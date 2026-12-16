# 05 · Alertas y avisos por Telegram

**En una frase.** Cada minuto el servidor revisa si la placa está callada, si reporta alarmas, si la temperatura
se sale de rango, si hay riesgo de condensación, si un sensor parece dañado o si la estación Davis dejó de mandar
datos; lo que dura lo suficiente se anota en la bitácora como «alerta» (y luego «alerta_resuelta»), y otra tarea
convierte esos eventos —y los de corridas, firmware y seguridad— en mensajes de Telegram para cada persona según
los temas que eligió.

**Dónde vive.**

- `servidor/app/servicios/alertas.py` — condiciones, antirrebote, restauración y la revisión periódica.
- `servidor/app/servicios/avisos.py` — de evento de la bitácora a mensaje; a quién se manda.
- `servidor/app/servicios/telegram.py` — llamadas a la API de Telegram y bandeja de salida por chat.
- `servidor/app/servicios/bot.py` — lo que el bot escucha (`/start`, `/stop`, `/estado`).
- `servidor/app/servicios/enlaces.py` — cómo cada persona conecta su Telegram y elige temas.
- `servidor/app/alertas.py` — comando de terminal `python -m app.alertas prueba`.
- Apoyos: `servidor/app/main.py` (tareas de fondo), `servidor/app/rutas/cuentas.py:254-320` (rutas «Mi cuenta →
  Telegram»), `servidor/app/rutas/panel.py:53` (`/estado` con alertas abiertas), `servidor/app/servicios/corridas.py:118`
  (detección de «ya está seco», explicada en el doc 04), `servidor/app/config.py:54-70` (ajustes).

---

## 1. Mapa del área

| Archivo | Responsabilidad | Líneas |
|---|---|---|
| `servidor/app/servicios/alertas.py` | Condiciones por placa y Davis, `Antirrebote`, `abiertas()`, `revisar()` | 307 |
| `servidor/app/servicios/avisos.py` | `mensaje()` (evento → tema y texto), `Avisador` (cursor de eventos, bandejas) | 216 |
| `servidor/app/servicios/telegram.py` | `llamar()`, `enviar_a()`, `nombre_bot()`, `Bandeja` (reintentos, tope por hora) | 204 |
| `servidor/app/servicios/bot.py` | `Escucha` (getUpdates), `texto_estado()` | 201 |
| `servidor/app/servicios/enlaces.py` | Códigos de un solo uso, vincular/desvincular chats, temas, destinatarios | 156 |
| `servidor/app/alertas.py` | Mensaje de prueba al chat de grupo desde la terminal | 38 |

### Flujo completo de una alerta

```mermaid
sequenceDiagram
    participant Placa
    participant API as telemetria.py
    participant DB as Bitácora (tabla evento)
    participant Tick as main._tareas_periodicas (cada 60 s)
    participant AL as alertas.revisar
    participant AV as avisos.Avisador.revisar
    participant B as telegram.Bandeja (por chat)
    participant TG as API de Telegram

    Placa->>API: telemetría (estado.alarmas, lecturas)
    Tick->>AL: condiciones() + Antirrebote.actualizar()
    AL->>DB: Evento "alerta" {clave, texto} (tras 180 s seguidos)
    Tick->>AV: eventos con id > cursor
    AV->>AV: mensaje() → (tema, texto); destinatarios(tema) + chat de grupo
    AV->>B: agregar(texto)
    AV->>B: vaciar() (≤ 30 s por vuelta)
    B->>TG: sendMessage
    TG-->>B: OK / reintentar / descartar / chat bloqueado
```

Orden dentro de cada vuelta de `_tareas_periodicas` (`servidor/app/main.py:64-87`): 1) `corridas.actualizar_estados`
y purga de sesiones, 2) `corridas.revisar_secado`, 3) `alertas.revisar`, 4) `avisos.avisador.revisar`. Cada paso
tiene su propio `try/except` para que un fallo no detenga a los demás, y su propia sesión de base de datos. Como
el aviso va al final, una alerta o un «ya está seco» detectado en una vuelta sale a Telegram en esa misma vuelta.

Al arrancar (`main.py:91-101`): `avisador.iniciar()` (lo que ya estaba en la bitácora no se vuelve a avisar), se
crea la tarea periódica, la escucha del bot solo si hay token (`telegram.configurado()`), y el lector Davis solo si
hay URL.

---

## 2. Alertas: `servidor/app/servicios/alertas.py`

### 2.1 Idea general (docstring, `alertas.py:1-10`)
Una **condición** es algo que está pasando ahora (p. ej. «TH3 a 72 °C»). Una **alerta** es una condición que lleva
`confirmar_s` (180 s) seguida: entonces se anota un `Evento("alerta")`. Cuando la condición lleva otros 180 s
desaparecida se anota `Evento("alerta_resuelta")`. Esto se llama **antirrebote** (como en un botón que rebota):
evita avisar de algo que parpadea. El estado vive en memoria porque la API corre en **un solo proceso**
(`--workers 1`); tras un reinicio se reconstruye desde la bitácora.

### 2.2 Constantes

| Constante | Valor | Para qué / por qué |
|---|---|---|
| `LECTURA_VIGENTE` (`:27`) | 10 min | Una medición más vieja no dice nada de la temperatura de ahora. Se usa la hora **de la medición**, no la de llegada: un lote atrasado que sube al reconectar no cuenta como «ahora» (`:154`). |
| `_SENSORES` (`:28`) | t1..t4 → TH1..TH4 | Nombres para el texto. |
| `_ALARMAS` (`:29-34`) | 4 alarmas conocidas | Traducción a español de lo que reporta la placa. |
| `_SEGURO` (`:35`) | `[^A-Za-z0-9_,]` | Limpia lo que la placa manda tras `sensores_fuera:` (nombres de sensor): sin caracteres de control ni texto arbitrario. |
| `SALTO_T_C` (`:58`) | 10 °C | Cambio de T entre dos lecturas que se considera «salto brusco». Medido en producción (19–20 nov 2026, ~4 500 lecturas): el mayor cambio real fue 1 °C (`:55-57`). |
| `SALTO_DENTRO_S` (`:59`) | 60 s | Solo cuenta si las dos lecturas están a ≤ 60 s; tras un hueco largo un cambio así pudo pasar de verdad. |
| `T_POSIBLE` (`:60`) | −20 a 100 °C | Fuera de esto, el valor es imposible para el secador. |
| `HR_MAX` (`:61`) | 102 % | En saturación algunos sensores capacitivos pasan un poco de 100 %. HR ≤ 0 también es imposible. |
| `VENTANA_MIN` (`:62`) | 10 min | Ventana mínima de lecturas recientes: aunque se apague «trabado», un salto sigue a la vista más que el antirrebote. |
| `ESTACION` (`:107`) | `"Davis"` | Va en `Evento.placa` para las alertas de la estación: el aviso dice «Solarsys · Davis: …». |

La HR **no** se vigila por saltos: brinca ~40 % si alguien le echa el aliento (`:57`).

### 2.3 `Ajustes` (`alertas.py:38-52`)
Dataclass inmutable con los umbrales, leídos de `settings` por `Ajustes.de_settings()`; las pruebas pasan los suyos.
Un 0 en `alerta_sensor_trabado_min` o `alerta_davis_sin_datos_min` se convierte en `None` = apagada.

| Campo | Variable de entorno | Valor por defecto (`config.py`) |
|---|---|---|
| `sin_conexion_min` | `SOLARSYS_ALERTA_SIN_CONEXION_MIN` | 15 (`:61`) |
| `confirmar_s` | `SOLARSYS_ALERTA_CONFIRMAR_S` | 180 (`:62`) |
| `t_max` | `SOLARSYS_ALERTA_T_MAX` | 65.0 °C (`config.py`); vacío/None apaga |
| `t_min` | `SOLARSYS_ALERTA_T_MIN` | None (apagada, `:64`) |
| `margen_cond` | `SOLARSYS_ALERTA_MARGEN_CONDENSACION_C` | 2.0 °C (`:66`) |
| `trabado_min` | `SOLARSYS_ALERTA_SENSOR_TRABADO_MIN` | 30 min (`:68`; 0 apaga). 30 deja margen sobre los 8 min medidos con T y HR iguales. |
| `davis_min` | `SOLARSYS_ALERTA_DAVIS_SIN_DATOS_MIN` | 30 min (`:70`; 0 apaga) |

### 2.4 `condiciones(placa, ultima, ahora, aj, recientes)` (`alertas.py:132`)
Devuelve `({clave: texto}, callada)`.

1. **Placa nunca conectada** (`ultimo_contacto` vacío): `({}, False)` — aún no instalada, no se alerta.
2. **Sin conexión** (`:140-142`): si `ahora − ultimo_contacto ≥ 15 min` → solo `{"sin_conexion": "sin conexión desde
   hace N min"}` y `callada = True`. Con la placa callada sus alarmas y temperaturas son de antes: **no se deben dar
   por resueltas** (ver «congelar»).
3. **Alarmas de la placa** (`:145-152`): recorre `placa.estado["alarmas"]` (lista que la placa manda en cada
   telemetría). Ignora lo que no sea texto. Las 4 conocidas se traducen con `_ALARMAS`. `sensores_fuera:TH2,TH4` →
   clave `sensores_fuera`, texto «sensor sin responder: TH2, TH4» (nombres limpiados con `_SEGURO`, máx. 16
   caracteres cada uno y 8 nombres). Alarmas desconocidas se ignoran.
4. Solo si la última lectura es **vigente** (medida hace ≤ 10 min, `:155`):
   - **Temperatura alta/baja** (`:156-164`): cualquier TH (incluido TH1 exterior y TH4 si existiera) por encima de
     `t_max` o por debajo de `t_min`. El texto lista los sensores y el límite.
   - **Condensación** (`:166-173`): solo si la lectura pertenece a una **corrida** (`corrida_id` no nulo: hay producto
     en las charolas; con el secador vacío el aire húmedo no daña nada). Para TH2 y TH3 calcula
     `margen = T − punto de rocío` (`margen_condensacion`, `:126`, Magnus del doc 04); si es menor que `margen_cond`
     se alerta.
   - **Sensores sospechosos** (`sensores_sospechosos`, abajo).
5. Devuelve `(activas, False)`.

### 2.5 `sensores_sospechosos(recientes, trabado_min)` (`alertas.py:66`)
`recientes` = lecturas de la placa de los últimos `max(trabado_min, 10)` minutos, **medidos desde la última lectura**
(no desde ahora: un envío atrasado no acorta la ventana, `revisar`, `:285-291`). Una clave **por sensor**
(«sensor_trabado:TH3»): si después se traba otro, también se avisa.

Para cada TH1..TH4:
- **Imposible** (`:81-86`): en la **última** lectura, T fuera de −20…100 °C o HR fuera de (0, 102] →
  `sensor_imposible:THn`.
- **Salto** (`:88-95`): en algún par de lecturas consecutivas, |ΔT| ≥ 10 °C con Δt ≤ 60 s y ambas T dentro del rango
  posible (si no, ya es «imposible») → `sensor_salto:THn`. Se queda activa mientras el salto siga dentro de la
  ventana (30 min con los ajustes por defecto), así que se avisa y luego se resuelve sola.
- **Trabado** (`:97-103`): si la ventana cubre al menos `trabado_min − 1` minutos y trae ≥ 10 lecturas, y el **par**
  (T, HR) de ese sensor es idéntico en todas, sin `None` → `sensor_trabado:THn`. Se exige el par: la T sola puede
  quedarse igual hasta 100 min (mide en pasos de 0.1 °C) pero T y HR juntas no pasaron de 8 min en producción.

### 2.6 `condicion_davis(ultima, ahora, sin_datos_min)` (`alertas.py:115`)
Si la última fila Davis **en línea** tiene ≥ 30 min, `{"sin_datos": "estación Davis sin datos desde hace X (último:
HH:MM). Revisa que la Raspberry esté encendida, recibiendo la estación y en Tailscale"}`. La Raspberry no avisa de
sus cortes (ya hubo de 1 a 60 días, `:116`). `_lapso` (`:110`) escribe «N min» (< 120 min), «N h» (< 48 h) o
«N días». Sin datos nunca o con la alerta apagada → `{}`.

### 2.7 `Antirrebote` (`alertas.py:186`)
Estado por `(placa, clave)` en `_Estado` (`:179`): `texto`, `activa_desde`, `inactiva_desde`, `avisada`.

`actualizar(placa, activas, ahora, confirmar_s, congelar=False)` (`:204`) recorre las claves activas y las que ya
tenía esa placa. `congelar` puede ser `True` (todo congelado: placa callada) o una tupla de prefijos (`DE_LECTURAS`,
`:29`): solo esas claves se congelan.
- **Activa**: crea el estado si no existe; mientras no se haya avisado, actualiza el texto (así el aviso lleva el
  valor más reciente); borra `inactiva_desde`; si lleva ≥ 180 s activa → `("alerta", clave, texto)` y
  `avisada = True`. Una vez avisada el texto **se congela**: la resolución dirá lo mismo que la alerta.
- **Inactiva**: si nunca se avisó, se olvida (un parpadeo corto no deja rastro). Si se avisó, cuenta desde
  `inactiva_desde`; tras 180 s → `("resuelta", clave, texto)` y se borra.
- **Congelar** (`:207-213`, placa callada): para claves que no están en `activas` (todas menos `sin_conexion`), lo
  avisado sigue abierto (se reinicia `inactiva_desde`) y lo pendiente se descarta (vuelve a contar desde cero).
  Así un corte de red no produce «✓ resuelto» falsos de temperaturas que no se pueden medir.

`restaurar(abiertas, ahora)` (`:193`): al primer `revisar` tras arrancar, carga las alertas que la bitácora dejó
abiertas como **ya avisadas** con `activa_desde = ahora`: no se repiten; si la condición ya no existe, se
resuelven tras 180 s.

`olvidar(presentes)` (`:235`): para placas que ya no existen en la tabla `placa`, borra su estado y devuelve como
resueltas las avisadas, con el texto «…; la placa ya no está registrada».

### 2.8 `abiertas(sesion)` (`alertas.py:246`)
Lee los últimos 500 eventos `alerta`/`alerta_resuelta` (por id descendente) y, por cada `(placa, clave)`, se queda
con el más reciente: si es `alerta`, está abierta. Devuelve `(placa, clave, texto, desde)`. Lo usan `restaurar` y la
ruta `/estado` del panel (`servidor/app/rutas/panel.py:68-70`, filtra la placa mostrada y la Davis).

### 2.9 `revisar(sesion, ahora, motor, ajustes)` (`alertas.py:269`)
1. Restaura desde la bitácora si es la primera vez.
2. Para cada placa: última lectura (por `hora` y `id`), lecturas recientes (solo hora, t y hr de TH1–TH4),
   `condiciones()`, `motor.actualizar(..., congelar=callada)`. `condiciones` devuelve `DE_LECTURAS` cuando la última
   lectura ya no es vigente (`:180`): temperatura, condensación y sensores no se dan por resueltos sin medir.
3. Davis: si existe alguna fila en línea, `condicion_davis` y `actualizar` con placa `"Davis"` (`:296-301`).
4. `olvidar()` lo de placas retiradas.
5. Escribe un `Evento(hora=ahora, placa, tipo="alerta"|"alerta_resuelta", detalle={clave, texto})` por cada
   cambio y confirma.

### 2.10 Tabla de TODAS las alertas

Tiempo efectivo de aviso = tiempo de la condición + `SOLARSYS_ALERTA_CONFIRMAR_S` (180 s). La resolución también
espera 180 s de condición ausente. «Placa» en el mensaje es el nombre de la placa (p. ej. `secador-1`) o `Davis`.

| Clave | Cuándo salta | Texto de ejemplo en Telegram | Cuándo se resuelve | Variable para ajustarla |
|---|---|---|---|---|
| `sin_conexion` | La placa no contacta al servidor en ≥ 15 min (aviso a los ~18 min) | `⚠ Solarsys · secador-1: sin conexión desde hace 15 min` | La placa vuelve a contactar y pasan 180 s | `SOLARSYS_ALERTA_SIN_CONEXION_MIN`, `…_CONFIRMAR_S` |
| `ventilador_sin_corriente` | La placa reporta esa alarma (ventilador encendido sin corriente; el umbral está en el firmware) | `⚠ Solarsys · secador-1: el ventilador está encendido pero no le pasa corriente` | La placa deja de reportarla 180 s | Solo `…_CONFIRMAR_S` (umbral en la placa) |
| `buffer_lleno` | La placa reporta que su memoria de lecturas se llenó | `⚠ Solarsys · secador-1: la memoria de lecturas de la placa se llenó: se están perdiendo datos` | Deja de reportarla 180 s | `…_CONFIRMAR_S` |
| `sin_hora` | La placa no tiene hora válida | `⚠ Solarsys · secador-1: la placa no tiene hora válida (las lecturas llevan hora estimada)` | Igual | `…_CONFIRMAR_S` |
| `tls_invalido` | La placa rechazó el certificado del servidor | `⚠ Solarsys · secador-1: la placa rechazó el certificado del servidor` | Igual | `…_CONFIRMAR_S` |
| `sensores_fuera` | Alarma `sensores_fuera:TH2,…` (un TH no responde por Modbus) | `⚠ Solarsys · secador-1: sensor sin responder: TH4` | Igual | `…_CONFIRMAR_S` |
| `temperatura_alta` | Algún TH > 65 °C en una lectura de ≤ 10 min | `⚠ Solarsys · secador-1: temperatura alta: TH3 72.4 °C (máx. 65 °C)` | Todas ≤ máx. 180 s (o la lectura envejece > 10 min, ver «Límites») | `SOLARSYS_ALERTA_T_MAX` |
| `temperatura_baja` | Algún TH < `t_min` (apagada por defecto) | `⚠ Solarsys · secador-1: temperatura baja: TH1 3.0 °C (mín. 5 °C)` | Igual | `SOLARSYS_ALERTA_T_MIN` |
| `condensacion` | Con corrida en curso, TH2 o TH3 a menos de 2 °C de su punto de rocío | `⚠ Solarsys · secador-1: riesgo de condensación: TH2 a 0.8 °C del rocío (mín. 2 °C)` | Margen ≥ 2 °C, o sin corrida, 180 s | `SOLARSYS_ALERTA_MARGEN_CONDENSACION_C` |
| `temperatura_fruta_cerca` | Con corrida en curso, una charola (TH2 o TH3, a 0.1 °C) a 3 °C o menos del tope de la fruta, sin pasarlo (`PREAVISO_FRUTA_C`, `alertas.py:41`; condición en `:247-264`) | `⚠ Solarsys · secador-1: cerca del tope de la fruta: TH2 52.3 °C (tope de la corrida 55 °C)` + la cola según el firmware (abajo) | Sale del rango 180 s | Tope de la corrida (55 °C por omisión, `bloques.T_MAX_FRUTA_C`) |
| `temperatura_fruta` | Con corrida en curso, una charola sobre el tope de la fruta. Va aparte de `temperatura_alta` aunque salten las dos | `⚠ Solarsys · secador-1: muy caliente para la fruta: TH3 56.1 °C (tope de la corrida 55 °C)` + el consejo del panel | Igual | Igual |
| `producto_gana_peso` | Con corrida en curso, el peso subió, en los últimos `SOLARSYS_ALERTA_GANA_PESO_MIN` = 60 min, más que lo mayor entre `SOLARSYS_ALERTA_GANA_PESO_G` = 10 g y `…_PCT` = 0.5 % del peso (medianas de 5 lecturas; un escalón de golpe, como cargar producto, no cuenta). El producto toma humedad del aire | `⚠ Solarsys · secador-1: el producto ganó 40 g en 60 min (ahora 640 g): está tomando humedad del aire` | Deja de ganar peso, 180 s | `SOLARSYS_ALERTA_GANA_PESO_MIN` (0 apaga), `…_G`, `…_PCT` |
| `sensor_imposible:THn` | Última lectura con T fuera de −20…100 °C o HR ≤ 0 o > 102 % | `⚠ Solarsys · secador-1: valor imposible en TH2: 150.0 °C (sensor dañado o mal leído)` | Valor posible 180 s | Constantes en código (`T_POSIBLE`, `HR_MAX`) |
| `sensor_salto:THn` | |ΔT| ≥ 10 °C entre lecturas a ≤ 60 s, dentro de la ventana | `⚠ Solarsys · secador-1: salto brusco de temperatura en TH3: 45.0 → 25.0 °C en 10 s (revisa el cable)` | El salto sale de la ventana (30 min, o 10 si trabado está apagado) + 180 s | Constantes `SALTO_T_C`, `SALTO_DENTRO_S`; ventana con `…_SENSOR_TRABADO_MIN` |
| `sensor_trabado:THn` | T y HR idénticas en ≥ 10 lecturas que cubren 30 min | `⚠ Solarsys · secador-1: sensor trabado: TH2 (23.0 °C, 52.6 %) sin cambiar en 30 min (revisa el cable o reinicia la placa)` | Cambia T o HR, 180 s | `SOLARSYS_ALERTA_SENSOR_TRABADO_MIN` (0 apaga) |
| `sin_datos` (placa `Davis`) | La Davis no tiene minutos nuevos en línea en ≥ 30 min | `⚠ Solarsys · Davis: estación Davis sin datos desde hace 2 h (último: 13:05). Revisa que la Raspberry esté encendida, recibiendo la estación y en Tailscale` | Llega un minuto nuevo, 180 s | `SOLARSYS_ALERTA_DAVIS_SIN_DATOS_MIN` (0 apaga) |
| (cualquiera de una placa retirada) | — | `✓ Solarsys · secador-1: resuelto (…; la placa ya no está registrada)` | Al borrar la placa de la tabla | — |

La resolución sale como `✓ Solarsys · <placa>: resuelto (<mismo texto de la alerta>)`.

**Tope de la etapa.** Si la corrida tiene «tope al final del secado», el tope baja con el avance (`tope_fruta.tope_efectivo`)
y el texto dice `(tope de esta etapa 52.0 °C)` en vez de `(tope de la corrida 55 °C)`. Eso solo se usa si la placa
tiene firmware 1.6.0 o más (`tope_fruta.baja_el_tope`, `alertas.py:482-487`): una placa anterior ventila con el tope
inicial, y avisar con otro tope sería avisar de algo que la placa no hace.

**La cola del aviso según el firmware** (`avisos.py:36-40`, `:70-77`). Las alertas de fruta caliente no traen consejo
en su texto; Telegram añade una cola que depende de la placa que avisa (su `fw_version`):

| Alerta | Placa con 1.5.0 o más (`FW_VENTILA_SOLA`) | Placa anterior o versión desconocida |
|---|---|---|
| `temperatura_fruta_cerca` | « La placa ventila sola si afuera está más fresco que las charolas.» (no hay pulso que pedir) | « En el panel: «En vivo» → «Pulso de 1 min». (si afuera no está más caliente que las charolas)» |
| `temperatura_fruta` | La misma cola del panel con el pulso (la placa ya ventilaba y aun así pasó el tope) | Igual |

En Telegram, el pulso manual de `temperatura_fruta_cerca` solo se sugiere a placas sin ventilación propia (fw < 1.5.0);
`temperatura_fruta` lo sugiere con cualquier firmware. El panel (`servidor/web/src/componentes/Alertas.tsx:22-23`) usa un
texto fijo: `temperatura_fruta` dice «No abras el secador», manda dar un pulso (si afuera no está más caliente) y, si sigue
subiendo tras 3 pulsos, «revisa desde afuera que el ventilador gire y avisa a quien administra el secador»;
`temperatura_fruta_cerca` dice que con 1.5.0 o más la placa ventila sola y que, si no, se dé un pulso. Ningún texto del
panel, Telegram ni el firmware pide abrir el secador ni mover charolas a media corrida, y una prueba lo vigila
(`Alertas.test.tsx`).

---

## 3. De evento a mensaje: `servidor/app/servicios/avisos.py`

### 3.1 Principio de diseño (docstring, `avisos.py:1-7`)
**Todo lo que se avisa ya es un `Evento` en la bitácora.** El aviso no se dispara desde el código que detecta algo,
sino leyendo la bitácora: así lo que se avisó y lo que quedó registrado coinciden, se puede reconstruir, y un fallo
de Telegram no afecta a la lógica del secador.

### 3.2 Constantes
- `MAX_VACIAR_S = 30` (`:26`): lo más que la tarea espera a Telegram por vuelta.
- `MAX_EVENTOS = 200` (`:27`): eventos por vuelta; el resto sigue en la siguiente.
- `ESPERA_HUECO = 3 min` (`:30`): ver cursor.
- `_VERSION` (`:31`): limpia la versión de firmware que manda la placa (solo `A-Za-z0-9._+-`, máx. 32).

Ayudantes de formato: `_g` (gramos con separador de miles), `_duracion` («2 h 15 min»), `_texto_corto` (colapsa
espacios y recorta; 120 por defecto, 300 para alertas, 64 para la placa, 32 para nombres de usuario).

### 3.3 `mensaje(s, ev)` (`avisos.py:56`) → `(tema, texto)` o `None`

| Evento | Tema | Texto (ejemplo) |
|---|---|---|
| `alerta` | alertas | `⚠ Solarsys · secador-1: temperatura alta: TH3 72.4 °C (máx. 65 °C)` |
| `alerta_resuelta` | alertas | `✓ Solarsys · secador-1: resuelto (temperatura alta: …)` |
| `corrida_iniciada` | corridas | `▶ Empezó «Mango 3»: 6 bloques, termina hacia las 17:30.` (cuenta bloques y hora local del último fin) |
| `corrida_terminada` | corridas | `■ Terminó «Mango 3»: 6 h, perdió 312 g (31.2 %), ventilador 1 h 40 min.` + `Reporte: <url_panel>/#/corridas/7/reporte` si hay `SOLARSYS_URL_PANEL` (usa `resumen_corrida`, doc 04) |
| `corrida_seca` | corridas | `⚖ «Mango 3»: el peso lleva 45 min sin bajar (699 g, −30 %). Puede que ya esté seco.` |
| `bloque_intervenido` | corridas | `✋ «Mango 3», bloque 3: pulso manual. Este bloque ya no cuenta al comparar estrategias.` |
| `ota` (de la placa) | placa | `⬆ secador-1 instaló el firmware 2.1.0 y se está reiniciando.` |
| `ota_revertida` | placa | `✗ secador-1: el firmware 2.1.0 no arrancó bien y volvió a la versión anterior.` |
| `ota_fallida` | placa | `✗ secador-1 rechazó la actualización 2.1.0 (descarga o firma inválida).` (versión tomada del comando) |
| `usuario_bloqueado` | seguridad | `🔒 La cuenta «ana» se bloqueó 15 min tras 30 intentos fallidos.` |
| `2fa_activada` | seguridad | `🔐 «ana» activó la verificación en dos pasos. Si no fue esa persona, quítasela en Usuarios y cámbiale la contraseña.` |
| `2fa_quitada` | seguridad | `🔓 Se quitó la verificación en dos pasos de «ana» (lo hizo admin).` |
| Cualquier otro | — | No se avisa |

Los eventos de seguridad solo se aceptan si `ev.placa is None` (`:115-116`): los escribe el servidor, no una placa.
Si la corrida o el bloque referido no existe, devuelve `None`.

### 3.4 `Avisador` (`avisos.py:129`)
Estado en memoria:
- `cursor`: todos los ids ≤ cursor ya se atendieron.
- `vistos`: ids atendidos por encima del cursor (detrás de un hueco).
- `huecos`: id faltante → cuándo se notó.
- `bandejas`: chat → `Bandeja`.

`iniciar(s)` (`:136`): cursor = máximo id actual; **lo anterior al arranque no se repite**.

`revisar(s, ahora)` (`:158`):
1. Lee hasta 200 eventos con `id > cursor` no vistos.
2. Si hay bot configurado: para cada evento arma el mensaje (un error en un evento se registra y se salta, `:170-174`),
   busca los destinatarios del tema (una consulta por tema y vuelta) y agrega el **chat de grupo**
   (`SOLARSYS_TELEGRAM_CHAT`) si el tema está en `TEMAS_GRUPO` (alertas, corridas, placa; **nunca** seguridad).
3. Encola en la bandeja de cada chat; marca los eventos como vistos (aunque no haya bot: así no se acumulan).
4. `_avanzar` (`:147`): mueve el cursor sobre ids consecutivos vistos. Si falta un id, espera hasta 3 min antes de
   darlo por perdido. Por qué: en PostgreSQL un evento puede aparecer **después** que otro con id mayor (su
   transacción tardó más en confirmarse); sin esta espera se perdería ese aviso (prueba
   `test_un_evento_que_aparece_tarde_no_se_pierde`).
5. `_vaciar` (`:191`):
   - Quita bandejas de chats que ya no son vigentes (persona desconectada o desactivada después de encolar).
   - `commit()` para soltar la conexión a la base mientras se espera a Telegram.
   - Vacía todas las bandejas con un tope de 30 s; si se agota, lo pendiente se reintenta en la siguiente vuelta.
   - Si una bandeja quedó `sin_chat` (la persona bloqueó al bot o borró el chat), se desconecta ese chat con
     `enlaces.desvincular(motivo="telegram")` (salvo el chat de grupo). Las bandejas vacías y sin envíos en la última
     hora se sueltan.

---

## 4. Conexión con Telegram: `servidor/app/servicios/telegram.py`

### 4.1 `Envio` y `Respuesta` (`telegram.py:28-40`)
Resultado de cada llamada: `OK`, `REINTENTAR` (red, 5xx o 429), `DESCARTAR` (error permanente o sin configurar),
`SIN_CHAT` (bloqueó al bot o chat inexistente). `Respuesta` lleva además `resultado`, `espera` (`retry_after` de un
429) y `codigo` HTTP.

### 4.2 Hilos y `llamar()` (`telegram.py:44`, `:69`)
- Dos hilos de un trabajador: `escucha` (getUpdates) y `envio` (sendMessage); un sondeo lento no frena un aviso.
- `_post` (`:52`): POST `https://api.telegram.org/bot<token>/<método>` con `urllib`, lee hasta 2 MB.
- `llamar(metodo, datos, hilo, timeout=8)`: sin token → `DESCARTAR` sin salir a la red. Traducción de errores:
  - HTTP 429 o ≥ 500 → `REINTENTAR` con `retry_after`.
  - HTTP 403, o 400 con «chat not found» → `SIN_CHAT`.
  - Otro HTTP → `DESCARTAR`.
  - Excepción de red/DNS/tiempo → `REINTENTAR`.
  - Estado ≠ 200 o JSON inválido → `REINTENTAR`.
- **El token nunca se registra**: va en la URL y los logs solo llevan el método, el código y la descripción de
  Telegram (`_detalle`, `:59`, recortada a 120 caracteres); en errores de red solo el tipo de excepción. Además
  `telegram_token` es `SecretStr` (`config.py:56`): no aparece al imprimir los ajustes (prueba
  `test_el_token_no_aparece_al_imprimir_los_ajustes`).

`enviar_a(chat, texto)` (`:95`): `sendMessage` con el texto recortado a `MAX_TEXTO = 4000` (`:25`; Telegram corta en
4 096) y sin vista previa de enlaces.

`nombre_bot()` (`:103`): usuario del bot por `getMe`, validado (alfanumérico y `_`, ≤ 64), guardado 1 h; si Telegram
no responde, recuerda el último resultado 60 s para no esperarlo en cada petición del panel.

### 4.3 `Bandeja` (`telegram.py:123`)
Cola de salida **por chat**:

| Parámetro | Valor | Efecto |
|---|---|---|
| `max_mensajes` | 20 | La cola es un `deque(maxlen=20)`: al llenarse, el más viejo se descarta y se cuenta en `omitidos`. |
| `max_edad` | 6 h | Un aviso más viejo que esto ya no se manda (perdió sentido). |
| `max_por_hora` | 12 | Tope de envíos por hora y chat (ventana deslizante con `_enviados`). Los que sobran se omiten. |

`vaciar(ahora)` (`:157`):
1. Si Telegram pidió esperar (429), no hace nada hasta `_pausa_hasta`.
2. Limpia de `_enviados` lo de hace más de 1 h.
3. Si hubo omitidos y hay cupo, pone **primero** el resumen `ℹ Solarsys: se omitieron N avisos por exceso; están en la
   bitácora`.
4. Para cada mensaje en orden: descarta si es viejo; si ya se llegó a 12 en la hora, lo omite; si no, lo **saca de la
   cola antes de enviar** (si la vuelta se corta a media llamada y Telegram sí lo entregó, no se repite) y envía:
   - `REINTENTAR` → lo regresa al frente, guarda la pausa si vino `retry_after`, y termina (se reintenta en la
     próxima vuelta, en orden).
   - `SIN_CHAT` → marca `sin_chat`, vacía la cola y termina.
   - `OK` → anota el envío. `DESCARTAR` → sigue con el siguiente.

`ocupada(ahora)` (`:151`): ¿le quedan pendientes, envíos de la última hora u omitidos? Si no, el `Avisador` la suelta.

Por qué así: una avalancha (p. ej. un sensor que se traba y destraba) no debe inundar el teléfono de nadie ni gastar
el cupo de la API; lo omitido no se pierde porque está en la bitácora del panel.

`enviador(chat)` (`:191`) adapta `enviar_a` a la firma que usa la bandeja. `enviar_telegram(texto)` (`:199`) manda al
chat de grupo (lo usa el comando de prueba).

---

## 5. Cómo cada persona conecta su Telegram: `enlaces.py`, `bot.py` y rutas

### 5.1 Pasos que vive la persona
1. En el panel, **Mi cuenta → Telegram → Conectar**: `POST /yo/telegram/codigo`
   (`servidor/app/rutas/cuentas.py:269`). Límite: 10 enlaces por persona cada 15 min (429). Si no hay bot o
   Telegram no responde → 503. Devuelve `https://t.me/<bot>?start=<código>`, un **QR** (SVG) del mismo enlace y
   la hora de vencimiento.
2. La persona abre el enlace (o escanea el QR); Telegram abre el chat con el bot y manda `/start <código>`.
3. El bot (`Escucha`) recibe el mensaje en su siguiente sondeo (cada 3 s mientras haya códigos vigentes), valida el
   código y conecta el chat a la cuenta. Contesta «Listo, <nombre>: aquí te llegarán los avisos de Solarsys…».
4. En el panel elige temas (`PUT /yo/telegram/temas`), prueba (`POST /yo/telegram/prueba`, máx. 5 cada 15 min) o
   desconecta (`DELETE /yo/telegram`). También puede escribir `/stop` al bot.

### 5.2 `enlaces.py`
- `VIGENCIA = 15 min` (`enlaces.py:17`).
- `TEMAS` (`:19`): `alertas` (Alertas del secador), `corridas`, `placa` (Placa y firmware), `seguridad`.
  `SOLO_ADMIN = {"seguridad"}` (`:25`). `TEMAS_GRUPO = (alertas, corridas, placa)` (`:26`).
- `temas_permitidos(rol)` (`:29`).
- `codigo_valido(codigo)` (`:37`): 16–64 caracteres alfanuméricos, `-` o `_`; evita buscar en la base cualquier
  cosa que llegue por Telegram.
- `crear_codigo(s, usuario_id)` (`:42`): borra los códigos anteriores de esa persona **y todos los vencidos**; crea
  `secrets.token_urlsafe(16)` (128 bits de azar) y guarda **solo su SHA-256** (`TelegramCodigo`,
  `servidor/app/modelos.py:224`). Si alguien lee la base, no puede usar los códigos.
- `hay_codigos_vigentes` (`:54`): decide si el bot sondea rápido.
- `vincular(s, codigo, chat_id, alias)` (`:67`):
  1. Forma válida y existe el hash; **el código se borra siempre** (un solo uso), aunque esté vencido o la cuenta
     desactivada.
  2. Vencido, usuario inexistente o inactivo → `None` («Este enlace ya no sirve…»).
  3. **Un chat pertenece a una sola cuenta y una cuenta a un solo chat** (`chat_id` único en `TelegramEnlace`,
     `modelos.py:213`): borra los enlaces previos de ese chat o de esa cuenta. Si el chat era de otra cuenta, anota
     `telegram_desconectado` con motivo `otra_cuenta` y lo informa (`antes_de`). Devuelve también los chats
     reemplazados de esta cuenta, para avisarles («Tu cuenta … se conectó a otro Telegram…»).
  4. Crea el enlace con alias (nombre en Telegram, ≤ 64), hora y **todos los temas permitidos** por su rol; anota
     `telegram_conectado`.
- `chats_vigentes` (`:100`), `usuario_del_chat` (`:107`, solo cuentas activas), `desvincular` (`:115`, por usuario o
  por chat, con evento `telegram_desconectado` y motivo `persona`, `stop` o `telegram`), `enlace_de` (`:129`).
- `poner_temas` (`:133`): valida contra los permitidos (si no, `ValueError` → 422); guarda sin repetidos y en orden
  fijo.
- `destinatarios(s, tema)` (`:146`): chats de personas **activas** que eligieron el tema y que **hoy** tienen el rol
  para recibirlo (se vuelve a mirar al mandar, por si cambió el rol). Un admin **sin verificación en dos pasos**
  cuenta como operador y no recibe «seguridad» (salvo con `SOLARSYS_DOS_PASOS=false`).

### 5.3 `bot.py` — la escucha
Sin webhook: el servidor **pregunta** a Telegram con `getUpdates`; así no queda expuesto a peticiones de Telegram
(está detrás de Cloudflare Access).

Constantes (`bot.py:24-35`): `RAPIDO_S = 3`, `LENTO_S = 20`; `MAX_ORDENES_MIN = 10` mensajes por minuto por chat;
`MAX_EDAD_MENSAJE = 15 min` (tras una caída, lo viejo no se contesta); `AYUDA_CADA = 10 min`; nombres de estrategias;
textos `SIN_CUENTA`, `CODIGO_MALO`, `COMANDOS`.

`Escucha.vuelta(sesiones)` (`:162`):
1. La **primera** vez pide `offset=-1` y solo toma el último `update_id` para descartar lo pendiente (ya se atendió
   antes del reinicio, o se repetiría un `/stop` viejo).
2. Errores: 409 (otro programa lee los mensajes del bot: webhook u otro servidor con el mismo token) → log y 60 s;
   401/404 (token no reconocido) → 600 s; reintentable → `max(retry_after, 30)` s; otro → 60 s.
3. Atiende cada mensaje (un error en uno no detiene la escucha) y avanza el `offset`.
4. Espera 3 s si hay códigos vigentes, si no 20 s.

`Escucha.atender(sesiones, u, ahora)` (`:99`):
- Solo `message` con `chat.id` entero.
- **Grupos**: no se atienden; la primera vez que ve un grupo registra en el log «el bot está en el chat de grupo N»
  (máx. 100 grupos recordados), para poder configurar `SOLARSYS_TELEGRAM_CHAT`.
- Ignora mensajes de más de 15 min y limita a 10 por minuto por chat (`Limitador` de `app/auth.py:109`).
- Órdenes (se acepta `/orden@NombreBot`):
  - `/start <código>` → `vincular` y respuestas descritas arriba.
  - `/stop` → `desvincular(motivo="stop")`: «Listo, ya no te mandaré avisos…» o «No tenías avisos activos.».
  - Chat **sin cuenta**: solo la ayuda `SIN_CUENTA`, como mucho una vez cada 10 min por chat (el diccionario se
    poda al llegar a 1 000), y **ninguna información** del secador.
  - `/estado` → `texto_estado`.
  - `/start` sin código → «Ya estás conectado como «ana». …»; otra cosa → «No entendí. …».

`texto_estado(s, ahora)` (`:47`): placa con último contacto («hace 3 min»), TH3 (T y HR) y exterior TH1, ventilador
y peso, número de alarmas activas (sin detalle), y la corrida activa con el bloque actual («bloque 3 de 6 (Por
humedad) hasta las 15:30»). Ejemplo:

```
☀ Solarsys · secador-1: último contacto hace menos de 1 min
Charola superior (TH3): 48.2 °C, 23 % HR · exterior 27.5 °C
Ventilador apagado · peso 812 g
Corrida «Mango 3»: bloque 3 de 6 (Por humedad) hasta las 15:30
```

`escuchar(sesiones)` (`:192`): bucle de fondo que nunca muere (excepción → log y 60 s).

### 5.4 Chat de grupo y comando de prueba
`SOLARSYS_TELEGRAM_CHAT` (opcional, `config.py:57`) recibe alertas, corridas y placa. Para saber su número: agregar
el bot al grupo, escribir algo y buscar «chat de grupo» en el log (`docker compose logs api | grep "chat de grupo"`).
Prueba desde el servidor: `docker compose exec api python -m app.alertas prueba` (`servidor/app/alertas.py:17`):
sale 2 si el uso es incorrecto, 1 si falta token o chat o falla el envío, 0 si se envió.

### 5.5 Varios secadores y corridas propias (diciembre 2026)

Con varios secadores y corridas propias, lo que es de una corrida solo lo recibe quien puede verla en el panel.

- **Avisos de corrida** (tema `corridas`: empezó, terminó, ya está seco, hora estimada, pulso manual): `aviso()`
  (`avisos.py`) devuelve un `Aviso(tema, texto, corrida)`; `Avisador` calcula los destinatarios con
  `enlaces.destinatarios(s, tema, solo)`, donde `solo` es el dueño de la corrida (`creado_por`). Les llega **solo
  al dueño y a los admins** (con dos pasos) que eligieron ese tema, **nunca al chat de grupo**. Una corrida sin
  dueño, o un aviso del tema sin corrida, va solo a los admins (falla cerrado). Un admin sin dos pasos recibe como
  operador: solo lo suyo.
- **Alertas del secador** siguen yendo a quien eligió `alertas` y al grupo, aunque mencionen el tope o el peso de la
  corrida en curso: las lecturas del secador son de todos (Rulings 2–3 del spec); nunca dicen el nombre de la
  corrida. Dicen el **nombre visible** del secador (`placa.alias`, o el técnico).
- **Reautorización de la cola** (`Avisador._reautorizar`): un aviso de corrida puede esperar en una bandeja hasta
  6 h si Telegram está caído. Antes de mandarlo se vuelve a leer la corrida (dueño de ahora, no el de la caché): el aviso
  **se descarta** para cada chat que ya no puede verla (dueño anterior tras reasignar, o todos si se borró); los
  admins que sí la ven lo siguen recibiendo. No se redirige al dueño nuevo.
  Revisa con el tema `corridas` porque hoy todo aviso con corrida es de ese tema.
- **`/estado` del bot** (`bot.texto_estado(s, persona)`): una sección por secador. La persona es la dueña del chat
  (`TelegramEnlace.usuario_id`), convertida con `persona_de_usuario` (así un admin sin dos pasos ve como operador).
  Si la corrida activa es suya (o es admin) sale su nombre y el bloque; si no, solo «Secador ocupado.», sin nombre
  ni bloque. Lecturas, peso, ventilador y alarmas del secador se muestran a todos, como en el panel. Sin persona
  (un chat que no es de nadie), toda corrida sale como ocupada.
- **Dueño por nombre de usuario**: no hay borrado ni renombrado de cuentas; si algún día se reusa un nombre, la
  cuenta nueva heredaría las corridas y sus avisos (pendiente en el doc 11).

Pruebas: `tests/test_telegram.py`, sección «corridas propias» (ana, beto, jefa con dos pasos, nueva sin ellos y un
grupo: cada quien recibe lo suyo, el grupo nada de corridas) y `tests/test_rutas_por_secador.py` (alerta con el
nombre visible, `/estado` con una sección por secador).

---

## 6. Aviso «ya está seco»

La detección está en `servidor/app/servicios/corridas.py:118` (explicada con su fórmula en el doc 04, §3 y §12.24):
si tras perder al menos `SOLARSYS_AVISO_SECO_G = 5 g` el peso lleva `SOLARSYS_AVISO_SECO_MIN = 45 min` sin bajar más
de 5 g (medianas de 5 lecturas, báscula cubriendo la ventana, corrida de al menos 90 min), anota **una vez por
corrida** el evento `corrida_seca` con el peso y el % perdido. `avisos.mensaje` lo convierte en (tema `corridas`):

`⚖ «Mango 3»: el peso lleva 45 min sin bajar (699 g, −30 %). Puede que ya esté seco.`

Es un aviso **informativo**: no termina la corrida ni cambia el control; la persona decide.

### 6.1 A qué hora estará seca (`servidor/app/servicios/estimacion.py`)

Para sacar la fruta a tiempo sin abrir el secador a revisar. «Seca» es **avance 1**, como la placa: peso =
referencia × (1 − 0.8), con la referencia y el tramo (tras la última tara o calibración) de
`tope_fruta` (una sola pasada por los pesos, `estados_por_lectura`, sirve para todos los cortes). Una exponencial nunca llega del todo, así que se da por **lista** cuando lo que falta
perder es menos que `corridas.umbral_quieto(referencia)` (`SOLARSYS_AVISO_SECO_G` o `_PCT` %, lo mayor), la misma
función que usa «ya está seco». **El panel nunca dice que la fruta está lista antes de que salga `corrida_seca`**
(que además mira las charolas y la pérdida de la fruta). Antes de eso, cerca del peso de seca solo dice «Casi lista».

- **Eje de sol, no de reloj:** el secado va con el sol. Cada peso se ubica por la **energía de sol útil** recibida
  (kWh/m²: solo horas de Open-Meteo con radiación ≥ `SOLARSYS_SOL_UTIL_W_M2 = 200` — con Davis, 200 × r, ver «Una
  sola escala» —, prorrateada dentro de la hora;
  la de la hora `t` es el promedio de t − 1 h a t). El pronóstico trae también los 7 días pasados (`past_days=7`,
  `pronostico.PASADO_DIAS`), que cubren el inicio de una corrida de hasta una semana.
- **Radiación medida:** el pasado de Open-Meteo es un modelo, no una medición. Por eso, si la estación Davis midió
  la hora (columna `solar`, con al menos 45 de sus 60 minutos), manda su promedio
  (`estimacion.radiacion_medida`, `pronostico.con_medida`). El endpoint dice cuál se usó en la ventana:
  `fuente_radiacion` = `davis` u `open-meteo`.
- **Una sola escala:** la Davis y Open-Meteo no miden igual. El pronóstico (y la hora en curso) se multiplica por
  r = un **cuantil alto (p90)** de Davis / Open-Meteo hora por hora, en todas las horas de la corrida donde las dos
  pasan de 200 W/m² (con menos de 4 horas, la mayor; acotada a 0.5–2; r = 1 sin horas en común). Las nubes que la
  Davis vio y el modelo no bajan la razón de sus horas: con un cuantil alto no cambian la escala, ni una tarde
  nublada entera (con la mediana bajaba a ~0.65 y la hora de mañana salía hasta 16 h de sol tarde). Lo que cuesta:
  la hora sale algo temprana. El umbral de sol útil también se multiplica (200 × r): así el ajuste, hecho con
  energía medida, y el recorrido hacia adelante usan la misma escala y las mismas horas útiles. El endpoint lo
  informa en `escala_radiacion`.
- **Ajuste:** ventana de los últimos `SOLARSYS_ESTIMACION_VENTANA_MIN = 90` minutos **de sol útil**
  (`estimacion._inicio_ventana`) **hasta la última hora completa**: la hora en curso no entra. No tiene Davis y
  contaría como sol pleno; con una nube en ella la hora saldría tarde.
  - Solo entran los pesos tomados en horas de sol útil: de noche no seca y la báscula se corre con la temperatura.
  - Esos pesos se agrupan en escalones de energía de 1/15 h de sol en el umbral (13.3 Wh/m²), por día, con la
    mediana de cada escalón, para que ningún tramo pese más que otro.
  - Tampoco entran los de los primeros `SOLARSYS_ESTIMACION_CALENTAMIENTO_MIN = 120` minutos de sol útil de cada
    día: mientras el secador se calienta la báscula se corre (a veces hacia arriba, como si la fruta ganara peso).
    Un día que no junta esos minutos no entra entero. La ventana se alarga para seguir teniendo 90 min de pesos
    (sin pasar del primer peso de la corrida). Mientras hoy no llega a esos minutos, la hora sale solo de los días anteriores (con el nivel menor y
    el tope de la báscula), nunca se dice «sin bajar» (sale «Sin estimación todavía») y no se manda el aviso de
    hora por Telegram, ni el primero ni uno de cambio: vuelven al terminar el calentamiento.
  - Con esos puntos, ln(peso − peso de seca) contra la energía con **efectos fijos**, en una pasada: una pendiente
    común y un nivel por día de sol (un día aporta a la pendiente con 2 escalones o más).
  - Se extrapola desde lo **menor** entre el nivel del primer día de la ventana, el del último y lo que marca la
    báscula en el corte. De noche cambia el nivel y no se sabe si fue la báscula (deriva, que lo sube) o la fruta que
    perdió peso (que lo baja): lo menor da la hora más temprana, el lado seguro para el color.
  - De noche la ventana es la última hora y media de sol de la tarde: el panel sigue diciendo «Lista mañana hacia
    las 11:00», aunque la báscula se corra 20 g en la noche.
- **Nubes por venir:** si mañana hay nubes que el pronóstico no ve, la fruta llega más tarde que la hora
  estimada: eso la estimación no lo puede saber antes.
- **De noche también pierde:** con al menos una noche ya medida en la corrida (`estimacion._perdida_noche`), se
  calcula cuántos gramos por hora pierde la fruta sin sol: del peso al terminar el sol de un día al peso al alba del
  siguiente. El del alba no se lee (la báscula sigue corrida por el frío): sale del ajuste de los primeros
  `SOLARSYS_ESTIMACION_NOCHE_AJUSTE_MIN = 180` min de sol tras el calentamiento (la noche cuenta cuando ya hay 90 min
  de ellos), llevado hacia atrás. Mediana de las noches, nunca negativa. Lo perdido de noche se
  cuenta aparte de lo que seca el sol (se le devuelve a cada peso antes del ajuste): la hora sale más temprana que
  si la noche frenara el secado del día siguiente, el lado seguro.
- **Antes de la primera noche medida:** se supone la mediana de lo que perdieron por hora sin sol las corridas
  anteriores del mismo sitio y la misma placa (en % de la referencia; la última medida de cada una). La tarea
  periódica la guarda como evento `corrida_noche` (`{corrida_id, sitio_id, pct_h, noches}`, sin migración; no va a
  Telegram) cada vez que la corrida mide una noche más. Las corridas que están en la papelera no cuentan
  (`estimacion._perdida_previa`). Las noches medidas **tras una tara o calibración** no se guardan
  (`noche_tras_tara`): su % es de la referencia de ese tramo, no de la fruta fresca, y la escala pudo cambiar al
  calibrar; queda como última la medida de antes, si la hubo. Los eventos se buscan en la base por `corrida_id`
  comparado como texto (igual en SQLite y PostgreSQL, y un id raro que mande la placa no tumba la consulta).
  Sin corridas anteriores, si el recorrido pasa por horas sin
  sol, no hay hora del reloj (podría salir tarde): solo las horas de sol que faltan (`solo_sol`), sin Telegram.
- **Hora:** se recorre el pronóstico hacia adelante desde la última hora completa (`estimacion._recorrer`): con sol
  baja lo que falta según la energía; sin sol, lo de la noche se pierde **aparte** (se suma a lo que puede quedar,
  sin achicar lo que el sol seca después). Redondeada a 10 min. Si llega de noche (antes del primer sol útil de su
  día o después del último) o en la primera hora de sol, el texto no da la hora: «Lista mañana a primera hora». Una
  hora sin sol entre dos de sol del mismo día (nublada) se da como hora de hoy.
- **La más temprana:** el ajuste corta en la última hora completa, así que entre horas solo cambia con otro corte.
  La hora que se muestra y se avisa es la más temprana de las calculadas con el corte de ahora y los de 1, 2, …
  horas antes dentro de `SOLARSYS_ESTIMACION_SUAVIZADO_MIN = 180` min (nunca antes de ahora). Un pico suelto de la
  báscula o una nube de 2–3 h que el pronóstico no vio no la atrasan. La de una hora antes tiene que existir: si no,
  sale «Sin estimación todavía» (en la primera hora, la escala de la Davis tiene muy pocas horas y una nube no
  tiene con qué compararse). No se guarda nada: el panel y Telegram dan lo mismo.
- **Sin frenar el servidor:** `calcular` es puro (sin la base) y corre en un hilo (`asyncio.to_thread`,
  `estimacion.py:686`): la tarea de cada minuto y cada `GET /estimacion` no detienen el envío de lecturas, el SSE de
  «En vivo» ni los comandos. Además hace una sola pasada por los pesos (tramo y pesos válidos por corte con
  `bisect`), corta los pesos de cada noche con `bisect` en vez de recorrerlos todos y reusa entre cortes las noches
  ya medidas: con 4 días de pesos cada 10 s (36 k) tarda ~0.09 s en la máquina de desarrollo (antes ~1.4 s; prueba
  `test_cuatro_dias_de_pesos_cada_10_s_se_calculan_rapido`, con cota de 0.5 s). El resultado es el mismo que antes.
- **Estados y textos** (`estado`, `texto`):
  - `estimada`: «Lista hacia las 15:30 (hoy)» / «Lista mañana hacia las 11:00» / «Lista mañana a primera hora» (de
    noche o en la primera hora de sol). El panel agrega «· espera el aviso de seca para sacarla» (`HoraSeca.tsx`):
    la hora es un cálculo y en corridas de varios días sale temprano (ver `11`, R5-27).
  - `por_terminar`: «Ya debería estar por terminar: espera el aviso de seca». La hora estimada ya pasó y todavía no
    salió `corrida_seca`: no se repite «hacia las <ahora>» ni se manda Telegram.
  - `solo_sol`: «Le faltan unas 14 h de sol; la hora sale cuando se mida la primera noche». Sin hora ni Telegram.
    Sale sin noches medidas ni corridas anteriores del sitio, si el recorrido pasa por horas sin sol.
  - `casi_lista`: «Casi lista: ya está cerca del peso de seca». Sale sin hora ni Telegram cuando el peso ya está
    dentro de `umbral_quieto` del peso de seca y todavía no salió `corrida_seca`.
  - `sin_bajar`: «El peso ya casi no baja; el aviso de seca llega cuando se confirme». Sale con avance ≥ 0.5 cuando
    la pendiente no es claramente negativa (menos de 3 errores estándar bajo cero) o la caída en la ventana es
    menor que `aviso_seco_pct` % del peso actual.
  - Una vez avisado `corrida_seca` en la corrida:
    - `lista`: «Ya llegó al peso de seca: sácala pronto para que no se oscurezca».
    - `puede_estar_lista`: «El peso ya casi no baja: puede que ya esté lista». Es lo mismo que dijo Telegram.
  - `sin_pronostico`: «Sin pronóstico: no se puede calcular la hora». Sale sin pronóstico o con uno guardado hace
    más de 3 h. **Sin pronóstico no hay estimación.**
  - `no_alcanza`: «Sin hora: el pronóstico no alcanza para calcularla».
  - `sin_estimacion`: «Sin estimación todavía: hace falta la báscula y un rato de secado». Sale con avance
    < `SOLARSYS_ESTIMACION_AVANCE_MIN = 0.3`, menos de 10 pesos, pesos que no cubren la ventana (5 min en las
    puntas, ningún hueco de más de 15 min de sol en medio), una tara dentro de la ventana o sin la estimación de
    hace una hora.
- **Panel:** `GET /api/v1/estimacion` (rol de lectura) responde `{"corrida_id", "estado", "hora", "horas_sol",
  "avance", "texto", "fuente_radiacion", "escala_radiacion"}`. Lee el pronóstico **solo de la caché**
  (`pronostico.en_cache`) y nunca espera a Open-Meteo: la tarea periódica es la que lo refresca, **también sin
  corrida activa** (`estimacion._refrescar_pronostico`, `estimacion.py:698-707`: una consulta por hora con la caché de 1 h, un reintento cada
  5 min tras un fallo; un error queda en el log y la tarea sigue). Así «¿Conviene arrancar hoy?» (`arranque`, que
  también lee solo la caché) tiene pronóstico justo cuando se usa, sin corrida. Se muestra en Inicio, En vivo y el
  detalle de la corrida activa.
- **Telegram:** la tarea periódica (junto a `revisar_secado`) anota `corrida_estimacion` con la hora en su detalle.
  - Solo con sol útil: de noche no se avisa (nada que hacer hasta mañana), ni durante el calentamiento.
  - El primero sale con avance ≥ `SOLARSYS_ESTIMACION_AVANCE_AVISO = 0.5`.
  - Si la hora del reloj se **adelantó** `SOLARSYS_ESTIMACION_ADELANTO_MIN = 30` min o más respecto a la del último
    aviso, sale siempre (llegar tarde oscurece la fruta) y no cuenta para el máximo (`"cuenta": false` en el detalle).
  - Si se **atrasó** `SOLARSYS_ESTIMACION_CAMBIO_MIN = 60` min o más, sale solo mientras los que cuentan (el primero
    y los de atraso) sean menos de `SOLARSYS_ESTIMACION_MAX_AVISOS = 3`, contando los eventos (sin migración; un
    reinicio no duplica).
  - Sin hora (sin pronóstico, no alcanza, sin bajar, casi lista, solo horas de sol, por terminar) no se avisa ni
    se cuenta. Con `SOLARSYS_ESTIMACION_MAX_AVISOS = 0` no sale ninguno, ni el primero ni los de adelanto.
  - Antes de anotar se comprueba que la corrida siga activa.
  - Tema `corridas`:

`⏱ «Mango 3»: estará lista mañana hacia las 11:00, más o menos. Espera el aviso de seca para sacarla.`

Si la hora cae de noche o en la primera hora de sol (`a_primera_hora` en el detalle):
`⏱ «Mango 3»: estará lista mañana a primera hora, más o menos. Espera el aviso de seca para sacarla.`

La hora es un cálculo: en corridas de varios días sale horas antes de tiempo (ver `11`, R5-27), así que el texto no
pide sacarla a esa hora sino esperar el aviso de seca (`corrida_seca`), que es el que dice «sácala pronto»
(`avisos.py:120-134`, `estimacion.py:74` `ESPERA_SECA`).

---

## 7. Cómo se prueba

| Archivo | Qué verifica |
|---|---|
| `servidor/tests/test_alertas.py` | Condiciones: placa en línea sin alarmas no da nada; nunca conectada no alerta; callada da `sin_conexion` y congela; alarmas traducidas; texto raro sin caracteres de control ni nombres largos; temperatura alta y baja; medición vieja no cuenta. Antirrebote: solo tras confirmar y una vez; parpadeo corto no alerta; resolución tras confirmar; congelar no resuelve lo avisado y reinicia lo pendiente; placas no se mezclan; restaurar evita repetir; olvidar cierra placas retiradas. Bandeja: reintenta en orden y descarta lo viejo; descarta lo rechazado y sigue; respeta la pausa 429; tope por hora con resumen. `llamar`: sin configurar no sale a la red; arma la petición; mapeo de errores; error de red sin filtrar el token; el token no se imprime. `revisar` con base: sin conexión y su resolución; alarma y temperatura; recupera abiertas de la bitácora; `/estado` trae las abiertas. Comando de prueba. Condensación solo con producto y bajo el margen. Sensores: que cambian, trabado tras la ventana, sin dato no es trabado, valor imposible, salto, cada sensor trabado aparte, `revisar` avisa trabado y salto aunque trabado esté apagado. Davis sin datos y su vuelta. |
| `servidor/tests/test_telegram.py` | Código de un solo uso que vence; pedir otro invalida el anterior; cuenta desactivada no conecta; un chat es de una sola cuenta; temas por rol y destinatarios; `/start` conecta y contesta; sondeo rápido con código vigente; al arrancar descarta lo pendiente; conectar otro Telegram avisa al anterior; tope de mensajes por chat; `/stop` y `/estado`; sin cuenta no da información; ignora grupos, mensajes viejos y basura; errores de getUpdates; avisa a cada quien lo suyo; quien bloqueó al bot se desconecta; lo pendiente no llega a quien se desconectó; un evento que aparece tarde no se pierde; sin bot no se acumula; textos de corrida y placa; «ya está seco» (una vez, no si sigue bajando o nunca bajó, no sin datos ni en corrida corta); fin por horario en la bitácora; rutas de «Mi cuenta → Telegram»; prueba detecta chat bloqueado; sin bot el panel lo dice; sin sesión no hay Telegram. |
| `servidor/tests/test_dos_pasos.py` | `test_avisos_de_2fa_van_al_tema_seguridad` (`:305`): los eventos de 2FA salen en el tema «seguridad» con el usuario y quién lo hizo; `test_eventos_de_2fa_son_de_seguridad` (`:297`). |

Al escribir este documento, `test_alertas.py` y `test_telegram.py` pasaban junto con el resto de las suites del área
(125 pruebas en total con las del doc 04).

---

## 8. Límites y riesgos conocidos

1. **Resolución falsa antes de «sin conexión»** (corregido, `013fe57`): con la lectura vencida, las claves que salen
   de las lecturas (`DE_LECTURAS`, `alertas.py:29`) se congelan; ya no llega «✓ resuelto» sin haber medido.
2. **Una placa puede fabricar alertas** (corregido, `013fe57`): `alerta` y `bloque_` están en `RESERVADOS`
   (`servidor/app/servicios/telemetria.py:58-59`); un evento así de la placa se renombra.
3. **Estado en memoria, un solo proceso.** Antirrebote, bandejas, cursor del avisador y límites del bot viven en RAM.
   Con más de un proceso habría avisos duplicados; tras un reinicio, lo que estaba en una bandeja sin enviar se
   pierde (sigue en la bitácora).
4. **Restauración limitada a 500 eventos** (`alertas.py:249`): con muchísimas alertas posteriores, una alerta vieja
   aún abierta no se restauraría y podría repetirse.
5. **Texto congelado.** Una vez avisada, la alerta conserva el texto del momento del aviso («hace 15 min», «72.4 °C»):
   la resolución no dice cuánto duró ni el valor máximo.
6. **Alarmas desconocidas** de la placa se ignoran sin registro: si el firmware añade una nueva, el servidor no la
   avisa hasta actualizar `_ALARMAS`.
7. **Temperatura en todos los TH**, incluido TH1 (exterior): con `t_min` activado, una noche fría avisaría por el
   aire exterior, no por el producto.
8. **Davis**: si no hay ninguna fila en línea (lector nunca funcionó), no hay alerta; si se apaga el lector a
   propósito, la alerta seguirá abierta hasta poner `SOLARSYS_ALERTA_DAVIS_SIN_DATOS_MIN=0`.
9. **Tope de 12 por hora por chat**: en una avalancha real (varias placas) se omiten avisos; solo llega el resumen.
   Con dos secadores el tope es el mismo por chat: las alertas de los dos lo comparten.
10. **Aviso de fin de corrida** calcula el resumen completo de la corrida (`avisos.py:77`), con varias consultas por
    bloque, dentro de la tarea periódica.
11. **Sondeo**: `/start` se atiende en ~3 s; fuera de esa ventana, `/estado` puede tardar hasta 20 s en contestarse.
12. **Sin confirmación de lectura**: Telegram dice «OK» cuando acepta el mensaje, no cuando la persona lo lee.
13. **La cola descarta y no redirige**: un aviso de corrida encolado antes de reasignarla se descarta al
    reautorizar; el dueño nuevo no lo recibe (5.5).

---

## 9. Preguntas que te pueden hacer

1. **¿Por qué esperan 3 minutos para avisar?** Para no avisar de parpadeos (antirrebote): una condición debe durar
   180 s, y lo mismo para darla por resuelta. Se ajusta con `SOLARSYS_ALERTA_CONFIRMAR_S`.
2. **Si se cae internet en el secador, ¿llegan avisos de «resuelto» falsos?** Una vez que la placa cuenta como sin
   conexión (15 min), lo ya avisado se congela y no se resuelve. Desde los 10 min (lectura vencida) ya se congelan
   temperatura, condensación y sensores, así que no hay ventana de «resuelto» falso.
3. **¿Qué pasa si el servidor se reinicia con alertas abiertas?** Se leen de la bitácora y se restauran como ya
   avisadas: no se repiten; si ya no aplican, se resuelven a los 3 min.
4. **¿Cómo detectan un sensor dañado?** Tres pruebas: valor imposible (T fuera de −20…100 °C, HR ≤ 0 o > 102 %),
   salto ≥ 10 °C en ≤ 60 s, y T y HR idénticas durante 30 min. Los umbrales salen de datos medidos en producción.
5. **¿Por qué la condensación solo con corrida activa?** Porque solo importa si hay producto en las charolas; con el
   secador vacío el aire húmedo no daña nada.
6. **¿Cómo sabe el sistema a quién mandar cada aviso?** Cada persona conecta su Telegram y elige temas; al mandar se
   revisa que la cuenta siga activa y que su rol permita el tema. El chat de grupo recibe alertas, corridas y placa.
7. **¿Cómo se conecta Telegram sin pedir el número de nadie?** Con un enlace de un solo uso (15 min, 128 bits, solo
   se guarda su hash) que abre el bot con `/start <código>`; el bot anota el chat de esa cuenta.
8. **¿Por qué no usan webhook?** Para que el servidor no tenga que aceptar peticiones de Telegram: él pregunta con
   `getUpdates` cada 3–20 s y sigue detrás de Cloudflare Access.
9. **¿Qué pasa si Telegram está caído o limita?** Los mensajes se quedan en la bandeja y se reintentan en orden; se
   respeta el `retry_after` de un 429; lo que tenga más de 6 h se descarta.
10. **¿Y si alguien bloquea al bot?** Telegram responde 403; su bandeja se vacía y su chat se desconecta (puede
    volver a conectarse desde el panel).
11. **¿Se puede inundar a alguien de mensajes?** No: máximo 20 en cola y 12 por hora por chat; lo omitido se resume en
    un mensaje y queda en la bitácora.
12. **¿Puede un desconocido obtener información escribiéndole al bot?** No: sin cuenta conectada solo recibe la
    explicación de cómo conectarse (como mucho cada 10 min); `/estado` solo se contesta a chats conectados.
13. **¿Dónde queda el token del bot?** En `SOLARSYS_TELEGRAM_TOKEN` como `SecretStr`; nunca se imprime ni se escribe en
    los logs.
14. **¿Cómo avisa que ya está seco?** Si tras perder peso el peso lleva 45 min sin bajar más de 5 g, se anota una vez
    `corrida_seca` y llega «⚖ … Puede que ya esté seco»; no detiene la corrida.
15. **¿Por qué los avisos salen de la bitácora y no directamente?** Así todo lo avisado queda registrado, el aviso
    se puede reconstruir tras un reinicio y un fallo de Telegram no afecta al control del secador.
