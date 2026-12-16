# 01 · Visión general del sistema

**En una frase.** Solarsys convierte un secador solar en una plataforma de experimentación: una placa junto al
secador mide temperatura, humedad y peso, decide cuándo dar **pulsos de aire** con un ventilador para sacar el aire
húmedo sin perder el calor, y manda todo a un servidor donde se ve en vivo, se controla con botones, se organizan
experimentos (corridas) y se exportan los datos para analizarlos o, en el futuro, entrenar un modelo.

Este capítulo da el mapa completo. Los demás bajan a cada pieza, bloque a bloque.

---

## 1. El problema que resuelve

Un secador solar calienta aire con el sol; el aire caliente absorbe agua del producto (fruta, hierbas, granos) y se
satura. Si ese aire húmedo se queda adentro, el secado se frena y puede haber **condensación** sobre el producto.
Si se ventila todo el tiempo, se pierde el calor acumulado. La idea del proyecto es **ventilar a pulsos**: sacar el
aire justo cuando ya cargó suficiente agua y volver a cerrar para recuperar temperatura.

Para decidir eso se compara la **humedad absoluta** (gramos de agua por kilogramo de aire seco) del aire de adentro
con la de afuera: la humedad relativa no sirve para comparar, porque baja sola al calentar el aire aunque el agua
sea la misma. Si adentro hay bastante más agua que afuera (por ejemplo 2 g/kg más) y el secador está caliente, vale
la pena un pulso.

Y para saber **qué estrategia seca mejor** hacen falta experimentos comparables: el mismo día, bloques alternados
de estrategias, con la energía solar recibida medida por la estación Davis para normalizar.

## 2. De dónde viene (historia por etapas)

| Etapa | Qué se hizo | Estado |
|---|---|---|
| 1 | Firmware MicroPython en la ESP32-S3: leer sensores CWT-TH por Modbus | ✔ 5 nov 2026 |
| 2 | Diagrama eléctrico (KiCad) | ✔ |
| 3 | Documento visual y simulación | ✔ |
| 4 | Banco de prueba con los 3 sensores reales | ✔ 15 nov |
| 5–6 | Envío por MQTT a una PC con Node-RED + InfluxDB + Grafana | ✔ 15 nov (sistema anterior, ver cap. 09) |
| 7 | Puente de la estación Davis | ✔ |
| 8 | **Control con pulsos + servidor Solarsys + panel web** | ✔ 19 nov, en producción en <dominio-del-panel> |
| — | Login propio con roles y 2FA, consola en Rust, alertas por Telegram, Davis por Tailscale, CSV por minuto, margen de condensación, velocidad de secado, sensores sospechosos, energía por día | ✔ 19–20 nov |
| — | **Cuidar el color de la fruta:** tope de temperatura por corrida (55 °C), aviso previo, el tope baja al final del secado (firmware 1.4.0 a 1.6.0), calificar el color al terminar y que el aprendizaje deje fuera las corridas oscuras | ✔ en el repo (firmware 1.6.0 sin cargar en la placa) |
| — | **Secar sin meter mano** (5 dic): hora estimada de término, «¿conviene arrancar hoy?», ficha del lote, chequeo de firmware al día y resumen de cada versión | ✔ en el repo, desplegado el servidor hasta el color; esta tanda aún sin desplegar (ver cap. 11) |

Fuente: `avances/README.md` y el diseño `docs/superpowers/specs/2026-11-19-control-pulsos-design.md`.

El sistema anterior (etapas 1–7) **solo monitoreaba** y necesitaba una laptop junto al secador. Solarsys registra
solo, días seguidos, sin laptop, y además controla.

## 3. Las piezas

| Pieza | Qué es | Dónde está el código | Capítulo |
|---|---|---|---|
| Placa principal | Waveshare **ESP32-S3-Relay-6CH** con MicroPython 1.29: lee sensores, decide, acciona el relé, guarda y envía | `firmware_micropython/` | 02 |
| Placa auxiliar | **ESP32-S3-Pico**: báscula (celda de carga + HX711) y corriente del ventilador; habla con la principal por UART | `firmware_pico/` | 02 |
| Sensores | 3–4 **CWT-TH** (temperatura y HR) en un bus RS-485 Modbus: TH1 entrada de aire (exterior), TH2 charola inferior, TH3 charola superior, TH4 salida (opcional) | — | 02 |
| Ventilador | En el relé CH1, contacto **normalmente abierto**: sin señal o sin energía queda apagado | — | 02 |
| Estación Davis | Vantage Pro 2 leída por radio (RTL-SDR) en una **Raspberry Pi**; da temperatura, HR, radiación solar, viento | `puente_davis/` y `servidor/app/servicios/davis.py` | 04, 09 |
| Servidor | **el servidor del proyecto** (Ubuntu, Docker): contenedor `api` (FastAPI) y contenedor `db` (PostgreSQL) | `servidor/app/`, `despliegue/` | 03, 09 |
| Acceso web | Túnel de **Cloudflare** a `<dominio-del-panel>` (opcionalmente con Cloudflare Access) | `despliegue/` | 06, 09 |
| Panel | Aplicación **React** servida por la misma API | `servidor/web/` | 07 |
| Avisos | Bot de **Telegram** propio del servidor | `servidor/app/servicios/telegram.py`, `bot.py` | 05 |
| Consola | Programa de terminal en **Rust** para configurar y probar la placa por USB | `consola/` | 08 |

## 4. Arquitectura

```mermaid
flowchart LR
  subgraph Secador["Secador (Wi-Fi del sitio)"]
    TH["Sensores CWT-TH<br/>TH1 TH2 TH3 (TH4)"] -- "RS-485 Modbus" --> P["ESP32-S3-Relay-6CH<br/>MicroPython"]
    Pico["ESP32-S3-Pico<br/>báscula + corriente"] -- "UART JSON" --> P
    P -- "relé CH1 (NA)" --> V["Ventilador"]
  end
  subgraph Sitio["Sitio"]
    D["Davis Vantage Pro 2"] -- radio --> R["Raspberry Pi<br/>API /api/serie"]
  end
  subgraph Servidor["el servidor del proyecto (Docker)"]
    API["api · FastAPI<br/>+ panel React"] --> DB[("db · PostgreSQL")]
  end
  P -- "HTTPS POST cada 10 s<br/>(token de placa)" --> CF["Cloudflare<br/>dominio del panel"] --> API
  API -- "pide cada minuto<br/>(Tailscale)" --> R
  N["Navegador<br/>(login + roles)"] -- HTTPS --> CF
  API -- avisos --> T["Telegram"]
  C["Consola Rust<br/>(USB)"] -. "configurar / probar" .-> P
```

**Regla central del diseño:** la **placa siempre inicia** la conexión y el servidor nunca la llama. El **control y
la seguridad viven en la placa**: si se cae internet, el servidor o Cloudflare, la placa sigue midiendo, decidiendo
y guardando; al volver la red, sube lo pendiente. El servidor guarda, muestra, analiza y le entrega parámetros,
horarios y comandos en la respuesta de cada envío.

## 5. Recorridos de punta a punta

### 5.1 Una lectura, del sensor a la gráfica

```mermaid
sequenceDiagram
  participant S as Sensores TH
  participant P as Placa
  participant F as Flash (buffer)
  participant A as API
  participant B as PostgreSQL
  participant W as Panel (navegador)
  P->>S: cada 10 s, Modbus (hasta 3 intentos por sensor)
  S-->>P: HR y T (en décimas)
  P->>P: humedad absoluta (Magnus, 84 kPa) → estrategia → seguridad → relé
  P->>F: guarda la lectura con su número seq
  P->>A: POST /api/v1/placa/telemetria (hasta 30 lecturas + pulsos + estado + eventos)
  A->>B: guarda sin duplicar (placa, seq)
  A-->>P: hora del servidor, último seq guardado, parámetros, horario, comandos
  P->>F: borra hasta el último seq guardado
  A-->>W: flujo en vivo (SSE) → En vivo se actualiza
```

Detalles: cap. 02 (placa) y cap. 03 (cómo entra un lote al servidor).

### 5.2 Un botón del panel (por ejemplo «Reiniciar» o un pulso de prueba)

1. Una persona con rol **operador** o **admin** pulsa el botón; el panel hace `POST /api/v1/comandos`.
2. El servidor guarda el comando con su hora. **No** lo manda a la placa: espera.
3. En el siguiente envío de la placa (≤ 10 s), el comando viaja en la respuesta.
4. La placa lo ejecuta **una sola vez**, solo si no tiene más de 120 s (`MAX_EDAD_CMD_S`), y pasando siempre por la
   seguridad (máximo 600 s por pulso y 20 min encendido por hora).
5. En el envío siguiente reporta el resultado; el panel lo muestra.

Por eso un botón tarda hasta un ciclo en tener efecto: es el precio de que la placa nunca reciba conexiones.

El «Pulso de 1 min» sirve para probar el relé o ayudar a mano. **No** es la respuesta a una charola que se acerca al
tope de la fruta: con firmware 1.5.0 o más la placa ventila sola en ese caso, y el aviso de Telegram ya no lo pide a
esas placas (el panel lo condiciona al firmware; cap. 05).

### 5.3 Una corrida (experimento)

1. Se crea una corrida en el panel: nombre, producto, masa inicial, caudal del ventilador, y un **plan** de bloques
   (estrategia + parámetros + duración), que puede repetirse.
2. Al **iniciarla**, el servidor calcula el horario de todos los bloques y lo manda a la placa.
3. La placa **rota los bloques sola con su reloj**, aunque se quede sin red, y marca cada lectura con el bloque.
4. El servidor resume cada bloque (temperatura, ventilador, energía solar, agua perdida en la báscula o estimada por
   el aire) y compara estrategias **contra el testigo** (bloques sin ventilar), normalizando por kWh/m².
5. Al terminar, el reporte trae la curva de peso y la **velocidad de secado** (g/h), y un aviso «ya está seco» si el
   peso deja de bajar.
6. Antes de iniciar, el panel dice si **conviene arrancar hoy**; durante la corrida, **a qué hora estará seca**; al
   terminar, el reporte lleva la **ficha del lote** y se califica el color de la fruta (5.6).

Detalles: cap. 04.

### 5.4 Una alerta

Cada minuto el servidor revisa condiciones (placa sin conexión, temperatura fuera de rango, riesgo de condensación,
sensor trabado o con valores imposibles, Davis sin datos…). Una condición debe durar **180 s** para avisarse (y
otros 180 s resuelta para darse por resuelta); se guarda como evento en la bitácora y se manda por Telegram a quien
haya conectado su cuenta. Detalles: cap. 05.

### 5.5 Una actualización de firmware (OTA)

Se publica una versión firmada (HMAC-SHA256) en el servidor; un comando le avisa a la placa; la placa espera a que no
haya pulso, descarga, verifica firma y hashes, reinicia en la versión nueva y la **confirma** tras 3 envíos buenos.
Si no arranca bien, al cuarto arranque **regresa sola** a la anterior. En la pantalla Placa se ve si la placa tiene la
versión más reciente (con un resumen de lo que trae cada una, de `firmware_micropython/CAMBIOS.md`) y quien opera la
actualiza con un botón. Detalles: cap. 02, 03 y 07.

### 5.6 Secar sin meter mano

Regla de fondo: **nadie abre el secador ni rota charolas hasta que la fruta se seque**; abrir enfría y pierde calor,
y mover la fruta cambia el peso. Por eso el sistema avisa lo que hace falta sin pedir eso:

| Qué | Para qué sirve | Dónde |
|---|---|---|
| **¿Conviene arrancar hoy?** | Antes de iniciar: horas de sol de hoy y mañana, lluvia y cuánto tardaron corridas parecidas. Es consejo, nunca impide iniciar | Cap. 04 (4 bis), 07 |
| **A qué hora estará seca** | Con la báscula y el pronóstico: la hora para tener lista la fruta (sale de noche «mañana a primera hora»). Telegram avisa si cambia mucho. Sin pronóstico, dice que no puede | Cap. 05 (6.1), 07 |
| **Ya está seco** | El peso dejó de bajar: sacar la fruta pronto, para que no se oscurezca | Cap. 04, 05 |
| **Tope de la fruta por etapa** | Una charola cerca del tope: con firmware 1.5.0 o más la placa ventila sola; el tope baja al final del secado (1.6.0) | Cap. 02, 05 |
| **Ficha del lote** | Al terminar: temperatura máxima, minutos arriba del tope, masa que quedó y color calificado, para decidir si el lote se vende | Cap. 04, 07 |
| **Firmware al día** | La pantalla Placa dice si la placa tiene la versión más reciente y qué trae cada una | Cap. 02, 07 |

Todo esto se calcula en el servidor con lo que ya mide la placa: no hay sensores nuevos.

## 6. Cifras para tener a la mano

| Qué | Valor | Dónde |
|---|---|---|
| Ciclo de lectura y control | 10 s | `config.ejemplo.py:31` |
| Envío al servidor | cada 10 s, hasta 30 lecturas por lote | `config.ejemplo.py:53-54` |
| Lecturas guardadas sin internet | 4 000 (≈ 11 h) en la flash | `config.ejemplo.py:55` |
| Pulso más largo permitido | 600 s | `config.ejemplo.py:73` |
| Ventilador encendido como máximo | 20 min por hora | `config.ejemplo.py:74` |
| Edad máxima de un comando | 120 s | `config.ejemplo.py:75` |
| Watchdog de la placa | 60 s | cap. 02 |
| Presión del sitio para la humedad absoluta | 84 kPa (Oaxaca) | `.env.ejemplo` |
| Punto de rocío | Magnus, A = 17.625, B = 243.04 °C | `firmware_micropython/psicrometria.py` |
| Confirmación de alertas | 180 s | `servidor/app/config.py` |
| Datos por día en la base | ~8 600 lecturas de la placa + 1 440 minutos de la Davis | medido en producción |

## 7. Las estrategias de control, en corto

| Estrategia | Cuándo prende el ventilador | Cuándo lo apaga |
|---|---|---|
| `testigo` | Nunca (es el control del experimento) | — |
| `tiempo` | Cada `periodo_min` (30 por omisión) | Tras `dur_s` (60 s) |
| `humedad` | Si la humedad absoluta de adentro supera a la de afuera en `umbral_g_kg` (2 g/kg), el interior está a ≥ `t_min_c` (35 °C) y pasaron `espera_min_min` (10 min) desde el último pulso | Tras su duración, si la temperatura cae más de `caida_max_c` (3 °C) desde el inicio, o si faltan datos |
| `exploracion` | Como `humedad`, pero con umbral y duración **sorteados** en cada pulso, para recorrer combinaciones y generar datos para un modelo futuro | Igual que `humedad` |
| `manual` | Solo con el botón de pulso | Al cumplir la duración pedida |

Código: `firmware_micropython/control.py:103-175`. Encima de cualquier estrategia está la **seguridad**
(`seguridad.py`), que nadie puede saltar desde la web.

## 8. Decisiones de diseño y por qué

| Decisión | Alternativas | Por qué |
|---|---|---|
| La placa hace **HTTPS directo** al servidor | MQTT por WebSocket; un equipo intermedio en campo | Una sola pieza en campo, sin puertos abiertos, pasa por Cloudflare; el costo es que un botón tarda ≤ 10 s |
| **MicroPython** en la placa | C++ (ESP-IDF), Rust, TinyGo | El código ya estaba probado, se itera rápido, la OTA es simple y la lógica pura se prueba en la PC |
| **Control y seguridad en la placa** | Control desde el servidor | Una falla de red o del servidor nunca deja el ventilador prendido ni arruina la corrida |
| Relé **normalmente abierto** | — | Sin energía, sin señal o reiniciando, el ventilador queda apagado |
| Número **`seq`** en cada lectura | Hora como llave | Reenviar un lote no duplica nada (idempotencia); se detectan huecos |
| **PostgreSQL** + CSV | InfluxDB (sistema anterior) | Una sola base relacional para lecturas, corridas, usuarios y bitácora; respaldos simples; CSV para análisis |
| **Login propio** con roles y 2FA (Access opcional) | Solo Cloudflare Access | Roles (admin, operador, observador) dentro de la app y avisos por persona |
| **Davis por Tailscale**, el servidor pide cada minuto | La Raspberry empuja | El mismo camino rellena huecos al volver la red |
| Avisos por un **bot propio** de Telegram | Correo | Llega al teléfono al instante; cada persona elige qué temas recibe |

## 9. Cómo leer esta documentación

| Capítulo | Para entender… |
|---|---|
| [02 · Firmware](02-firmware.md) | Qué hace la placa cada 10 s, las estrategias, la seguridad, el envío, la OTA |
| [03 · Servidor](03-servidor-api.md) | La API, las 19 tablas, cómo entra la telemetría, el catálogo de rutas y las variables de configuración |
| [04 · Datos y análisis](04-datos-y-analisis.md) | Corridas, métricas, comparación, CSV por minuto, Davis y **todas las fórmulas** con ejemplos |
| [05 · Alertas y Telegram](05-alertas-y-telegram.md) | Cada alerta, el antirrebote y cómo llega el mensaje |
| [06 · Seguridad](06-seguridad.md) | Login, roles, 2FA, tokens de dispositivos y el modelo de amenazas |
| [07 · Panel web](07-panel-web.md) | Cada pantalla, de dónde saca sus datos y quién puede verla |
| [08 · Consola](08-consola.md) | Cómo se configura y prueba la placa por USB |
| [09 · Despliegue y operación](09-despliegue-y-operacion.md) | Infraestructura, respaldos y el manual para operar y resolver problemas |
| [10 · Guía para explicarlo](10-guia-para-explicarlo.md) | Cómo contarlo en 1, 5 y 20 minutos, glosario y preguntas difíciles |
| [11 · Hallazgos y pendientes](11-hallazgos-y-pendientes.md) | Lo que se encontró al revisar todo el código, qué se corrigió y qué queda |

Orden sugerido para estudiar: 01 → 10 (para tener el relato) → 02 → 03 → 04 → 05 → 07 → 06 → 09 → 08 → 11.
