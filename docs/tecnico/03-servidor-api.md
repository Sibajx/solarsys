# 03 · Servidor: API, base de datos y telemetría

**En una frase:** el servidor Solarsys es una aplicación FastAPI de un solo proceso que recibe por HTTPS los lotes
de datos de la placa ESP32-S3 y del puente de la estación Davis, los guarda en PostgreSQL (SQLite en desarrollo),
les contesta con órdenes (comandos, parámetros, horario de la corrida) y sirve el panel web React junto con una API
para las personas y un flujo «en vivo» (SSE).

**Dónde vive:**

- `servidor/app/` — el código de la API (este documento cubre el núcleo; la seguridad va en `06-seguridad.md`).
- `servidor/app/rutas/` — las rutas HTTP (`dispositivos.py`, `ota.py`, `cuentas.py`, `panel.py`).
- `servidor/app/servicios/` — la lógica (aquí: `telemetria.py`, `ota.py`; otras áreas: corridas, alertas, Davis…).
- `servidor/tests/` — pruebas con pytest.
- `servidor/Dockerfile`, `despliegue/docker-compose.yml`, `despliegue/initdb/` — cómo se empaqueta y arranca.
- `servidor/web/dist` — el panel ya compilado, que la API sirve como archivos estáticos.

Términos que se usan mucho:

- **FastAPI**: marco de Python para hacer APIs HTTP; cada función decorada con `@router.get/post…` es una ruta.
- **Dependencia (Depends)**: función que FastAPI ejecuta antes de la ruta (abrir la sesión de base, comprobar el
  rol…); si lanza un error, la ruta no corre.
- **Pydantic / esquema**: clase que describe la forma exacta de un JSON; lo que no cumple se rechaza con 422.
- **SQLAlchemy (asíncrono)**: biblioteca que traduce clases de Python a tablas SQL y consultas.
- **SSE (Server-Sent Events)**: una respuesta HTTP que no termina; el servidor va escribiendo «eventos» de texto y
  el navegador los recibe al instante. Es como el panel ve las lecturas en vivo.
- **Upsert**: «inserta, y si ya existe, actualiza (o no hagas nada)», en una sola sentencia atómica.
- **Epoch**: hora como número de segundos desde 1970-01-01 UTC.

---

## 1. Mapa del área

| Archivo | Responsabilidad | Líneas |
|---|---|---|
| `servidor/app/main.py` | Crea la app: arranque/parada, tareas de fondo, middleware de guardas y cabeceras, rutas, `/api/salud`, 404 → panel, archivos estáticos | 175 |
| `servidor/app/config.py` | Todas las variables `SOLARSYS_*` y sus validaciones | 160 |
| `servidor/app/database.py` | Motor SQLAlchemy asíncrono, fábrica de sesiones, `get_db` | 23 |
| `servidor/app/dependencias.py` | Atajo `DbDep` (sesión de base inyectada en las rutas) | 8 |
| `servidor/app/concurrencia.py` | `por_loop`: candados/semaforos asyncio por event loop | 20 |
| `servidor/app/modelos.py` | Las 19 tablas (clases ORM) y el tipo `Hora` (UTC siempre) | 269 |
| `servidor/app/tiempo.py` | Hora UTC, conversión epoch, hora de Oaxaca | 25 |
| `servidor/app/eventos.py` | `Difusor`: reparte mensajes a los clientes SSE | 38 |
| `servidor/app/esquemas.py` | Esquemas Pydantic de entrada/salida (placa, Davis, panel, cuentas) | 509 |
| `servidor/app/rutas/dispositivos.py` | `POST /placa/telemetria`, `GET /placa/ping`, `POST /davis` | 39 |
| `servidor/app/servicios/telemetria.py` | Procesa un lote de la placa y arma la respuesta | 171 |
| `servidor/app/rutas/ota.py` | Manifiesto y archivos de firmware, lista de versiones con sus notas | 28 |
| `servidor/app/servicios/ota.py` | Carpetas de versiones, manifiesto con SHA-256, validación de nombres, `notas.txt` para el panel | 126 |
| `servidor/app/servicios/estimacion.py` | A qué hora estará seca la corrida activa (detalle en `05-alertas-y-telegram.md`, 6.1); mantiene el pronóstico del sitio en la caché | 759 |
| `servidor/app/servicios/arranque.py` | «¿Conviene arrancar hoy?»: sol de hoy y mañana, lluvia y duración de corridas parecidas | 267 |
| `servidor/app/servicios/ficha_lote.py` | Ficha del lote del reporte: temperatura máxima, minutos sobre el tope, masa final | 121 |
| `servidor/app/servicios/tope_fruta.py` | Avance del secado y tope de la fruta por etapa, como la placa; versión de firmware que baja el tope o ventila sola | 165 |
| `servidor/app/rutas/panel.py` | Rutas del panel (estado, series, vivo, comandos, corridas, CSV, bitácora, estimación, arranque) | 604 |
| `servidor/app/rutas/cuentas.py` | Login, Mi cuenta, 2FA, Telegram, usuarios (detalle en `06-seguridad.md`) | 363 |
| `servidor/app/usuarios.py` | Programa de terminal para crear usuarios, restablecer claves, quitar 2FA | 100 |

### Flujo principal: un envío de la placa

```mermaid
sequenceDiagram
    participant P as Placa ESP32-S3
    participant CF as Cloudflare / nginx placa-lan
    participant MW as Middleware guardas (main.py)
    participant R as rutas/dispositivos.py
    participant T as servicios/telemetria.py
    participant DB as PostgreSQL
    participant D as Difusor SSE
    participant W as Panel (navegador)

    P->>CF: POST /api/v1/placa/telemetria (Bearer token, JSON ≤ 512 KB)
    CF->>MW: misma petición (+ CF-Connecting-IP)
    MW->>MW: Content-Length ≤ 512 KB; Authorization ⇒ sin chequeo de origen
    MW->>R: ruta
    R->>R: Pydantic valida Telemetria (422 si no)
    R->>R: placa_actual: SHA-256(token) en SOLARSYS_DISPOSITIVOS
    R->>T: procesar(db, "secador-1", datos)
    T->>DB: placa.ultimo_contacto/estado; upsert config; INSERT lecturas ON CONFLICT (placa,seq) DO NOTHING
    T->>DB: INSERT pulsos ON CONFLICT (placa,inicio) DO NOTHING; comandos hechos; eventos
    T->>DB: SELECT comandos pendientes (≤120 s), últimos parámetros, horario, (OTA)
    T->>DB: COMMIT
    T->>D: publicar lectura / pulso / estado / comando
    D-->>W: event: lectura … (SSE /api/v1/vivo)
    T-->>P: RespuestaTelemetria {hora_servidor, ultimo_seq_guardado, comandos, parametros, horario, config_recibida}
```

---

## 2. Análisis bloque a bloque

### 2.1 `servidor/app/config.py` — la configuración

Una sola clase `Settings` (`servidor/app/config.py:11`) hereda de `BaseSettings` de `pydantic-settings`: cada
atributo se llena con la variable de entorno del mismo nombre con prefijo `SOLARSYS_` (mayúsculas), o del archivo
`.env` del directorio de trabajo (`env_file=".env"`, `extra="ignore"`: variables desconocidas no rompen,
`servidor/app/config.py:12`). Al final se crea una instancia global `settings` (`servidor/app/config.py:105`), que
todo el código importa.

#### Tabla completa de variables

| Variable | Por omisión | Para qué sirve | Línea |
|---|---|---|---|
| `SOLARSYS_DATABASE_URL` | `sqlite+aiosqlite:///./solarsys.db` | Base de datos. En producción la pone `docker-compose.yml` como `postgresql+asyncpg://solarsys_app:…@db:5432/solarsys` | 19 |
| `SOLARSYS_CF_ACCESS_TEAM_DOMAIN` | `""` | Dominio del equipo de Cloudflare Access. Junto con el AUD activa la verificación del JWT de Access | 23 |
| `SOLARSYS_CF_ACCESS_AUD` | `""` | «Application Audience Tag» de la aplicación de Access | 24 |
| `SOLARSYS_AUTH_DESACTIVADA` | `false` | Quita el login (todos son admin «dev@local»). **Solo** se acepta con SQLite | 25 |
| `SOLARSYS_USUARIO_DEV` | `dev@local` | Nombre de la persona ficticia en modo sin login | 26 |
| `SOLARSYS_SESION_HORAS` | `12` | Vida máxima de una sesión desde el login (h) | 29 |
| `SOLARSYS_SESION_2FA_DIAS` | `30` | Vida máxima de una sesión abierta con el código de dos pasos (días) | |
| `SOLARSYS_SESION_2FA_INACTIVA_DIAS` | `7` | Días sin uso que cierran una sesión abierta con código | |
| `SOLARSYS_SESION_INACTIVA_MIN` | `120` | Minutos sin uso que cierran la sesión | 30 |
| `SOLARSYS_BLOQUEO_FALLOS` | `5` | Fallos de un usuario desde una misma IP que frenan ese par | 34 |
| `SOLARSYS_BLOQUEO_CUENTA_FALLOS` | `30` | Fallos seguidos de la cuenta (cualquier IP) que la bloquean | 35 |
| `SOLARSYS_BLOQUEO_MIN` | `15` | Duración de los bloqueos y ventana de los frenos (min) | 36 |
| `SOLARSYS_IP_MAX_FALLOS` | `20` | Intentos de login por IP dentro de la ventana | 37 |
| `SOLARSYS_IP_VENTANA_MIN` | `15` | Ventana del límite por IP (min) | 38 |
| `SOLARSYS_CLAVE_2FA` | `""` (secreta) | Llave de 32 bytes en base64 que cifra los secretos TOTP y firma los códigos de respaldo. Obligatoria con PostgreSQL | 42 |
| `SOLARSYS_DOS_PASOS` | `true` | Enciende/apaga la verificación en dos pasos | 44 |
| `SOLARSYS_DISPOSITIVOS` | `"{}"` | JSON `{"nombre": {"tipo": "placa"\|"davis", "token_sha256": "…"}}` | 47 |
| `SOLARSYS_OTA_DIR` | `./ota` (en Docker `/app/ota`) | Carpeta con versiones de firmware `<dir>/<version>/<archivos>` | 50 |
| `SOLARSYS_WEB_DIR` | `servidor/web/dist` (en Docker `/app/web`) | Panel compilado (Vite) | 54 |
| `SOLARSYS_DAVIS_URL` | `""` | API de la Raspberry de la Davis (por Tailscale). Vacío = no hay lector propio | 58 |
| `SOLARSYS_DAVIS_RELLENAR_DIAS` | `120` | Con la tabla `davis` vacía, cuántos días de histórico se traen al empezar | 59 |
| `SOLARSYS_PRESION_KPA` | `84.0` | Presión atmosférica media de Oaxaca para la humedad absoluta (kPa) | 61 |
| `SOLARSYS_MAX_EDAD_CMD_S` | `120` | Un comando más viejo que esto ya no se entrega a la placa (s) | 62 |
| `SOLARSYS_PLACA_FUERA_DE_LINEA_S` | `300` | Sin contacto más que esto, el panel muestra la placa «fuera de línea» (s) | 63 |
| `SOLARSYS_TELEGRAM_TOKEN` | `""` (secreta) | Token del bot de Telegram del servidor | 67 |
| `SOLARSYS_TELEGRAM_CHAT` | `""` | Chat de grupo opcional para alertas, corridas y placa | 68 |
| `SOLARSYS_URL_PANEL` | `""` | URL pública del panel; con ella el aviso de fin de corrida trae el enlace al reporte | 69 |
| `SOLARSYS_AVISO_SECO_MIN` | `45` | «Ya está seco»: minutos que el peso lleva sin bajar… | 70 |
| `SOLARSYS_AVISO_SECO_G` | `5.0` | …más de estos gramos | 71 |
| `SOLARSYS_AVISO_SECO_PCT` | `1.0` | …o de este % del peso inicial, lo que sea mayor (también: a cuánto del peso de seca la hora estimada da la fruta por lista) | 72 |
| `SOLARSYS_AVISO_SECO_T_MIN_C` | `35.0` | «Ya está seco»: con las charolas más frías que esto (noche, nublado) el peso tampoco baja y no se avisa | 73 |
| `SOLARSYS_AVISO_SECO_FRUTA_PCT` | `50.0` | Si la corrida es de fruta, no se da por seca antes de perder este % de su peso (el mango queda en 16–19 %) | 74 |
| `SOLARSYS_ESTIMACION_VENTANA_MIN` | `90` | «A qué hora estará seca»: minutos de **sol útil** (la noche no cuenta) de pesos para el ajuste | 76 |
| `SOLARSYS_ESTIMACION_CALENTAMIENTO_MIN` | `120` | Minutos de sol útil del principio de cada día que no entran al ajuste (la báscula se corre mientras el secador se calienta); la ventana se alarga para tener sus 90 min. Mientras tanto: solo días anteriores, nunca «sin bajar» ni aviso por Telegram | 77 |
| `SOLARSYS_ESTIMACION_NOCHE_AJUSTE_MIN` | `180` | Minutos de sol útil tras el calentamiento con cuyo ajuste se calcula el peso al alba para medir lo que la fruta perdió de noche (la noche cuenta desde `SOLARSYS_ESTIMACION_VENTANA_MIN` de ellos; no puede ser menor que esa: el servidor no arranca) | 78 |
| `SOLARSYS_ESTIMACION_SUAVIZADO_MIN` | `180` | La hora que se informa es la más temprana de las calculadas con el corte de ahora y los de 1, 2, … horas antes dentro de estos minutos: un pico suelto de la báscula o una nube no medida no la atrasan. La de una hora antes tiene que existir | 79 |
| `SOLARSYS_ESTIMACION_AVANCE_MIN` | `0.3` | Antes de este avance no se estima | 80 |
| `SOLARSYS_ESTIMACION_AVANCE_AVISO` | `0.5` | Primer aviso por Telegram desde este avance | 81 |
| `SOLARSYS_ESTIMACION_CAMBIO_MIN` | `60` | Otro aviso si la hora se atrasa esto o más (min); cuenta para el máximo | 82 |
| `SOLARSYS_ESTIMACION_ADELANTO_MIN` | `30` | Otro aviso si la hora se adelanta esto o más (min), siempre: no cuenta para el máximo | 83 |
| `SOLARSYS_ESTIMACION_MAX_AVISOS` | `3` | Avisos de hora estimada por corrida que cuentan (el primero y los de atraso), como mucho; 0 los apaga todos | 84 |
| `SOLARSYS_SOL_UTIL_W_M2` | `200.0` | Radiación de Open-Meteo desde la que una hora cuenta como de sol útil (para la energía y las horas de sol). Con Davis, la estimación y el arranque usan 200 × r (r = escala Davis / Open-Meteo, `estimacion.escala`) | 85 |
| `SOLARSYS_ARRANQUE_SOL_MIN_H` | `3.0` | «¿Conviene arrancar hoy?»: aviso suave si hoy quedan menos horas de sol útil que estas | 86 |
| `SOLARSYS_ARRANQUE_LLUVIA_PCT` | `60.0` | …o si la probabilidad de lluvia de hoy llega a este % | 87 |
| `SOLARSYS_ALERTA_SIN_CONEXION_MIN` | `15` | Placa callada más que esto = alerta «sin conexión» | 86 |
| `SOLARSYS_ALERTA_CONFIRMAR_S` | `180` | Una condición se avisa (y se da por resuelta) tras durar esto | 87 |
| `SOLARSYS_ALERTA_T_MAX` | `65.0` | °C máximos en cualquier TH; vacío/None apaga | 88 |
| `SOLARSYS_ALERTA_T_MIN` | `None` | °C mínimos; None apaga | 89 |
| `SOLARSYS_ALERTA_MARGEN_CONDENSACION_C` | `2.0` | °C mínimos entre T de una charola y su punto de rocío con producto adentro | 91 |
| `SOLARSYS_ALERTA_GANA_PESO_MIN` | `60` | El producto gana peso (toma humedad del aire): ventana en minutos; 0 apaga, si no al menos 15 | 100 |
| `SOLARSYS_ALERTA_GANA_PESO_G` | `10.0` | …más de estos gramos… | 101 |
| `SOLARSYS_ALERTA_GANA_PESO_PCT` | `0.5` | …o de este % del peso actual, lo que sea mayor | 102 |
| `SOLARSYS_ALERTA_SENSOR_TRABADO_MIN` | `30` | Minutos con T y HR idénticas en un TH = sensor trabado (0 apaga) | 93 |
| `SOLARSYS_ALERTA_DAVIS_SIN_DATOS_MIN` | `30` | Minutos sin datos nuevos de la Davis (0 apaga) | 95 |
| `SOLARSYS_DOCS` | `false` | Publica `/api/docs` y `/api/openapi.json` (solo desarrollo) | 102 |
| `SOLARSYS_MAX_CUERPO_BYTES` | `524288` (512 KiB) | Tope del cuerpo de cualquier petición que cambia algo; la telemetría más grande ronda 60 KB | 104 |
| `SOLARSYS_MAX_VIVO` | `20` | Conexiones SSE simultáneas del panel | 106 |

Las variables de alertas, Telegram y Davis se explican a fondo en los documentos de esas áreas; aquí solo importa
que viven en el mismo `Settings`.

#### `_sin_puerta_trasera` (`servidor/app/config.py:79-95`)

Validador que corre al crear `Settings`. Si falla, **la API no arranca** (es un `ValueError` al importar
`app.config`). Comprueba tres cosas:

1. `auth_desactivada` con una base que no empieza por `sqlite` → error (`:82-83`). Así nadie puede dejar la API de
   producción (PostgreSQL) sin login por un descuido en el `.env`.
2. `davis_url` no vacía y sin `http://`/`https://` → error (`:84-85`).
3. Si hay `clave_2fa` **o** la base no es SQLite, la clave debe decodificar en base64 estricto a exactamente
   32 bytes (`:86-94`). Con PostgreSQL es obligatoria; en SQLite sin clave, `dos_pasos.py` usa una de desarrollo.

#### `tabla_dispositivos` (`servidor/app/config.py:118-119`)

Propiedad con caché que convierte el texto JSON de `SOLARSYS_DISPOSITIVOS` en un `dict`. El validador
`_revisar_dispositivos` (`:103-116`) lo revisa **al arrancar**: un JSON mal escrito impide que la API arranque, con un
mensaje claro (`f65acc4`).

### 2.2 `servidor/app/database.py` y `dependencias.py` — conexión a la base

- `Base` (`servidor/app/database.py:9`): clase raíz de todos los modelos ORM; su `metadata` sabe qué tablas
  existen.
- `engine = create_async_engine(settings.database_url, pool_pre_ping=True)` (`:13`): el «motor» con un *pool*
  (reserva) de conexiones. `pool_pre_ping` hace un ping antes de prestar una conexión, para no usar una que
  PostgreSQL ya cerró (por ejemplo tras reiniciar el contenedor `db`).
- `SesionLocal = async_sessionmaker(engine, expire_on_commit=False)` (`:14`): fábrica de sesiones. Con
  `expire_on_commit=False` los objetos siguen legibles después de `commit()` sin volver a consultar la base (útil
  en código asíncrono, donde una carga perezosa fallaría).
- `get_db()` (`:17-23`): generador que abre una sesión por petición y, si la ruta lanza una excepción, hace
  `rollback()` antes de propagarla. `DbDep` (`servidor/app/dependencias.py:8`) es el atajo
  `Annotated[AsyncSession, Depends(get_db)]` que reciben las rutas.

**Creación del esquema / migraciones.** No hay herramienta de migraciones (no hay Alembic en
`servidor/requirements.txt`). Las tablas se crean con `Base.metadata.create_all` al arrancar
(`servidor/app/main.py:92-93`) y también en el programa de terminal (`servidor/app/usuarios.py:91-92`).
`create_all` solo crea tablas que **no existen**; nunca agrega columnas a una tabla existente. Por eso, cuando hizo
falta guardar datos nuevos de una persona, se crearon tablas aparte (`Perfil`, `ClaveTemporal`, `IpConfiable`,
`Totp`…) en lugar de columnas en `usuario`: lo dice el comentario de `servidor/app/modelos.py:195`.

**Rol de base de datos.** En producción la API entra con el rol `solarsys_app`, creado por
`despliegue/initdb/10-rol-app.sh:8` con `NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION` y permisos
`CONNECT` + `USAGE, CREATE ON SCHEMA public` (`:9-10`). Detalle en `06-seguridad.md`.

### 2.3 `servidor/app/concurrencia.py` — candados por event loop

`por_loop(fabrica)` (`servidor/app/concurrencia.py:10-20`) devuelve una función que entrega un objeto asyncio
(Lock, Semaphore) **propio del event loop que está corriendo**, guardado en un `WeakKeyDictionary`. Motivo (lo dice
el docstring, `:1`): en las pruebas cada prueba abre su propio loop y un `asyncio.Lock` creado en otro loop fallaría;
en producción hay uno solo. Lo usan `claves._tope` (semáforo de 2 verificaciones argon2) y
`usuarios._candado_admins`.

### 2.4 `servidor/app/tiempo.py` — horas

| Función | Qué hace | Línea |
|---|---|---|
| `OAXACA` | Zona fija UTC−6 («México ya no cambia de horario») | 3 |
| `ahora()` | `datetime.now(UTC)` — toda hora del servidor es UTC con zona | 6 |
| `a_epoch(h)` | `datetime` → segundos enteros (o None) | 10 |
| `de_epoch(s)` | segundos → `datetime` UTC | 14 |
| `utc(h)` | Si la hora no trae zona (SQLite), se asume UTC | 18 |
| `hora_local(h)` | `HH:MM` en hora de Oaxaca, para los avisos | 23 |

Decisión: todo se guarda y calcula en UTC; solo se convierte a hora local al mostrar (avisos de Telegram, panel).

### 2.5 `servidor/app/modelos.py` — las tablas

#### El tipo `Hora` (`servidor/app/modelos.py:13-32`)

`_HoraUTC` es un `TypeDecorator`: envuelve `DateTime(timezone=True)`. Al guardar convierte cualquier hora con zona
a UTC y, si la base es SQLite (que no guarda zonas), le quita la zona (`:19-24`). Al leer, si viene sin zona, se la
pone como UTC (`:26-29`). Resultado: el código siempre recibe horas «conscientes» en UTC, sea PostgreSQL o SQLite.

`Json = JSON().with_variant(JSONB(), "postgresql")` (`:10`): en PostgreSQL las columnas JSON son `JSONB` (binario,
indexable); en SQLite, JSON en texto.

#### Diagrama entidad-relación

Las relaciones con línea continua son llaves foráneas reales (`ForeignKey`); las punteadas son **relaciones
lógicas** (columnas que guardan el id pero sin restricción en la base).

```mermaid
erDiagram
    PLACA {
        string nombre PK "≤64"
        string fw_version "≤32"
        datetime ultimo_contacto
        json estado
        int ultimo_seq
    }
    CONFIG_PLACA {
        string placa PK "≤64"
        json config
        datetime recibida
    }
    LECTURA {
        int id PK
        string placa "UNIQUE(placa,seq)"
        int seq
        datetime hora "índice ix_lectura_hora"
        datetime hora_servidor
        bool hora_estimada
        float t1_hr1_ha1_a_t4_hr4_ha4 "12 columnas"
        float peso_g
        float i_vent_a
        bool vent_on
        string modo "≤16"
        string estrategia "≤16"
        string motivo "≤32"
        int bloque_id
        int corrida_id "índice"
        int version_parametros
    }
    PULSO {
        int id PK
        string placa "UNIQUE(placa,inicio)"
        datetime inicio "índice"
        datetime fin
        string motivo
        string motivo_fin
        string estrategia
        int bloque_id
        int corrida_id
        json params
    }
    DAVIS {
        int id PK
        datetime hora "índice"
        bool en_linea
        float t
        float hr
        float ha
        float rocio
        float vpd
        float solar
        float uv
        float viento
        json datos
    }
    CORRIDA {
        int id PK
        string nombre "≤120"
        string producto
        float masa_inicial_g
        float caudal_m3_h
        text notas
        json plan
        int repeticiones
        string estado "único parcial si 'activa'"
        datetime inicio
        datetime fin
        int version_horario
        string creado_por
        int sitio_id FK "índice"
        float t_max_fruta_c
    }
    SITIO {
        int id PK
        string nombre "≤120, UNIQUE"
        float lat
        float lon
        float altitud_m
        datetime inicio
        datetime fin "único parcial si vacío (uq_sitio_activo)"
        int anterior_id FK
        string creado_por
    }
    BLOQUE {
        int id PK
        int corrida_id FK "índice"
        int orden
        string estrategia
        json valores
        datetime inicio
        datetime fin
        bool intervenido
    }
    PARAMETROS {
        int version PK
        string estrategia
        json valores
        string creado_por
        datetime creado
    }
    COMANDO {
        int id PK
        string placa
        string tipo "≤32"
        json args
        string creado_por
        datetime creado "índice"
        datetime entregado
        datetime hecho
        string resultado "≤64"
    }
    EVENTO {
        int id PK
        datetime hora "índice"
        string placa
        string tipo "≤48"
        json detalle
    }
    USUARIO {
        int id PK
        string nombre "UNIQUE ≤32"
        string clave_hash
        string rol
        bool activo
        datetime creado
        int fallos
        datetime bloqueado_hasta
        datetime ultimo_login
    }
    PERFIL {
        int usuario_id PK,FK
        string nombre_visible "≤64"
    }
    SESION {
        string token_sha256 PK
        int usuario_id FK "índice"
        datetime creada
        datetime ultimo_uso
        string ip "≤64"
    }
    TELEGRAM_ENLACE {
        int usuario_id PK,FK
        bigint chat_id "UNIQUE"
        string alias
        datetime conectado
        json temas
    }
    TELEGRAM_CODIGO {
        string codigo_sha256 PK
        int usuario_id FK "índice"
        datetime vence
    }
    IP_CONFIABLE {
        int usuario_id PK,FK
        string ip_sha256 PK
        datetime ultimo
    }
    CLAVE_TEMPORAL {
        int usuario_id PK,FK
        datetime desde
    }
    TOTP {
        int usuario_id PK,FK
        string secreto_cifrado
        datetime activo_desde
        bigint ultimo_paso
    }
    TOTP_RESPALDO {
        int id PK
        int usuario_id FK "índice"
        string codigo_hmac "UNIQUE"
        datetime usado
    }

    CORRIDA ||--o{ BLOQUE : "corrida_id (FK)"
    SITIO ||--o{ CORRIDA : "sitio_id (FK)"
    SITIO |o--o| SITIO : "anterior_id (FK, el sitio que dejó)"
    USUARIO ||--o| PERFIL : "ON DELETE CASCADE"
    USUARIO ||--o{ SESION : "ON DELETE CASCADE"
    USUARIO ||--o| TELEGRAM_ENLACE : "ON DELETE CASCADE"
    USUARIO ||--o{ TELEGRAM_CODIGO : "ON DELETE CASCADE"
    USUARIO ||--o{ IP_CONFIABLE : "ON DELETE CASCADE"
    USUARIO ||--o| CLAVE_TEMPORAL : "ON DELETE CASCADE"
    USUARIO ||--o| TOTP : "ON DELETE CASCADE"
    USUARIO ||--o{ TOTP_RESPALDO : "ON DELETE CASCADE"
    PLACA ||..o{ LECTURA : "placa (lógica)"
    PLACA ||..o| CONFIG_PLACA : "placa (lógica)"
    PLACA ||..o{ PULSO : "placa (lógica)"
    PLACA ||..o{ COMANDO : "placa (lógica)"
    CORRIDA ||..o{ LECTURA : "corrida_id (lógica)"
    BLOQUE ||..o{ LECTURA : "bloque_id (lógica)"
    BLOQUE ||..o{ PULSO : "bloque_id (lógica)"
    PARAMETROS ||..o{ LECTURA : "version_parametros (lógica)"
```

#### Tabla por tabla

**`placa`** (`servidor/app/modelos.py:35-41`) — una fila por placa que ha hablado. Se crea sola en el primer envío
(`servidor/app/servicios/telemetria.py:79-81`).

| Columna | Tipo | Significado |
|---|---|---|
| `nombre` | String(64), PK | Nombre del dispositivo en `SOLARSYS_DISPOSITIVOS` (p. ej. `secador-1`) |
| `fw_version` | String(32) | Última versión de firmware informada |
| `ultimo_contacto` | Hora | Llegada del último envío (hora del servidor) |
| `estado` | Json | Último `estado` reportado (modo, versión de parámetros/horario, RSSI, memoria, alarmas…) |
| `ultimo_seq` | Integer, def. 0 | El `seq` más alto guardado; se devuelve como `ultimo_seq_guardado` |

**`config_placa`** (`:44-49`) — la última configuración **no secreta** que mandó la placa; el panel la muestra en
solo lectura. PK = `placa`; columnas `config` (Json) y `recibida` (Hora).

**`lectura`** (`:52-81`) — una fila por ciclo de medición de la placa.

- Restricciones: `UniqueConstraint("placa", "seq")` (la llave de **deduplicación**: el mismo número de secuencia de
  la misma placa no se guarda dos veces) e `Index("ix_lectura_hora", "hora")` para los rangos de tiempo
  (`:54`). Además `corrida_id` tiene índice propio (`index=True`, `:80`), para el CSV y los resúmenes por corrida.
- `hora`: hora de la medición (de la placa, o estimada); `hora_servidor`: cuándo llegó; `hora_estimada`: True si
  `hora` se calculó en el servidor (`:58-60`).
- `t1..t4`, `hr1..hr4`, `ha1..ha4`: temperatura (°C), humedad relativa (%) y humedad absoluta (g/kg) de los cuatro
  sensores CWT-TH (TH1…TH4) (`:61-72`).
- `peso_g` (g), `i_vent_a` (corriente del ventilador, A), `vent_on` (ventilador encendido) (`:73-75`).
- `modo` (≤16), `estrategia` (≤16), `motivo` (≤32): qué hacía el control en ese instante (`:76-78`).
- `bloque_id`, `corrida_id`, `version_parametros`: a qué bloque/corrida/versión de parámetros pertenece
  (`:79-81`).

**`pulso`** (`:84-96`) — cada encendido del ventilador. `UniqueConstraint("placa", "inicio")` deduplica reenvíos;
`inicio` tiene índice. `motivo`/`motivo_fin` (≤32) explican por qué empezó y terminó; `params` (Json) guarda los
parámetros usados.

**`davis`** (`:99-112`) — un minuto de la estación Davis: `t`, `hr`, `ha`, `rocio`, `vpd`, `solar` (W/m²), `uv`,
`viento`, `en_linea`, y `datos` con el cuerpo completo. Índice en `hora`.

**`corrida`** (`:115-133`) — un experimento de secado. `plan` (Json) es la lista
`[{"estrategia","valores","duracion_min"}]`; `estado` es `borrador|activa|terminada`; `version_horario` sube cada
vez que cambia el horario que debe recibir la placa. Restricción clave: el índice **único parcial**
`uq_corrida_activa` sobre `estado` solo donde `estado = 'activa'` (`:118-120`), en PostgreSQL y SQLite: la base
misma impide dos corridas activas («la placa solo sigue un horario»).

**`bloque`** (`:136-145`) — cada tramo del horario de una corrida (`ForeignKey("corrida.id")`, con índice).
`intervenido` se pone True la primera vez que alguien manda un pulso manual dentro del bloque.

**`parametros`** (`:148-154`) — versiones de los parámetros de la estrategia; `version` es autoincremental y la
placa compara con la suya. Es **global** (no por placa).

**`comando`** (`:157-167`) — órdenes del panel para la placa. Ciclo: `creado` → `entregado` (primera vez que salió
en una respuesta) → `hecho` + `resultado` (cuando la placa lo confirma). Índice en `creado`.

**`evento`** (`:170-176`) — la bitácora: `hora` (índice), `placa` (opcional), `tipo` (≤48), `detalle` (Json). La
escriben el servidor (logins, usuarios, corridas, parámetros…) y la placa (sus propios eventos).

Tablas de personas y seguridad (`usuario`, `perfil`, `sesion`, `telegram_enlace`, `telegram_codigo`,
`ip_confiable`, `clave_temporal`, `totp`, `totp_respaldo`, `servidor/app/modelos.py:179-269`): se describen en
`06-seguridad.md`. Todas sus llaves foráneas a `usuario.id` llevan `ondelete="CASCADE"`.

### 2.6 `servidor/app/eventos.py` — el difusor en vivo

`Difusor` (`servidor/app/eventos.py:7-35`) es un «tablón de anuncios» en memoria:

- `_colas`: conjunto de colas `asyncio.Queue`, una por navegador conectado a `/api/v1/vivo`, de tamaño máximo
  `max_cola=200` mensajes (`:8-10`).
- `suscribir(maximo)` (`:12-18`): crea una cola; si ya hay `maximo` suscriptores devuelve `None` (la ruta responde
  429). El máximo viene de `SOLARSYS_MAX_VIVO=20`.
- `cancelar(cola)` (`:20-21`): la quita al desconectarse.
- `publicar(tipo, datos)` (`:23-31`): arma el texto SSE `event: <tipo>\ndata: <json>\n\n` (con `default=str`, para
  que fechas se serialicen) y lo mete en cada cola sin esperar. Si una cola está llena (navegador lento) **descarta
  el mensaje más viejo** y mete el nuevo: el servidor nunca se bloquea por un cliente lento.
- Una instancia global `difusor` (`:38`).

Decisión de diseño: al vivir en memoria, todo debe correr en **un solo proceso**; por eso el `Dockerfile` arranca
uvicorn con `--workers 1` (`servidor/Dockerfile:41-43`).

Tipos de evento que se publican: `lectura`, `pulso`, `estado`, `comando` (telemetría), `davis`
(`servidor/app/rutas/dispositivos.py:37`), `comando_nuevo` y `corrida` (`servidor/app/rutas/panel.py`), y
`sesion_vencida` (lo emite el propio flujo `/vivo`). El lector Davis también publica `davis` (`servidor/app/servicios/davis.py:116`); ver su
documento.

### 2.7 `servidor/app/main.py` — la aplicación

#### Constantes y cabeceras (`servidor/app/main.py:25-44`)

- `mimetypes.add_type("application/manifest+json", ".webmanifest")` (`:26`): el manifiesto de la PWA sale con su
  tipo correcto.
- `VERSION = "1.0.0"` (`:28`).
- `CABECERAS` (`:32-43`): cabeceras de seguridad que se agregan a **toda** respuesta (CSP, `nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, `Permissions-Policy`, HSTS de 1 año). Ver
  `06-seguridad.md`.
- `METODOS_SEGUROS = {"GET", "HEAD", "OPTIONS"}` (`:44`).

#### `origen_ajeno(request)` (`:47-61`)

Protección CSRF (que otro sitio no pueda hacer que el navegador de una persona logueada mande una orden). Devuelve
True (rechazar) si la petición cambia algo, no trae `Authorization` y el navegador dice que viene de otro sitio
(`Sec-Fetch-Site` distinto de `same-origin`/`none`) o su `Origin` no coincide con el host. Detalle en
`06-seguridad.md`.

#### `_tareas_periodicas()` (`:71-101`)

Bucle infinito que cada **60 s** abre sesiones nuevas y corre, cada una en su propio `try` (si una falla, se registra
con `log.exception` y las demás siguen):

1. `corridas.actualizar_estados` + `usuarios.purgar_sesiones` + `telemetria.expirar_comandos` (`:76-78`) — avanza
   corridas por horario, borra sesiones vencidas y marca los comandos sin confirmar.
2. `corridas.revisar_secado` (`:83`) — aviso «ya está seco».
3. `estimacion.revisar` (`:88`) — hora estimada de la corrida activa (aviso por Telegram) y, **con o sin corrida
   activa**, el pronóstico del sitio en la caché (una consulta a Open-Meteo por hora; sin corrida, un error queda en
   el log y no corta la tarea). El cálculo de la hora corre en un hilo para no frenar el event loop.
4. `alertas.revisar` (`:93`) — condiciones de alerta.
5. `avisos.avisador.revisar` (`:98`) — manda a Telegram lo nuevo de la bitácora.

Los detalles de 1–5 están en los documentos de corridas y alertas (`05`, §6.1 para la estimación).

#### `ciclo_de_vida(app)` (`:90-108`) — arranque y parada

Al arrancar:

1. `Base.metadata.create_all` (`:92-93`): crea las tablas que falten.
2. `claves.hash_ficticio` en el threadpool (`:94`): precalcula un hash argon2 (≈64 MiB y unos cientos de ms) para
   que el primer login con usuario inexistente no lo calcule bloqueando el event loop.
3. `avisos.avisador.iniciar(s)` (`:95-96`): marca lo que ya está en la bitácora como avisado, para no repetir avisos
   viejos tras un reinicio.
4. Crea las tareas de fondo: siempre `_tareas_periodicas`; `bot.escuchar` si Telegram está configurado; y
   `davis.escuchar` si hay `SOLARSYS_DAVIS_URL` (`:97-101`).

Al parar: cancela las tareas, espera a que terminen ignorando `CancelledError`, y cierra el motor
(`engine.dispose()`) (`:103-108`).

#### `crear_app()` (`:111-172`)

1. `FastAPI(...)` con `docs_url`/`openapi_url` solo si `SOLARSYS_DOCS=true`; `redoc_url=None` (`:112-114`). En
   producción no se publica la descripción de la API.
2. **Middleware `guardas`** (`:116-135`), que envuelve cada petición:
   - En métodos que cambian algo: si no hay `Content-Length` pero sí `Transfer-Encoding` (cuerpo «en trozos») →
     **411** (`:120-121`); si `Content-Length` no es un número o pasa de `max_cuerpo_bytes` (512 KiB) → **413**
     (`:122-123`). Así un cuerpo enorme se rechaza antes de leerlo.
   - Si la ruta empieza por `/api/` y `origen_ajeno` → **403** «Origen no permitido» (`:124-125`).
   - Tras la respuesta: agrega `CABECERAS` con `setdefault` (no pisa las que la ruta haya puesto) (`:127-128`).
   - Fuera de `/api/` (el panel): `/assets/*` lleva `Cache-Control: public, max-age=31536000, immutable` (los
     archivos llevan huella en el nombre); todo lo demás (`index.html`, `tema.js`, manifiesto) `no-cache`, para que
     tras un despliegue se vea el panel nuevo al recargar (`:129-134`).
3. Incluye los cuatro routers con prefijo `/api/v1` (`:136-139`).
4. `GET /api/salud` (`:141-149`): sin autenticación. Si la petición trae `CF-Connecting-IP` (llegó por Cloudflare o
   por el nginx de la red local, que la pone) solo responde `{"ok": true}`; si no (monitoreo local en localhost,
   el `HEALTHCHECK` del contenedor) agrega `version`, `placas_hace_s` (`{nombre: segundos o null}` por cada placa
   de `SOLARSYS_DISPOSITIVOS`; sin ninguna en la config, las que ya hablaron; `null` = aún no se conecta),
   `placa_hace_s` (por compatibilidad: la **más callada** de las que ya hablaron, así una placa caída no queda tapada
   por otra que sí envía) y `davis_hace_s`.
5. Manejador de `RequestValidationError` (`:151-159`): responde 422 con `loc`, `msg`, `type` de cada error, **sin**
   `input` ni `ctx` (no devuelve lo que mandó el cliente, y un NaN no rompe el JSON de la respuesta). Registra un
   `warning` con la ruta y hasta 5 campos (sin valores).
6. Manejador de 404 (`:161-168`): si la ruta no es de la API y existe `web_dir/index.html`, devuelve `index.html`
   (así funcionan las rutas internas del panel, que es una SPA — aplicación de una sola página); en la API, JSON
   `{"detail": …}`.
7. Si existe `web_dir`, monta `StaticFiles(..., html=True)` en `/` (`:170-171`): sirve el panel compilado.

`app = crear_app()` (`:175`) es lo que arranca uvicorn (`app.main:app`).

### 2.8 `servidor/app/esquemas.py` — la forma de los datos

Constantes:

| Constante | Valor | Por qué | Línea |
|---|---|---|---|
| `Estrategia` | `testigo, tiempo, humedad, exploracion, manual` | Estrategias de control conocidas | 8 |
| `TipoComando` | `pulso_manual, estrategia, detener, reanudar, tara, calibrar, ota, reiniciar` | Comandos válidos | 9 |
| `SENSORES` | `TH1..TH4` | Los únicos sensores que se guardan | 10 |
| `Epoch` | entero 0 … 4 102 444 800 (año 2100) | Una hora absurda haría fallar el lote entero | 13 |
| `Valores` | dict ≤24 claves (≤32 car.) de escalares | Viajan a la RAM de la placa; sin anidar | 15-16 |
| `MAX_BLOQUES` | 48 | El horario completo se guarda en la flash de la placa | 20 |

#### Placa → servidor

- `LecturaSensor` (`:24-28`): `t`, `hr`, `ha` opcionales; sin NaN/Infinity.
- `LecturaEntrada` (`:31-50`): `seq ≥ 0`; `hora` (Epoch o None si la placa no tiene hora válida); `edad_s`
  (0 … 10 años en s: cuánto llevaba guardada la lectura al enviarla); `th` (dict de sensores; el validador
  `solo_sensores_conocidos` descarta claves que no sean TH1–TH4, `:47-50`); `peso_g`, `i_vent_a`, `vent_on`,
  `modo` (≤16), `estrategia` (≤16), `motivo` (≤32), ids.
- `PulsoEntrada` (`:53-62`): `inicio`, `fin` (Epoch), motivos, estrategia, ids, `params_usados` (`Valores`).
- `ComandoHecho` (`:65-68`): `id`, `resultado` (≤64).
- `EventoEntrada` (`:71-75`): `hora` opcional, `tipo` (≤48), `detalle` (`Valores`).
- `EstadoPlacaEntrada` (`:78-93`): `modo`, `version_parametros` y `version_horario` (por omisión 0),
  `corrida_id`, `hora_valida`, `rssi`, `mem_libre`, `uptime_s`, `alarmas` (≤20 textos de ≤80), `errores_bus`
  (≤8), `pendientes`, `fw`. Claves extra se ignoran.
- `SensorConfig` y `ConfigPlacaEntrada` (`:100-126`): **lista cerrada** de valores no secretos de la configuración
  (modo, SSID, periodos, pin del relé, presión, límites del pulso, zona horaria, watchdog, OTA, hasta 8 sensores con
  dirección Modbus 0–255). `extra="ignore"`: si la placa mandara una clave de Wi-Fi o un token, se descarta sin
  guardarse. Usa `StrictInt`/`StrictBool` (no acepta `"5"` por 5) y `SIN_CONTROL` (sin caracteres de control).
- `Telemetria` (`:129-159`): el lote completo. Topes: `lecturas ≤ 500`, `pulsos ≤ 200`, `comandos_hechos ≤ 100`,
  `eventos ≤ 100`, `fw_version ≤ 32`. El validador previo `_config_aparte` (`:142-155`): (a) borra cualquier
  `config_invalida` que mande el cliente (solo la pone el servidor); (b) si `config` no valida, la cambia por `None`
  y anota en `config_invalida` **la ruta del campo** que falló (p. ej. `sensores.0.direccion`, máx. 64 car.), nunca
  su valor. Así una config mala no tira las lecturas del mismo envío. `trae_config` (`:157-159`) dice si el envío
  traía config (válida o no), para responder `config_recibida`.

#### Servidor → placa

`ComandoSalida`, `BloquePlaca`, `HorarioPlaca`, `ParametrosPlaca`, `OtaPlaca` y `RespuestaTelemetria`
(`:162-207`). `RespuestaTelemetria` lleva `hora_servidor` (epoch, la placa puede ajustar su reloj),
`ultimo_seq_guardado`, `comandos`, `parametros` (o None), `horario` (o None), `ota` (siempre None hoy) y
`config_recibida` (la placa deja de mandar su config cuando la ve en True).

#### Davis

`DavisEntrada` (`:210-237`): `extra="allow"` (se guardan las claves extra del puente, como `calidad`, `edad_seg`…),
con el validador `_acotar` (`:216-228`): máximo 40 claves, nombres ≤32 caracteres, sin objetos ni listas
anidados, textos ≤200. Campos conocidos: `en_linea`, `t`, `hr`, `rocio`, `vpd`, `solar`, `uv`, `viento`.

#### Panel

`ParametrosEntrada/Salida` (`:241-251`), `ComandoEntrada` (`:254-286`) con validación por tipo:

| Tipo | Argumento obligatorio | Rango |
|---|---|---|
| `pulso_manual` | `dur_s` | 1–600 s (se guarda como entero) |
| `estrategia` | `clave` | una de las 5 estrategias |
| `calibrar` | `peso_ref_g` | >0 y ≤50 000 g |
| `ota` | `version` | texto de 1–32 caracteres |
| los demás | — | `args` se vacía |

`PasoPlan` (duración 1–1440 min), `CorridaEntrada` (nombre 1–120, notas ≤5000, plan de 1–20 pasos, repeticiones
1–200, y plan × repeticiones ≤ `MAX_BLOQUES`=48), y los esquemas de salida de corridas y bloques
(`:301-353`). Los de cuentas, 2FA y Telegram (`:356-509`) se explican en `06-seguridad.md`.

### 2.9 `servidor/app/rutas/dispositivos.py` — entrada de la placa y la Davis

| Ruta | Quién | Qué hace | Línea |
|---|---|---|---|
| `POST /api/v1/placa/telemetria` | token de placa | Llama a `telemetria.procesar` y devuelve `RespuestaTelemetria` | 18-20 |
| `GET /api/v1/placa/ping` | token de placa | Prueba de conexión de la consola: `{placa, hora_servidor}`; no toca estado ni `ultimo_contacto` | 23-26 |
| `POST /api/v1/davis` | token del puente Davis | Guarda un minuto Davis y lo publica en vivo | 29-39 |

`recibir_davis` (`:29-39`): si `en_linea`, calcula la humedad absoluta con
`psicrometria.humedad_absoluta_g_kg(t, hr, presion_kpa)` (el **mismo** módulo que usa la placa:
`firmware_micropython/psicrometria.py`, copiado a la imagen en `servidor/Dockerfile:34`; devuelve None si falta un
dato). Redondea a 3 decimales, guarda la fila con `hora=ahora()` (hora del servidor, no la del puente) y `datos` con
el cuerpo completo, hace commit y publica `davis` con hora, t, hr, ha, solar y en_linea.

### 2.10 `servidor/app/servicios/telemetria.py` — cómo entra un lote

#### Constantes

- `FUTURO_MAX = timedelta(minutes=5)` (`servidor/app/servicios/telemetria.py:18`): una hora de lectura más de 5 min
  por delante de la llegada no se cree (reloj de la placa mal puesto).
- `_NUM` (`:19`): TH1→"1"… para armar los nombres de columna `t1`, `hr1`, `ha1`…
- `RESERVADOS` (`:58-59`): prefijos de tipos de evento que solo escribe el servidor: `sesion_`, `usuario_`, `2fa_`,
  `telegram_`, `perfil_`, `corrida_`, `parametros`, `alerta` y `bloque_`.

#### `_insert(sesion)` (`:22-23`)

Devuelve el `insert` de PostgreSQL o de SQLite según el dialecto, porque `ON CONFLICT` es específico de cada uno.

#### `_fila_lectura(placa, lec, recibido)` (`:26-42`)

Convierte una `LecturaEntrada` en un dict de columnas:

- Si `hora_creible(hora, recibido)` la acepta (entre el 1 ene 2025 y `recibido + 5 min`, `telemetria.py:23-28`) → se
  usa tal cual, `hora_estimada=False`.
- Si no trae hora, es de antes de NTP (año 2000) o «del futuro» → `hora = recibido − edad_s`, `hora_estimada=True`. Ejemplo: llega a las
  12:00:00 con `edad_s=600` → se guarda 11:50:00 estimada.
- Por cada TH1–TH4: si no vino, sus tres columnas quedan `None`.

Decisión: no se rechaza la lectura por una hora mala (se perdería el dato); se corrige y se marca.

#### `tipo_de_placa(tipo)` (`:51-52`)

Si el tipo de un evento de la placa empieza con un prefijo reservado, lo renombra `placa_<tipo>` (cortado a 48).
Motivo (comentario `:46-47`): que una placa (o quien robe su token) no pueda fabricar eventos de seguridad, de
corridas o de parámetros, que además se avisan por Telegram. La placa sí puede mandar `ota*`.

#### `_horario_para(sesion, estado)` (`:54-73`)

Decide si hay que mandar a la placa un horario nuevo:

1. Candidata = la corrida `activa`; si no hay, la corrida que la placa dice tener (`estado.corrida_id`).
2. Sin candidata o con `version_horario == 0` → nada.
3. Si la placa ya tiene esa corrida con una versión ≥ → nada.
4. Si la candidata no está activa y no es la de la placa → nada («corrida terminada que la placa ya no tiene»).
5. Si no, arma `HorarioPlaca` con todos los bloques ordenados por `orden`, con `inicio`/`fin` en epoch.

Así, cuando una corrida termina, la placa que todavía la tiene recibe la versión nueva (que indica el final), y una
placa sin corrida no recibe corridas viejas.

#### `procesar(sesion, nombre_placa, t)` (`:76-167`) — el algoritmo

1. `recibido = ahora()` (`:77`): una sola hora de llegada para todo el lote.
2. **Placa**: la busca o la crea; actualiza `ultimo_contacto`, `fw_version` (si vino) y `estado` (`:78-84`).
3. **Config** (`:86-93`): si vino válida → *upsert* atómico en `config_placa` (`INSERT … ON CONFLICT (placa) DO
   UPDATE`), para que dos envíos simultáneos (un reintento tras timeout) no choquen con la llave primaria. Si vino
   inválida → evento `config_invalida` con el campo que falló.
4. **Lecturas** (`:95-99`): inserta todas en una sentencia con `ON CONFLICT (placa, seq) DO NOTHING`. Esta es la
   **deduplicación**: si la placa reenvía un lote (porque no le llegó la respuesta), las lecturas ya guardadas se
   ignoran sin error. `placa.ultimo_seq = max(anterior, seq más alto del lote)`.
5. **Pulsos** (`:101-113`): inserta cada uno con `ON CONFLICT (placa, inicio) DO NOTHING`. Si el pulso es `manual`
   y trae `bloque_id`, hace `UPDATE bloque SET intervenido=true WHERE id=… AND intervenido=false RETURNING
   corrida_id`; solo si cambió algo (primera vez) anota el evento `bloque_intervenido`.
6. **Comandos hechos** (`:115-121`): `UPDATE comando SET hecho, resultado WHERE id=… AND placa=<esta placa> AND
   hecho IS NULL RETURNING tipo`. Solo el primer «hecho» cuenta (un reenvío no lo cambia ni repite avisos), y una
   placa no puede marcar comandos de otra. Si era `ota` y el resultado empieza con `error` → evento `ota_fallida`.
7. **Eventos de la placa** (`:134-136`): con su hora si `hora_creible` la acepta (si no, la de llegada) y el tipo
   pasado por `tipo_de_placa`.
8. **Respuesta** (`:127-145`):
   - Comandos pendientes: de esta placa, sin `hecho`, creados hace ≤ `max_edad_cmd_s` (120 s), en orden de id. A
     los que no tenían `entregado` se les pone la hora. Un comando sigue saliendo en cada respuesta hasta que la
     placa lo confirma o cumple 120 s.
   - Parámetros: la versión más alta de `parametros`; se manda solo si es mayor que `estado.version_parametros`.
   - Horario: `_horario_para`.
   - OTA: `ota.pendiente_para` (hoy siempre `None`).
9. `commit()` (`:146`): **todo el lote es una transacción**; si algo falla, no queda nada a medias.
10. Arma `RespuestaTelemetria` (`:148-156`); `ultimo_seq_guardado` le dice a la placa hasta dónde puede borrar su
    buffer (y si el número del servidor es mayor que su contador, la placa salta adelante:
    `firmware_micropython/protocolo.py:134-141`).
11. **Después del commit**, publica en vivo (`:158-166`): la última lectura del lote, cada pulso, el estado y los
    comandos hechos. Publicar después garantiza que el panel no muestre algo que no quedó guardado.

`contar_lecturas` (`:170-171`): cuenta total de lecturas (ayuda).

### 2.11 OTA: `servidor/app/servicios/ota.py` y `servidor/app/rutas/ota.py`

OTA = *over the air*: actualizar el firmware de la placa por red. Flujo (docstring `servidor/app/servicios/ota.py:1-6`):
un operador crea el comando `ota` con una versión; la placa baja el manifiesto, baja cada archivo, verifica su
SHA-256 y solo entonces cambia de versión.

| Elemento | Qué hace | Línea |
|---|---|---|
| `VERSION_VALIDA` | `^[0-9A-Za-z][0-9A-Za-z._-]{0,31}$` — 1 a 32 caracteres, no empieza con punto | 18 |
| `ARCHIVO_VALIDO` | nombre ≤64 que termina en `.py` o `.json` (los certificados `.der` van por cable, no por OTA) | 19 |
| `EXCLUIDOS` | `{"boot.py", "main.py", "config.py"}`: la config local nunca viaja por OTA; `boot.py` y `main.py` no se actualizan a distancia y tampoco se firman | 22 |
| `carpeta(version)` | Valida el nombre, resuelve la ruta y exige que su padre sea exactamente `ota_dir` y que exista. Impide salir de la carpeta (`..`, enlaces simbólicos a otro lado) | 25-33 |
| `archivos(version)` | Archivos regulares de la carpeta que pasan `ARCHIVO_VALIDO` y no están excluidos, ordenados | 34-41 |
| `FIRMA` | `firma.txt`, la escribe `herramientas_pc/firmar_ota.py`; el servidor no conoce la llave privada | 42 |
| `manifiesto(version)` | `{"version", "archivos":[{nombre, sha256, bytes}], "firma"?}`; la firma se lee de `firma.txt` (máx. 128 caracteres) | 55-73 |
| `versiones()` | Carpetas de `ota_dir` con al menos un archivo válido | 76-79 |
| `archivo(version, nombre)` | Ruta del archivo solo si está en la lista de `archivos` (lista blanca) | 117-121 |
| `NOTAS`, `notas(version)` | `notas.txt` de la carpeta: texto plano para el panel (sin el «## versión» del encabezado, ≤ 2000 caracteres, `None` si falta). Se lee solo si es un archivo regular (`O_NOFOLLOW`; un enlace o un FIFO no se abren). **No es parte del manifiesto firmado**: ni lo firma `firmar_ota.py` ni lo baja la placa | 82-108 |
| `para_panel(version)` | Manifiesto + `notas`, solo para `GET /firmware` | 111-114 |
| `pendiente_para(...)` | «Reservado»: siempre `None`; la OTA se dispara por comando | 124-126 |

Rutas (`servidor/app/rutas/ota.py`): `GET /placa/ota/{version}/manifiesto` y `GET /placa/ota/{version}/{nombre}`
(token de placa; 404 si no existe; el archivo sale como `application/octet-stream`), y `GET /firmware` (observador;
lista de manifiestos para el panel, cada uno con `notas`: lo que trae esa versión, en palabras simples, de `firmware_micropython/CAMBIOS.md`). En producción la carpeta se monta en solo lectura
(`despliegue/docker-compose.yml:46`). Al crear el comando `ota`, el panel comprueba que el manifiesto exista y
agrega `manifiesto_url` a los argumentos (`servidor/app/rutas/panel.py`, función `crear_comando`).

### 2.12 `servidor/app/rutas/panel.py` — lo esencial para el catálogo

Ayudas internas:

- `_rango(desde, hasta)`: por omisión las últimas 6 h; exige `desde < hasta` y un rango ≤ **62 días** (422 si no).
- `SecadorDep` (`rutas/secadores.py`): el secador de cada consulta del panel (ver 2.15). Ya no se adivina la
  placa «más reciente».
- Límites en memoria: `MAX_CORRELACIONES_A_LA_VEZ = 2`, `MAX_FILAS_CSV = 1 000 000` (~115 días a una lectura cada
  10 s); y en `app/descargas.py`, compartidos por todos los CSV (también el de aprendizaje), `MAX_CSV_A_LA_VEZ = 2` y
  `MAX_CSV_SEGUNDOS = 30 min`; más allá → 429 con `Retry-After`. Las rutas JSON del aprendizaje tienen su propio tope
  en el mismo archivo (`turno_panel`), que espera en vez de responder 429 (sección «Sitios y tope de descargas»).
- `celda_csv` usa `descargas.texto_seguro_csv`: antepone `'` a textos que empiezan con `= + - @ tab CR`, para que
  una hoja de cálculo no los tome como fórmula (inyección de fórmulas en CSV).
- `/vivo`: suscribe una cola, **cierra la sesión de base** antes de empezar el flujo (no retiene una conexión),
  manda `retry: 5000`, un latido `: latido` cada 15 s sin mensajes (mantiene viva la conexión a través de
  Cloudflare), y cada `CHEQUEO_SESION_S = 15` s comprueba que la sesión siga vigente sin renovarla; si venció manda
  `event: sesion_vencida` y corta.
- `/eventos`: los tipos `sesion_%`, `usuario_%`, `2fa_%` solo los ve un admin y solo pidiendo `seguridad=true`.

El contenido de series, correlación, energía, resúmenes y CSV por minuto se explica en los documentos de análisis
de datos.

**Librerías de aprendizaje (etapa 2).** `numpy==2.5.4` y `scikit-learn==1.9.1` (`servidor/requirements.txt:13-14`)
las usa **solo el proceso nocturno** (`app/aprendizaje/modelos.py` y `noche.py`, que lanza el timer de systemd). La API
(`main.py`, `rutas/*`) nunca las importa: por eso `rutas/aprendizaje.py` lee `bloques` (que no las necesita) y la tabla
`modelo_aprendizaje` (`modelos.py:295`, migración 0003), y no `modelos` ni `noche`. Así el servidor web arranca igual
de rápido y no carga cientos de MB de librerías numéricas.

**Sitios y tope de descargas (etapa 4).** El secador puede cambiar de lugar: `rutas/sitios.py` (registrado en
`main.py`) lista los sitios y, solo para un admin, muda el secador (`servicios/sitios.py:29`; migración 0005). Las
rutas de aprendizaje muestran lo del sitio activo. Dos reglas nuevas en `rutas/aprendizaje.py`: el `rec_id` de aceptar
y rechazar va de 1 a 2^31−1 (`IdPropuesta`, `:28`; fuera de rango, 422) y toda ruta que arma la tabla de bloques
tiene tope. `bloques.csv` es una descarga: toma un lugar del tope de los CSV (`descargas.ocupar`, `:118`) y responde 429
con `Retry-After` de inmediato si no hay. Las rutas JSON (`/bloques`, `/modelo` sin modelo, `/recomendacion` por el
seguimiento y `/ficha`) **esperan su turno** en un tope aparte de 2 (`descargas.turno_panel`, un `asyncio.Semaphore`;
`_filas`, `:42`): el panel pide tres a la vez y con un 429 la tercera tarjeta fallaba. Si en
`ESPERA_PANEL_SEGUNDOS = 20` no hubo turno, 503 «El servidor está ocupado calculando otras consultas…» con
`Retry-After: 30`. Aceptar o rechazar la propuesta de otro sitio da 409 «La propuesta es de otro sitio.» (`:180`).

### 2.13 Catálogo completo de rutas HTTP

Rol: **obs.** = observador o más; **oper.** = operador o más; **admin** = admin con 2FA activa (si la 2FA está
encendida). «Placa»/«Davis» = token `Bearer` de dispositivo de ese tipo. Todas las de personas pasan además por
Cloudflare Access si está configurado.

| Método | Ruta | Rol | Devuelve | Archivo:línea |
|---|---|---|---|---|
| GET | `/api/salud` | ninguno | `{ok}` (+ `version`, `placa_hace_s`, `placas_hace_s`, `davis_hace_s` si es local) | `main.py:155` |
| GET | `/api/docs`, `/api/openapi.json` | ninguno | Solo con `SOLARSYS_DOCS=true` | `main.py:113` |
| POST | `/api/v1/placa/telemetria` | Placa | `RespuestaTelemetria` | `rutas/dispositivos.py:18` |
| GET | `/api/v1/placa/ping` | Placa | `{placa, hora_servidor}` | `rutas/dispositivos.py:23` |
| POST | `/api/v1/davis` | Davis | `{ok: true}` | `rutas/dispositivos.py:29` |
| GET | `/api/v1/placa/ota/{version}/manifiesto` | Placa | Manifiesto JSON | `rutas/ota.py:10` |
| GET | `/api/v1/placa/ota/{version}/{nombre}` | Placa | Archivo binario | `rutas/ota.py:18` |
| GET | `/api/v1/firmware` | obs. | Lista de manifiestos, cada uno con `notas` (texto de `notas.txt`, ≤ 2000 caracteres, o null; solo aquí, no en el manifiesto de la placa) | `rutas/ota.py:26` |
| POST | `/api/v1/sesion` | ninguno | 200 `PersonaSalida` + cookie, o 202 `RetoSalida` si pide código | `rutas/cuentas.py:31` |
| POST | `/api/v1/sesion/codigo` | ninguno (reto) | `PersonaSalida` + cookie | `rutas/cuentas.py:75` |
| DELETE | `/api/v1/sesion` | ninguno | 204, borra la cookie | `rutas/cuentas.py:104` |
| GET | `/api/v1/yo` | obs. (permitido con clave temporal) | `PersonaSalida` | `rutas/cuentas.py:114` |
| PUT | `/api/v1/yo/nombre` | obs. | `NombreVisible` | `rutas/cuentas.py:122` |
| POST | `/api/v1/yo/clave` | obs. (permitido con clave temporal) | 204 + cookie nueva | `rutas/cuentas.py:135` |
| GET | `/api/v1/yo/2fa` | obs. (404 si 2FA apagada) | `DosPasosSalida` | `rutas/cuentas.py:181` |
| POST | `/api/v1/yo/2fa/iniciar` | obs. | `DosPasosInicio` (secreto, QR SVG, URI) | `rutas/cuentas.py:186` |
| POST | `/api/v1/yo/2fa/activar` | obs. | `CodigosRespaldo` + cookie nueva | `rutas/cuentas.py:198` |
| POST | `/api/v1/yo/2fa/respaldo` | obs. | `CodigosRespaldo` nuevos | `rutas/cuentas.py:232` |
| POST | `/api/v1/yo/2fa/desactivar` | obs. | 204, cierra sesiones | `rutas/cuentas.py:238` |
| GET | `/api/v1/yo/telegram` | obs. | `TelegramSalida` | `rutas/cuentas.py:264` |
| POST | `/api/v1/yo/telegram/codigo` | obs. | `CodigoTelegram` (enlace t.me + QR, 15 min) | `rutas/cuentas.py:269` |
| PUT | `/api/v1/yo/telegram/temas` | obs. | `TelegramSalida` | `rutas/cuentas.py:284` |
| DELETE | `/api/v1/yo/telegram` | obs. | 204 | `rutas/cuentas.py:296` |
| POST | `/api/v1/yo/telegram/prueba` | obs. | 204 (o 409/502) | `rutas/cuentas.py:303` |
| GET | `/api/v1/usuarios` | admin | `list[UsuarioSalida]` | `rutas/cuentas.py:324` |
| POST | `/api/v1/usuarios` | admin | 201 `UsuarioSalida` | `rutas/cuentas.py:331` |
| PATCH | `/api/v1/usuarios/{id}` | admin | `UsuarioSalida` | `rutas/cuentas.py:341` |
| POST | `/api/v1/usuarios/{id}/quitar-2fa` | admin | 204 | `rutas/cuentas.py:352` |
| GET | `/api/v1/estado` | obs. | Placa, config, corrida activa, alertas abiertas, última lectura, báscula (estado, peso, última tara y calibración), hora | `rutas/panel.py:53` |
| GET | `/api/v1/estimacion` | obs. | A qué hora estará seca la corrida activa: `{corrida_id, estado, hora, horas_sol, avance, texto, fuente_radiacion, escala_radiacion}` o `{"corrida_id": null}`. Pronóstico solo de la caché | `rutas/panel.py:163` |
| GET | `/api/v1/arranque` | obs. | ¿Conviene arrancar hoy? Sol útil de hoy/mañana/pasado, lluvia, horas de sol que tardaron corridas parecidas (`producto`, `variedad`, `grosor`) y aviso suave; solo consejo (`bloquea` false), pronóstico solo de la caché (la tarea periódica lo mantiene aunque no haya corrida) | `rutas/panel.py:176` |
| GET | `/api/v1/series` | obs. | Lecturas, Davis y pulsos submuestreados (10–5000 puntos, ≤62 días) | `rutas/panel.py:79` |
| GET | `/api/v1/correlacion` | obs. | Interior vs Davis por tramos (`sensor` TH2/TH3/promedio) | `rutas/panel.py:91` |
| GET | `/api/v1/vivo` | obs. | Flujo SSE (`text/event-stream`) | `rutas/panel.py:118` |
| GET | `/api/v1/energia` | obs. | Energía solar por día (kWh/m²) | `rutas/panel.py:150` |
| GET | `/api/v1/parametros` | obs. | Última versión de parámetros o `null` | `rutas/panel.py:157` |
| POST | `/api/v1/parametros` | oper. | 201 `ParametrosSalida` | `rutas/panel.py:162` |
| POST | `/api/v1/comandos` | oper. | 201 `ComandoPanel` | `rutas/panel.py:173` |
| GET | `/api/v1/comandos` | obs. | Últimos comandos (1–200, por omisión 30) | `rutas/panel.py:192` |
| GET | `/api/v1/corridas` | obs. | `list[CorridaSalida]` sin las de la papelera. `CorridaSalida` trae `creado` (hora en que se escribió; null en filas de antes de la migración 0009 que nunca corrieron), `eliminada` y `eliminada_por` | `rutas/panel.py:285` |
| POST | `/api/v1/corridas` | oper. | 201 `CorridaSalida` | `rutas/panel.py:292` |
| GET | `/api/v1/corridas/frecuentes` | oper. | Hasta 3 `{producto, plan, repeticiones, t_max_fruta_c, caudal_m3_h, masa_inicial_g, veces, ultima}`: lo que **esta persona** suele usar, solo de sus propias corridas (`creado_por`), sin las de la papelera. Agrupa por firma (producto sin mayúsculas ni espacios de más, plan, repeticiones, tope de la fruta, caudal) y puntúa Σ 0,5^(días desde `creado` —o `inicio`— / 30); la masa sale de la más reciente. Sin ventilador omite las que usan aire o caudal. Va antes de `/corridas/{id}` | `rutas/panel.py:301` |
| GET | `/api/v1/corridas/comparar?ids=…` | obs. | Comparación de 2–4 corridas; 422 si alguna sigue en borrador o está en la papelera | `rutas/panel.py:308` |
| GET | `/api/v1/corridas/{id}` | obs. | `CorridaDetalle` con bloques (también si está en la papelera: trae `eliminada`) | `rutas/panel.py:338` |
| PUT | `/api/v1/corridas/{id}` | oper. | Editar un borrador. Cuerpo `CorridaEntrada` (misma validación que crear, incluido el equipo); no cambia `creado_por`, `sitio_id` ni `creado`. 200 `CorridaDetalle`; 404; 409 si no es borrador o está en la papelera. Evento `corrida_editada` | `rutas/panel.py:346` |
| DELETE | `/api/v1/corridas/{id}` | oper. | A la papelera (borrador o terminada). 200 `CorridaSalida` con `eliminada` y `eliminada_por`; 409 si está activa («termínala primero») o ya está en la papelera. Evento `corrida_eliminada` | `rutas/panel.py:359` |
| POST | `/api/v1/corridas/{id}/recuperar` | oper. | La saca de la papelera con el estado que tenía. 200 `CorridaSalida`; 409 si no está en la papelera. Evento `corrida_recuperada` | `rutas/panel.py:372` |
| POST | `/api/v1/corridas/{id}/iniciar` | oper. | `CorridaDetalle`; 409 si no es borrador o está en la papelera | `rutas/panel.py:384` |
| POST | `/api/v1/corridas/{id}/terminar` | oper. | `CorridaDetalle` | `rutas/panel.py:396` |
| PUT | `/api/v1/corridas/{id}/calidad` | oper. | Cómo salió el color de la fruta. Cuerpo `CalidadEntrada` `{color: "bien" \| "algo_oscura" \| "oscura", nota?}` (nota de hasta 500 caracteres, sin espacios alrededor; vacía = null). Guarda `calidad_color`, `calidad_nota`, `calidad_por` y `calidad_cuando`; se puede volver a calificar. 200 `CorridaDetalle`; 404 si no existe o está en la papelera; 409 si no está terminada; 422 si el valor no es válido. Evento `corrida_calificada` `{corrida_id, color, por}`. Las corridas «algo_oscura» u «oscura» no cuentan para el aprendizaje (`fruta_oscurecio`) | `rutas/panel.py:408` |
| GET | `/api/v1/corridas/{id}/resumen` | obs. | Métricas de la corrida (`curva=true` agrega la curva y la `ficha` del lote: temperatura máxima de las charolas, minutos sobre el tope, masa anotada, masa inicial y final de la báscula, % que quedó y alertas de fruta caliente; ver 04, «Ficha del lote») | `rutas/panel.py:448` |
| GET | `/api/v1/papelera` | obs. | `list[CorridaSalida]` de las corridas eliminadas, de la eliminada más recientemente a la más vieja. Lo de la papelera no aparece en la lista de corridas, la comparación ni el aprendizaje (tabla de bloques, modelos, seguimiento, ficha); no hay purga automática | `rutas/panel.py:417` |
| DELETE | `/api/v1/papelera/{id}` | admin | Borrar para siempre (tiene que estar en la papelera). Borra la corrida y sus bloques; sus lecturas y pulsos se quedan con `corrida_id`/`bloque_id` en null y la propuesta que la creó queda sin `corrida_id`. 204; 404; 409 si no está en la papelera. Evento `corrida_borrada` `{corrida_id, nombre, por}` | `rutas/panel.py:424` |
| DELETE | `/api/v1/papelera` | admin | Vaciar la papelera (borrar para siempre todas, igual que la anterior). 200 `{borradas: n}` | `rutas/panel.py:436` |
| GET | `/api/v1/sitios` | obs. | `{activo, sitios}`: el sitio donde está el secador (el de `fin` vacío, o `null`) y todos, del más nuevo al más viejo; sin `creado_por` (detalle en `04-datos-y-analisis.md`, sección 8 quinquies) | `rutas/sitios.py:12` |
| POST | `/api/v1/sitios` | admin | Mudar el secador. Cuerpo `{nombre, lat?, lon?, altitud_m?}` (nombre de 1 a 120 letras sin espacios sobrantes; lat ±90, lon ±180, altitud −500 a 6000). Cierra el sitio activo, vence su propuesta pendiente y abre el nuevo. 201 con el sitio; 409 «Hay una corrida activa…» o nombre repetido | `rutas/sitios.py:19` |
| GET | `/api/v1/equipo` | obs. | `{ventilador, cambiado, cambiado_por}`: si el secador tiene ventilador instalado (también va en `/estado` como `equipo.ventilador`) | `rutas/equipo.py:25` |
| PUT | `/api/v1/equipo` | admin | Cuerpo `{ventilador: bool}`. Sin ventilador solo vale la estrategia testigo: `/parametros`, los comandos `pulso_manual` y `estrategia`, y crear o iniciar corridas con aire forzado o caudal responden 409. Al quitarlo deja la placa en testigo (parámetros nuevos) y cancela pulsos sin entregar; 409 si la corrida activa todavía tiene bloques con aire por delante | `rutas/equipo.py:30` |
| GET | `/api/v1/aprendizaje/ficha?sitio_id=` | obs. | Ficha JSON del sitio (el activo si no se pide otro), como descarga `ficha-sitio-<id>.json`. 404 si el sitio no existe, 422 si `sitio_id` está fuera de 1 a 2^31−1, 503 si en 20 s no hubo turno para armarla (detalle en la sección 8 quinquies de `04-datos-y-analisis.md`) | `rutas/aprendizaje.py:132` |
| GET | `/api/v1/aprendizaje/modelo` | obs. | Modelo elegido por el proceso nocturno, error de cada candidato y coeficientes de ridge; sin modelo, cuántos bloques y días faltan (detalle en `04-datos-y-analisis.md`, secciones 8 ter y 8 quinquies: del sitio activo; con lo heredado descartado responde `estado: "heredado_descartado"`) | `rutas/aprendizaje.py:71` |
| GET | `/api/v1/aprendizaje/recomendacion` | obs. | `{propuesta, historial, seguimiento}`: la propuesta de corrida vigente (o `null`), cuántas se aceptaron, rechazaron o vencieron, y cuántos bloques «mejor» de corridas aceptadas le ganaron al testigo (detalle en `04-datos-y-analisis.md`, sección 8 quater) | `rutas/aprendizaje.py:157` |
| POST | `/api/v1/aprendizaje/recomendacion/{id}/aceptar` | oper. | Cuerpo `{nombre, producto?, masa_inicial_g?, plan?}`. Revisa el plan con `rangos.validar_plan` (422 con la lista de errores), reclama la propuesta y crea la corrida en borrador. 201 `{corrida_id}`; 404 si no existe, 409 si ya no está vigente o si es de otro sitio («La propuesta es de otro sitio.»), 422 si el id está fuera de 1 a 2^31−1 | `rutas/aprendizaje.py:192` |
| POST | `/api/v1/aprendizaje/recomendacion/{id}/rechazar` | oper. | Cuerpo `{motivo}` (3 a 500 letras). Devuelve la propuesta rechazada; 404 si no existe, 409 si ya no está vigente o si es de otro sitio, 422 si el id está fuera de 1 a 2^31−1 | `rutas/aprendizaje.py:231` |
| GET | `/api/v1/minuto.csv` | obs. | CSV por minuto (interior + Davis + bitácora) | `rutas/panel.py:312` |
| GET | `/api/v1/minuto/diccionario` | obs. | CSV con el diccionario de columnas | `rutas/panel.py:354` |
| GET | `/api/v1/csv` | obs. | CSV de lecturas por rango o por corrida | `rutas/panel.py:360` |
| GET | `/api/v1/eventos` | obs. (admin con `seguridad=true`) | Bitácora (1–500) | `rutas/panel.py:413` |
| GET | `/api/v1/secadores` | obs. | Lista de secadores con su estado (ver 2.15) | `rutas/secadores.py:82` |
| PUT | `/api/v1/secadores/{placa}` | admin | Nombre visible `{nombre}` (1–40); 404 si no existe | `rutas/secadores.py:87` |
| PUT | `/api/v1/corridas/{id}/dueno` | admin | Reasigna la corrida `{usuario}` (ver 2.15) | `rutas/panel.py:495` |
| GET | `/*` (no API) | ninguno | Archivos del panel o `index.html` | `main.py:161-171` |

Las rutas de `servidor/app/rutas/` llevan ruta relativa desde `servidor/app/`.

### 2.14 `servidor/app/usuarios.py` — el programa de terminal

Se usa dentro del contenedor: `docker compose exec api python -m app.usuarios <orden>` (`servidor/app/usuarios.py:1-8`).

| Orden | Qué hace |
|---|---|
| `crear <nombre> [--rol observador\|operador\|admin] [--definitiva]` | Crea la cuenta; por omisión rol `observador` y contraseña **temporal** (se pide cambiarla al entrar) salvo `--definitiva` |
| `clave <nombre> [--definitiva]` | Restablece la contraseña y cierra sus sesiones |
| `listar` | id, nombre, rol, activo/desactivado (nunca el hash) |
| `quitar-2fa <nombre>` | Quita la 2FA (perdió teléfono y códigos) y cierra sus sesiones |

`_pedir_clave` (`:17-27`) pide la contraseña dos veces con `getpass` (no se ve al teclear), la valida (12–256) y
nunca la imprime. `ejecutar` (`:46-85`) devuelve códigos de salida: 0 bien, 1 error de negocio, 2 nombre inválido.
`_principal` (`:88-96`) crea las tablas si faltan y cierra el motor al final. Sirve para crear el **primer admin**
(sin admin no hay quién cree cuentas desde el panel).

### 2.15 Varios secadores y corridas propias (diciembre 2026, migración 0014)

Un solo Solarsys atiende varios secadores (cada placa de `SOLARSYS_DISPOSITIVOS` con `tipo: "placa"` es uno) y
cada persona ve solo sus corridas. Diseño completo en
`docs/superpowers/specs/2026-12-14-varios-secadores-corridas-propias-design.md`. La tabla 2.13 conserva los números
de línea de antes; lo que cambió está aquí.

**Elegir el secador: parámetro `placa`.** Las rutas del panel que son de un secador reciben `?placa=secador-2`
(al crear una corrida o aceptar la propuesta va en el cuerpo). `SecadorDep` (`rutas/secadores.py:35`) llama a
`secadores.resolver` (`servicios/secadores.py:30`):

| Petición | Respuesta |
|---|---|
| `placa` viene y existe | Ese secador |
| `placa` viene y no existe | 404 «Ese secador no existe» |
| Sin `placa` y hay un solo secador | Ese (clientes viejos siguen funcionando) |
| Sin `placa` y hay varios | **422 «Elige el secador (placa)»**: nunca se adivina |
| No hay ningún secador | `None`: la ruta responde como antes, sin placa |

Lo reciben `/estado`, `/estimacion`, `/series`, `/correlacion`, `/minuto.csv`, `/csv` por rango, `/comandos`
(crear y listar), `/parametros` (leer y crear), `/equipo` (leer y cambiar), crear corrida y aceptar la propuesta.
`/eventos` lo toma como filtro opcional (los de ese secador, los generales y los de la Davis). `/csv?corrida_id=` no
lo pide: la corrida ya dice su secador. La lista de secadores es la config más las filas de `placa` (una placa que
se quitó de la config sigue apareciendo para ver su historia), ordenada por nombre.

**`GET /secadores`** (observador): `[{placa, nombre, en_linea, ultimo_contacto, fw_version, sensores, con_humedad,
ocupado, corrida_propia}]`. `nombre` es el alias (`placa.alias`) o el nombre técnico; `sensores`, los nombres que
declara la config; `con_humedad`, si la config trae un sensor de humedad o, si no lo dice, si alguna lectura de
los 15 min anteriores a la última de esa placa trae `hr*` (una placa callada conserva su tipo).
`PUT /secadores/{placa}` (admin) cambia el alias y anota el evento
`secador_renombrado`.

**Corridas por secador.** `corrida.placa` es obligatoria; editar un borrador no cambia el secador (otra placa da
422). Hay a lo más una corrida activa **por secador** (índice `uq_corrida_activa_placa`). Iniciar en un secador
que ya tiene una da **409 «Ya hay una corrida activa en «nombre»»**. Cada placa recibe solo el horario, los
parámetros, el tope y el equipo de su secador; lecturas o pulsos con un `corrida_id` de otro secador se guardan
sin corrida ni bloque.

**Al iniciar** (`corridas._preparar_placa`), además:

- **A2.** Los comandos sin hacer que otras personas dejaron en ese secador se cancelan con resultado
  `cancelado_otra_corrida` (la placa los recibiría dentro de la corrida nueva). Los del dueño y de quien inicia
  se quedan.
- **A3.** Si la placa está en pausa (`modo: "detenido"`), se encola un `reanudar` a nombre del dueño (decisión del
  usuario): sin él la corrida quedaría guardada sin correr. Se anuncia por el flujo en vivo con `comando_nuevo`,
  igual que un comando del panel.

**Corridas propias: 404 para lo ajeno.** `servicios/acceso.py` decide: una corrida es visible para su dueño
(`creado_por`) y para un admin **con dos pasos** (`persona.puede("admin")`); una corrida sin dueño solo para el
admin. Toda ruta que nombra una corrida ajena responde **404 «Corrida no encontrada»**, igual que si no existiera,
y no cambia nada: detalle, editar, iniciar, terminar, calidad, papelera (mandar y recuperar), resumen
(también `?curva=1`), `/csv?corrida_id=` (una inexistente también es 404) y `/corridas/comparar` (404
«Corrida no encontrada (#N)»). Las listas `/corridas` y `/papelera` filtran por dueño y traen `creado_por` y `placa`;
`/corridas/frecuentes` es siempre de la propia persona (también para el admin) y no trae esos campos. El filtro vive en las rutas, no en los servicios (una sola capa decide).

**`PUT /corridas/{id}/dueno`** (admin): `{usuario}`; 422 si la persona no existe, no está activa o es observadora;
al mismo dueño no anota nada; si no, evento `corrida_reasignada` `{corrida_id, antes, dueno, por}` (`antes` y `por`
solo los ve un admin en la bitácora). El nuevo dueño tampoco ve al anterior en ningún otro lado: el `por` de los
eventos de la corrida y `calidad_por`/`eliminada_por` de la corrida (detalle, listas, papelera) pasan por
`acceso.autor_visible` (salen nulos si no fue él; `por: "horario"` se ve siempre: no es una persona).

**Candados.** `acceso.corrida_visible(..., bloquear=True)` lee la corrida **sin** bloqueo, comprueba el dueño y solo
entonces la relee `FOR UPDATE` (con `populate_existing`) y vuelve a comprobar: una corrida ajena nunca toma el
candado. `POST /comandos` y `POST /parametros` toman primero el candado del secador (`equipo.bloquear_secador`, la
fila de su equipo `FOR UPDATE`) y después miran si está ocupado, igual que iniciar una corrida.

**Secador ocupado.** `/estado` y `/secadores` dicen si hay corrida activa. `corrida_activa` es `null`,
`{id, nombre, propia: true, dueno}` para su dueño o un admin, o `{id: null, nombre: null, propia: false}` para los
demás. `/estimacion` responde `{corrida_id: null, ocupado: true}` si la activa es ajena. Comandos y parámetros de
un secador ocupado por la corrida de otra persona dan **409 «El secador está ocupado por la corrida de otra
persona»** (el panel reconoce ese texto); el admin sí puede. Sin corrida activa, cualquier operador controla
cualquier secador.

**Bitácora.** Quien no es admin no ve eventos de corridas ajenas (`corrida_*` y `bloque_intervenido`; se filtran en
Python por tandas de 500, hasta 20 tandas). La columna `bitacora` de `/minuto.csv` sigue la misma regla
(`minuto.filas(..., visibles)` con `acceso.ids_visibles`). Tampoco ve quién hizo un cambio ajeno (`por`, `creado_por` de comandos
y parámetros, `cambiado_por` del equipo) ni la cuenta de otra persona en eventos `perfil_*` y `telegram_*`.

---

## 3. Cómo se prueba

Las pruebas usan SQLite en memoria (`servidor/tests/conftest.py:26-39`) y un cliente HTTP que llama a la app sin
red (`httpx.ASGITransport`). `conftest.py` define tokens de placa y Davis de prueba y arranca con
`SOLARSYS_AUTH_DESACTIVADA=true`; la fixture `app_real` (`:58-79`) vuelve a encender el login.

| Archivo | Qué verifica |
|---|---|
| `servidor/tests/test_telemetria.py` | Sin token o token ajeno → 401; lecturas guardadas e **idempotentes** (reenvío no duplica); lectura sin hora usa la del servidor; **hora del futuro no se cree**; entrega de comandos y registro del resultado; comando sin placa (409) e inválido (422); parámetros solo con versión nueva; pulsos y `intervenido`; Davis; `/estado`; **lote demasiado grande**; config guardada y confirmada, sin claves desconocidas, inválida sin tirar lecturas, límites, tipos estrictos y texto limpio, no-objeto, la placa no puede marcar `config_invalida`, reemplazo; ping sin tocar estado; `bloque_intervenido` y `ota_fallida` una sola vez |
| `servidor/tests/test_contrato_placa.py` | El envío que arma el firmware real pasa el esquema del servidor (contrato placa↔servidor) |
| `servidor/tests/test_auth_ota.py` | Manifiesto y descarga; la OTA **no sale de su carpeta** (`..`, `../etc`, `%2e%2e`); comando `ota` valida la versión; `/api/salud` informa la edad de la placa |
| `servidor/tests/test_roles.py` | Metaprueba: **toda ruta `/api/v1` declara exactamente un rol** o es de dispositivo; los cambios piden al menos operador |
| `servidor/tests/test_dos_pasos.py` | Entre otras: entradas raras dan 422 y no 500; `/api/salud` desde internet no dice la versión; la placa no fabrica eventos del servidor |
| `servidor/tests/test_rutas_por_secador.py`, `test_dos_secadores.py`, `test_secadores.py` | `placa` en cada ruta, 422 sin ella con dos secadores, una activa por secador, cada placa recibe solo lo suyo |
| `servidor/tests/test_corridas_propias.py`, `test_idor.py` | 404 y sin efectos en toda ruta con una corrida ajena; 409 de secador ocupado; admin sin dos pasos como operador; un comando no cruza de un secador al otro |
| `servidor/tests/test_usuarios_cli.py` | El programa de terminal: no imprime la clave, pide confirmación, nombres inválidos, cierra sesiones, `listar` sin hashes, `quitar-2fa` |

Se corren con `cd servidor && ../.venv/bin/python -m pytest` (según la estructura; el `CLAUDE.md` del proyecto
documenta además las pruebas del panel con `vitest`).

---

## 4. Límites y riesgos conocidos

1. **Un solo proceso.** El difusor SSE, el limitador de logins, los retos de 2FA y los contadores de CSV viven en
   memoria. Con más de un worker de uvicorn, cada uno tendría su copia y fallarían. Un reinicio los borra.
2. **Sin migraciones.** `create_all` no altera tablas existentes; un cambio de columna en una tabla ya creada
   requiere SQL manual o una tabla nueva.
3. **Una sola placa en la lógica del panel.** `_placa_unica` toma la de contacto más reciente; los comandos van a
   esa. `parametros` es global. Con dos placas, se mezclarían órdenes.
4. **`SOLARSYS_DISPOSITIVOS` se valida al arrancar** (corregido, `f65acc4`): un JSON mal escrito impide arrancar con
   un mensaje claro (`servidor/app/config.py:103-116`).
5. **Hora de los eventos de la placa** (corregido, `013fe57`): se aplica `hora_creible` como a las lecturas; fuera de
   rango se usa la hora de llegada (`telemetria.py:135`).
6. **La hora de la Davis es la de llegada** al servidor, no la de la medición (`servidor/app/rutas/dispositivos.py:32`).
7. **Comandos**: un comando no confirmado se reenvía en cada respuesta durante 120 s; la placa debe ignorar ids
   repetidos. Pasados 120 s queda sin `hecho` para siempre (expirado de hecho, pero sin marca).
8. **Duplicación de `model_config`** (corregido, `013fe57`): cada esquema tiene una sola asignación y
   `allow_inf_nan=False` aplica en todos, incluido `DavisEntrada`.
9. **El manifiesto OTA se cachea** (corregido): se guarda por carpeta con la fecha, el tamaño y el inodo de cada archivo
   y de `firma.txt`, y solo se vuelve a leer y calcular el SHA-256 si algo cambió (`servicios/ota.py:50-73`).
10. **`OtaPlaca` y `pendiente_para` están reservados** y no se usan: la respuesta siempre trae `ota: null`.

---

## 5. Preguntas que te pueden hacer

1. **¿Qué pasa si la placa manda dos veces el mismo lote?** — Nada malo: las lecturas se insertan con
   `ON CONFLICT (placa, seq) DO NOTHING` y los pulsos con `ON CONFLICT (placa, inicio) DO NOTHING`; los comandos
   solo cuentan el primer «hecho». La respuesta trae `ultimo_seq_guardado` para que la placa borre lo confirmado.
2. **¿Y si el reloj de la placa está mal?** — Si la hora viene más de 5 min adelantada (`FUTURO_MAX`) o falta, el
   servidor la estima como «llegada − edad_s» y marca `hora_estimada=true`. Además la respuesta trae
   `hora_servidor` para que la placa se corrija.
3. **¿Puede quedar un lote a medias?** — No: todo `procesar` es una transacción con un solo `commit`; el panel en
   vivo se avisa después del commit.
4. **¿Cómo se evita que haya dos corridas activas?** — Con un índice único parcial en la base
   (`uq_corrida_activa`), no solo con código.
5. **¿Por qué SQLite y PostgreSQL?** — PostgreSQL en producción; SQLite para pruebas y desarrollo. El tipo `Hora`
   y `Json` con variante JSONB esconden las diferencias; `_insert` elige el `ON CONFLICT` de cada motor.
6. **¿Cómo ve el panel los datos en vivo?** — Por SSE en `/api/v1/vivo`: el difusor en memoria reparte cada
   lectura/pulso/estado a una cola por navegador (máx. 20 conexiones, 200 mensajes por cola, descarta los viejos si
   el cliente es lento). Latido cada 15 s y verificación de sesión cada 15 s.
7. **¿Por qué un solo worker?** — Porque el difusor, los límites de login y los retos 2FA viven en memoria del
   proceso. Para este sistema (una placa, pocas personas) es suficiente y más simple que Redis.
8. **¿Qué impide que la placa guarde su clave de Wi-Fi en el servidor?** — `ConfigPlacaEntrada` es una lista
   cerrada con `extra="ignore"`: las claves desconocidas se descartan; y la OTA nunca sirve `config.py`.
9. **¿Qué tan grande puede ser un envío?** — 512 KiB de cuerpo (middleware), ≤500 lecturas, ≤200 pulsos, ≤100
   comandos hechos y ≤100 eventos por lote.
10. **¿Cómo se actualiza el firmware?** — Un operador manda el comando `ota` con una versión que exista en
    `ota_dir`; la placa baja el manifiesto (SHA-256 y firma de cada archivo) y los archivos, los verifica y cambia.
    El servidor no conoce la llave de firma.
11. **¿Cómo se crea el primer usuario?** — Desde la terminal del servidor: `python -m app.usuarios crear <nombre>
    --rol admin`; la contraseña se teclea sin verse y nunca se imprime.
12. **¿Cómo se sabe si el servidor está vivo?** — `GET /api/salud`; desde dentro (Docker healthcheck) además dice
    la versión y hace cuántos segundos habló la placa.
13. **¿Por qué los eventos `sesion_…` de la placa se renombran?** — Para que alguien con el token de la placa no
    pueda inventar eventos de seguridad, corridas o parámetros (que además se avisan por Telegram).
14. **¿Qué pasa si la placa pierde su contador `seq`?** — El servidor devuelve un `ultimo_seq_guardado` mayor; la
    placa salta su contador adelante (`firmware_micropython/protocolo.py:134-141`) y se pierde a lo sumo ese lote.
