# 04 · Datos y análisis: corridas, métricas, curvas y exportación

**En una frase.** Esta parte del servidor convierte las lecturas crudas de la placa (una cada ~10 s) y de la
estación Davis (una por minuto) en experimentos ordenados (**corridas** con **bloques**), en métricas de secado
comparables entre estrategias (pérdida de peso, agua extraída, energía solar, velocidad de secado) y en archivos
y series listos para graficar o analizar fuera (CSV por lectura y CSV unido por minuto).

**Dónde vive.**

- `servidor/app/servicios/corridas.py` — crear, iniciar y terminar corridas; armar el horario de bloques; aviso de
  «ya está seco».
- `servidor/app/servicios/metricas.py` — resumen por bloque, por estrategia y por corrida; comparación contra el
  testigo; curva y velocidad de secado.
- `servidor/app/servicios/comparar.py` — comparar de 2 a 4 corridas con una curva común.
- `servidor/app/servicios/series.py` — series de tiempo reducidas para las gráficas del panel.
- `servidor/app/servicios/correlacion.py` — interior del secador contra la Davis (regresiones).
- `servidor/app/servicios/energia.py` — energía solar por día (kWh/m²).
- `servidor/app/servicios/minuto.py` — CSV unido por minuto y su diccionario de datos.
- `servidor/app/servicios/davis.py` — lector de la API de la Raspberry de la Davis (por Tailscale).
- `servidor/app/rutas/panel.py` — las rutas HTTP que exponen todo lo anterior.
- `firmware_micropython/psicrometria.py` — las fórmulas de aire húmedo (las usan la placa **y** el servidor).
- Apoyos: `servidor/app/servicios/telemetria.py` (entrega del horario a la placa, marca de bloque intervenido),
  `servidor/app/main.py` (tareas periódicas), `servidor/app/modelos.py`, `servidor/app/esquemas.py`,
  `servidor/app/tiempo.py`, `servidor/app/config.py`.

Diseño de referencia: `docs/superpowers/specs/2026-11-19-control-pulsos-design.md`, sección 10 («Experimentación»).

---

## 1. Mapa del área

| Archivo | Responsabilidad | Líneas |
|---|---|---|
| `firmware_micropython/psicrometria.py` | Presión de saturación, presión de vapor, razón de humedad, punto de rocío | 56 |
| `servidor/app/servicios/corridas.py` | Ciclo de vida de una corrida (borrador → activa → terminada), bloques, aviso de secado | 152 |
| `servidor/app/servicios/metricas.py` | Métricas por bloque, agregados por estrategia, totales, vs testigo, curva de secado | 274 |
| `servidor/app/servicios/comparar.py` | Resumen de varias corridas y curva común en % del peso inicial | 63 |
| `servidor/app/servicios/series.py` | Series reducidas (promedio por intervalos) para uPlot | 65 |
| `servidor/app/servicios/correlacion.py` | Series alineadas interior/exterior/Davis por tramos y regresiones | 102 |
| `servidor/app/servicios/energia.py` | kWh/m² por día de Oaxaca, pico y cobertura | 63 |
| `servidor/app/servicios/minuto.py` | CSV unido por minuto (placa + Davis + bitácora) y diccionario | 193 |
| `servidor/app/servicios/davis.py` | Lector periódico de la Raspberry con relleno y cursor | 141 |
| `servidor/app/servicios/tope_fruta.py` | Avance del secado y tope de la fruta por etapa, iguales a los de la placa | 140 |
| `servidor/app/servicios/estimacion.py` | Hora estimada en que el peso llega al de «seca», contra la energía de sol útil | 695 |
| `servidor/app/servicios/arranque.py` | «¿Conviene arrancar hoy?»: sol de hoy y mañana, lluvia y horas de sol de corridas parecidas | 255 |
| `servidor/app/servicios/ficha_lote.py` | Ficha del lote que lleva el reporte | 120 |
| `servidor/app/rutas/panel.py` | Rutas `/estado`, `/series`, `/correlacion`, `/energia`, `/estimacion`, `/arranque`, `/corridas/*`, `/csv`, `/minuto.csv`, `/minuto/diccionario`, `/eventos` | 604 |

### Flujo principal de una corrida

```mermaid
sequenceDiagram
    participant P as Panel (operador)
    participant API as rutas/panel.py
    participant C as servicios/corridas.py
    participant DB as PostgreSQL
    participant T as servicios/telemetria.py
    participant Placa as Placa ESP32-S3
    participant Tick as main.py (cada 60 s)
    participant M as servicios/metricas.py

    P->>API: POST /corridas (plan, repeticiones, masa, caudal)
    API->>C: crear() → estado "borrador"
    P->>API: POST /corridas/{id}/iniciar
    API->>C: iniciar(): borrador→activa, arma N bloques contiguos, version_horario=1
    C->>DB: Bloque×N + Evento "corrida_iniciada"
    Placa->>T: POST /placa/telemetria (estado: corrida_id, version_horario)
    T-->>Placa: respuesta con "horario" (todos los bloques) si su versión es vieja
    Placa->>T: lecturas y pulsos con bloque_id/corrida_id
    Tick->>C: actualizar_estados() (¿pasó el último bloque? → terminada)
    Tick->>C: revisar_secado() (¿el peso dejó de bajar? → "corrida_seca")
    P->>API: GET /corridas/{id}/resumen[?curva=true]
    API->>M: resumen_corrida() → bloques, por_estrategia, totales, vs_testigo, secado
```

### Flujo de los datos de la Davis

```mermaid
flowchart LR
    RPi["Raspberry de la Davis<br/>/api/serie (promedio por minuto)"] -- "Tailscale, cada 60 s" --> L["davis.Lector.sincronizar()"]
    Puente["Puente antiguo"] -- "POST /api/v1/davis" --> R["rutas/dispositivos.py"]
    L --> TD[("tabla davis")]
    R --> TD
    TD --> E["energia.por_dia()"]
    TD --> MB["metricas.resumen_bloque() (energía del bloque)"]
    TD --> S["series.davis()"]
    TD --> CO["correlacion.calcular()"]
    TD --> MI["minuto.filas()"]
    TD --> AL["alertas.condicion_davis() (ver doc 05)"]
```

---

## 2. Psicrometría compartida: `firmware_micropython/psicrometria.py`

Es Python puro, sin dependencias, para que **el mismo archivo** corra en la placa (MicroPython) y en el servidor
(CPython). El servidor lo importa como `import psicrometria` gracias a `PYTHONPATH=.:../firmware_micropython`
(ver `CLAUDE.md` del proyecto). Así la humedad absoluta que calcula la placa y la que calcula el servidor para la
Davis salen de la misma fórmula y se pueden restar sin sesgo.

| Elemento | Valor | Por qué |
|---|---|---|
| `PRESION_ESTANDAR_KPA` (`psicrometria.py:7`) | 101.325 kPa | Valor por defecto (nivel del mar). En la práctica **no** se usa: la placa pasa `PRESION_KPA = 84.0` (`config.ejemplo.py:68`, FASBIT-UABJO a ~1 550 m) y el servidor `settings.presion_kpa = 84.0` (`servidor/app/config.py:50`). |
| `_A`, `_B` (`psicrometria.py:8-9`) | 17.625 y 243.04 °C | Coeficientes de Magnus según Alduchov y Eskridge (1996), válidos de −40 a 60 °C con error < 0.4 % (comentario en `psicrometria.py:3`). |
| `_E0` (`psicrometria.py:10`) | 0.61094 kPa | Presión de saturación a 0 °C de la misma fórmula. |
| `_EPSILON_G_KG` (`psicrometria.py:11`) | 621.97 | 1000 × (18.015/28.965): razón de masas molares agua/aire seco, en g/kg. |

Funciones:

- `_recortar_hr(hr)` (`psicrometria.py:14`): fuerza la HR a 0–100 %. Un sensor capacitivo puede dar 100.4 % en
  saturación; recortar evita presiones de vapor mayores que la de saturación.
- `presion_saturacion_kpa(t_c)` (`:22`): Magnus. `None` si falta T.
- `presion_vapor_kpa(t_c, hr)` (`:29`): es × HR/100.
- `humedad_absoluta_g_kg(t_c, hr, p_kpa)` (`:36`): **razón de humedad** (gramos de vapor por kilogramo de aire
  seco; en el proyecto se le llama «humedad absoluta» o HA). Devuelve `None` si pv ≥ p (físicamente imposible,
  indica lectura errónea).
- `punto_rocio_c(t_c, hr)` (`:48`): Magnus invertida. `None` si HR ≤ 0 (logaritmo de cero).

Dónde se usa: la placa calcula `ha1..ha4` en `firmware_micropython/ciclo.py:58`; el servidor calcula la HA de la
Davis en `servidor/app/servicios/davis.py:83` y `servidor/app/rutas/dispositivos.py:31`; el rocío y el VPD del CSV
por minuto en `servidor/app/servicios/minuto.py:114-121`; el margen de condensación de las alertas en
`servidor/app/servicios/alertas.py:126`.

Todas las fórmulas, con unidades y ejemplos, están juntas en la sección 12 («Fórmulas»).

---

## 3. Corridas, bloques y horario: `servidor/app/servicios/corridas.py`

### Vocabulario

- **Corrida**: un experimento de secado, con nombre, producto, masa inicial (g), caudal del ventilador (m³/h,
  opcional), notas, un **plan** y un número de **repeticiones** (modelo `Corrida`, `servidor/app/modelos.py:115`).
- **Plan**: lista de pasos `{estrategia, valores, duracion_min}` (`PasoPlan`, `servidor/app/esquemas.py:301`).
  Estrategias posibles: `testigo`, `tiempo`, `humedad`, `exploracion`, `manual` (`esquemas.py:8`). `duracion_min`
  va de 1 a 1440 (24 h). Máximo 20 pasos por plan, repeticiones de 1 a 200.
- **Bloque**: un paso del plan ya colocado en el reloj, con inicio y fin absolutos (`Bloque`, `modelos.py:136`).
  Tope: `MAX_BLOQUES = 48` (`esquemas.py:20`), validado en `CorridaEntrada._bloques_que_caben` (`esquemas.py:318`).
  Por qué 48: el horario completo vive en la RAM y la flash de la placa (diseño, sección 10, «ajuste tras la
  revisión»); para más bloques se encadenan corridas.
- **Testigo**: bloque de control (sin la estrategia que se evalúa), contra el que se comparan las demás.
- **Intervenido**: un bloque donde alguien dio un pulso manual; deja de contar en las comparaciones.

Estados: `borrador` → `activa` → `terminada` (`modelos.py:129`). El índice único parcial `uq_corrida_activa_placa`
(migración 0014) garantiza en la base que **nunca haya dos corridas activas en el mismo secador**: cada placa sigue
un solo horario. Con varios secadores puede haber una activa en cada uno (`corrida.placa`).

### `ErrorCorrida` (`corridas.py:14`)
Excepción para operaciones no permitidas en el estado actual; la ruta la traduce a HTTP 409
(`rutas/panel.py:253`, `:265`).

### `crear(sesion, datos, usuario)` (`corridas.py:18`)
Guarda la corrida en `borrador` con el plan serializado como lista de dicts y `creado_por`. No arma bloques
todavía: un borrador se puede revisar antes de comprometer el horario.

### `bloques_de(sesion, corrida_id)` (`corridas.py:27`)
Bloques de una corrida ordenados por `orden`.

### `iniciar(sesion, corrida_id, usuario)` (`corridas.py:32`)
Pasos:
1. Valida que exista (`LookupError` → 404) y que esté en borrador.
2. Busca si ya hay otra activa (mensaje claro «Ya hay una corrida activa (#n)»).
3. `inicio = ahora()` sin microsegundos (`:41`).
4. **Cambio de estado atómico** (`:45-53`): `UPDATE corrida SET estado='activa', inicio, version_horario=1 WHERE
   id=… AND estado='borrador'`. Si dos peticiones llegan a la vez, solo una cambia una fila (`rowcount == 1`); la
   otra recibe «La corrida ya no está en borrador». Si otra corrida distinta se activó en paralelo, el índice
   único lanza `IntegrityError` → «Ya hay una corrida activa».
5. Arma los bloques **contiguos** (`:54-62`): para cada repetición y cada paso, `fin = t + duracion_min`, guarda
   `Bloque(orden, estrategia, valores, inicio=t, fin)` y avanza `t = fin`. Con plan `[testigo 60, humedad 60]` y
   3 repeticiones salen 6 bloques: T, H, T, H, T, H, de 60 min cada uno, el primero empezando en el instante del
   inicio.
6. Anota `Evento("corrida_iniciada", {"corrida_id", "por"})` (lo usa Telegram, doc 05) y confirma.

Por qué `version_horario=1`: la placa informa en cada envío qué `corrida_id` y qué `version_horario` tiene; el
servidor le reenvía el horario solo si el suyo es más nuevo (ver «Horario a la placa» abajo).

### `terminar(sesion, corrida_id, usuario)` (`corridas.py:73`)
Termina a mano una corrida activa. Lee la corrida con `FOR UPDATE` (`corridas.py:76`): dos clics, o el cierre por
horario a la vez, no la cierran dos veces.
1. `fin = ahora()` sin microsegundos.
2. Borra los bloques que aún no empezaban (`Bloque.inicio >= fin`, `:81`).
3. Recorta el bloque en curso: si `b.fin > fin`, `b.fin = fin`.
4. Caso borde (`:85-87`): si no queda ningún bloque (se terminó en el mismo segundo en que empezó), crea uno vacío
   `testigo` con inicio = fin, para que la placa reciba un horario y **cierre** su corrida.
5. `estado = "terminada"`, `fin`, y **`version_horario += 1`** (`:89`): así la placa recibe el horario recortado y
   pasa a modo libre.
6. Evento `corrida_terminada` con `por = usuario`.

### `actualizar_estados(sesion)` (`corridas.py:96`)
Corre cada 60 s desde `_tareas_periodicas` (`servidor/app/main.py:64-70`). Si la corrida activa tiene su último
bloque ya vencido, la pasa a `terminada` con `fin = fin del último bloque` usando un `UPDATE … WHERE
estado='activa'` condicional; solo si cambió una fila anota `corrida_terminada` con `por = "horario"`. No cambia
`version_horario`: la placa ya tenía el horario completo y lo agota sola.

### Horario a la placa (`servidor/app/servicios/telemetria.py:54`, `_horario_para`)
No está en `corridas.py`, pero cierra el ciclo:
- Candidata = la corrida activa **de ese secador**; si no hay, la corrida que la placa dice tener
  (`estado.corrida_id`), solo si es de ese secador. Lecturas y pulsos con un `corrida_id` o `bloque_id` de otro
  secador se guardan sin corrida ni bloque: los datos de un secador nunca entran a una corrida del otro.
- No se manda nada si la candidata nunca se inició (`version_horario == 0`), si la placa ya tiene esa versión o
  una mayor, o si es una corrida terminada que la placa ya no tiene.
- Si toca, se manda `HorarioPlaca(corrida_id, version, bloques=[{bloque_id, inicio, fin (epoch), estrategia,
  valores}])` dentro de la respuesta a la telemetría.

Decisión de diseño (spec, sección 10): **la placa rota los bloques sola con su reloj**; una caída de internet no
rompe la alternancia. Cada lectura y cada pulso que la placa sube llevan su `bloque_id` y `corrida_id`, y de eso
dependen todas las métricas.

**Marca de intervenido** (`telemetria.py:107-113`): cuando llega un pulso con `motivo == "manual"` y `bloque_id`,
el servidor pone `intervenido = True` (solo la primera vez, `WHERE intervenido IS FALSE … RETURNING`) y anota el
evento `bloque_intervenido`.

### Aviso «ya está seco»: `revisar_secado(sesion, momento)` (`corridas.py:335`)
Corre cada 60 s (`main.py`). Decide si la corrida activa **dejó de perder peso**. Los criterios salen de los papers
del maestro (Hernández-Flores): umbral relativo a la masa, que la charola esté caliente y que la fruta haya perdido
lo suficiente.

Parámetros (`servidor/app/config.py:70-74`): `aviso_seco_min = 45` min, `aviso_seco_g = 5.0` g, `aviso_seco_pct = 1.0` %,
`aviso_seco_t_min_c = 35.0` °C y `aviso_seco_fruta_pct = 50.0` % (variables `SOLARSYS_AVISO_SECO_*`).

Pasos:
1. Solo con corrida activa y con `inicio`.
2. `ventana = 45 min`; `desde = momento − ventana`. Si la corrida empezó hace menos de **dos ventanas** (90 min) no
   se evalúa: hace falta haber perdido peso antes de la ventana que se mira.
3. Si ya existe un `corrida_seca` con ese `corrida_id`, no repite (una vez por corrida).
4. Lecturas con peso de la corrida **dentro de algún bloque**: las de los primeros `CARGA_MIN` minutos (`carga`) y
   todas las de la ventana (`recientes`).
5. Se exige `len(carga) ≥ 5` y `len(recientes) ≥ 10`, y que la báscula haya cubierto la ventana: la primera
   reciente a menos de 5 min del principio y la última a menos de 5 min de ahora.
6. Medianas (resisten picos): `inicial` = la mayor mediana de 5 lecturas seguidas de `carga` (cubre la carga en
   curso); `al_empezar` = mediana de las 5 primeras de la ventana; `ahora_g` = mediana de las 5 últimas. Un peso
   inicial o actual ≤ 0 (báscula desconectada) no avisa.
7. Condición de «seco»: con `quieto = umbral_quieto(inicial)` (`corridas.py:328`: lo mayor entre `aviso_seco_g` y
   `aviso_seco_pct` % del peso), `inicial − ahora_g ≥ quieto` (sí perdió agua) **y** `al_empezar − ahora_g ≤ quieto`
   (en los últimos 45 min no bajó más).
8. Dos frenos más: si la mediana de la charola más caliente de cada lectura está bajo `aviso_seco_t_min_c` (noche o
   nublado: el peso tampoco baja) no se avisa (sin temperatura medida no se calla); y si la corrida es de fruta y
   perdió menos de `aviso_seco_fruta_pct` % no se considera seca (el mango queda en 16–19 % de su peso).
9. Anota `Evento("corrida_seca", {corrida_id, minutos, peso_g, perdida_pct, fruta})` con
   `perdida_pct = 100·(inicial − ahora_g)/inicial`. Telegram lo convierte en «⚖ … Puede que ya esté seco» (doc 05).
   `umbral_quieto` también lo usa la hora estimada de término (`estimacion`), para que los dos avisos no se contradigan.

Ejemplo: corrida de fruta de 1 000 g que lleva 4 h; las 5 primeras lecturas dan mediana 1 000 g; hace 45 min la
mediana era 702 g, ahora 699 g, y las charolas están a 45 °C. Con `quieto` = 10 g perdió 301 g (≥ 10) y en la ventana
solo 3 g (≤ 10); las charolas están sobre 35 °C y la fruta perdió 30.1 %: falta llegar al 50 % (`aviso_seco_fruta_pct`),
así que todavía no avisa. Con 300 g ahora (y 302 g hace 45 min) sí avisa (`perdida_pct = 70.0`).

`_mediana(xs)` (`corridas.py:322`): mediana clásica (promedio de los dos centrales si n es par).

---

## 4. Métricas de secado: `servidor/app/servicios/metricas.py`

El docstring (`metricas.py:1-11`) resume las 5 métricas: pérdida de peso, índice de agua extraída, agua estimada
en gramos, temperatura sostenida y velocidad de secado; todo normalizado por la energía solar de la Davis cuando
la hay.

**Cambio respecto al diseño:** el spec define el índice con `HA_TH4 − HA_TH1` (aire de salida menos aire de
entrada). El secador **no tiene TH4** en la salida (decisión del 19-11-2026, `metricas.py:4-6`), así que se usa el
promedio de las charolas TH2 (inferior) y TH3 (superior).

### Constantes
- `R_AIRE = 287.05` J/(kg·K) (`:23`): constante de gas del aire seco, para la densidad.
- `DT_MAX_S = 60` (`:24`): al integrar, un intervalo entre lecturas mayor a 60 s **no se integra**. Las lecturas
  llegan cada ~10 s; un hueco mayor es una caída y no se inventan datos en él.
- `PUNTAS_PESO = 5` (`:140`): lecturas de cada punta para el peso inicial y final.
- `METRICAS_VS_TESTIGO` (`:141`): `perdida_g_por_kwh_m2`, `perdida_peso_g_por_hora`, `indice_agua_por_hora`.
- `VENTANA_TRAMOS = 3` (`:205`): la velocidad de un tramo usa los tramos a ±3 de él.

### Ayudantes
- `_media(vals)` (`:27`): promedio ignorando `None`, redondeado a 3 decimales; `None` si no hay datos.
- `charolas(f, campo)` (`:32`): promedio de `campo2` y `campo3` (`"ha"` o `"t"`); si falta uno, el otro; si faltan
  los dos, `None`. Así un sensor caído no anula la métrica (prueba `test_charolas_promedia_y_aguanta_un_sensor_caido`).
- `_integrar(filas, valor)` (`:38`): integral por **regla del rectángulo izquierdo** en minutos: para cada par de
  lecturas consecutivas `(a, b)`, suma `valor(a) × dt/60` si `0 < dt ≤ 60 s` y `valor(a)` no es `None`. Devuelve
  `None` si no se integró nada.

### `resumen_bloque(sesion, b, corrida)` (`:51`)
Entradas: un bloque y su corrida. Lee las lecturas del bloque (`bloque_id`), sus pulsos y las filas de la Davis
**en línea** entre `b.inicio` y `b.fin`.

Calcula (claves del diccionario de salida):

| Clave | Cálculo | Unidad |
|---|---|---|
| `lecturas`, `pulsos` | conteos | — |
| `min_encendido` | `_integrar(vent_on ? 1 : 0)` (`:60`) | min |
| `indice_agua_g_kg_min` | `_integrar(HA_charolas − HA1)` con ventilador encendido; con ventilador apagado aporta 0 (`:61-69`) | g/kg·min |
| `agua_estimada_g` | índice × caudal/60 × ρ, solo si la corrida tiene `caudal_m3_h` (`:71-75`) | g |
| `perdida_peso_g` | primer peso − último peso del bloque | g |
| `perdida_peso_pct` | 100 × pérdida / `masa_inicial_g` | % |
| `energia_solar_wh_m2` | Σ max(G, 0)·60/3600 por fila Davis (un minuto cada una) en `[inicio, fin)` (`:84-87`); `None` sin filas con radiación | Wh/m² |
| `perdida_g_por_kwh_m2` | pérdida / (energía/1000) (`:98`) | g por kWh/m² |
| `caida_t_pulso_media` | promedio, por pulso, de `T3 al inicio del pulso − mínimo de T3 durante el pulso` (`:91-95`), con ≥ 2 lecturas | °C |
| `recuperacion_min_media` | promedio, por pulso que se recuperó, del tiempo de recuperación (definición abajo, `recuperacion_pulsos`) | min |
| `pulsos_sin_recuperacion` | pulsos con ΔHA previo > 0 que no volvieron al 90 % antes del siguiente pulso o del fin del bloque | — |
| `t_int_media` | media de T3 | °C |
| `delta_t_media` | media de T3 − T1 | °C |
| `delta_ha_media` | media de HA3 − HA1 | g/kg |
| `duracion_min` | fin − inicio del bloque | min |

Detalles y decisiones:
- La densidad del aire usa la T media de las charolas (o 40 °C si no hay dato, `:73`) y la presión del sitio
  `settings.presion_kpa` (84 kPa): ρ = P/(R·T). A 84 kPa el aire es ~17 % menos denso que a nivel del mar; usar
  101.3 kPa sobrestimaría el agua.
- El índice es **relativo**: sirve para comparar bloques del mismo secador, no es una masa de agua (diseño,
  sección 10). Solo con el caudal se vuelve gramos.
- **Tiempo de recuperación tras un pulso** (`recuperacion_pulsos`): minutos desde el **fin** del pulso hasta la
  primera lectura en que ΔHA = HA de las charolas − HA1 vuelve al **90 %** de su valor previo al pulso. El valor
  previo es la media de ΔHA en los **5 min antes** del inicio. Se busca hasta el inicio del siguiente pulso o el fin
  del bloque. Casos: sin ΔHA en los 5 min previos, o ΔHA previo ≤ 0 (charolas más secas que afuera), el pulso no
  tiene qué recuperar y no cuenta; si ΔHA no vuelve en la ventana, el pulso cuenta en `pulsos_sin_recuperacion`
  (solo cuando la ventana ya cerró: en un bloque en curso todavía puede volver). Ejemplo: ΔHA previo 5 g/kg
  (meta 4.5); el pulso termina a las 10:12 y ΔHA llega a 4.6 a las 10:16 → 4 min.
- La pérdida de peso del bloque usa el **primer y último** peso crudos (no medianas), a diferencia de los totales
  de la corrida.

### `_agregar(bloques)` (`:113`) — promedios por estrategia
Agrupa por `estrategia`:
- Bloques con `lecturas == 0` → `sin_datos` (un bloque futuro o una caída no es un cero medido).
- Bloques `intervenido` → `excluidos`.
- El resto cuenta en `bloques` y se promedian, **por hora de bloque** (`valor / (duracion_min/60)`): pulsos por
  hora, minutos de ventilador por hora, pérdida de peso g/h, índice de agua por hora; y sin normalizar por hora:
  `perdida_g_por_kwh_m2`, `t_int_media`, `delta_t_media`, `caida_t_pulso_media`, `recuperacion_min_media`.

Por qué por hora: los bloques de distintas estrategias pueden durar distinto; la tasa los hace comparables.

### `peso_extremos(pesos)` (`:149`)
Peso inicial y final = mediana de las primeras `n` y de las últimas `n` lecturas, con `n = min(5, len//2)` para
que las puntas **no se traslapen**. Con menos de 2 pesos, `(None, None)`.

### `totales(corrida, bloques, pesos, temps, ahora, t_stats)` (`:158`)
Totales de toda la corrida:
- `duracion_min`: de `inicio` a `fin` (o a `ahora` si sigue activa); `None` si es borrador.
- `bloques`, `lecturas`, `pulsos`: sumas de los resúmenes.
- `min_encendido` y `pct_encendido = 100 × encendido / duración`.
- `peso_inicial_g`, `peso_final_g` (de `peso_extremos`), `agua_perdida_g`, `agua_perdida_pct` (sobre
  `masa_inicial_g`).
- `agua_estimada_g` y `energia_solar_wh_m2`: suma de los bloques (`_suma` ignora `None`).
- `t_int_media`, `t_int_max`: de `t_stats` (calculadas en la base) o de `temps`.

### `vs_testigo(por_estrategia)` (`:187`)
Para cada estrategia distinta de `testigo` y cada métrica de `METRICAS_VS_TESTIGO`:
`100 × (v − base)/base`, redondeado a 0.1 (+ = rinde más que el testigo). Si la base es `None`, cero o negativa,
el resultado es `None` (`:200`): un índice negativo (la charola **ganó** humedad) haría que el signo se leyera al
revés. Sin bloque testigo, `{}`.

### Curva y velocidad de secado
- `paso_curva(duracion)` (`:208`): tramos de 600 s (10 min) si la corrida dura ≤ 2 días; si no, 1 800 s (30 min).
- `_pendiente(xs, ys)` (`:212`): pendiente por **mínimos cuadrados**; `None` con menos de 4 puntos o si todos los x
  son iguales.
- `curva_secado(muestras, paso)` (`:221`):
  1. Agrupa los `(epoch, peso)` por tramo `h // paso × paso`.
  2. Cada tramo da **la mediana del peso** (un pico de la báscula no la mueve) y como hora la **mediana de las
     horas** de sus lecturas (en un tramo a medias, como las puntas, el centro no sería representativo).
  3. Velocidad de cada tramo: recta por los tramos a ±3 pasos (±30 min con pasos de 10 min); `−pendiente × 3600` en
     g/h (positivo = pierde peso).
  4. `velocidad_media_g_h = (peso[0] − peso[-1]) / horas entre el primer y el último tramo`.
  5. Los tramos sin lecturas **no se inventan**: un hueco queda como hueco y, junto a él, la ventana tiene menos de
     4 tramos y la velocidad sale `None`.
  Salida: `{paso_s, hora[], peso_g[], velocidad_g_h[], velocidad_media_g_h}`.
- `secado_de(sesion, corrida)` (`:242`): lee por tandas (`stream`, `yield_per=5000`) los pesos de la corrida dentro
  de bloques y llama `curva_secado`.

### `resumen_corrida(sesion, corrida, curva=False)` (`:346`)
1. Resumen de cada bloque (`_resumenes`, `:314`): tres consultas por corrida (lecturas, pulsos y Davis de todos sus
   bloques), repartidas por bloque en Python (la tabla de aprendizaje le pasa las lecturas y la Davis ya leídas); da lo mismo que `resumen_bloque` bloque por bloque (probado en
   `tests/test_pendientes_baja.py`).
2. Media y máximo de T3 **calculados en la base** (`func.avg`, `func.max`) y solo las puntas del peso
   (primeras 10 y, si hay más, las últimas 5), en vez de traer todas las filas.
3. Solo cuentan lecturas **dentro de algún bloque** (`bloque_id IS NOT NULL`), igual que los resúmenes por bloque:
   así los totales cuadran con la tabla de bloques.
4. Devuelve `{corrida_id, nombre, bloques, por_estrategia, totales, vs_testigo}` y, si `curva=True`, `secado`
   (la curva recorre todo el peso: solo se pide para el reporte, no para la vista que se refresca sola).

Ruta: `GET /corridas/{id}/resumen?curva=` (`rutas/panel.py:448`). Con `curva=true` agrega la `ficha` del lote.

### Ficha del lote: `servidor/app/servicios/ficha_lote.py`

Lo que el reporte de una corrida cuenta para decidir si el lote se puede vender. Un solo recorrido de las lecturas de
la corrida (`ficha_lote`, `:81`), solo cuando el reporte pide la curva. Campos:

| Campo | Qué es | Cómo sale |
|---|---|---|
| `t_max_charolas_c` | La temperatura más alta de las charolas (TH2 y TH3) en toda la corrida | Máximo de las lecturas, tal cual |
| `tope_c`, `tope_fin_c` | Tope de la fruta al inicio y al final del secado | De la corrida (55 °C por omisión) |
| `min_sobre_tope` | Minutos con una charola sobre el tope **de su etapa** | `minutos_sobre_el_tope` (`:26`): la unión de los tramos entre una lectura sobre el tope y la siguiente de su placa, cada uno de a lo más 300 s (`MAX_HUECO_S`): una placa sin red no suma de más; dos placas a la vez no suman doble. Desde 30 s cuenta el minuto |
| `masa_anotada_g` | La masa que la persona escribió al cargar | Tal cual; va en su renglón aparte, nunca se mezcla con la de la báscula |
| `masa_ref_g`, `masa_final_g`, `pct_quedo` | Cuánto pesaba la carga y cuánto quedó | `masas` (`:53`), solo de la báscula: la inicial es la referencia del primer tramo (`tope_fruta`), la final es la mediana de los últimos 5 pesos válidos antes del fin, y el % es final / inicial |
| `masa_motivo` | Por qué la masa final y el % salen «—» | Una tara o calibración después del primer peso (`MOTIVO_TARA`), o un % fuera de 5–100 (`MOTIVO_PCT`: se cargó o quitó fruta) |
| `alertas_muy_caliente`, `alertas_cerca` | Cuántas alertas de fruta caliente hubo, separadas | Eventos `alerta` con clave `temperatura_fruta` y `temperatura_fruta_cerca` de las placas de esa corrida, entre su inicio y su fin |

Solo cuenta las lecturas de la corrida **entre su inicio y su fin**: tras el fin, la placa sigue mandando el id viejo
hasta recibir el horario nuevo, y esos segundos no son del lote.

La ficha se muestra arriba del reporte (`ReporteCorrida.tsx`), también al imprimir. Si la báscula no estuvo, o se tocó a
media corrida, las masas salen «—» con su motivo: es mejor no decir un número que decir uno falso.
---

## 4 bis. Avance, hora estimada y duración típica

Tres piezas nuevas (revisión del 5-12) que comparten la misma regla de peso y la misma idea: **el secado va con el
sol, no con el reloj**.

1. **Avance y tope de la fruta** (`servicios/tope_fruta.py`). Reproduce lo que mide la placa (`ciclo.py`): la mediana
   de las últimas 5 lecturas de la báscula (con 3 ya hay), la referencia es la mediana más alta del tramo (solo sube si la mediana pasa de referencia × `SUBE_REF` = 1.01, `:33`; ver el límite 15), y perder el
   80 % de la masa es avance 1 (`PERDIDA_TOTAL`, `:28`). Cada tara o calibración abre un tramo nuevo
   (`_recorrer`, `:75`). El tope de la etapa baja de la mitad del secado en adelante (`tope_efectivo`, `:130`). Las
   constantes son constantes y no ajustes a propósito: deben ser iguales a las del firmware y una prueba lee
   `ciclo.py` y exige que coincidan. `firmware_desde` / `baja_el_tope` (`:55`, `:61`) dicen si la placa (por su
   `fw_version`) ya ventila sola (1.5.0, `FW_VENTILA_SOLA`) o ya baja el tope (1.6.0, `FW_TOPE_FINAL`): las alertas y
   Telegram dicen solo lo que esa placa hace.
2. **Hora estimada de término** (`servicios/estimacion.py`, detalle y estados en `05`, sección 6.1). Ajusta
   `ln(peso − peso de seca)` contra la **energía de sol útil** acumulada (una recta: el secado es una exponencial que
   nunca llega del todo; «sol útil» son las horas de Open-Meteo con radiación ≥ `SOLARSYS_SOL_UTIL_W_M2` = 200 W/m²,
   corregidas por la escala Davis/Open-Meteo, `estimacion.escala`) y recorre el pronóstico hacia adelante hasta que
   falte menos que `umbral_quieto`. Usa los pesos de la ventana de sol, un nivel por día (la báscula se corre de
   noche) y la hora más temprana de las últimas 3 h de cortes: se equivoca hacia lo temprano, que es el lado seguro
   para el color. Sin pronóstico no hay hora.
3. **Duración típica** (`servicios/arranque.py`, `duraciones_parecidas`, `:209`). Para el consejo «¿conviene arrancar
   hoy?»: de las últimas `MAX_CORRIDAS = 20` corridas terminadas del mismo producto (y variedad, y grosor a ±2 mm si se
   dan) mide cuántas **horas de sol útil** tardaron hasta `corrida_seca` o avance 1, con el promedio por hora de la
   Davis y la misma escala r. Hacen falta `PARECIDAS_MIN = 2`. Una corrida cuya Davis dejó de medir alguna hora de día
   (menos de `MINUTOS_MEDIDOS_MIN` minutos) se descarta. La consulta cuesta lo mismo con 3 que con 300 corridas
   (`CANDIDATAS = 300`). El consejo (`calcular`, `:116`) compara con el sol de hoy y la lluvia
   (`SOLARSYS_ARRANQUE_SOL_MIN_H`, `SOLARSYS_ARRANQUE_LLUVIA_PCT`); es solo consejo: `bloquea` siempre es `false`.
   **Ya probado** (`ya_probada`): `/arranque` agrega `probada: {veces, color: {bien, algo_oscura, oscura,
   sin_calificar}, medidas, secas, horas_sol_mediana}` con las corridas terminadas **de todas las personas** con
   ese producto (y variedad y grosor si se dan), sin nombre, id ni dueño. `veces` y `color` cuentan todas las
   parecidas (hasta `CANDIDATAS`); `secas` (llegaron a avance 1 o `corrida_seca`) y `horas_sol_mediana` salen de
   las `MAX_CORRIDAS` medidas (cuántas: `medidas`, para decir «de las últimas N»), porque medir cuesta consultas.

Límite honesto de las tres: las horas de sol no incluyen lo que la fruta pierde de noche, y la escala de la Davis contra
el modelo se mide hoy y se aplica a corridas viejas (si el sensor se limpió, no corresponde exacto).

---

## 5. Comparar corridas: `servidor/app/servicios/comparar.py`

Objetivo: poner 2 a 4 corridas lado a lado aunque hayan empezado a horas distintas y duren distinto.

- `PASO_MIN_S = 300`, `MAX_TRAMOS = 300` (`comparar.py:17-18`).
- `rejilla(duracion_s)` (`:21`): `paso = max(300, ceil(duración/300))`, `n = ceil(duración/paso)`. Corrida de 6 h
  → tramos de 5 min (72); corrida de 3 días (259 200 s) → tramos de 864 s y 300 puntos.
- `_con_peso(c)` (`:27`): lecturas de la corrida, dentro de bloque, con peso y no anteriores al inicio.
- `comparar(sesion, corridas)` (`:32`):
  1. Para cada corrida: `resumen_corrida` (sin curva) y sus datos básicos; guarda `peso_inicial_g` (la misma
     mediana que usan los totales).
  2. Duración común = la mayor `(última lectura con peso − inicio) + 1 s`.
  3. Curva: en **horas desde el inicio de cada corrida** y peso en **% del peso inicial**. El promedio por tramo
     se hace **en la base** (`GROUP BY` del tramo calculado con `extract(epoch)` convertido a entero), así llegan a
     lo más 300 filas por corrida aunque dure días.
  4. Sin báscula o con peso inicial 0 la serie queda llena de `None` (no se divide entre cero).
  Salida: `{corridas: [...], curva: {paso_min, horas (centro de cada tramo), series}}`.

Ruta: `GET /corridas/comparar?ids=…` (`rutas/panel.py:212-230`): de 2 a `MAX_COMPARAR = 4` ids, sin repetidos,
dentro del entero de 32 bits (fuera de rango sería un 500 en PostgreSQL), existentes (404) y no en borrador (422).
La ruta se declara antes de `/corridas/{corrida_id}` para que «comparar» no se tome como id.

---

## 6. Series para gráficas: `servidor/app/servicios/series.py`

- `CAMPOS_LECTURA` (`series.py:10`): t, hr, ha de TH1–TH4, `peso_g`, `i_vent_a`. `CAMPOS_DAVIS` (`:12`): t, hr, ha,
  solar, viento.
- `_reducir(filas, campos, puntos, desde, hasta)` (`:15`): si hay menos filas que `puntos`, las devuelve tal cual;
  si no, divide el rango en intervalos iguales de `paso = (hasta − desde) // puntos` segundos y promedia cada
  campo por intervalo (ignora `None`); para `vent_on` usa **«alguno encendido»** (`any`, `:35`) para que un pulso
  corto no desaparezca al promediar. La hora de cada punto es el centro del intervalo. Devuelve columnas (formato
  de la librería de gráficas uPlot).
- `lecturas(...)` (`:42`), `davis(...)` (`:51`, solo filas en línea) y `pulsos(...)` (`:60`, todos los pulsos que se
  traslapan con el rango, sin reducir: inicio, fin, motivo, estrategia, bloque y parámetros).

Ruta: `GET /series?desde&hasta&puntos` (`rutas/panel.py:79`), `puntos` de 10 a 5 000 (por defecto 1 500).
`_rango` (`panel.py:38`): por defecto las últimas 6 h, `desde < hasta` y **máximo 62 días**.

---

## 7. Interior contra exterior: `servidor/app/servicios/correlacion.py`

Pregunta que responde: ¿cuánto calienta y humedece el secador según el sol? ¿El TH1 (exterior, entrada de aire)
mide lo mismo que la Davis?

- `SENSORES_INTERIOR = ("TH2", "TH3", "promedio")` (`correlacion.py:15`).
- `paso_para(desde, hasta)` (`:18`): tramos de 300 s si el rango es ≤ 2 días, 900 s si ≤ 14 días, 3 600 s si más.
- `_interior(fila, campo, sensor)` (`:27`): TH2, TH3 o promedio de ambos (el que haya).
- `relacion(xs, ys)` (`:34`): con los pares donde ambos tienen dato (≥ 3): **r de Pearson**, **pendiente** de la
  recta de y contra x (`sxy/sxx`) y **desfase** = media(y) − media(x). Ojo: «desfase» es un **sesgo constante**
  (diferencia de nivel, en °C o g/kg), **no un retraso en el tiempo**.
- `calcular(sesion, desde, hasta, sensor)` (`:50`):
  1. Recorre por tandas (`stream`, `yield_per=5000`) las lecturas y la Davis del rango; solo guarda en memoria las
     listas de cada tramo (con 62 días hay ~500 mil lecturas).
  2. Por tramo promedia: `solar`, `t_davis`, `ha_davis`, `hr_davis`, `t_ext` (T1), `ha_ext` (HA1), `t_int`,
     `ha_int`, `vent` (fracción encendido); y calcula `d_t = t_int − t_ext`, `d_ha = ha_int − ha_ext`.
  3. Relaciones: `calor_vs_sol` (solar → d_t), `humedad_vs_sol` (solar → d_ha), `t_th1_vs_davis` (T Davis → T1) y
     `ha_th1_vs_davis` (HA Davis → HA1).

Ruta: `GET /correlacion?sensor=TH3` (`rutas/panel.py:91`). `MAX_CORRELACIONES_A_LA_VEZ = 2` (`:87`): un tercer
cálculo simultáneo recibe 429 con `Retry-After: 10`. El contador es una variable global del proceso (válido porque
el servidor corre con un solo proceso).

---

## 8. Energía solar por día: `servidor/app/servicios/energia.py`

Calcula la parte de E = ∫G·A dt que no depende del área del colector: kWh por m². Con el área A del colector,
basta multiplicar (`energia.py:1-7`).

- `PUNTO_S = 60`, `J_POR_KWH = 3 600 000`, `MAX_DIAS = 31` (`:17-19`; el panel pide 14).
- `_kwh(suma_g)` (`:22`): Σ G × 60 s / 3.6·10⁶.
- `_medianoche(d)` (`:26`): medianoche de Oaxaca (`OAXACA = UTC−6` fijo, `servidor/app/tiempo.py:3`, «México ya no
  cambia de horario»).
- `por_dia(sesion, dias, ahora)` (`:30`):
  1. Fechas de Oaxaca desde hace `dias − 1` hasta hoy.
  2. Recorre la Davis en línea con `solar` no nulo; cada fila suma `max(G, 0)` a su día (un sensor que marca
     negativo de noche no resta, `:46`), cuenta puntos y guarda el pico.
  3. Por día: `kwh_m2` (o `None` sin datos), `pico_w_m2`, `cobertura = min(1, n·60 / segundos transcurridos)` (del
     día completo, o hasta ahora si es hoy) y `en_curso`.
  Decisión: **no se interpolan huecos**; un minuto sin dato no suma y la cobertura dice cuánto del día está
  medido.

Ruta: `GET /energia?dias=14` (`rutas/panel.py:150`), 1 a 31.

---

## 8 bis. Aprendizaje · etapa 1: `servidor/app/aprendizaje/` y `rutas/aprendizaje.py`

Primera etapa de aprender del secador: no decide nada, solo junta los datos. Dos piezas, ambas de solo lectura
(observador o más):

- **Perfil horario** (`perfil.py:35`, `perfil_horario(sesion, dias=14)`): por cada hora de Oaxaca (0-23) y por cada
  variable (`ha_ext_davis`, `ha_ext_th1`, `ha_int`, `delta_ha`, `t_int`, `solar`; `VARIABLES`, `:19`) devuelve
  `{p10, p50, p90, n}` (`resumir`, `:23`, percentiles inclusivos) o `null` si no hubo datos, más `dias_con_datos`
  (fechas con alguna lectura de la placa a esa hora) y `dias_con_davis` (fechas con alguna fila de la Davis en línea a
  esa hora, `perfil.py:43`, `:64`, `:73`; puede ser menor: la línea de afuera sale de la Davis).
  `dias` va de `MIN_DIAS` a `MAX_DIAS` = 1 a 31 (`:20`; recorre en Python, como `energia.py`); la ruta usa esas
  mismas constantes. Ruta: `GET /aprendizaje/perfil?dias=N`.
- **Tabla de bloques** (`bloques.py:245`, `tabla_bloques(sesion, desde, hasta, corrida_ids=None)`): una fila por bloque **ya terminado**
  (uno a medias tendría una velocidad parcial y contaminaría al testigo). Las columnas son `COLUMNAS` (`:152`):
  identidad (`corrida_id`, `corrida`, `producto`, `bloque_id`, `orden`, `fecha`, `hora_inicio`, `duracion_min`),
  lo que se hizo (`estrategia`, `valores`, `umbral_medio_g_kg`, `pulsos`, `min_encendido`, `recuperacion_min_media`), el clima
  (`energia_solar_wh_m2`, `t_ext_media`, `ha_ext_media`, `viento_medio`, `delta_ha_media`), el resultado
  (`fraccion_restante`, `velocidad_g_h`, `perdida_g_por_kwh_m2`, `testigo_g_h`, `velocidad_rel_pct`, `perdida_kwh_rel_pct`) y la calidad
  (`t_max_charolas`, `margen_rocio_min`, `rompe_limites`, `cobertura`, `bascula_calibrada`, `davis_presente`, `util`,
  `excluido_por`) y, al final, `sitio_id` (etapa 4; al final para que quien lea el CSV por posición no se rompa),
  `tipo_producto`, `grosor_mm`, `variedad`, `placa` (el secador de la corrida) y `con_humedad`.
  - **Varios secadores y bloques sin humedad**: la tabla usa las corridas **de todos** los secadores y personas (el
    aprendizaje es común). `con_humedad` se decide con las lecturas del propio bloque (`secadores.con_humedad`:
    alguna con `hr1`..`hr4`), no con la config de hoy. En un secador DS18B20 (solo temperaturas) es `false` y
    `delta_ha_media` y `margen_rocio_min` quedan **vacíos (None), nunca 0**: un 0 diría «a punto de condensar».
    Por eso `rompe_limites` no lo marca por el rocío (solo por la temperatura). El bloque no se excluye: entra al
    modelo con la humedad vacía (NaN en `modelos.matriz`), que el imputador del pipeline (mediana, ajustado solo con
    los días de entrenamiento) rellena. Si algún día ensucian, excluirlos es un filtro en `entrenables`.
  - `velocidad_bloque` (`:36`): recta de peso por mínimos cuadrados; `None` con menos de 30 lecturas o menos de 15
    min de cobertura.
  - `testigo_vecino` (`:65`): compara cada bloque con el testigo más cercano hacia atrás y hacia adelante (promedio
    de los que sirven), para que el clima del día no entre en la comparación. `velocidad_rel_pct` es contra ese
    testigo. Un testigo sirve de base solo si es **confiable** (`testigo_confiable`, `:48`): tiene velocidad, no
    está intervenido, `bascula_calibrada`, sin `bascula_ajustada` y `cobertura >= MIN_COBERTURA` (0.8). La falta de
    Davis no importa (la base es solo su velocidad). Si el testigo más cercano de un lado no es confiable, ese lado
    no cuenta y no se busca otro más lejos. Una fila sin alguna de esas claves cuenta como confiable (pruebas puras).
    Tampoco sirve de base un testigo con `sensor_trabado` (`bloques.py:54`).
  - `perdida_kwh_rel_pct` (`testigo_vecino`, `bloques.py:91`): el `perdida_g_por_kwh_m2` del bloque contra el promedio
    del de **los mismos testigos vecinos** que usa `velocidad_rel_pct` (no se busca otra pareja), en % con un decimal
    (`_relativo_pct`, `:58`). Es `None` si falta la pérdida del bloque o la de todos sus testigos (sin Davis), o si
    la base no es positiva. Va en `COLUMNAS` justo después de `velocidad_rel_pct`, así que el CSV la trae sola.
  - **Báscula tocada a mitad de bloque:** `tabla_bloques` lee **todos** los eventos `bascula` de la corrida (también
    los de solo tara; solo los que traen `factor` cuentan para `bascula_calibrada`, `_calibrada`, `:191`). Si hay
    alguno con hora en (inicio, fin] del bloque, la fila lleva la clave interna `bascula_ajustada` (`_fila`, `:239`),
    que no está en `COLUMNAS` y se quita antes de devolver, igual que `intervenido`: el salto de la tara o del
    factor rompe la recta de peso.
  - `fraccion_restante` (`:95`) es el peso al empezar el bloque entre el de la corrida, salvo que sea **`None`**
    porque el primer bloque de la corrida no estaba calibrado o porque hubo cualquier evento `bascula` en
    (inicio del primer bloque, inicio de este bloque]: con la escala del peso cambiada ya no compara lo mismo.
  - `motivos_exclusion` (`:121`): un bloque es **útil** si la lista está vacía. Motivos, en este orden: `intervenido`
    (una acción manual lo contaminó), `pocas_lecturas` (cobertura < 80 %), `sensor_trabado`, `bascula_sin_calibrar`,
    `bascula_ajustada` (se taró o calibró durante el bloque), `sin_peso`, `sin_davis`, `sin_testigo` (solo para los
    que no son testigo). Salen juntos en `excluido_por`, separados por coma.
  - **`sensor_trabado`** (`sensor_trabado(lec)`, `bloques.py:108`; clave interna en `_fila`, `:240`, que se quita antes de
    devolver la fila como `intervenido` y `bascula_ajustada`, `:323`): TH2 o TH3 con al menos `MIN_MUESTRAS_PESO` (30)
    lecturas no nulas en el bloque, todas iguales, **y** el otro sensor de charola o TH1 con un rango (máximo menos
    mínimo) de al menos `RANGO_AIRE_VIVO_C` = 1.0 °C en el mismo bloque. Un sensor que dejó de responder repite el
    último valor, pero uno sano también puede quedarse quieto con el aire estable: los sensores marcan de 0.1 en 0.1 °C
    y en producción TH2 o TH3 quedaron constantes en 25 de 111 ventanas de 15 a 45 min con los demás variando 0.0 a
    0.1 °C. Por eso solo cuenta si los otros sensores muestran que el aire sí cambió. Un bloque así tampoco sirve de
    testigo base.
  - `rompe_limites` (`bloques.py:155`): T de charolas sobre el tope de la fruta de la corrida (55 °C por omisión,
    `T_MAX_FRUTA_C`, `:28`) o margen al punto de rocío bajo 2 °C (`MARGEN_ROCIO_C`, `:30`).
    - **Tope por etapa** (`_fila`, `bloques.py:284-289`). Si la corrida tiene «tope al final del secado»
      (`t_max_fruta_fin_c`) el tope baja con el avance (desde la mitad del secado, `tope_fruta.tope_efectivo`,
      `servicios/tope_fruta.py:130`). Un bloque tardío que quedó bajo el tope inicial pero sobre el de su etapa
      también cuenta como `rompe_limites`: la fruta se oscurece igual, aunque la placa fuera de una versión sin esa
      regla. Cada lectura se compara con el tope de su momento (`tope_en_lectura`, `:180`; `pasa_tope_de_etapa`,
      `:196`), con el avance más alto que hubo hasta ella en la báscula **de su placa** (`avances_retenidos`,
      `tope_fruta.py:97`: lo que mide la placa, con taras y calibraciones como tramos nuevos y el mismo criterio de
      peso válido, `peso_valido`, `:49`). Solo se leen los pesos de las corridas con tope final y algún bloque que
      pudiera pasar el tope de su etapa sin pasar el inicial (`puede_pasar_tope_de_etapa`, `:173`): una consulta
      para todas (`tabla_bloques`, `:370-387`). Sin pesos de esa placa, el tope es el inicial.
  - `fruta_oscurecio`: la persona calificó el color de la corrida como `algo_oscura` u `oscura` (`COLOR_OSCURO`, con
    `PUT /corridas/{id}/calidad`). Sale todo bloque de esa corrida; sin calificar no se excluye. Es clave interna de
    `_fila` (no es columna del CSV); la ficha cuenta esos bloques en `bloques_fruta_oscurecio`.
  - `umbral_medio_g_kg` (`umbral_medio`, `bloques.py:196`; va en `COLUMNAS` justo después de `valores`): en los bloques
    de estrategia `exploracion` es la media del umbral que sorteó la placa en cada pulso. La placa lo sortea en
    `control.py::preparar_exploracion` y lo guarda en los parámetros del pulso (`params_usados["umbral_g_kg"]`,
    `control.py:146`); el servidor lo deja en `Pulso.params` (`telemetria.py:115`). Es la media de esos
    `umbral_g_kg` de los pulsos del bloque; un pulso sin la clave no cuenta y un bloque sin pulsos con umbral queda
    en `None`, igual que todo bloque que no es de exploración (ahí el umbral fijo ya está en `valores`). Se lee con una sola consulta
    para todos los bloques de exploración de las corridas (`Pulso.bloque_id`; esa columna no tiene índice, igual que
    en la consulta de pulsos de `metricas._resumenes`).
  - Consultas: una sola lectura de las lecturas de todos los bloques (columnas de `metricas._COLUMNAS` más `hr2` y
    `hr3`, filtradas también por `Lectura.corrida_id`, que tiene índice) y una de la Davis por corrida; las dos se
    pasan a `metricas._resumenes(..., lecturas=, davis=)` (`metricas.py:314`), que así no las vuelve a leer (sin
    esos argumentos consulta como siempre; `resumen_corrida` no cambia).
  - Rutas (`rutas/aprendizaje.py`): `GET /aprendizaje/bloques?dias=N` (`:61`; 1-120, por omisión 60: la tabla se
    arma en memoria) devuelve `{bloques, utiles, total, necesarios, dias_utiles, dias_necesarios}`.
    **`utiles` cuenta los bloques comparables**: útiles, que **no** son testigo y tienen `velocidad_rel_pct` (los
    que sirven para entrenar; un testigo útil es base, no dato); `dias_utiles` son las fechas distintas de esas
    mismas filas; `total` son todas las filas. **Anónimo**: quien no es admin (`acceso.ve_todo`; un admin sin dos
    pasos tampoco) ve las filas de corridas ajenas (también las viejas sin dueño) con `corrida`, `corrida_id` y
    `bloque_id` vacíos (`_anonimas`; el `bloque_id` también, porque el `/csv` crudo da el par bloque → corrida); el
    producto, el secador y los números sí salen, son el aprendizaje común. Los contadores se sacan antes y no
    cambian. La ficha, el modelo, el perfil y la propuesta (ver, aceptar, rechazar) no llevan nombres, ids de
    corrida ajena ni usuarios (`tests/test_aprendizaje_anonimo.py` las recorre y busca los ids a cualquier
    profundidad). Por lo mismo, quien cambió el secador (`creado_por` de `/comandos` y `/parametros`,
    `cambiado_por` de `/equipo`, `por` de los eventos que no son de corrida) solo lo ve el admin o quien fue
    (`acceso.autor_visible`, `acceso.detalle_visible`): cruzado con la hora diría de quién es una corrida ajena.
    `GET /aprendizaje/bloques.csv?dias=N` (`:115`) baja las mismas columnas, igual de anónimas, y comparte el tope
    de descargas a la vez con los demás CSV (`descargas.ocupar`, 429 si está lleno; la ruta JSON `/bloques` usa en
    cambio el turno del panel, ver la sección 8 quinquies). En
    el CSV, un texto que empiece con `=`, `+`, `-`, `@`, tabulador o retorno lleva un apóstrofo delante
    (`descargas.texto_seguro_csv`, el mismo que usa `panel.py`) para que la hoja de cálculo no lo tome por fórmula.
  - Suficiente para empezar a aprender: `MIN_BLOQUES_UTILES = 20` bloques comparables repartidos en
    `MIN_DIAS_UTILES = 3` días (`:162-163`). El panel lee esos números de la respuesta, no los trae escritos.

---

## 8 ter. Aprendizaje · etapa 2: `servidor/app/aprendizaje/modelos.py` y `noche.py`

Segunda etapa: con la tabla de bloques de la etapa 1, aprende a predecir qué tan rápido seca un bloque respecto
al testigo (`velocidad_rel_pct`). Todavía **no decide nada ni toca la placa**: solo guarda qué modelo eligió y cuánto
se equivoca, para que una persona lo vea en el panel.

- **Quién y cuándo.** Un timer de systemd (`despliegue/solarsys-aprendizaje.timer`, 02:30 CDMX) corre
  `python -m app.aprendizaje noche` (`__main__.py`, `noche.py:93`) fuera de la API. Así numpy y scikit-learn
  (`requirements.txt:13-14`) solo se cargan en ese proceso; la API nunca importa `modelos` ni `noche`.
  Lo que limita su consumo: un solo hilo de BLAS (`OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`, `MKL_NUM_THREADS=1`) y
  `nice -n 10` dentro del contenedor, más el `mem_limit` del servicio `api`. No hay tope de CPU: `Nice=` y
  `CPUQuota=` de la unidad de systemd no llegarían al contenedor (lo crea dockerd, fuera del cgroup de la unidad).
- **Qué lee** (`noche.py:23`, `_filas_del_sitio`; `correr_noche`, `:41`, `correr_noche`): `tabla_bloques` de los últimos `DIAS_ENTRENAMIENTO = 120` días
  (`bloques.py:166`; el mismo tope que la ruta de bloques) y se queda con `entrenables` (`bloques.py:169`): bloques
  útiles, que no son testigo y con `velocidad_rel_pct`. Es la misma regla que usa el contador del panel, para que
  todos cuenten igual.
- **Mínimo para entrenar** (`modelos.suficientes`, `modelos.py:39`): los mismos `MIN_BLOQUES_UTILES = 20` bloques en
  `MIN_DIAS_UTILES = 3` días de la etapa 1. Con menos, `entrenar` (`:323`) devuelve `elegido = None` y `correr_noche`
  **no escribe nada**; la salida dice cuántos faltan.
- **Qué entrena** (`candidatos`, `:144`), de más sencillo a más flexible (`ORDEN`, `:36`):
  - `base`: la media de cada estrategia (`MediaPorEstrategia`, `:94`); no mira el clima. Una estrategia que no vio
    al entrenar recibe la media global. Es contra lo que se mide todo.
  - `ridge`: regresión lineal con penalización (`RidgeCV`), con valores faltantes rellenos con la mediana y variables
    escaladas.
  - `arbol`: árboles pequeños (`GradientBoostingRegressor`, profundidad 2, 100 árboles).
  - `gp`: proceso gaussiano (kernel RBF más ruido).
  - Variables (`matriz`, `:72`): una columna 1/0 por estrategia, los parámetros de `valores` (`PARAMETROS`, `:30`) y
    el clima (`CLIMA`, `:32`: sol, temperatura y humedad de afuera, diferencia de humedad, fracción de agua restante y
    hora). Lo que falta queda vacío y cada candidato lo rellena. En las filas de estrategia `exploracion` la columna
    `p_umbral_g_kg` toma `umbral_medio_g_kg` (la media del umbral sorteado; vacío si falta), porque `valores` solo trae el
    rango; las demás estrategias siguen leyendo el umbral de `valores`.
- **Cómo se mide** (`validar`, `:165`): se deja fuera **un día completo** en cada vuelta (`LeaveOneGroupOut`), se
  entrena con el resto y se mide el error absoluto en el día que quedó fuera. Los bloques de un mismo día comparten
  clima y fruta; si se mezclaran entre entrenamiento y prueba, cualquier modelo parecería mejor de lo que es. Salen
  `mae` (error medio sobre todos los bloques, en puntos de velocidad contra el testigo) y `mae_por_dia`.
- **Regla de elección** (`elegir`, `:202`). Gana la `base`, salvo que otro candidato cumpla **las dos** cosas
  (`:221`):
  1. su `mae` es a lo más `MARGEN_BASE = 0.9` (`:34`) veces el de la base, o sea mejora al menos 10 %; y
  2. le gana a la base en **más de la mitad** de los días de prueba (`gana_mas_de_la_mitad`, `:216`).
  Entre los que cumplen gana el de menor error; en un empate, el más sencillo. Un error no numérico (NaN) no compite.
  El margen evita cambiar de modelo por una mejora mínima; la regla de los días evita que uno o dos días muy buenos
  decidan solos.
- **Qué guarda** (`noche.py:58-70`, tabla `ModeloAprendizaje`, `app/modelos.py:295`, migración 0003): una fila por
  candidato, todas con la misma `version` (la máxima + 1), `elegido` solo en el ganador, `mae`, `metricas`
  (`mae`, `mae_por_dia`, `n`), `parametros` y `datos` (bloques, días, desde, hasta, variables). Todo en un solo
  `commit`: nunca queda una noche a medias. En `parametros` de ridge van los coeficientes con su «±» (cuánto cambian al
  dejar fuera cada día; `coeficientes_ridge`, `:231`).
- **Por qué no hay pickle** (`modelos.py:9`): no se guarda el objeto del modelo, solo JSON (errores, hiperparámetros,
  coeficientes). El modelo se vuelve a entrenar cada noche desde la tabla, así que no hay archivos binarios que
  versionar, que dependan de la versión exacta de sklearn ni que alguien pueda reemplazar para ejecutar código al
  cargarlos. Cuando una etapa posterior necesite predecir, reentrena con los mismos datos.
- **Límite que se acepta: pocos días.** Con 3 o 4 días de datos un modelo sin efecto real puede ganar por azar:
  pasó en 1 de 8 simulaciones. Se acepta porque la etapa 2 solo
  muestra el resultado y en la etapa 3 hay **aprobación humana** antes de usar cualquier modelo; además el panel
  enseña el error de cada candidato y los días con que se entrenó, para que la persona vea que es poca evidencia. El
  mínimo de 3 días es lo que alcanza para validar, no para estar seguro.
- **Ruta** (`rutas/aprendizaje.py:71`): `GET /aprendizaje/modelo` devuelve la última versión
  (`estado: entrenado`, `elegido`, `supera_base`, `candidatos`, `coeficientes`, `datos`) o `sin_modelo` con
  `faltan_bloques` y `faltan_dias`, calculados al vuelo con `entrenables` solo cuando no hay modelo (con modelo valen 0 y
  no se arma la tabla de bloques, que es cara).

---

## 8 quater. Aprendizaje · etapa 3: `rangos.py`, `recomendar.py`, `noche.py` y `rutas/aprendizaje.py`

Tercera etapa: el modelo de la etapa 2 deja de solo mostrarse y **propone la corrida de mañana**. Una persona (rol
operador o más) la acepta, la edita o la rechaza; solo al aceptar nace una corrida **en borrador**, que sigue
necesitando que alguien la inicie. Nada llega a la placa por sí solo.

- **Quién y cuándo.** El mismo proceso nocturno de la etapa 2 (`noche.py:41`, `correr_noche`). Al terminar de entrenar
  llama a `recomendar.recomendar` (`noche.py:75`), vence la propuesta anterior que siguiera pendiente (`:77`) y guarda
  la nueva como `Recomendacion` en estado `propuesta` (`:79`), todo en un solo `commit`. Siempre deja una propuesta,
  haya modelo o no.
- **Rangos y malla** (`rangos.py`). `RANGOS` (`:13`) dice mínimo, máximo y paso de cuatro parámetros: `umbral_g_kg`
  0.5–6 cada 0.5, `dur_max_s` 30–600 cada 30, `espera_min_min` 5–60 cada 5 y `t_min_c` 25–50 cada 5 (el techo de
  `t_min_c` baja a `T_MAX_FRUTA_C − 5`, `t_min_max`, `:35`). `FIJOS` (`:20`) no se aprenden: `caida_max_c = 3.0` y
  `sensor_interior = "promedio"`. La **malla** (`malla()`, `:54`) es el producto de todos los puntos de la rejilla
  (12 × 20 × 12 × 6 = 17 280 combinaciones con los fijos incluidos). Una propuesta solo puede caer en un punto de esa
  rejilla: lo que llega a la placa es un valor que ya se probó o que está entre dos probados, nunca algo exótico.
  `validar_valores` (`:94`) y `validar_plan` (`:118`) usan los mismos límites para revisar lo que llega a la API.
  - Decisión: el tope de `dur_max_s` es 600 s, el `limite_pulso_s` por omisión de la placa; no se lee de la placa. La
    placa recorta igual, pero si ella tuviera otro límite la propuesta podría pedir más de lo que hará.
  - Decisión: en `exploracion`, `dur_max_s` debe ser de al menos 60 s (`DUR_MAX_EXPLORACION_MIN_S`, `:30`), el
    `dur_min_s` por omisión de la placa: con un máximo menor la placa da pulsos de 60 s igual. La exploración no
    prueba pulsos de 30 s.
  - Decisión: la duración de cada bloque editado va de 15 a 120 min (`DURACION_MIN_BLOQUE`, `:22`): evita bloques
    sin sentido. Un operador no puede proponer bloques más largos desde aquí.
- **Qué predice** (`recomendar.recomendar`, `recomendar.py:172`). Con datos suficientes (`modelos.suficientes`, los
  mismos 20 bloques y 3 días de la etapa 2) ajusta el proceso gaussiano `gp` de `modelos` con los bloques
  `entrenables` (`_predecir`, `:139`) y lo hace predecir en toda la malla como si fuera `humedad` (`_filas_malla`,
  `:100`). Para cada punto da `mu` (cuánto se espera que gane al testigo, en puntos de `velocidad_rel_pct`) y `sigma`
  (qué tan seguro está). Se predice en lotes de 4096 filas (`LOTE_PREDICCION`, `:37`) para acotar la memoria.
  - Decisión: el GP predice con el clima en la **mediana** del entrenamiento y con fracción restante 0.7
    (`FRACCION_RESTANTE_PREDICCION`, `:35`), porque no hay pronóstico. La ganancia esperada vale para un día típico y
    a media corrida, no para el clima de mañana.
- **Mejora esperada** (`mejora_esperada`, `:82`). Es la *expected improvement* para maximizar:
  `(mu − mejor − xi)·Φ(z) + sigma·φ(z)`, con `z = (mu − mejor − xi)/sigma`, `xi = 0.01` y `mejor` la mayor
  `velocidad_rel_pct` ya medida. Premia por igual un `mu` alto y una `sigma` alta, y por eso el sistema sigue
  aprendiendo en vez de repetir lo mismo. Donde `sigma` es 0 vale 0 (no hay nada que aprender).
- **Qué entra al plan.** El «mejor conocido» es el punto de mayor `mu` (`argmax`, `:183`). Los **exploratorios**
  (`_exploratorios`, `:162`) son hasta 2 puntos de mayor mejora esperada distintos del mejor y que esperen alguna
  mejora; si ninguno la espera se propone solo uno, el de mayor mejora esperada que no sea el mejor.
  - Decisión: los exploratorios son bloques `humedad` con valores de la malla, **no** la estrategia `exploracion`:
    así se sabe exactamente qué se probó. `exploracion` solo aparece en el plan frío.
- **Plan** (`_armar_plan`, `:117`). Bloques de `DURACION_BLOQUE_MIN = 45` min, en el patrón testigo, mejor, exploratorio
  1, testigo, mejor, exploratorio 2, testigo…, con tantos como quepan en la ventana (mínimo 3, máximo `MAX_PASOS = 20`,
  `esquemas.py:22`). Cada bloque queda comparable con un testigo vecino que vivió el mismo clima. Cada paso guarda
  `rol` (`testigo`, `mejor`, `exploratorio` o `frio`), `ganancia_pct` y `mas_menos` (1.96·sigma, o sea ±95 %).
  - Decisión: si el recorte no termina en testigo, el último bloque se cambia por testigo (todo bloque necesita su
    testigo vecino) y, si eso deja dos testigos seguidos, se quita uno (n = 3 queda T, M, T). Dos testigos rodean al
    mejor, a costa de un exploratorio menos en ventanas cortas.
- **Ventana horaria** (`ventana_horaria`, `recomendar.py:53`). El tramo seguido más largo de horas, entre las 8 y las 18,
  en que la mediana (p50) del sol de la Davis, tomada del perfil horario de la etapa 1, llega a `SOLAR_MIN_W_M2 = 300`.
  Mínimo 3 h (`VENTANA_MIN_HORAS`); en un empate gana el más temprano. Sin datos de sol o con un tramo más corto
  usa 10:00–16:00 (`HORAS_OMISION`, `:28`) y lo dice en `hora_motivo`, con un motivo distinto para cada caso: «sin datos
  de sol de la Davis» o «hay datos de sol, pero ningún tramo de al menos 3 h con sol fuerte».
  - Decisión: el criterio estaba abierto en el diseño. Puede sugerir horas con poca diferencia de humedad, porque
    solo mira el sol.
- **Plan frío** (`rangos.plan_frio`, `rangos.py:134`). Con datos insuficientes la propuesta es `tipo = "frio"`, con
  `modelo_version = None`: siete bloques de 45 min (testigo, humedad, exploración, testigo, humedad, exploración,
  testigo), la humedad con `VALORES_OMISION_HUMEDAD` (`:27`) y la exploración sorteando el umbral entre 0.5 y 6.0.
  Así hay algo que correr desde el primer día y se juntan los bloques que la etapa 2 necesita.
  - Decisión: el plan frío es de la etapa 4 y se adelantó a esta.
- **Guardado** (tabla `recomendacion`, `Recomendacion`, `app/modelos.py:313`, migración 0004): `plan` (lista de
  pasos `{estrategia, valores, duracion_min, rol, ganancia_pct, mas_menos}`), `hora_inicio`, `hora_fin`,
  `hora_motivo`, `modelo_version`, `tipo` y `estado`: `propuesta`, `aceptada`, `rechazada` o `vencida`. `corrida_id`
  apunta a la corrida que nació al aceptar; `resuelta_por`, `resuelta` y `motivo` dicen quién, cuándo y por qué.
- **Aceptar** (`POST /aprendizaje/recomendacion/{id}/aceptar`, `rutas/aprendizaje.py:192`, operador). Orden: 1) arma
  el plan (el guardado o el que mandó la persona editado) y lo revisa con `rangos.validar_plan`, que devuelve 422 con
  la lista de errores («Bloque N: …») sin tocar la base; 2) valida el cuerpo como `CorridaEntrada`; 3) **reclama** la
  propuesta con `_reclamar` (`:171`): un `UPDATE … WHERE estado = 'propuesta'` y mira `rowcount`. De dos
  peticiones simultáneas solo una ve 1; la otra recibe 409, y un id que no existe, 404; 4) crea la corrida con
  `corridas.crear` y 5) guarda `corrida_id`. Si crear falla, la propuesta vuelve a `propuesta` para poder
  reintentar, pero solo si sigue `aceptada` y sin `corrida_id` (si otro proceso la cambió, no se le pisa). La corrida lleva en `notas` «Propuesta del aprendizaje #N. Hora sugerida: HH:MM–HH:MM (motivo).», porque la
  propuesta deja de estar vigente al aceptarla y quien inicia el borrador necesita la hora.
  Responde 201 `{corrida_id}`.
- **Rechazar** (`POST …/{id}/rechazar`, `:231`, operador). Pide un `motivo` de 3 a 500 letras
  (`RecomendacionRechazar`, `esquemas.py:362`), usa el mismo `_reclamar` (404 y 409 igual) y devuelve la propuesta
  con su estado nuevo. El motivo queda guardado.
- **Vencer.** Una propuesta que nadie resolvió pasa a `vencida` la noche siguiente (`noche.py:77`), con el motivo
  «reemplazada por la propuesta de una noche más reciente». Una aceptada o rechazada es historia y no se toca.
- **Seguimiento** (`seguimiento.seguimiento`, `app/aprendizaje/seguimiento.py:16`): ¿el «mejor conocido» le gana al testigo? Lee las
  propuestas `aceptada` con corrida y resueltas en los últimos `DIAS_ENTRENAMIENTO` (120) días, arma la tabla solo de
  esas corridas (`tabla_bloques(..., corrida_ids=…)`, para no leer todo el historial en cada carga) y se queda con
  los bloques útiles con `velocidad_rel_pct`. Devuelve `bloques_mejor`, `mejor_gano` (cuántos con velocidad relativa
  mayor que 0) y `media_rel_pct`.
  - Decisión: un bloque cuenta como «mejor» si su estrategia y sus valores coinciden con los de un paso de rol
    `mejor` del plan guardado. Así vale aunque el plan se haya editado o movido; si la persona edita los valores del
    mejor, ese bloque deja de contar.
  - Decisión: solo cuentan propuestas aceptadas en los últimos 120 días; las corridas más viejas dejan de contar.
- **Ruta de lectura** (`GET /aprendizaje/recomendacion`, `rutas/aprendizaje.py:157`, observador): `{propuesta, historial, seguimiento}`.
  `propuesta` es la más reciente en estado `propuesta` o `null`; `historial` cuenta `aceptadas`, `rechazadas` y
  `vencidas`.
- **Límites que se aceptan.**
  - Con pocos días la propuesta se apoya en poca evidencia (ver el límite de la etapa 2): por eso hay aprobación
    humana y el panel muestra el error esperado de cada bloque (± 95 %).
  - La ganancia esperada es para un día típico (sin pronóstico), y la ventana horaria solo mira el sol.
  - La API nunca importa numpy, sklearn ni scipy: `rutas/aprendizaje.py` usa `rangos` y `bloques`, y solo el
    proceso nocturno carga `recomendar`. `tests/test_aprendizaje_noche.py::test_la_api_no_importa_sklearn` lo vigila.
- **Pruebas.** `tests/test_aprendizaje_rangos.py`, `test_aprendizaje_recomendar.py` (con un secador simulado de
  semilla fija 7: es una prueba de comportamiento, no una garantía de que converja; 11 de 12 semillas convergieron),
  `test_aprendizaje_noche.py` y `test_aprendizaje_rutas.py` (aceptar, rechazar, los 409 y 422, y el seguimiento).

## 8 quinquies. Aprendizaje · etapa 4: sitios, herencia y ficha

Cuarta etapa: el secador puede **cambiar de lugar** y lo aprendido no se pierde ni se mezcla. Cada lugar es un
**sitio**; el modelo, la propuesta y las tablas del panel son del sitio donde está el secador ahora, y un sitio nuevo
arranca con lo del anterior, pero valiendo la mitad, hasta que junte días propios. Además cada corrida lleva su propia
temperatura máxima de la fruta y hay una ficha JSON del sitio para comparar con otros.

- **Qué es un sitio** (tabla `sitio`, `Sitio`, `app/modelos.py:115`, migración 0005): `nombre` único, `lat`, `lon`,
  `altitud_m` (opcionales), `inicio`, `fin`, `anterior_id` (el sitio que se dejó) y `creado_por`. El **activo** es el
  que tiene `fin` vacío. Que nunca haya dos lo garantiza la base con un índice único parcial, `uq_sitio_activo`
  (`modelos.py:123`): todas las filas con `fin` vacío caen en la misma entrada y la segunda choca, igual en SQLite y
  en PostgreSQL. `Corrida.sitio_id` (`:155`) dice dónde corrió cada corrida; `modelo_aprendizaje.sitio_id` y
  `recomendacion.sitio_id` (`:303`, `:321`) son enteros sueltos, sin llave foránea.
  - Decisión: las coordenadas se guardan a 2 decimales (~1 km, `redondear`, `servicios/sitios.py:16`): basta para
    comparar climas.
  - Decisión: no hay ruta para renombrar un sitio. Un nombre mal escrito se queda así.
- **Migración 0005** (`migraciones/versions/0005_sitio.py:28`): crea `sitio`, el índice y las columnas nuevas de
  `corrida`, y **siempre** inserta «Sitio inicial» (`:56`), con `inicio` en la corrida más vieja (o en este momento si
  no hay corridas). Todo lo que ya existía (corridas, modelos y propuestas) pasa a ese sitio (`:58-59`). Así en
  producción siempre hay un sitio activo. Las coordenadas quedan vacías y el nombre es genérico, porque no se puede
  renombrar: el sitio siguiente se nombra al mudar el secador.
- **Mudar** (`sitios.mudar`, `servicios/sitios.py:29`). No se muda con una corrida activa (409): sus lecturas
  quedarían repartidas entre dos lugares, y tampoco con un nombre repetido. Cierra el sitio activo (`fin = ahora`),
  **vence** en la misma transacción la propuesta pendiente de ese sitio con el motivo «el secador se mudó de sitio»
  (una propuesta pensada para otro clima no sirve; la noche siguiente se propone para el sitio nuevo) y abre el nuevo
  con `anterior_id`. Dos mudanzas a la vez: la segunda choca con el índice y también da 409.
  - Una corrida **toma el sitio al crearse** (`corridas.crear`, `servicios/corridas.py:19-22`) y **otra vez al
    iniciarse** (`corridas.iniciar`, `:44-51`, en el mismo `UPDATE` que la pasa a activa): el sitio es donde corre, no
    donde se escribió el borrador. Un borrador de antes de la mudanza queda en el sitio donde arranca.
- **T máxima de la fruta por corrida.** `Corrida.t_max_fruta_c` (`modelos.py:156`; `CorridaEntrada.t_max_fruta_c`,
  de 30 a 90 °C, `esquemas.py:344`). La tabla de bloques la usa para decidir `rompe_limites` (`bloques.py:284`, con
  `rompe_limites(..., t_max_fruta)` en `:155`): una corrida sin tope propio usa 55 °C (`T_MAX_FRUTA_C`, `:28`).
  - Límite: `rangos.py` sigue con el tope global (55 °C) para el techo de `t_min_c` (`min(50, T_MAX_FRUTA_C − 5)`,
    `rangos.py:42`), porque la propuesta se arma antes de que exista la corrida y su tope. Al aceptarla, la corrida
    usa 55 por omisión. El tope viaja a la placa desde el firmware 1.5.0 (ventila sola cerca del tope) y el tope
    final desde la 1.6.0.
- **Todo lo que lee o entrena filtra por sitio.** `tabla_bloques(..., sitio_ids=)` (`bloques.py:245`; una lista vacía
  no deja ninguna fila, `None` no filtra) y `perfil_horario(..., desde_min=)` (`perfil.py:35`, recorte en `:43-44`:
  el perfil arranca cuando llegó el secador y nunca se alarga). En la noche, `_filas_del_sitio` (`noche.py:23`) separa
  las filas **propias** (sitio activo, últimos 120 días) de las **heredadas** (las del sitio anterior en los 120 días
  antes de que se cerrara). La herencia mira **solo un sitio atrás**, no toda la cadena. Sin sitio activo (solo en
  pruebas) no se filtra nada, como antes.
- **Herencia a medio peso** (`modelos.entrenar(filas, heredadas)`, `modelos.py:323`). Solo se usa si lo propio no
  alcanza (menos de 20 bloques útiles en 3 días) y lo heredado sí alcanza solo; con lo propio suficiente se ignora
  lo heredado. Entonces `mezclar` (`:272`) arma «propias + propias + heredadas»: cada bloque propio entra dos veces y
  cada heredado una.
  - Decisión: se repiten las filas en vez de usar `sample_weight`, porque el proceso gaussiano de sklearn no acepta
    pesos. Para el GP, la copia es más ruido repetido; en los demás el efecto es el mismo.
- **Validación en días propios** (`validar`, `modelos.py:165`, con `grupos_prueba`). La validación sigue dejando fuera
  un grupo entero en cada vuelta, pero con herencia **solo se prueba en los días propios**: los días del sitio
  anterior siempre entrenan y nunca se usan para medir el error, porque medir el error en el aire de otro lugar no
  diría nada del sitio nuevo. Como los bloques propios van repetidos, el error de una fila repetida se cuenta una sola
  vez (`_sin_repetir`, `:191`), para que `n` y `mae` no se inflen con la copia.
  - Los grupos son **(sitio, fecha)**, no solo la fecha (`_grupo`, `:267`): si la mudanza fue un día, el mismo día
    podría tener bloques de los dos sitios y no deben juntarse.
  - Por eso, en `metricas.mae_por_dia` de lo guardado, las claves son `"fecha@sitio"` (p. ej. `"2026-11-22@2"`) cuando
    hubo herencia, y `"fecha"` a secas cuando no (el camino normal agrupa por fecha y sus claves no cambiaron).
- **El descarte** (`entrenar`, `modelos.py:356-366`). Sin días propios no hay dónde comprobar: se valida dejando fuera
  cada día del sitio anterior y el resultado queda como `heredado = "sin_comprobar"`. Con días propios se compara el
  error del elegido (promediado por bloques en esos días propios) contra el de una **media por estrategia hecha solo
  con datos propios** en esos mismos días (`_referencia_propia`, `:278`): cada día propio se predice con los otros
  días propios. Si el elegido es peor, `heredado = "descartado"` y `elegido = None`; si no, `"comprobado"`.
  - Decisión: no se compara contra la `base` de la mezcla, porque `elegir` ya garantiza que el elegido no le pierde
    (la comparación nunca se dispararía). La media de lo medido aquí es la vara que importa: «¿lo heredado predice
    mejor que lo que sé de este sitio?».
  - Con **un solo día propio** no hay otros días para predecirlo: cada bloque se predice con los demás bloques de ese
    mismo día. Eso favorece a la media (mismo clima), así que con un día lo heredado se descarta con más facilidad; es
    el lado seguro. Con un solo bloque propio no hay media posible y se usa la base de la mezcla (no descarta).
  - Límite: sin días propios, un mal modelo heredado puede proponer una corrida antes del primer día propio. La
    propuesta pide aprobación humana igual.
- **Qué guarda lo heredado** (`correr_noche`, `noche.py:41`). Con `elegido` guarda una fila por candidato con
  `sitio_id` y, en `datos`, `heredado` (`false`, `"sin_comprobar"` o `"comprobado"`), `dias_propios` y
  `sitio_anterior_id`. **Lo descartado también se guarda** (`noche.py:58`): los cuatro candidatos con `elegido = False`
  y `datos.heredado = "descartado"`, para que el panel pueda decir que se probó y predijo peor. Esa noche la propuesta
  sale **fría** (`modelo_version = None`) con el `motivo` `MOTIVO_DESCARTADO` (`noche.py:19`): «lo aprendido en el
  sitio anterior se descartó…». Al aceptar o rechazar la propuesta, ese `motivo` se reescribe, como con cualquier otra.
  - `GET /aprendizaje/modelo` (`rutas/aprendizaje.py:71`) responde entonces `estado: "heredado_descartado"`, con sus
    candidatos y `elegido: null`; todas las respuestas traen la clave `heredado`.
- **Rutas del panel por sitio.** `/aprendizaje/modelo`, `/recomendacion`, `/bloques`, `bloques.csv` y `/perfil`
  muestran lo del sitio activo (`_del_sitio`, `rutas/aprendizaje.py:56`; `_filas_sin_tope`, `:48`): el panel enseña lo
  mismo con lo que se entrena. Aceptar o rechazar una propuesta de **otro** sitio da 409 «La propuesta es de otro
  sitio.» (`_reclamar`, `:171`, el aviso en `:180`). La noche vence las pendientes de todos los sitios.
- **Ficha del sitio** (`aprendizaje/ficha.py:80`, `ficha()`; ruta `GET /aprendizaje/ficha`, `rutas/aprendizaje.py:132`).
  Un JSON descargable para comparar sitios, armado **campo por campo** (`FORMATO_FICHA = 1`, `:19`): nunca copia
  filas, lecturas, nombres de corrida, notas ni quién hizo qué. Trae `sitio` (nombre, altitud y coordenadas a **1
  decimal**, ~11 km, `_sitio_publico`, `:24`), `periodo`, `frutas`, `clima` por hora (`ha_ext`, `fuente_ha_ext`,
  `solar`, `t_int`, medianas; `_clima`, `:32`), `bloques_utiles`, `mejor_configuracion` (el paso «mejor» de la última
  propuesta aceptada con su ganancia medida; `:52`) y `modelo` (el elegido más reciente del sitio; `:65`).
  - `fuente_ha_ext` dice de dónde salió la humedad absoluta de afuera de esa hora: `"davis"` si la Davis midió
    (es la referencia), `"th1"` si solo midió el sensor de la placa y `null` si ninguno (`:41-46`). La TH1 lee unos
    2.8 g/kg menos que la Davis: sin decirlo, comparar el clima de dos sitios mezclaría dos varas. Nació con
    `FORMATO_FICHA = 1`: la ficha aún no se había desplegado.
  - La ganancia de `mejor_configuracion` (`ganancia_media_pct`, `bloques`) es la del seguimiento: la media de
    `velocidad_rel_pct` de los bloques «mejor» de **todas** las propuestas aceptadas del sitio en los últimos 120 días,
    no solo de la última, aunque `estrategia` y `valores` sí son los de la última.
  - Decisión: el periodo es `[inicio, fin o ahora]`; los bloques útiles y las frutas se cuentan en los últimos 120
    días de ese periodo y el clima en los últimos 31 (`DIAS_CLIMA`, `:21`), el mismo tope que la noche: armar más
    leería demasiadas lecturas.
  - El cálculo del seguimiento se movió a `aprendizaje/seguimiento.py:16`, compartido por `/recomendacion` y la ficha.
- **Seguridad.** `rec_id` de aceptar y rechazar va de 1 a 2^31−1 (`IdPropuesta`, `rutas/aprendizaje.py:28`; fuera de
  rango, 422: PostgreSQL daría 500 con un id mayor). Todo lo que arma la tabla de bloques tiene tope, porque lee hasta
  120 días de lecturas en el proceso de la API:
  - `bloques.csv` es una descarga: toma un lugar del tope de los CSV (`descargas.ocupar`, `descargas.py:15`,
    compartido con los de lecturas; `MAX_CSV_A_LA_VEZ = 2`) y responde 429 con `Retry-After: 30` de inmediato si
    están ocupados.
  - Las rutas JSON (`/bloques`, `/modelo` sin modelo, `/recomendacion` por el seguimiento y la ficha) **esperan su
    turno** en un tope aparte (`descargas.turno_panel`, `descargas.py:54`; un `asyncio.Semaphore` de
    `MAX_PANEL_A_LA_VEZ = 2`). La vista Aprendizaje pide bloques, modelo y recomendación a la vez: con el 429 de los
    CSV la tercera tarjeta fallaba y el panel no reintenta. Si en `ESPERA_PANEL_SEGUNDOS = 20` (`:39`) no hubo turno,
    503 «El servidor está ocupado calculando otras consultas; intenta en un momento» con `Retry-After: 30`.
  - Decisión: 20 s porque armar una tabla tarda segundos; esperar más solo dejaría colgada la tarjeta. Los dos topes
    son independientes: en el peor caso hay 2 tablas del panel y 2 descargas a la vez.
  - El turno se toma una sola vez por petición y nunca dentro de otro (`_filas`, `rutas/aprendizaje.py:42`; el
    seguimiento lo recibe como `con_lugar`; la ficha lo toma entero y no lo pasa): anidado, el tope se trabaría
    contra sí mismo. Se devuelve siempre, aunque armar la tabla falle.
- **Pruebas.** `tests/test_sitios.py` (mudar, índice único, el sitio de cada corrida), `test_aprendizaje_modelos.py`
  (herencia, validación solo en días propios, descarte con 1 y 2 días propios), `test_aprendizaje_noche.py` (la noche
  por sitio, el descarte guardado), `test_aprendizaje_ficha.py` (también la fuente de la HA por hora) y
  `test_aprendizaje_rutas.py` (filtro por sitio, 409, 422, el 429 de `bloques.csv`, las tres tarjetas a la vez dan 200
  y el 503 al vencer la espera).

---

## 9. Lector de la Davis: `servidor/app/servicios/davis.py`

La estación Davis tiene una Raspberry que ya promedia por minuto y ofrece `/api/serie`. El servidor la consulta
por **Tailscale** (red privada entre equipos) cada minuto. El mismo camino sirve para lo nuevo y para **rellenar**
el histórico al empezar o tras un corte.

Constantes (`davis.py:27-36`): `RES = 60` s; `TRAMO = 2 días` por petición (≈2 900 puntos);
`TRAMOS_POR_VUELTA = 3` (el relleno avanza 6 días por minuto sin cargar a la Raspberry); `MAX_BYTES = 8 MiB`
(respuesta más grande = error); `COLUMNAS` mapea variables de la API a columnas (`temp→t`, `humedad→hr`, `rocio`,
`vpd`, `solar`, `uv`, `viento`); `EXTRAS = rafaga, direccion, calidad` van a la columna JSON `datos`.

Configuración: `SOLARSYS_DAVIS_URL` (vacío = sin lector, `config.py:47`; debe empezar con `http://` o `https://`,
validado en `config.py:84`) y `SOLARSYS_DAVIS_RELLENAR_DIAS = 120` (`config.py:48`).

- `configurado()` (`:41`).
- `_pedir_bloqueante(desde, hasta)` (`:45`): GET `…/api/serie?desde&hasta&res=60&vars=…` con `urllib`, timeout
  20 s, lee como mucho 8 MiB + 1 byte. `pedir_serie` (`:56`) lo corre en un hilo para no bloquear el servidor.
- `_num(v)` (`:60`): acepta solo números finitos (no `bool`, no NaN).
- `filas_de_serie(serie, desde, hasta)` (`:67`): una fila `Davis` por minuto cuyo epoch sea entero y esté en
  `[desde, hasta)`; descarta minutos **sin T ni HR** (Raspberry encendida pero sin paquetes de la estación);
  calcula la HA con la presión del sitio (`:83`); marca `datos.fuente = "api"`.
- `Lector` (`:90`) con `cursor`:
  - `sincronizar(sesion, ahora_s)` (`:97`): `fin` = minuto actual cerrado; `inicio` = última hora guardada + 60 s,
    o `fin − 120 días` con la tabla vacía; si hay `cursor`, `inicio = max(inicio, cursor)`. Pide hasta 3 tramos;
    guarda las filas y avanza `cursor = max(cursor, min(hasta, fin − ESPERA_S))` (`:121`): lo vacío de hace más de
    10 min (`ESPERA_S`, `:31`) se cruza **una sola vez**, y lo más reciente se vuelve a pedir por si la Raspberry lo
    guardó tarde. Si la petición lanza error, el cursor no avanza.
  - Solo el tramo más reciente (`hasta == fin`) publica el último punto al panel en vivo (`difusor.publicar`).
- `escuchar(sesiones)` (`:125`): tarea de fondo (arranca en `main.py:100-101` si hay URL). Un fallo se registra
  **una vez** (sin la URL completa del error, solo el tipo de excepción) y se reintenta cada 60 s; registra en
  info cuando se recupera o trae más de 100 minutos.

Existe además el camino antiguo `POST /api/v1/davis` (`servidor/app/rutas/dispositivos.py:29`), con token de
dispositivo, que guarda una fila con la hora de llegada.

---

## 10. CSV unido por minuto: `servidor/app/servicios/minuto.py`

Para la investigación (y la futura red neuronal): **una fila por minuto** con interior + Davis + bitácora del
proceso.

### `COLUMNAS` (`minuto.py:22`) — diccionario de datos en código
Lista de `(columna, unidad, origen, descripción)`. De ella salen **a la vez** el encabezado del CSV (`NOMBRES`,
`:57`) y el diccionario (`diccionario_csv`, `:74`): no se pueden desfasar. Columnas:
`hora_utc`, `hora_oaxaca`, `n_lecturas`; `t1, hr1, ha1, t2, hr2, ha2, t3, hr3, ha3` (TH1 exterior/entrada, TH2
charola inferior, TH3 charola superior); `peso_g`, `i_vent_a`, `vent_frac` (fracción de lecturas con ventilador
encendido), `pulso` (0/1), `estrategia`, `modo`, `corrida_id`, `bloque_id`; calculadas: `dt_sup = t3 − t1`,
`dt_estrat = t3 − t2`, `dha_sup = ha3 − ha1`, `rocio3`, `vpd3`, `margen2`, `margen3`; Davis: `davis_t`, `davis_hr`,
`davis_ha` (calculada con la misma presión que la placa), `davis_rocio`, `davis_vpd` (los dos reportados por la
estación), `davis_solar`, `davis_uv`, `davis_viento`, `davis_rafaga`, `davis_direccion`; y `bitacora`.

`diccionario_csv()` añade una nota con la presión usada (`settings.presion_kpa`).

### Lista blanca de la bitácora
- `EVENTOS_SERVIDOR` (`:60`): `parametros`, `corrida_iniciada`, `corrida_terminada`, `corrida_seca`, `alerta`,
  `alerta_resuelta`, `bloque_intervenido`, `ota_fallida`, `config_invalida`.
- `EVENTOS_PRIVADOS` (`:62`): prefijos `sesion_`, `usuario_`, `2fa_`, `telegram_`, `perfil_`.
- `evento_exportable(tipo, placa)` (`:66`): del servidor, solo la lista blanca; de la placa, solo tipos simples
  (`[a-z0-9_]{1,48}`) que no empiecen con un prefijo privado. Por qué: el CSV se comparte con terceros y **no debe
  llevar datos de personas** (logins, cuentas, 2FA, Telegram).

### Ayudantes
`_num` (`:85`), `_prom` (`:89`), `_resta` (`:93`) y `_seguro` (`:97`): antepone `'` a textos que empiezan con
`= + - @ tab CR` para que una hoja de cálculo no los ejecute como fórmula (**inyección de fórmulas CSV**).

### `_fila_placa(g)` (`:103`)
Con las lecturas de un minuto: promedios de cada campo, `vent_frac`, lo último del minuto para estrategia, modo,
corrida y bloque, las restas, y psicrometría sobre los promedios: `margen2/3 = t − rocío(t, hr)` y, si hay t3 y
hr3, `rocio3` y `vpd3 = es − ea`.

### `filas(sesion, desde, hasta)` (`:125`) — generador asíncrono
1. Carga la Davis del rango en un dict por minuto (`epoch // 60 × 60`), con ráfaga y dirección desde `datos`.
2. Carga la bitácora exportable por minuto (tipos unidos con `; `).
3. Carga los pulsos; `en_pulso(m)` (`:153`) = 1 si algún pulso cubre parte del minuto.
4. Recorre las lecturas por tandas (`yield_per=5000`) agrupando por minuto. Hace un **merge ordenado** con los
   minutos de la Davis: antes de emitir un minuto de placa, emite los minutos solo-Davis anteriores; si coinciden,
   los une en una fila.
5. Al final emite los minutos solo-Davis restantes dentro del rango.

### Rutas de exportación (`servidor/app/rutas/panel.py`)
- `GET /minuto.csv?desde&hasta` (`panel.py:326`): rango por `_rango` (máx. 62 días). Toma un «lugar» de descarga
  (`descargas.ocupar`, `servidor/app/descargas.py:15`, compartido con el CSV de aprendizaje: `MAX_CSV_A_LA_VEZ = 2`,
  un lugar se libera solo tras `MAX_CSV_SEGUNDOS = 30 min`); si no hay, 429 con `Retry-After: 30`. Escribe en un búfer y lo envía cada 64 KiB; si pasan 30 min corta la descarga;
  libera el lugar en el `finally` del generador **y** en una `BackgroundTask` (idempotente), por si el generador
  nunca arranca. Usa una sesión propia de la base (`AsyncSession(db.bind)`). Nombre:
  `solarsys_por_minuto_AAAAMMDD_AAAAMMDD.csv`.
- `GET /minuto/diccionario` (`panel.py:364`): el diccionario como CSV descargable.
- `GET /csv?desde&hasta` o `?corrida_id=` (`panel.py:370`): una fila **por lectura** con `COLUMNAS_CSV` (`:312`):
  hora, hora_estimada, seq, corrida, bloque, modo, estrategia, motivo, versión de parámetros, vent_on y los
  campos de lectura. Tope `MAX_FILAS_CSV = 1 000 000` (~115 días a 10 s). `celda_csv` (`:319`) aplica el mismo
  escape anti-fórmula (`descargas.texto_seguro_csv`). Con `corrida_id` no se aplica el límite de 62 días.

---

## 11. Otras rutas del panel relacionadas (`servidor/app/rutas/panel.py`)

- `GET /estado` (`:53`): placa más reciente (en línea si su último contacto fue hace menos de
  `placa_fuera_de_linea_s = 300` s, `config.py:52`), corrida activa, alertas abiertas de esa placa y de la Davis
  (doc 05), última lectura, hora del servidor.
- `GET /eventos` (`:413`): bitácora; los eventos `sesion_`, `usuario_`, `2fa_` solo los ve un admin y solo si pide
  `seguridad=true` (el `_` se escapa porque en `LIKE` es comodín, `:410`).
- Todas exigen sesión (`LectorDep`); crear/iniciar/terminar corridas exige rol operador (`OperadorDep`).

---

## 12. Fórmulas

Notación: T en °C, HR en %, P en kPa, t en segundos salvo que se diga. Los ejemplos se calcularon con el propio
`psicrometria.py`.

### 12.1 Presión de vapor de saturación (Magnus) — `psicrometria.py:22`

$$e_s(T) = 0.61094 \cdot \exp\!\left(\frac{17.625\,T}{T + 243.04}\right)\quad[\text{kPa}]$$

Ejemplo: T = 30 °C → e_s = **4.2367 kPa**. (45 °C → 9.5904 kPa.)

### 12.2 Presión parcial de vapor — `psicrometria.py:29`

$$e_a = e_s(T)\cdot \frac{\min(\max(HR,0),100)}{100}\quad[\text{kPa}]$$

Ejemplo: 30 °C, 50 % → e_a = 4.2367 × 0.5 = **2.1183 kPa**.

### 12.3 Razón de humedad («humedad absoluta», HA) a 84 kPa — `psicrometria.py:36`

$$W = 621.97\cdot\frac{e_a}{P - e_a}\quad[\text{g de agua / kg de aire seco}],\qquad P = 84\ \text{kPa}$$

`None` si e_a ≥ P. Ejemplo: 30 °C, 50 %, P = 84 kPa → W = 621.97 × 2.1183/(84 − 2.1183) = **16.09 g/kg**. Con
P = 101.325 kPa daría 13.28 g/kg: usar la presión del nivel del mar subestimaría la HA en ~17 % en Oaxaca; por eso
la placa (`PRESION_KPA`) y el servidor (`SOLARSYS_PRESION_KPA`) usan 84 kPa.

### 12.4 Punto de rocío (Magnus invertida, A = 17.625, B = 243.04 °C) — `psicrometria.py:48`

$$\gamma = \ln\!\left(\frac{HR}{100}\right) + \frac{A\,T}{B + T},\qquad T_d = \frac{B\,\gamma}{A - \gamma}\quad[°\text{C}]$$

`None` si HR ≤ 0. Ejemplo: 30 °C, 50 % → **T_d = 18.45 °C**. (25 °C, 90 % → 23.24 °C.)

### 12.5 Déficit de presión de vapor (VPD) — `minuto.py:121`

$$VPD = e_s(T) - e_a\quad[\text{kPa}]$$

Indica cuánta «sed» tiene el aire: a mayor VPD, más rápido evapora el producto. Ejemplo: 30 °C, 50 % →
4.2367 − 2.1183 = **2.118 kPa**. (25 °C, 90 % → 0.316 kPa: aire casi saturado.)

### 12.6 Margen de condensación — `alertas.py:126`, `minuto.py:115`

$$M = T - T_d\quad[°\text{C}]$$

A 0 el agua se condensa sobre el producto. Ejemplo: 30 °C, 50 % → M = 11.55 °C (seguro). 25 °C, 90 % →
M = 1.76 °C < 2 °C → con corrida en curso, dispara la alerta `condensacion` (doc 05).

### 12.7 Densidad del aire seco — `metricas.py:74`

$$\rho = \frac{P\cdot 1000}{R_{aire}\,(T + 273.15)},\qquad R_{aire} = 287.05\ \text{J/(kg·K)}\quad[\text{kg/m}^3]$$

T = media de las charolas en el bloque (40 °C si no hay dato). Ejemplo: 84 kPa, 40 °C → **0.9345 kg/m³**.

### 12.8 Integral por rectángulo izquierdo — `metricas.py:38`

$$\int v\,dt \approx \sum_{i} v(f_i)\cdot\frac{t_{i+1}-t_i}{60}\quad\text{solo si } 0 < t_{i+1}-t_i \le 60\ \text{s}\quad[\text{unidad de } v \cdot \text{min}]$$

### 12.9 Minutos de ventilador encendido — `metricas.py:60`

$$t_{on} = \int \mathbb{1}[\text{vent\_on}]\,dt\quad[\text{min}],\qquad \%_{on} = 100\cdot\frac{t_{on}}{\text{duración}}$$

Ejemplo: 360 lecturas cada 10 s, 90 con el ventilador encendido → 15 min; en un bloque de 60 min → 25 %.

### 12.10 Índice de agua extraída — `metricas.py:61-69`

$$I = \int \big(\overline{HA}_{charolas} - HA_1\big)\cdot \mathbb{1}[\text{vent\_on}]\,dt\quad[\text{g/kg·min}],\qquad \overline{HA}_{charolas} = \tfrac{HA_2 + HA_3}{2}$$

Ejemplo: durante 60 min con el ventilador encendido, las charolas tienen 2 g/kg más que el aire de entrada →
I = 2 × 60 = **120 g/kg·min**.

### 12.11 Agua extraída estimada por el aire — `metricas.py:75`

$$m_{agua} = I \cdot \frac{Q}{60}\cdot \rho\quad[\text{g}]$$

con Q el caudal en m³/h (Q/60 en m³/min). Unidades: (g/kg·min) × (m³/min) × (kg/m³) → g. Ejemplo: I = 120,
Q = 100 m³/h, ρ = 0.9345 → 120 × 1.667 × 0.9345 = **186.9 g**. Solo si la corrida trae `caudal_m3_h`.

### 12.12 Energía solar del bloque — `metricas.py:84-87`

$$E_{bloque} = \sum_i \max(G_i, 0)\cdot\frac{60}{3600}\quad[\text{Wh/m}^2]$$

Cada fila de la Davis es el promedio de un minuto. Es el mismo método que la energía por día. Ejemplo: bloque de
60 min con G = 800 W/m² constante → 60 filas × 800 × 60/3600 = **800 Wh/m²**.

### 12.13 Energía solar por día — `energia.py:22`

$$E_{día} = \frac{\sum_i \max(G_i, 0)\cdot 60}{3\,600\,000}\quad[\text{kWh/m}^2],\qquad \text{cobertura} = \min\!\left(1, \frac{n\cdot 60}{s_{transcurridos}}\right)$$

Ejemplo: 720 minutos con dato y G medio de 500 W/m² → 500 × 720 × 60/3.6·10⁶ = **6.0 kWh/m²**, cobertura 0.5 para
un día completo (720 de 1 440 minutos). Para el colector: E_colector = E_día × A.

### 12.14 Pérdida de peso y normalización — `metricas.py:77-79`, `:98`, `:169-179`

$$\Delta m = m_0 - m_1\ [\text{g}],\quad \%\Delta m = 100\cdot\frac{\Delta m}{m_{inicial}},\quad \frac{\Delta m}{E} = \frac{\Delta m}{E_{Wh/m^2}/1000}\ [\text{g por kWh/m}^2]$$

Ejemplo: un bloque pierde 120 g de 1 000 g → 12 %; con 786.7 Wh/m² → 120/0.7867 = **152.5 g por kWh/m²**. En los
totales m₀ y m₁ son **medianas** de las 5 primeras y 5 últimas lecturas (`peso_extremos`, `:149`); en el bloque,
primer y último peso crudos.

### 12.15 Tasas por hora de bloque — `metricas.py:128`

$$x_{/h} = \frac{x}{\text{duración\_min}/60}$$

Ejemplo: 6 pulsos en un bloque de 30 min → 12 pulsos/h.

### 12.16 Diferencia contra el testigo — `metricas.py:187`

$$\Delta\% = 100\cdot\frac{v - v_{testigo}}{v_{testigo}}\quad(\text{solo si } v_{testigo} > 0)$$

Ejemplo: estrategia «humedad» 180 g por kWh/m², testigo 150 → **+20.0 %**.

### 12.17 Mediana por tramo — `metricas.py:231-232`, `corridas.py:112`

$$\tilde{m}_k = \text{mediana}\{m_i : \lfloor t_i/\text{paso}\rfloor = k\},\qquad \tilde{t}_k = \text{mediana}\{t_i\}$$

Ejemplo: pesos de un tramo [500, 498, **1 500** (pico), 497, 499] → mediana **499 g**; el promedio habría dado
698.8 g.

### 12.18 Pendiente por mínimos cuadrados y velocidad de secado — `metricas.py:212`, `:237`

$$m = \frac{\sum (x_i-\bar x)(y_i-\bar y)}{\sum (x_i-\bar x)^2}\ [\text{g/s}],\qquad v = -m\cdot 3600\ [\text{g/h}]$$

con los tramos a ±3 pasos (mínimo 4 puntos). Ejemplo: x = 0, 600, 1 200, 1 800 s; y = 1 000, 990, 981, 970 g →
m = −0.0165 g/s → **v = 59.4 g/h**.

Velocidad media: $v_{media} = (m_0 - m_N)/((t_N - t_0)/3600)$. Ejemplo: 1 000 → 700 g en 5 h → 60 g/h.

### 12.19 Caída de temperatura por pulso — `metricas.py:91-95`

$$\Delta T_{pulso} = T_3(\text{inicio del pulso}) - \min T_3(\text{durante el pulso})$$

Ejemplo: 52.0 °C al empezar, mínimo 49.5 °C → 2.5 °C. Se promedia sobre los pulsos del bloque.

### 12.20 Correlación de Pearson, pendiente y desfase — `correlacion.py:34`

$$r = \frac{S_{xy}}{\sqrt{S_{xx}S_{yy}}},\quad b = \frac{S_{xy}}{S_{xx}},\quad \text{desfase} = \bar y - \bar x$$

Ejemplo (T Davis → T1): x = 20, 25, 30, 28 °C; y = 21.5, 26.0, 31.5, 29.0 °C → r = **0.998**, b = 0.987,
desfase = **+1.25 °C** (el TH1 lee en promedio 1.25 °C más que la Davis).

### 12.21 Diferencias interior − exterior — `correlacion.py:90-92`, `minuto.py:110-112`

$$d_T = T_{int} - T_1,\quad d_{HA} = HA_{int} - HA_1,\quad dt_{sup} = t_3 - t_1,\quad dt_{estrat} = t_3 - t_2,\quad dha_{sup} = ha_3 - ha_1$$

### 12.22 Reducción de puntos — `series.py:26`

$$\text{paso} = \max\!\left(1, \left\lfloor\frac{t_{hasta}-t_{desde}}{\text{puntos}}\right\rfloor\right),\quad \text{punto}_k = \text{promedio del intervalo } k,\ \text{hora} = t_{desde} + k\,\text{paso} + \text{paso}/2$$

Ejemplo: 6 h (21 600 s) con 1 500 puntos → intervalos de 14 s.

### 12.23 Rejilla y curva comparada — `comparar.py:21`, `:57`

$$\text{paso} = \max(300, \lceil D/300\rceil),\quad n = \lceil D/\text{paso}\rceil,\quad \%_k = 100\cdot\frac{\overline{m}_k}{m_0}$$

Ejemplo: corrida de 3 días → paso 864 s, 300 tramos; un tramo con peso medio 850 g y m₀ = 1 000 g → 85 %.

### 12.24 Condición «ya está seco» — `corridas.py:146`

$$\tilde m_{inicio} - \tilde m_{ahora} \ge 5\ \text{g}\quad\wedge\quad \tilde m_{hace\,45\,min} - \tilde m_{ahora} \le 5\ \text{g}$$

con medianas de 5 lecturas. Pérdida informada: $100\cdot(\tilde m_{inicio} - \tilde m_{ahora})/\tilde m_{inicio}$.

---

## 13. Cómo se prueba

Pruebas en `servidor/tests/` (ejecutadas al escribir este documento: las 10 suites del área pasan, 125 pruebas):

| Archivo | Qué verifica |
|---|---|
| `test_corridas.py` | Iniciar genera los bloques y el horario para la placa; una sola corrida activa; terminar recorta y sube la versión del horario; validaciones del plan; resumen con métricas; CSV de corrida; `charolas()` promedia y tolera un sensor caído. |
| `test_reporte.py` | `peso_extremos` usa la mediana de las puntas (y con pocas lecturas); `totales` de corrida terminada, activa (cuenta hasta ahora), sin báscula/Davis/masa y en borrador; `vs_testigo` (normal, sin testigo, base negativa); totales ignoran lecturas fuera de bloque; una sola lectura de peso. |
| `test_secado.py` | Pérdida constante → velocidad constante; un pico de la báscula no mueve la curva; huecos y pocos datos dan `None`; `paso_curva` según duración; el resumen trae la curva con `curva=true`. |
| `test_comparar.py` | Rejilla de 5 min y tope de 300 puntos; dos corridas de distinta duración; sin báscula la curva queda vacía; lecturas fuera de bloque no alargan la curva; topes y errores de la ruta; corrida activa y lecturas antes del inicio; peso inicial cero no divide; corrida larga. |
| `test_correlacion.py` | `relacion()` básica; `paso_para` según rango; la ruta alinea por tramos; promedio de charolas y validación del sensor; cupo de 2 cálculos (429). |
| `test_energia.py` | Energía por día en hora de Oaxaca; día sin datos sale vacío; ruta `/energia`. |
| `test_minuto.py` | Une placa, Davis y bitácora por minuto; rango vacío y rango largo (> 62 días); el diccionario cubre cada columna; la bitácora solo trae eventos del proceso; la placa no puede fabricar eventos de perfil. |
| `test_davis_lector.py` | Convierte la serie en filas; ignora minutos fuera de rango y basura; rellena y luego solo trae lo nuevo; un hueco largo se cruza una vez; si falla la red no avanza el cursor; la URL debe ser http(s). |
| `test_telegram.py` | (parte de este documento) `revisar_secado`: avisa una vez cuando el peso deja de bajar; no avisa si sigue bajando o nunca bajó; no avisa sin datos recientes ni en corrida corta; el fin por horario queda en la bitácora. |

Comando: `cd servidor && ../.venv/bin/python -m pytest tests/test_corridas.py tests/test_reporte.py …`

---

## 14. Límites y riesgos conocidos

1. **Dos métodos de energía** (corregido, `461bb03`). Bloque y día suman G × 60 s por minuto y recortan G negativos;
   el bloque es `[inicio, fin)` y ya cuenta su último minuto.
2. **Tasas «por hora» de un bloque en curso.** `_agregar` divide entre la duración **planeada** del bloque
   (`metricas.py:128`), no la transcurrida: mientras el bloque corre, las tasas salen bajas.
3. **`delta_ha_media` usa solo TH3** (`metricas.py:105`) mientras el índice usa el promedio TH2/TH3: dos criterios
   distintos en el mismo resumen.
4. **El «tiempo de recuperación» tras un pulso** (corregido): `recuperacion_min_media` y
   `pulsos_sin_recuperacion` en `resumen_bloque` (definición en la sección 4).
5. **Pérdida del bloque con extremos crudos** (`metricas.py:77`): un pico de báscula en la primera o última lectura
   del bloque mueve el resultado (los totales sí usan medianas).
6. **Costo del resumen** (corregido): eran 3 consultas por bloque (hasta 48 bloques → ~144); ahora son 3 por
   corrida, con solo las columnas que usan las métricas. Las lecturas de toda la corrida quedan en memoria a la vez.
7. **CSV por minuto y pulsos**: `en_pulso` recorre todos los pulsos para cada minuto (`minuto.py:153`): con 62 días
   (89 280 minutos) y miles de pulsos son cientos de millones de comparaciones en Python; puede tardar mucho y
   chocar con el corte de 30 min.
8. **Lector Davis y minutos tardíos** (corregido, `461bb03`): el cursor solo cruza lo vacío de hace más de 10 min
   (`davis.py:31`, `:121`); un minuto que llega tarde se vuelve a pedir.
9. **Davis sin llave única por hora**: la tabla no impide filas repetidas del mismo minuto si conviven el lector y el
   puente `POST /davis`; y como el lector arranca desde `max(Davis.hora)`, una fila del puente con la hora actual
   haría saltar el relleno.
10. **Una corrida activa a la vez** y **un solo proceso**: los cupos de CSV y de correlación son variables en memoria
    (`panel.py:87`, `:284`); con varios procesos dejarían de ser globales.
11. **Carrera en `terminar`** (corregido, `461bb03`): `terminar` lee la corrida con `FOR UPDATE` (`corridas.py:76`) y
    `actualizar_estados` usa `UPDATE … WHERE estado='activa'`; no quedan dos `corrida_terminada`.
12. **«Desfase» no es retraso**: la correlación no calcula un retraso temporal entre TH1 y la Davis (p. ej. por
    correlación cruzada); solo la diferencia media de nivel.
13. **Psicrometría a presión fija**: 84 kPa constante; no corrige por la variación diaria de la presión atmosférica
    (la Davis no la manda en `COLUMNAS`).
14. **Tope por etapa y firmware** (revisión del 5-12). El aprendizaje juzga cada bloque con el tope de su etapa aunque
    la placa tenga un firmware anterior a la 1.6.0 (que ventila con el tope inicial): la fruta se oscurece igual. Las
    corridas viejas se juzgan con el tope de hoy; una corrida terminada no guarda otro (los topes de una corrida en
    marcha no se pueden editar, solo los de un borrador).
15. **Constantes del peso iguales a las de la placa** (`tope_fruta.py:23-37`): `PESO_MAX_G`, `SUBE_REF` y las demás
    las lee una prueba directo de `ciclo.py` y exige que coincidan. Si cambian en el firmware, hay que cambiarlas
    aquí; el servidor no puede saberlo.

---

## 15. Preguntas que te pueden hacer

1. **¿Por qué la placa rota los bloques y no el servidor?** Porque así una caída de internet no rompe la
   alternancia: la placa recibe el horario completo al iniciar y lo sigue con su reloj; las lecturas suben después
   con su `bloque_id`.
2. **¿Cómo evitan dos corridas activas?** Con un índice único parcial en la base (`uq_corrida_activa`) y un cambio de
   estado condicional (`UPDATE … WHERE estado='borrador'`); la segunda petición recibe 409.
3. **¿Qué es la «humedad absoluta» que reportan?** La razón de humedad: gramos de vapor por kilogramo de aire seco,
   calculada con Magnus a la presión del sitio (84 kPa).
4. **¿Por qué 84 kPa y no 101.3?** Oaxaca está a ~1 550 m; con la presión del mar la HA saldría ~17 % más baja y la
   densidad del aire ~20 % más alta.
5. **¿Cómo comparan estrategias justamente si el sol cambia?** Normalizando la pérdida de peso por la energía solar
   del bloque (g por kWh/m², de la Davis), alternando bloques con un testigo y expresando cada estrategia en % contra
   el testigo.
6. **¿Qué pasa si alguien da un pulso manual durante un bloque?** El bloque se marca `intervenido` y se excluye de
   los promedios por estrategia.
7. **¿El índice de agua extraída es una masa?** No: es un índice relativo en g/kg·min. Solo con el caudal del
   ventilador se convierte a gramos (índice × Q/60 × ρ).
8. **¿Por qué usan medianas para el peso?** La celda de carga da picos (alguien toca la charola); la mediana de 5
   lecturas o de un tramo no se mueve con un pico, el promedio sí.
9. **¿Cómo calculan la velocidad de secado?** Tramos de 10 min (30 min si la corrida dura más de 2 días), mediana por
   tramo, y la pendiente por mínimos cuadrados de los tramos a ±30 min; v = −pendiente × 3600 en g/h.
10. **¿Qué pasa con los huecos de datos?** No se inventan: la integral ignora intervalos > 60 s, la curva deja el
    tramo vacío, la energía diaria reporta la cobertura.
11. **¿Cómo saben que ya está seco?** Si tras haber perdido ≥ 5 g el peso lleva 45 min sin bajar más de 5 g (con
    medianas y la báscula cubriendo la ventana), se anota `corrida_seca` una vez y se avisa por Telegram.
12. **¿El CSV puede filtrar datos personales?** No: la bitácora del CSV usa una lista blanca de eventos del proceso y
    descarta prefijos de sesiones, usuarios, 2FA, Telegram y perfil; además escapa textos que parecerían fórmulas.
13. **¿Cómo llegan los datos de la Davis?** El servidor pide cada minuto a la Raspberry (por Tailscale) los minutos
    cerrados; con la tabla vacía rellena 120 días, 6 días por vuelta; un corte de la Raspberry se cruza una vez.
14. **¿Qué significa r y el desfase en la correlación?** r mide qué tanto se mueven juntas dos series (1 = igual);
    la pendiente cuánto cambia y por unidad de x; el desfase es la diferencia promedio de nivel (sesgo), no un
    retraso.
15. **¿Por qué limitan los rangos a 62 días y las descargas a 2?** Para que un cálculo o una descarga no acapare la
    base ni la memoria del único proceso del servidor.
