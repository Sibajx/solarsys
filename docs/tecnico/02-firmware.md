# 02 · Firmware de la placa (ESP32-S3)

**En una frase.** El firmware es el programa en MicroPython que corre en la placa Waveshare ESP32-S3-Relay-6CH
junto al secador: cada 10 s lee los sensores CWT-TH por Modbus RS-485, calcula la humedad absoluta, decide con una
estrategia si hay que dar un pulso de aire, pasa esa decisión por unos límites de seguridad que nadie puede saltar,
acciona el relé del ventilador, guarda la lectura en la memoria flash y la manda por HTTPS a Solarsys, de donde
recibe a cambio parámetros, horario de corrida, comandos y actualizaciones (OTA).

**Dónde vive.**

- `firmware_micropython/` — placa principal (Relay-6CH). Todo lo que se explica aquí, salvo `config.py`
  (no se abre; se usa `config.ejemplo.py` y `config_reporte.py`). `bin/` trae la imagen de MicroPython
  (`ESP32_GENERIC_S3-20260824-v1.29.0.bin`) y `certs/` las 4 raíces TLS en DER.
- `firmware_pico/` — segunda placa ESP32-S3-Pico (opcional desde el 22-11-2026): báscula HX711 y corriente del
  ventilador. La báscula también puede ir directo a la Relay-6CH (`bascula.py`, `hx711.py`; ver 2.20).
- `herramientas_pc/` — utilidades de PC relacionadas con la placa: `placa_simulada.py`, `nuevo_token.py`,
  `firmar_ota.py`, `configurar_sensor.py`, `preparar_certificados.sh`, `cargar_placa.sh` y, del camino MQTT
  antiguo, `registro_mqtt.py`.
- `tests/firmware/` — 128 pruebas con pytest que corren el código «puro» del firmware en la PC
  (todas pasan: `.venv/bin/python -m pytest tests/firmware`).
- Diseño de referencia: `docs/superpowers/specs/2026-11-19-control-pulsos-design.md`, secciones 7 (firmware) y 8
  (contrato de la API). En los comentarios del código aparece como «diseño 7.2», «diseño 7.5», etc.

**Términos que conviene tener claros desde el inicio**

| Término | Qué significa aquí |
|---|---|
| MicroPython | Python reducido para microcontroladores. Sin `requests` con verificación TLS, sin `hmac` garantizado, ~224 KB de RAM libre en esta placa (diseño §3). |
| Modbus RTU / RS-485 | Protocolo serie maestro-esclavo: la placa pregunta («dame los registros 0 y 1 del esclavo 3») y el sensor contesta. RS-485 es el cable de 2 hilos (A/B) que comparten todos los sensores. |
| Humedad absoluta (HA, razón de humedad) | Gramos de vapor de agua por kilogramo de aire seco (g/kg). A diferencia de la HR, no cambia al calentar el aire, por eso sirve para comparar el aire de dentro con el de fuera. |
| Pulso | Un intervalo con el ventilador encendido. Se registra con inicio, fin, motivo y parámetros usados. |
| Estrategia | Regla que decide cuándo empezar/terminar pulsos: `testigo`, `tiempo`, `humedad`, `exploracion`, `manual`. |
| Corrida / bloque | Un experimento con horario: una lista de bloques (inicio, fin, estrategia, valores) que la placa rota sola según la hora. |
| `seq` | Número de secuencia de cada lectura. Nunca retrocede; con él el servidor guarda sin duplicar (idempotencia). |
| Watchdog (WDT) | Temporizador de hardware que reinicia la placa si el programa deja de «alimentarlo» 60 s. |
| OTA | Over-the-air: actualizar el firmware a distancia, descargando archivos desde el servidor. |
| HMAC-SHA256 | Firma con clave secreta compartida. Solo quien tiene la clave puede producir una firma que la placa acepte. |
| littlefs | Sistema de archivos de la flash del ESP32; `rename` reemplaza el destino de forma atómica (no queda a medias). |

---

## 1. Mapa del área

### 1.1 Placa principal — `firmware_micropython/`

| Archivo | Responsabilidad | Líneas | ¿Toca hardware? |
|---|---|---|---|
| `boot.py` | Primer archivo que ejecuta MicroPython: elige la carpeta de la versión OTA activa. No se actualiza por OTA. | 13 | No (FS) |
| `main.py` | Lanza `secador.principal()` (modo `solarsys`) o `monitoreo_mqtt` (modo `mqtt`); ante error, reinicia. No se actualiza por OTA. | 30 | Sí |
| `secador.py` | La aplicación: arma todas las piezas, bucle de 10 s, Wi-Fi, envío, comandos externos, OTA, reinicio diario, temporizador de corte. | 362 | Sí |
| `ciclo.py` | Un paso del control: lecturas → HA → estrategia → seguridad → decisión y registro. Puro. | 113 | No |
| `control.py` | Las 5 estrategias de pulsos y la memoria del pulso en curso. Puro. | 175 | No |
| `seguridad.py` | Límites infranqueables: duración máxima de pulso, minutos por hora, edad de comandos. Puro. | 117 | No |
| `estado_placa.py` | Modo (`libre`/`corrida`/`detenido`), estrategia libre, parámetros, horario; persistencia JSON. Puro. | 167 | No |
| `psicrometria.py` | Fórmulas de Magnus: presión de saturación, presión de vapor, HA, punto de rocío. Puro; también lo usa el servidor. | 56 | No |
| `protocolo.py` | Contrato placa↔servidor: arma el cuerpo de cada envío y aplica la respuesta. Puro (con archivos). | 170 | No |
| `buffer.py` | Cola persistente de lecturas en la flash (JSON por línea) y contador de `seq` que nunca retrocede. | 242 | FS |
| `enlace.py` | Cliente HTTP/HTTPS mínimo con verificación del certificado, token Bearer y encabezados de Cloudflare Access. | 216 | Red |
| `ota.py` | Descarga firmada, verificación de hashes, cambio de versión y regreso automático. | 193 | FS/red |
| `reloj.py` | Hora UTC válida solo tras NTP o tras la hora del servidor; hora local. | 53 | RTC |
| `sensores.py` | Lectura de los CWT-TH con reintentos y «fuera de línea». | 55 | Vía Modbus |
| `modbus_rtu.py` | Maestro Modbus RTU mínimo (funciones 0x03 y 0x06, CRC-16). | 123 | UART |
| `actuador.py` | Relé del ventilador; arranca apagado. | 15 | GPIO |
| `pico_link.py` | Recibe peso y corriente de la Pico por UART; le manda tara y calibración. | 48 | UART |
| `config_reporte.py` | Lista blanca de valores de `config.py` que se reportan al servidor (sin secretos). | 64 | No |
| `config.ejemplo.py` | Plantilla de `config.py` (pines, sensores, tiempos, red, límites, OTA, MQTT). | 91 | — |
| `herramienta_sensores.py` | Utilidad de consola (REPL) para configurar sensores desde la propia placa. | 92 | UART |
| `monitoreo_mqtt.py` | Programa anterior (etapas 5–7): solo monitoreo por MQTT, multi-red. | 297 | Sí |
| `respaldo.py` | Cola en flash del camino MQTT (archivos CSV con «época» del reloj). | 158 | FS |

### 1.2 Placa auxiliar — `firmware_pico/`

| Archivo | Responsabilidad | Líneas |
|---|---|---|
| `main.py` | Cada 5 s manda `{"peso_g","i_vent_a","ok"}` por UART; atiende `tara` y `calibrar`. | 92 |
| `hx711.py`, `ordenes.py` | Viven en `firmware_micropython/` y se comparten (ver 2.20). | — |
| `config.ejemplo.py` | Pines del HX711, del ADC de corriente, sensibilidad y UART. | 17 |

### 1.3 Herramientas de PC relacionadas

| Archivo | Para qué | Líneas |
|---|---|---|
| `herramientas_pc/placa_simulada.py` | Corre el mismo núcleo (`ciclo`, `estado_placa`, `seguridad`, `protocolo`) con un modelo térmico y habla con la API. | 199 |
| `herramientas_pc/nuevo_token.py` | Genera el token de un dispositivo y la entrada con su SHA-256 para el servidor. | 22 |
| `herramientas_pc/firmar_ota.py` | Crea la clave OTA o firma la carpeta de una versión (`firma.txt`). | 64 |
| `herramientas_pc/preparar_ota.sh` | Arma una versión OTA desde un commit, la compila, la firma y le pone su `notas.txt`. | 47 |
| `herramientas_pc/notas_version.py` | Saca de `firmware_micropython/CAMBIOS.md` la sección de una versión. | 47 |
| `firmware_micropython/CAMBIOS.md` | Qué trae cada versión del firmware, en palabras simples (una sección por versión, de la más nueva a la más vieja). | 35 |
| `herramientas_pc/configurar_sensor.py` | Configura sensores con un adaptador USB-RS485 (buscar, volcar, leer, cambiar ID, comparar). | 133 |
| `herramientas_pc/preparar_certificados.sh` | Copia en DER las raíces ISRG X1/X2 y GTS R1/R4 del sistema a `firmware_micropython/certs/`. | 16 |
| `herramientas_pc/cargar_placa.sh` | Copia todo el firmware a la placa con `mpremote` y la reinicia. | 46 |
| `herramientas_pc/registro_mqtt.py` | (Camino MQTT antiguo) guarda en CSV todo lo que llega a `secador/#`. | 109 |

### 1.4 Flujo principal (vida de la placa)

```mermaid
flowchart TD
    A[Encendido / reinicio<br/>relé abierto por hardware] --> B[boot.py<br/>ota.elegir_al_arrancar]
    B -->|carpeta /v/versión o base| C[main.py<br/>lee config.MODO]
    C -->|mqtt| M[monitoreo_mqtt.py<br/>camino antiguo]
    C -->|solarsys| D[secador.Aplicacion.__init__<br/>UART, sensores, relé APAGADO,<br/>estado.json, uso.txt, buffer, seq, Enlace]
    D --> E[correr: WDT 60 s, Wi-Fi hasta 8 s, NTP]
    E --> F{{Bucle cada 10 s}}
    F --> G[sensores.leer + pico.actualizar]
    G --> H[ciclo.paso:<br/>HA → estrategia → seguridad]
    H --> I[ventilador.poner + temporizador de corte]
    I --> J[protocolo.registrar → buffer en flash<br/>guardar estado.json y uso.txt]
    J --> K{¿toca enviar?}
    K -->|sí y hay Wi-Fi| L[enlace.post_json /placa/telemetria]
    L -->|respuesta| N[ajustar hora, confirmar buffer,<br/>parámetros, horario, comandos]
    L -->|falla| F
    N --> O{¿OTA pendiente / reiniciar / reinicio diario?}
    K -->|no| O
    O -->|no| P[dormir el resto de 10 s<br/>alimentando el WDT] --> F
    O -->|OTA| Q[ota.descargar → version.json pendiente] --> R[apagar relé, avisar, guardar, machine.reset] --> A
    O -->|reinicio| R
```

---

## 2. Análisis bloque a bloque

El orden sigue la vida de la placa: arranque → configuración → bucle → piezas del ciclo (sensores, psicrometría,
estrategias, seguridad, estado) → persistencia y protocolo → red → OTA → Pico → camino MQTT → herramientas.

### 2.1 `boot.py` — elegir la versión antes de arrancar

`firmware_micropython/boot.py:1-13`. MicroPython ejecuta `boot.py` y luego `main.py`. Aquí:

1. Importa `ota` (el de la raíz de la flash, la versión «base») y llama `ota.elegir_al_arrancar()` (`boot.py:7`).
2. Si devuelve una carpeta (p. ej. `/v/1.2.0`), la pone **primera** en `sys.path` (`boot.py:9`): desde ese momento
   `import secador`, `import control`, etc. cargan los archivos de esa carpeta si existen, y si no, los de la raíz.
3. Borra `ota` de `sys.modules` (`boot.py:11`) para que la versión elegida cargue **su propio** `ota.py` más tarde.
4. Cualquier excepción se traga y se arranca la versión base (`boot.py:12-13`).

**Por qué así.** `boot.py` no se actualiza por OTA (`ota.py:31`) y debe «no fallar nunca» (`boot.py:2`): si una
versión nueva rompe algo, el arranque y la capacidad de volver atrás siguen en código que nunca cambia a distancia.

**Caso borde.** Una versión OTA solo trae los archivos que cambiaron; los demás se siguen tomando de la raíz. Así
conviven módulos de dos versiones (ver «Límites»).

### 2.2 `main.py` — elegir el programa

`firmware_micropython/main.py:1-30`.

- Lee `config.MODO` (por omisión `"solarsys"`, también si `config.py` no existe: `main.py:12-16`).
- `"mqtt"` → `import monitoreo_mqtt`, que corre al importarse (`main.py:18-19`).
- Otro valor → `secador.principal()` (`main.py:21-23`). `KeyboardInterrupt` (Ctrl+C) solo imprime; cualquier otra
  excepción imprime la traza, espera 5 s y hace `machine.reset()` (`main.py:26-30`).
- Tampoco se actualiza por OTA.

**Por qué reiniciar.** Un error inesperado no debe dejar la placa colgada: tras el reinicio el relé arranca abierto
(apagado), se restaura el modo desde la flash y el control sigue.

### 2.3 `config.ejemplo.py` — la configuración (y por qué no viene de la web)

`firmware_micropython/config.ejemplo.py:1-91`. Es la plantilla de `config.py`, que vive solo en la placa y en la PC
del operador (lleva la clave del Wi-Fi, el token de la placa, el secreto de Access y la clave OTA; **nunca** viaja
por OTA: `ota.py:31`, servidor `servicios/ota.py:19`).

| Grupo | Constantes (valor de ejemplo) | Razón / comentario |
|---|---|---|
| Bus RS-485 | `UART_ID=1`, `PIN_TX=17`, `PIN_RX=18`, `PIN_DE=None`, `BAUDIOS=4800`, `TIMEOUT_MS=300` (`:5-11`) | La placa Waveshare controla la dirección del transceptor sola (sin pin DE). 4800 8N1 es el valor de fábrica del sensor. |
| Sensores | `SENSORES=[("TH1",1,"exterior / entrada de aire"),("TH2",2,"charola inferior"),("TH3",3,"charola superior")]`; TH4 (salida de aire) comentado (`:15-20`) | Tupla (nombre, dirección Modbus, posición). TH1 es **siempre** el aire exterior de referencia (`control.py:7`). |
| Mapa de registros | `REG_INICIO=0x0000`, `REG_CANTIDAD=2`, `IDX_HUMEDAD=0`, `IDX_TEMPERATURA=1`, `ESCALA=10` (`:24-28`) | Verificado con el manual CWT-THxxS V1.0: HR = reg0/10, T = int16(reg1)/10 (resolución 0,1). |
| Tiempos | `PERIODO_CONSULTA_S=10`, `PERIODO_PUBLICACION_S=30` (MQTT), `REINTENTOS=2`, `CICLOS_FUERA_LINEA=3`, `WATCHDOG_ACTIVO=True` (`:31-35`) | Del plan de actividades §13. En desarrollo se pone el WDT en False para poder parar con Ctrl+C. |
| Programa | `MODO="solarsys"` (`:39`) | `"mqtt"` arranca el monitoreo antiguo. |
| Red y servidor | `ENVIO_ACTIVO=True`, `WIFI_SSID`, `WIFI_CLAVE`, `SERVIDOR_URL="https://<dominio-del-panel>/api/v1"`, `TOKEN_PLACA`, `CF_ACCESS_CLIENT_ID/SECRET=None`, `PERIODO_ENVIO_S=10`, `MAX_LOTE=30`, `MAX_BUFFER=4000` (`:43-55`) | Hay una alternativa comentada por la red local del secador (el firewall del sitio bloquea el dominio). 4000 lecturas × 10 s ≈ 11 h sin internet. |
| OTA | `OTA_CLAVE=None` (`:60`) | Con `None` la placa rechaza toda OTA. |
| Pico | `PIN_PICO_TX=None`, `PIN_PICO_RX=None`, `I_MIN_VENTILADOR_A=0.05` (`:63-65`) | Sin pines, la Pico se considera ausente. Por debajo de 0,05 A con el relé cerrado → alarma. |
| Control | `PRESION_KPA=84.0` (`:68`), `PIN_RELE_VENTILADOR=1`, `RELE_ACTIVO_ALTO=True` (`:69-70`) | 84 kPa = presión media en FASBIT-UABJO, Oaxaca (~1 550 m). El GPIO del CH1 está marcado «VERIFICAR». |
| Seguridad | `LIMITE_PULSO_S=600`, `MAX_MIN_ENCENDIDO_POR_HORA=20`, `MAX_EDAD_CMD_S=120`, `HORA_REINICIO_DIARIO=3`, `ZONA_HORARIA_H=-6` (`:73-77`) | «NO se cambian desde la web»: solo con un firmware nuevo (decisión de diseño §7.4). |
| MQTT | `MQTT_ACTIVO`, `REDES`, `MQTT_PUERTO=1883`, `MQTT_CLIENTE`, `MQTT_PREFIJO="secador"`, `RESPALDO_ACTIVO`, `RESPALDO_PERIODO_S=60`, `RESPALDO_MAX_REGISTROS=30000`, `NTP_SERVIDOR` (`:80-91`) | Solo para el modo `mqtt`. |

`secador.py` lee los opcionales con `_cfg(nombre, defecto)` (`secador.py:36-37`), así un `config.py` viejo sin una
constante nueva sigue funcionando (p. ej. `MAX_LOTE` → 30, `MAX_BUFFER` → 4000, `PERIODO_ENVIO_S` → 10).

### 2.4 `secador.py` — la aplicación

#### Constantes (`secador.py:26-33`)

| Constante | Valor | Para qué |
|---|---|---|
| `FW_VERSION` | `"1.6.0"` | Versión que se reporta en cada envío y en el evento `arranque`. Es fija en el código; `preparar_ota.sh` exige que coincida con la versión OTA. |
| `RUTA_ESTADO` | `/estado.json` | Estado de la placa (modo, horario…), sobrevive reinicios. |
| `RUTA_BUFFER` | `/datos/pendientes.jsonl` | Cola de lecturas por enviar. |
| `RUTA_SEQ` | `/datos/seq.txt` | Tope reservado del contador `seq`. |
| `RUTA_COMANDOS` | `/datos/comandos.json` | Ids de comandos ya ejecutados y resultados por confirmar (se guarda antes de reiniciar). |
| `RUTA_USO` | `/datos/uso.txt` | Segundos encendido en la última hora, para que el tope horario sobreviva un reinicio. |
| `SEG_SIN_CORRIENTE_ALARMA` | 30 s | Tiempo con relé cerrado y corriente < `I_MIN_VENTILADOR_A` antes de la alarma. |
| `MARGEN_CORTE_S` | 15 s | El temporizador de hardware corta 15 s después del límite de software. |

#### Ayudantes de archivos (`secador.py:40-69`)

- `_leer_texto(ruta)`: devuelve el contenido o `None` si no existe.
- `_guardar_texto(ruta, texto)`: escribe en `ruta.tmp` y hace `os.rename` (atómico en littlefs: nunca queda sin
  archivo). Un `OSError` solo se imprime.
- `_certificados()`: lee todos los `*.der` de `/certs`, **ordenados por nombre**, como lista de bytes. Con los
  archivos actuales el orden es `gts_root_r1`, `gts_root_r4`, `isrg_root_x1`, `isrg_root_x2`.

#### `Wifi` (`secador.py:72-98`)

- Activa la interfaz estación (`STA_IF`).
- `asegurar(esperar_ms=0)`: si ya hay conexión → `True`. Si no y no está «conectando», llama `connect(SSID, clave)`.
  Espera hasta `esperar_ms` (solo al arrancar se usan 8 000 ms, `secador.py:256`); en el bucle espera 0 ms: **el control
  no se frena por el Wi-Fi**.
- `rssi()`: potencia de la señal en dBm o `None`.

#### `Aplicacion.__init__` — el arranque (`secador.py:102-161`)

Pasos en orden:

1. Crea `/datos` si falta (`:103-107`).
2. `Reloj()` (todavía sin hora válida).
3. UART1 a `BAUDIOS` 8N1, pin DE opcional, `MaestroModbus` y `Sensores` (`:109-113`).
4. `Ventilador(PIN_RELE_VENTILADOR, RELE_ACTIVO_ALTO)` — **arranca apagado** (`:115-116`).
5. UART2 a 115 200 baudios para la Pico si hay `PIN_PICO_TX`; si no, `PicoLink(None)` (`:118-120`).
6. Restaura `EstadoPlaca` desde `/estado.json` (cualquier error → estado inicial seguro) y guarda su JSON para
   comparar después y solo escribir cuando cambie (`:122-123`).
7. `Limites(LIMITE_PULSO_S, MAX_MIN_ENCENDIDO_POR_HORA, MAX_EDAD_CMD_S)` (`:124`).
8. Siembra `random` con 4 bytes de `os.urandom` (`:125-130`) — la estrategia `exploracion` sortea con él.
9. Reloj monótono propio `_mono_ms` (`:132-133`), ver `_mono_s` abajo.
10. `Seguridad(limites)` y `sembrar(uso.txt, 0)`: lo que estuvo encendido en la última hora antes del reinicio
    **cuenta** contra el tope por hora (`:134-135`).
11. `Ciclo(estado, seguridad, PRESION_KPA, random)` (`:137`).
12. `Protocolo` con `Buffer(RUTA_BUFFER, MAX_BUFFER)`, `FW_VERSION`, `max_lote=MAX_LOTE`, `ContadorSeq(RUTA_SEQ)` y
    `ruta_comandos` (`:138-140`).
13. `proto.arranque = random.getrandbits(30)`: identificador al azar de este arranque, para saber si una lectura sin
    hora es de este mismo arranque (`:141`).
14. `proto.config = config_reporte.reporte(C)`: la configuración no secreta se manda en cada envío hasta que el servidor
    confirme (`:143`).
15. `machine.Timer(0)` para el corte de hardware (o `None` si falla) (`:144-147`).
16. `Enlace(SERVIDOR_URL, TOKEN_PLACA, CF_ID, CF_SECRET, certificados)` (`:148-149`).
17. `Wifi()` solo si `ENVIO_ACTIVO` (`:150`); `ota.Confirmador()` (`:151`).
18. Eventos: `ota_revertida` si `version.json` trae `revertida`, y siempre `arranque` con `{"fw", "modo"}` (`:158-161`).

#### Reloj monótono — `_mono_s()` (`secador.py:164-168`)

Suma las diferencias de `time.ticks_ms()` en un entero propio. `ticks_ms` da la vuelta cada ~12 días (2^30 ms en
MicroPython); sumando diferencias con `ticks_diff` se obtiene un contador que no salta. **Por qué**: la seguridad
mide pulsos y el tope por hora con tiempo monótono, para que un ajuste del reloj de pared (NTP u hora del servidor)
no borre ni alargue los límites (`seguridad.py:5-7`).

#### Temporizador de corte por hardware — `_armar_corte` (`secador.py:170-182`)

- Si el ventilador quedó encendido, pide a la seguridad `restante_s(mono)` = cuánto puede seguir el pulso antes de
  un corte (mín. entre lo que falta para `LIMITE_PULSO_S` y lo que falta del tope por hora) y arma un `Timer`
  **de un disparo** con periodo `(restante + 15 s) × 1000` ms cuyo callback apaga el relé.
- Si está apagado, desarma el temporizador.
- Se rearma en cada ciclo, así que en operación normal nunca dispara: solo actúa si el bucle se traba (red lenta,
  excepción, bloqueo) con el ventilador encendido. Es la segunda línea de defensa después de la seguridad de software.

#### Uso persistente — `_guardar_uso` (`secador.py:184-188`)

Escribe en `/datos/uso.txt` los segundos encendido en la última hora **cuando el número cambia**.

#### Alarmas — `_alarmas(vent_on, i_vent)` (`secador.py:190-205`)

Lista de textos que viaja en `estado.alarmas`:

| Alarma | Condición |
|---|---|
| `ventilador_sin_corriente` | Relé cerrado, la Pico reporta corriente y es < `I_MIN_VENTILADOR_A` (0,05 A) durante ≥ 30 s (se acumulan `PERIODO_CONSULTA_S` por ciclo). Sin Pico (`i_vent=None`) no se evalúa. |
| `sensores_fuera:TH2,TH3` | Algún sensor declarado fuera de línea. |
| `sin_hora` | `reloj.valida` es falso. |
| `buffer_lleno` | El buffer descartó alguna vez lecturas viejas por falta de espacio (`buffer.descartados > 0`). |
| `tls_invalido` | El último intento de envío falló la verificación TLS. |

#### Persistencia del estado — `_guardar_estado` (`secador.py:207-211`)

Serializa `EstadoPlaca` y solo escribe si cambió (ahorra escrituras en la flash).

#### Comandos que no resuelve el núcleo — `_comando_externo(cmd)` (`secador.py:213-225`)

| `tipo` | Acción | Resultado que se reporta |
|---|---|---|
| `tara` | `pico.enviar({"orden":"tara"})` | `"ok"` (escrito por UART) o `"sin_pico"` |
| `calibrar` | `pico.enviar({"orden":"calibrar","peso_ref_g":X})` | `"ok"` o `"sin_pico"` |
| `ota` | Guarda el comando en `_ota_pendiente` (se ejecuta al final del ciclo, si no hay pulso) | después: `"ok_reiniciando"` o `"error_ota"` |
| `reiniciar` | Marca `"ok"` y `_reiniciar_pronto=True` | `"ok"` |
| otro | — | `"comando_desconocido"` |

#### OTA — `_hacer_ota(ahora)` (`secador.py:227-239`)

Toma el comando pendiente y llama
`ota.descargar(enlace, args.manifiesto_url, args.version, clave=OTA_CLAVE, alimentar=wdt.feed)`: la descarga
alimenta el watchdog antes del manifiesto y de cada archivo.
Cualquier excepción → `"error_ota"` y sigue con la versión actual. Si sale bien → `"ok_reiniciando"`, evento
`ota {"version"}` y pide reinicio.

#### Reinicio diario — `_reinicio_diario(ahora)` (`secador.py:241-247`)

Verdadero solo si: `HORA_REINICIO_DIARIO` no es `None` (por defecto 3), el reloj es válido, la placa lleva más de
**7 200 s** (2 h) encendida, la hora local (`ZONA_HORARIA_H`, −6) es la configurada y **no hay pulso en curso**.
La condición de 2 h evita reiniciar en bucle durante la hora 3. **Por qué existe**: MicroPython fragmenta la RAM con
el tiempo; un reinicio programado de noche la limpia (diseño §4 y §7.4). Como modo y horario están en la flash, la
corrida sigue sola.

#### El bucle — `correr()` (`secador.py:250-316`)

Antes del bucle: crea el WDT de **60 s** (o uno falso si `WATCHDOG_ACTIVO=False`), intenta Wi-Fi hasta 8 s y, si
conecta, NTP.

Cada vuelta (periodo `PERIODO_CONSULTA_S` = 10 s):

1. `t_ciclo = ticks_ms()`, `ahora = reloj.epoch()` (hora de pared, puede no ser válida).
2. `crudas = sensores.leer()` → `{"TH1": {"t", "hr"}, …}`.
3. `pico.actualizar()` y `peso, i_vent = pico.valores()`.
4. `mono = _mono_s()`.
5. `reg, cerrados = ciclo.paso(crudas, ahora, reloj.valida, mono)` — toda la decisión (§2.6).
6. `ventilador.poner(reg["vent_on"])` y `_armar_corte(...)`.
7. `alarmas = _alarmas(...)`.
8. Dentro de un `try`: `proto.registrar(reg, cerrados, ahora, reloj.valida, {"peso_g","i_vent_a"}, mono_s=mono)`,
   `_guardar_estado()`, `_guardar_uso(mono)`. Un `OSError` (flash llena/dañada) solo se imprime: **se pierde el
   registro, pero el control sigue** (`:271-277`).
9. Imprime por USB una línea legible y la línea `@S {json}` que lee la consola Rust (`:278-281`).
10. `wdt.feed()`.
11. **¿Enviar?** Si hay Wi-Fi configurado y (nunca se ha enviado, o pasaron ≥ `PERIODO_ENVIO_S`, o **no hay hora
    válida**): `wifi.asegurar()` (sin esperar); si conectó y no hay hora, intenta NTP; luego `_enviar(...)`
    (`:284-290`). Sin hora válida se intenta en cada ciclo, porque la respuesta trae `hora_servidor`.
12. `wdt.feed()`.
13. Si hay OTA pendiente **y no hay pulso** → `_hacer_ota(ahora)` (`:293-294`).
14. Si hay que reiniciar (comando, OTA correcta o reinicio diario) (`:295-308`): apaga el relé; si hay resultados
    de comandos por avisar, hace un último envío; `proto.guardar_comandos()` (para no repetir `reiniciar`/`ota` si el
    servidor los reenvía); guarda estado y uso; espera 200 ms; `machine.reset()`.
15. `gc.collect()` y duerme lo que falte de los 10 s en tramos de ≤ 5 s alimentando el WDT (`:310-316`).

#### El envío — `_enviar(ahora, rssi, alarmas)` (`secador.py:318-349`)

1. Arma `extra` = `{"hora_valida","rssi","mem_libre","uptime_s","errores_bus","alarmas","pendientes","fw"}` y
   `cuerpo = proto.armar(ahora, extra, mono)`.
2. `resp = enlace.post_json("/placa/telemetria", cuerpo)`.
3. Errores:
   - `ErrorTLS` → agrega la alarma `tls_invalido` y sale (las lecturas siguen en el buffer).
   - `ErrorHTTP` 400, 413 o 422 cuya respuesta empieza con `{"detail"` (viene de la API, no de un proxy) →
     `proto.rechazado(cuerpo, estado, ahora, cuerpo_resp)`: parte el lote a la mitad; si una sola lectura sigue
     rechazada, la descarta junto con los pulsos, eventos y resultados de ese envío y deja el evento `lote_descartado`
     (`protocolo.py:142-166`). Otros estados (401, 403, 5xx) no tocan nada.
   - `ErrorEnlace`, `OSError`, `ValueError`, `MemoryError` → imprime, `gc.collect()`, sale. **No hay reintento
     inmediato**: el siguiente ciclo (10 s) vuelve a intentar porque `_ultimo_envio` no cambió.
4. Si salió bien: quita `tls_invalido`, `reloj.ajustar_desde_servidor(resp["hora_servidor"])`.
5. `externos = proto.aplicar_respuesta(cuerpo, resp, ahora)`; si la respuesta es rara (`MemoryError`, `KeyError`,
   `TypeError`, `ValueError`, `AttributeError`) no se aplica y se reintenta en el próximo envío (`:338-344`).
6. Ejecuta cada comando externo, guarda el estado, `confirmador.exito()` (cuenta para confirmar una OTA) y
   `_ultimo_envio = ahora`.

#### `principal()` (`secador.py:352-362`)

Crea la aplicación y corre el bucle. El `finally` apaga el relé y desarma el temporizador ante **cualquier** salida
del bucle, antes de que `main.py` reinicie.

### 2.5 Sensores: `modbus_rtu.py` y `sensores.py`

#### `modbus_rtu.py`

- **Excepciones** (`:22-31`): `ModbusError`, y sus hijas `TimeoutModbus` y `CRCModbus`.
- **`crc16(data)`** (`:34-44`): CRC-16/MODBUS, polinomio reflejado 0xA001, valor inicial 0xFFFF. Se añade con el
  **byte bajo primero** (`_con_crc`, `:47-49`).
- **`int16(v)`** (`:52-54`): complemento a 2 de 16 bits (temperaturas bajo cero).
- **`MaestroModbus(uart, timeout_ms=300, pin_de=None, baudios=4800)`** (`:57-64`):
  - Silencio entre tramas = 3,5 caracteres de 11 bits: `max(2, int(3.5·11·1000/baudios)+1)` ms. A 4 800 baudios:
    3,5·11·1000/4800 = 8,02 → **9 ms**.
  - Tiempo por carácter = 11·1000/baudios = 2,29 ms (para soltar el pin DE tras transmitir).
- **`_transaccion(trama, largo_esperado)`** (`:70-106`): vacía la UART, espera el silencio, (DE=1), escribe, (espera
  `len·t_char+1` ms, DE=0), y lee hasta `largo_esperado` bytes o hasta `timeout_ms`. Si llegan ≥ 5 bytes con el bit 7
  del código de función, es una **respuesta de excepción** de 5 bytes. Validaciones en orden: sin bytes →
  `TimeoutModbus`; CRC malo → `CRCModbus`; dirección distinta (salvo difusión 0xFF) → `ModbusError`; excepción →
  `ModbusError("excepción Modbus código N")`; incompleta → `TimeoutModbus`.
- **`leer_registros(esclavo, registro, cantidad)`** (`:108-115`): función 0x03. Trama de 8 bytes
  `[id, 03, regH, regL, cantH, cantL, crcL, crcH]`; respuesta esperada `5 + 2·cantidad` bytes (9 para 2 registros);
  verifica el conteo de bytes y devuelve enteros sin signo big-endian.
- **`escribir_registro(esclavo, registro, valor)`** (`:117-123`): función 0x06; la respuesta debe ser el eco exacto.

#### `sensores.py`

- `Sensor(nombre, direccion, posicion)` (`:7-16`): guarda `t`, `hr`, `fallos_seguidos`, `en_linea`, `errores`.
- `Sensores._consultar(s)` (`:25-40`): hasta `REINTENTOS + 1` = **3 intentos**. Si uno sale bien: `hr = reg[0]/10`,
  `t = int16(reg[1])/10`, `fallos_seguidos=0`, `en_linea=True`. Cada intento fallido suma `errores`. Si los 3 fallan,
  `fallos_seguidos += 1`; al llegar a `CICLOS_FUERA_LINEA` = **3 ciclos** seguidos, `en_linea=False` y `t=hr=None`.
- `leer()` (`:42-48`): `{"TH1": {"t","hr"}, …}` en el orden de `config.SENSORES`.
- `errores_bus()` (`:50-52`): `{"TH1": n, …}` acumulado desde el arranque (el servidor lo espera por sensor).
- `fuera_de_linea()` (`:54-55`): nombres con `en_linea=False` (también los que aún no han respondido nunca).

**Decisión de diseño.** Entre el primer y el tercer ciclo fallido el sensor conserva su **último valor** (hasta
~20 s); así un CRC suelto por ruido no borra la lectura ni dispara «sin_datos» en el control. **Peor caso de
tiempo**: 3 sensores × 3 intentos × 300 ms ≈ 2,7 s de bus por ciclo si nadie responde.

### 2.6 `psicrometria.py` — fórmulas del aire húmedo (compartido con el servidor)

`firmware_micropython/psicrometria.py:1-56`. Python puro; el servidor lo importa
(`servidor/app/rutas/dispositivos.py:13`, `servicios/minuto.py:19`, `servicios/davis.py:23`, `servicios/alertas.py:25`),
así placa y servidor calculan **exactamente** lo mismo.

Constantes (`:7-11`):

| Constante | Valor | Significado |
|---|---|---|
| `PRESION_ESTANDAR_KPA` | 101,325 kPa | Nivel del mar (valor por omisión). |
| `_A` | 17,625 | Coeficiente de Magnus (Alduchov y Eskridge, 1996). |
| `_B` | 243,04 °C | Coeficiente de Magnus. |
| `_E0` | 0,61094 kPa | Presión de saturación a 0 °C. |
| `_EPSILON_G_KG` | 621,97 | 1000 × (18,015/28,965): masa molar del agua / del aire seco, en g/kg. |

Funciones:

- `presion_saturacion_kpa(t)` (`:22-26`): **eₛ(T) = 0,61094 · exp(17,625·T / (T + 243,04))** [kPa, T en °C].
  Válida −40…60 °C con error < 0,4 %. Sobre agua líquida (no hielo).
- `presion_vapor_kpa(t, hr)` (`:29-33`): **e = eₛ(T) · HR/100**, con la HR recortada a 0–100 % (`_recortar_hr`).
- `humedad_absoluta_g_kg(t, hr, p=101,325)` (`:36-45`): **W = 621,97 · e / (p − e)** [g de agua / kg de aire seco].
  Devuelve `None` si falta un dato o si `e ≥ p` (físicamente imposible en el secador: indica lectura errónea).
- `punto_rocio_c(t, hr)` (`:48-56`): inversa de Magnus: **γ = ln(HR/100) + A·T/(B+T)**, **Td = B·γ / (A − γ)**.
  `None` si falta un dato o HR ≤ 0.

**Por qué la presión del sitio importa.** W depende de la presión total: a 25 °C y 50 % HR da 9,88 g/kg al nivel del
mar y **11,96 g/kg a 84 kPa** (Oaxaca) (`tests/firmware/test_psicrometria.py:14-23`). La placa usa `PRESION_KPA` de
`config.py` (84,0); el servidor usa su `settings.presion_kpa` (84,0 por omisión, `servidor/app/config.py:50`).

Ejemplo a mano (25 °C, 50 %, 84 kPa): eₛ = 0,61094·e^(17,625·25/268,04) = 0,61094·e^1,644 ≈ 3,162 kPa;
e ≈ 1,581 kPa; W = 621,97·1,581/(84 − 1,581) ≈ 11,93 g/kg (la prueba acepta 11,96 ± 1 %).

### 2.7 `ciclo.py` — un paso del control

`firmware_micropython/ciclo.py:1-113`. Python puro: lo usa la placa real, la placa simulada y las pruebas.

- `COMANDOS_NUCLEO = ("detener", "reanudar", "estrategia", "pulso_manual")` (`:10`): los resuelve el núcleo; el resto
  (`tara`, `calibrar`, `ota`, `reiniciar`) los maneja `secador.py`.
- `Ciclo.__init__(estado, seguridad, presion_kpa, aleatorio)` (`:14-23`): guarda `EstadoPulso()`, `vent_on=False`,
  el pulso manual pendiente, y el bloque/estrategia con que empezó el pulso en curso.

#### `procesar_comando(cmd, ahora_s)` (`:26-37`)

1. Si el tipo no es del núcleo → `None` (lo decidirá `protocolo`/`secador`).
2. Si `seguridad.comando_vigente(cmd["creado"], ahora)` es falso → `"vencido"` (|ahora − creado| > 120 s).
3. `pulso_manual` → `_pedir_manual(args.dur_s)`.
4. `detener` cancela además cualquier manual pendiente.
5. Resto → `estado.aplicar_comando(cmd)`.

#### `_pedir_manual(dur_s, ahora_s)` (`:39-49`)

`"rechazado_detenido"` si el modo es `detenido`; `"ya_en_pulso"` si hay pulso o un manual pendiente; recorta la
duración a [0, `LIMITE_PULSO_S`]; `"duracion_invalida"` si queda ≤ 0; si no, la deja pendiente, marca el bloque
como intervenido (`estado.registrar_manual`) y devuelve `"ok"`.

#### `calcular(crudas)` (`:52-60`)

A cada sensor le agrega `ha` = humedad absoluta redondeada a 3 decimales (o `None`).

#### `paso(crudas, ahora_s, hora_valida, mono_s)` (`:62-113`) — el algoritmo central

1. `lecturas = calcular(crudas)`.
2. `estado.actualizar(ahora)`: si el horario terminó, pasa a `libre`/`testigo`.
3. `(clave, valores, bloque_id) = estado.estrategia_vigente(ahora, hora_valida)`.
4. `valores = seguridad.recortar_parametros(valores)` (duraciones dentro de [0, 600 s]).
5. Si la estrategia es `exploracion` y no hay umbral sorteado → `control.preparar_exploracion` (sortea).
6. ¿Hay manual pendiente y no hay pulso? → `manual`.
7. Decisión de la estrategia:
   - modo `detenido` → `Decision(False, "detenido")` (gana sobre todo, incluso sobre un pulso en curso);
   - si no, manual → `Decision(True, "manual", dur, {"dur_s": dur})`;
   - si no → `control.decidir(clave, valores, lecturas, pulso, ahora, aleatorio)`.
8. `encender, corte = seguridad.aplicar(dec.encender, mono_s or ahora)`; `motivo = corte or dec.motivo`.
9. Si había manual, se borra el pendiente (se ejecutó o la seguridad lo negó).
10. Transiciones:
    - Encender y no había pulso → `pulso.iniciar(ahora, T_interior, dur_objetivo, motivo, params_usados)` y recuerda
      `bloque_id` y `estrategia` de inicio.
    - Apagar y había pulso → `pulso.terminar(ahora)` + `motivo_fin`, `bloque_id`, `estrategia` → lista `cerrados`;
      si la estrategia es `exploracion`, se sortea el umbral del siguiente pulso.
11. Devuelve `registro` = `{"th", "vent_on", "motivo", "modo", "estrategia", "bloque_id", "corrida_id",
    "version_parametros"}` y la lista de pulsos cerrados.

**Importante**: las estrategias trabajan con la **hora de pared** (`ahora_s`, epoch) y la seguridad con el **tiempo
monótono** (`mono_s`). Un pulso queda registrado con `inicio`/`fin` en epoch.

### 2.8 `control.py` — las estrategias de pulsos

`firmware_micropython/control.py:1-175`. Puro: `decidir()` no toca hardware, red ni reloj.

#### Datos

- `ESTRATEGIAS = ("testigo", "tiempo", "humedad", "exploracion", "manual")`, `EXTERIOR = "TH1"`,
  `MOTIVO_MANUAL = "manual"` (`:9-11`).
- `Decision(encender, motivo, dur_objetivo_s=None, params_usados=None)` (`:14-22`): las dos últimas solo al iniciar.
- `EstadoPulso` (`:25-59`): `en_pulso`, `inicio_s`, `t_inicio` (T interior al iniciar, para medir la caída),
  `dur_objetivo_s`, `motivo`, `params_usados`, `ultimo_inicio_s`, `ultimo_fin_s`, `umbral_siguiente` (exploración).
  `terminar()` devuelve `{"inicio","fin","motivo","params_usados"}` y anota `ultimo_fin_s`.

#### Auxiliares

- `interior(lecturas, sensor, campo)` (`:70-77`): valor de `TH2`, `TH3`, etc., o con `"promedio"` la media de TH2 y
  TH3 **disponibles** (si uno falla se usa el otro; si ambos, `None`).
- `_num(params, clave, defecto)` (`:80-84`): toma el parámetro solo si es número (no booleano); si no, el defecto.
  Así un valor basura desde la web nunca rompe el control.
- `preparar_exploracion(pulso, params, aleatorio)` (`:87-91`): **umbral = round(umin + U·(umax − umin), 2)** con
  U uniforme en [0,1), `umin = umbral_min_g_kg` (1,0 por omisión), `umax = umbral_max_g_kg` (= umin por omisión).
- `_sortear_duracion(params, aleatorio)` (`:94-99`): entero uniforme en [`dur_min_s`, `dur_max_s`]
  (60 s y = dmin por omisión): `min(dmax, dmin + int(U·(dmax − dmin + 1)))`.

#### Árbol de decisión

```mermaid
flowchart TD
    S[decidir] --> P{¿pulso en curso?}
    P -->|sí| SP[_seguir_pulso]
    P -->|no| E{estrategia}
    E -->|desconocida| X1[apagar: estrategia_desconocida]
    E -->|testigo| X2[apagar: testigo]
    E -->|manual| X3[apagar: manual_sin_pedido]
    E -->|tiempo| T[_por_tiempo]
    E -->|humedad| H[_por_humedad con umbral_g_kg y dur_max_s]
    E -->|exploracion| EX{¿umbral sorteado?}
    EX -->|no| X4[apagar: sin_umbral]
    EX -->|sí| H2[_por_humedad con umbral sorteado,<br/>duración sorteada]
```

#### Estrategia `testigo` — control negativo

Nunca enciende (`:157-158`). Sirve de referencia en los experimentos (qué pasa sin ventilar). También es el estado
«seguro» por omisión: sin hora válida, sin corrida activa o al terminar una corrida, la placa queda en `testigo`.

#### Estrategia `manual` — solo botones

Sin pedido, no enciende (`"manual_sin_pedido"`, `:159-160`). Los pulsos llegan por el comando `pulso_manual`.

#### Estrategia `tiempo` — `_por_tiempo(params, pulso, ahora)` (`:123-128`)

| Parámetro | Por omisión | Unidad |
|---|---|---|
| `periodo_min` | 30 | min entre **inicios** de pulso |
| `dur_s` | 60 | s de cada pulso (recortado a ≤ 600) |

Regla: enciende si nunca hubo pulso o si `ahora − ultimo_inicio ≥ periodo_min·60`; `params_usados =
{"periodo_min", "dur_s"}`. El primer pulso es **inmediato** (también tras cada reinicio, porque `EstadoPulso` no se
guarda en flash). Durante el pulso solo se mira la duración.

#### Estrategia `humedad` — `_por_humedad(...)` (`:131-148`, llamada en `:163-165`)

| Parámetro | Por omisión | Significado |
|---|---|---|
| `umbral_g_kg` | 2,0 g/kg | diferencia mínima HA_interior − HA_exterior para iniciar |
| `t_min_c` | 35,0 °C | temperatura interior mínima para iniciar |
| `espera_min_min` | 10 min | tiempo mínimo entre el **fin** de un pulso y el inicio del siguiente |
| `dur_max_s` | 300 s | duración del pulso (recortada a ≤ 600 s) |
| `caida_max_c` | 3,0 °C | caída de T interior desde el inicio que corta el pulso |
| `sensor_interior` | `"TH3"` | `TH2`, `TH3` o `promedio` |

Condiciones de inicio, en orden (la primera que falla da el motivo):

1. Hay `ha` y `t` interiores y `ha` exterior (TH1); si no → `"sin_datos"`.
2. Pasaron `espera_min_min` desde el último fin; si no → `"espera"`.
3. `T_int ≥ t_min_c`; si no → `"temperatura_baja"`.
4. **HA_int − HA_ext ≥ umbral_g_kg**; si no → `"diferencia_baja"`.
5. Enciende con motivo `"humedad"`, duración `dur_max_s` y `params_usados = {"umbral_g_kg","dur_s",
   "sensor_interior","ha_int","ha_ext"}` (las HA redondeadas a 2 decimales).

**Idea física**: si el aire de dentro lleva bastante más vapor que el de fuera y está caliente, conviene renovarlo;
si está frío no vale la pena (se perdería el calor acumulado), y la caída de temperatura es la señal de que se está
enfriando el secador.

#### Estrategia `exploracion` — humedad con variación al azar (`:166-175`)

Igual que `humedad`, pero el **umbral** se sortea en [`umbral_min_g_kg`, `umbral_max_g_kg`] antes de cada pulso y la
**duración** en [`dur_min_s`, `dur_max_s`] al iniciarlo. Motivo `"exploracion"`; `params_usados` incluye
`"exploracion": True`, el umbral y la duración usados. Sin umbral preparado o sin generador aleatorio → `"sin_umbral"`.
**Para qué**: generar datos variados (pares umbral/duración → resultado) para comparar o entrenar un modelo después.

#### Tope de la fruta — `_por_tope(...)` (firmware 1.5.0; baja al final desde la 1.6.0)

Antes de `tiempo`, `humedad` y `exploracion` (no en `testigo` ni `manual`) se mira el sensor **más caliente** de las
charolas (`max(TH2, TH3)`, no el promedio; las lecturas `None` o NaN no cuentan). Si llega a `t_max_fruta_c −
margen_tope_c`, enciende con motivo `"temperatura_alta"` y la duración de la estrategia (`dur_s` en `tiempo`, sorteada
en `exploracion`, `dur_max_s` en `humedad`), salvo que:

- el aire de afuera (TH1) esté igual o más caliente que esa charola (no enfría);
- no hayan pasado `min(espera de la estrategia, 120 s)` desde el fin del último pulso (en `tiempo`, 120 s, sin
  mirar `espera_min_min`; un fin «en el futuro» por un reloj que retrocedió no hace esperar);
- la duración sea 0 o menos.

| Parámetro | Por omisión | Significado |
|---|---|---|
| `t_max_fruta_c` | 55,0 °C (`T_MAX_FRUTA_C`) | tope de la fruta; ausente, no numérico, NaN o fuera de 30–90 → 55 |
| `margen_tope_c` | 2,0 °C | se ventila desde tope − margen; fuera de 0–10 o inválido → 2 |
| `t_max_fruta_fin_c` | — (no baja) | tope al final del secado (1.6.0); fuera de 30–90, NaN, no numérico o mayor que el tope → se ignora |

**Tope que baja al final del secado — `tope_por_avance(params, avance)` (firmware 1.6.0).** Con mucha agua la fruta
se enfría al evaporar y aguanta más; casi seca y caliente es cuando más se oscurece. Con `t_max_fruta_fin_c` válido y
el avance del secado conocido (`ciclo.avance`: 0 al empezar, 1 al perder el 80 % de la masa, con la báscula), el tope
se queda en `t_max_fruta_c` hasta avance `AVANCE_BAJA_TOPE = 0,5` y de ahí baja en línea recta hasta
`t_max_fruta_fin_c` en avance 1 (redondeado a 0,1 °C). Ejemplo con 55 y 50: avance 0,5 → 55; 0,75 → 52,5; 1 → 50. El
avance fuera de 0–1 se acota: el tope nunca sube del inicial ni baja del final. Sin avance (sin báscula, menos de 3
pesos, o la báscula callada 12 ciclos) o sin final válido → el tope inicial. El avance supone que el producto pierde
~80 % de su masa (mango); uno que pierde menos quizá nunca llegue al tope final.

**El tope de la etapa no vuelve a subir en la corrida.** `Ciclo.retener_tope` guarda en el estado
(`tope_etapa = [corrida_id, °C]`, en `/estado.json`, sobrevive un reinicio) el tope más bajo que alcanzó la corrida,
y `decidir(..., avance, tope_retenido)` usa `min(retenido, calculado)` (acotado entre el final y el inicial). Así, si
la báscula se pierde o se tara al final del secado, justo cuando la fruta más se oscurece, el tope no brinca al
inicial. Solo se borra al cambiar de corrida (no con una tara o calibración).

`decidir` le pasa a `_por_tope` el mismo `avance` que usa el umbral de humedad. El pulso guarda además
`t_max_fruta_inicial_c`, `t_max_fruta_fin_c`, `avance`, `t_max_fruta_retenido_c` (si hay) y `peso_ref_g`, `peso_g`, y
`t_max_fruta_c` es el tope **usado**: el corte por «enfriada» de ese pulso se mide con él. Un final inválido deja
`t_max_fruta_fin_invalido: true`. El servidor aplica la misma regla en las alertas
(`servidor/app/servicios/tope_fruta.py`): toma el avance **más alto** que hubo en la corrida (por tramos entre
taras, con la lectura a la hora de la tara ya en el tramo nuevo, como la placa), lo que da el mismo tope retenido. Solo
lo hace si la placa reporta firmware 1.6.0 o más (las viejas ventilan con el tope inicial) y si una charola está a
menos de 3 °C del tope final. Las pruebas de los dos lados comparan los mismos puntos.

La protección nunca queda apagada: sin tope en los valores, la placa usa 55 °C. El servidor pone siempre el tope de
la corrida (o 55 si la corrida no tiene) en los valores de cada bloque y en los parámetros del modo libre cuando hay
corrida activa; sin corrida no manda nada. El tope solo se edita en borrador, así que no cambia con la corrida en
marcha. `params_usados = {"t_max_fruta_c","margen_tope_c","dur_s","t_caliente","sensor_caliente","t_ext"}` (más los
del tope final, si la corrida lo tiene). Si la corrida tiene tope final, el servidor también lo manda
(`t_max_fruta_fin_c`); si no, lo quita de los valores.

El pulso termina por duración (`"fin_duracion"`) o cuando la charola más caliente baja de `tope − margen − 3 °C`
(`"enfriada"`). No se corta por caída de temperatura ni por `"sin_datos"`: enfriar es lo que busca. Los límites de
`seguridad.py` siguen mandando. Arriba del tope el mango se oscurece y no se puede vender. La ficha de aprendizaje
cuenta en `bloques_rompen_limites` los bloques descartados por pasar el tope (o acercarse al rocío), y en
`bloques_fruta_oscurecio` los de corridas cuya fruta la persona calificó como oscura al terminar.

#### Pulso en curso — `_seguir_pulso(...)` (`:103-119`)

1. Pulso manual: sigue hasta `dur_objetivo_s` → `"fin_manual"`, **en cualquier estrategia**.
2. Si la estrategia actual es `testigo`, `manual` o desconocida → `"cambio_estrategia"` (p. ej. cambió el bloque).
3. `transcurrido ≥ dur_objetivo_s` → `"fin_duracion"`.
4. Para `humedad`/`exploracion`: faltan `t` interior o `ha` exterior → `"sin_datos"`; `T_inicio − T_int >
   caida_max_c` → `"caida_temperatura"`.
5. Si no, `"en_pulso"`.

Nótese que el pulso de humedad **no** se corta cuando la diferencia de HA baja: dura `dur_max_s` salvo caída de
temperatura o falta de datos. La resolución es la del ciclo: un pulso termina en el primer ciclo con
`transcurrido ≥ duración`, o sea, se redondea hacia arriba a múltiplos de ~10 s.

#### Motivos posibles (columna `motivo` de cada lectura)

`detenido`, `manual`, `en_pulso`, `fin_manual`, `cambio_estrategia`, `fin_duracion`, `sin_datos`,
`caida_temperatura`, `testigo`, `manual_sin_pedido`, `estrategia_desconocida`, `periodo`, `espera`,
`temperatura_baja`, `diferencia_baja`, `humedad`, `sin_umbral`, `exploracion`, `temperatura_alta`, `enfriada`, y los de seguridad `limite_pulso`,
`limite_hora`, `reloj`.

### 2.9 `seguridad.py` — límites que nadie puede saltar

`firmware_micropython/seguridad.py:1-117`. Los valores vienen de `config.py` y **no** de la web.

- `VENTANA_S = 3600` (ventana móvil de 1 h), `_CLAVES_DURACION = ("dur_s", "dur_max_s", "dur_min_s")` (`:9-10`).
- `Limites(limite_pulso_s=600, max_min_por_hora=20, max_edad_cmd_s=120)` (`:13-17`): guarda `max_s_por_hora = 1200`.

`Seguridad` (`:20-117`) guarda los intervalos `[inicio, fin]` de pulsos terminados dentro de la ventana, el inicio
del pulso en curso y la última hora vista.

- `segundos_encendido(ahora)` (`:27-36`): suma de la parte de cada intervalo dentro de `[ahora − 3600, ahora]`, más el
  pulso en curso.
- `aplicar(quiere_encender, ahora)` (`:48-75`) → `(encender, motivo_corte)`:
  1. Si el tiempo **retrocedió** respecto a la última llamada: borra todo y apaga; motivo `"reloj"` si se quería
     encender. (Con el tiempo monótono de `secador.py` no debería ocurrir; protege si alguien le pasa hora de pared.)
  2. Poda intervalos fuera de la ventana.
  3. No quiere encender → cierra el pulso, `(False, None)`.
  4. Pulso en curso con `ahora − inicio ≥ 600 s` → cierra, `"limite_pulso"`.
  5. `segundos_encendido ≥ 1200 s` → cierra, `"limite_hora"`.
  6. Si no había pulso, anota el inicio. `(True, None)`.
- `restante_s(ahora)` (`:77-86`): `max(0, min(600 − duración_actual, 1200 − encendido_en_la_hora))`; `None` si apagado.
  Es lo que usa el temporizador de hardware.
- `sembrar(segundos_usados, ahora)` (`:88-99`): al arrancar, agrega un intervalo `[ahora − usados, ahora]`
  (recortado a 0…1200). Ponerlo «justo antes de ahora» es lo más prudente: tarda una hora completa en liberarse.
  Texto basura → no hace nada.
- `comando_vigente(creado, ahora)` (`:101-106`): `|ahora − creado| ≤ 120 s` (en ambos sentidos, para tolerar relojes
  algo distintos). Sin `creado` → falso.
- `recortar_parametros(params)` (`:108-117`): copia con `dur_s`, `dur_max_s`, `dur_min_s` en [0, 600]; un valor no
  numérico se vuelve 0.

**Capas de seguridad del ventilador, de dentro hacia fuera**

1. Recorte de parámetros (≤ 600 s).
2. `Seguridad.aplicar` (pulso ≤ 600 s, ≤ 20 min por hora móvil, sembrado tras reinicio).
3. `detener` gana sobre todo (`ciclo.py:75-76`).
4. Temporizador de hardware: corta 15 s después del límite si el bucle se traba (`secador.py:173-182`).
5. Watchdog de 60 s: reinicia la placa si se cuelga.
6. Al reiniciar, el GPIO arranca en el nivel «apagado» (`actuador.py:9`) y el relé es normalmente abierto (diseño H1).
7. `finally` de `principal()` y `main.py` apagan antes de reiniciar.

### 2.10 `estado_placa.py` — modo, estrategia, parámetros y horario

`firmware_micropython/estado_placa.py:1-167`. Se guarda como JSON en `/estado.json`.

- `MODOS = ("libre", "corrida", "detenido")`, `TESTIGO = ("testigo", {}, None)` (`:13-14`).
- Campos (`:18-26`): `modo="libre"`, `modo_previo`, `estrategia_libre="testigo"`, `parametros`
  (`{"version","estrategia","valores"}`), `horario` (`{"corrida_id","version","bloques":[…]}`),
  `pendiente_parametros`, `pendiente_horario`, `intervenidos` (ids de bloques con pulsos manuales).
- Propiedades `version_parametros`, `version_horario` (0 si no hay) y `corrida_id` (`:29-39`).
- `bloque_activo(ahora)` (`:41-47`): el bloque con `inicio ≤ ahora < fin`.

| Modo | Qué corre | Se entra | Se sale |
|---|---|---|---|
| `libre` | `estrategia_libre` con los `valores` de `parametros` **solo si** `parametros.estrategia` coincide (`:58-61`) | por omisión; al acabar una corrida; `reanudar` | al llegar un horario |
| `corrida` | La estrategia del bloque activo; sin bloque (hueco) → `testigo` | al llegar un horario (`aplicar_horario`) | al pasar el fin del último bloque (`actualizar`) → `libre` en `testigo` |
| `detenido` | `testigo`, ventilador apagado; guarda (no aplica) parámetros y horarios nuevos | comando `detener` | solo `reanudar` |

- `estrategia_vigente(ahora, hora_valida)` (`:49-61`): sin hora válida o detenido → `testigo`. Sin hora no se sabe en
  qué bloque estamos, y la regla es «si no sé, no ventilo».
- `aplicar_parametros(p)` (`:64-72`): ignora versiones ≤ a la actual; en `detenido` la deja pendiente; si la
  estrategia es conocida, también la vuelve `estrategia_libre`.
- `aplicar_horario(h)` (`:74-85`): ignora horarios vacíos; en `detenido` lo deja pendiente; ignora la misma corrida con
  versión ≤; si es otra corrida, limpia `intervenidos`; pone `modo = "corrida"`.
- `actualizar(ahora)` (`:87-94`): cierra la corrida al pasar `max(fin)` de sus bloques; vuelve a `libre` en `testigo`
  («sin corrida, nada se mueve solo»).
- `aplicar_comando(cmd)` (`:97-128`):
  - `detener` → guarda `modo_previo` (solo si no estaba ya detenido, para no perderlo) → `"ok"`.
  - `reanudar` → `"no_detenido"` si no lo estaba; vuelve al modo previo (si era `corrida` pero ya no hay horario, a
    `libre`), y aplica lo que quedó pendiente → `"ok"`. Al volver a `corrida` corre **el bloque que toca por la hora**.
  - `estrategia{clave}` → `"rechazado_detenido"`, `"rechazado_en_corrida"`, `"estrategia_desconocida"` o `"ok"`.
  - otro → `"comando_desconocido"`.
- `registrar_manual(ahora)` (`:130-139`): en `libre`+`manual` no marca nada; en `corrida` marca el bloque activo como
  intervenido (la comparación de estrategias excluye esos bloques; diseño §7.3.2).
- `a_json()` / `desde_json(texto)` (`:142-167`): si el JSON es inválido, el modo desconocido, la estrategia
  desconocida o `corrida` sin horario, restaura un **estado inicial seguro** (libre/testigo).

### 2.11 `buffer.py` — la cola persistente y el `seq`

`firmware_micropython/buffer.py:1-242`.

**Formato**: `/datos/pendientes.jsonl`, una lectura JSON por línea en orden de `seq`. En RAM solo hay contadores: las
lecturas se leen por tandas, así una caída larga del Wi-Fi no agota la RAM (`:4-5`).

**Desplazamiento**: lo ya confirmado no se borra enseguida; se salta con un desplazamiento en bytes guardado en
`pendientes.jsonl.ini`. Al confirmarse todo se vacía el archivo; si el desplazamiento pasa de
`COMPACTAR_BYTES = 32 KiB` se **compacta** (copia el resto a `.tmp` y lo renombra).

`Buffer(ruta, max_registros=4000)` (`:40-48`):

- `_leer_inicio()` (`:50-62`): lee el `.ini` y solo lo acepta si el byte anterior es un `\n` (debe caer al inicio de
  una línea); si no, 0.
- `_cargar()` (`:74-96`): si falta el archivo pero quedó el `.tmp` de una compactación interrumpida, lo recupera;
  cuenta líneas válidas desde el desplazamiento (una línea cortada por un apagón se ignora, `_seq_de` → `None`) y
  el `seq` máximo; si hay más de `max_registros`, descarta las más viejas.
- `_lineas(n)` (`:98-120`): hasta n registros con el byte donde termina cada uno.
- `agregar(registro)` (`:155-167`): añade una línea; si se pasa del tope, salta las más viejas, suma `descartados`
  y compacta o guarda el desplazamiento. **El control nunca se detiene por falta de espacio.**
- `lote(n)` (`:169-170`): los n más viejos pendientes.
- `confirmar(hasta_seq)` (`:172-202`): avanza el desplazamiento sobre todas las líneas con `seq ≤ hasta_seq` (lo
  confirmado siempre está al principio); vacía, compacta o guarda.
- `_compactar()` (`:130-143`): **primero** pone el desplazamiento en 0 y **luego** reemplaza el archivo: si se corta
  la luz en medio, lo peor es reenviar lecturas (el servidor las ignora por `(placa, seq)`), nunca saltarse alguna.

`ContadorSeq(ruta, paso=1000)` (`:208-242`): el `seq` nunca retrocede aunque el buffer quede vacío y la placa se
reinicie. Guarda en la flash un **tope reservado** (`valor + 1000`) y solo reescribe al alcanzarlo: una escritura cada
1 000 lecturas (~2,8 h a 10 s). Al reiniciar continúa desde el tope (se salta hasta 1 000 números, lo cual no importa:
el servidor solo necesita que crezca). `al_menos(n)` lo adelanta.

**Ritmo de vaciado**: cada envío manda hasta `MAX_LOTE` = 30 lecturas y cada ciclo agrega 1; con Wi-Fi de vuelta,
un buffer lleno (4 000) se vacía en ≈ 4000/29 ≈ 138 envíos ≈ 23 min.

### 2.12 `protocolo.py` — el contrato placa ↔ servidor

`firmware_micropython/protocolo.py:1-170`. Arma el cuerpo de cada envío y aplica la respuesta; no hace HTTP.

Constantes: `MAX_PULSOS = 100`, `MAX_EVENTOS = 50`, `MAX_RECORDADOS = 50` (`:7-9`).

- `_finito(v)` (`:13-21`): reemplaza NaN/±inf por `None` recursivamente (`json.dumps` los escribiría como
  `NaN`/`Infinity`, que no es JSON válido). Truco: `v − v == 0` es falso para NaN e inf.
- `linea_vivo(reg, peso, i_vent)` (`:24-28`): línea `@S {"th":…, "vent":bool, "modo", "estrategia", "peso_g",
  "i_vent_a"}` que imprime la placa por USB en cada ciclo; la consola Rust la lee (`consola/src/vivo.rs:1-6`).

`Protocolo(ciclo, buffer, fw_version, max_lote=60, contador=None, ruta_comandos=None)` (`:30-49`):
`pulsos` (cerrados sin confirmar), `eventos`, `hechos` (`[{"id","resultado"}]` por confirmar), `config` (reporte
pendiente), `_recordados` (ids ya ejecutados), y carga `comandos.json`.

- `registrar(registro, pulsos_cerrados, ahora, hora_valida, extra, mono_s)` (`:85-101`): copia el registro y agrega
  `seq` (siguiente del contador), `hora` (epoch o `None` si no es válida), y **sin hora válida** `t_mono` y
  `arranque`; luego `peso_g`, `i_vent_a`. Lo escribe en el buffer. Los pulsos cerrados se guardan **en RAM** con su
  `corrida_id` (máximo 100).
- `evento(tipo, ahora, detalle)` (`:103-105`): `{"hora","tipo","detalle"}` en RAM (máximo 50).
- `armar(ahora, extra, mono_s)` (`:108-129`): toma el lote del buffer; para cada lectura quita `t_local` (formato
  viejo), `t_mono` y `arranque`, y calcula **`edad_s`** = `mono_s − t_mono` si no tiene hora y es del mismo arranque;
  en otro caso 0. Arma `estado` con `modo`, versiones y `corrida_id` más `extra`. Agrega `config` si está pendiente.
- `aplicar_respuesta(cuerpo, resp, ahora)` (`:131-165`):
  1. `ultimo = resp["ultimo_seq_guardado"]`. Si es mayor que el `seq` local, la placa perdió su contador (flash
     nueva o borrada): se adelanta para que lo nuevo no se tome por repetido.
  2. `buffer.confirmar(ultimo)`.
  3. Si `config_recibida` y se había mandado `config` → deja de mandarla.
  4. Quita los pulsos y eventos enviados (por cantidad) y los `hechos` confirmados (por id).
  5. `estado.aplicar_parametros(resp["parametros"])`, `estado.aplicar_horario(resp["horario"])`.
  6. Para cada comando: si su id ya se ejecutó, se ignora (el servidor reenvía hasta recibir el resultado); si es del
     núcleo, se ejecuta y se anota el resultado; si no, y está vigente, se devuelve como externo; si está vencido,
     `"vencido"`.
- `hecho(id, resultado)` (`:167-170`): recuerda el id (últimos 50) y agrega el resultado por confirmar.
- `guardar_comandos()` (`:72-80`) / `_cargar_comandos()` (`:61-70`): persisten `recordados` y `hechos` en
  `/datos/comandos.json` antes de un reinicio voluntario, para que un `reiniciar` u `ota` reenviado no se ejecute
  dos veces.

### 2.13 Formato exacto de los mensajes placa ↔ servidor

Todo viaja como JSON UTF-8 en una sola petición `POST {SERVIDOR_URL}/placa/telemetria` (con la URL de ejemplo:
`/api/v1/placa/telemetria`). Las horas son **enteros epoch UTC en segundos**. La placa no manda su nombre: el servidor
la identifica por el token.

**Encabezados** (`enlace.py:103-118`):

```
POST /api/v1/placa/telemetria HTTP/1.1
Host: <host>
Connection: close
User-Agent: solarsys-placa
Accept: application/json
Authorization: Bearer <TOKEN_PLACA>
CF-Access-Client-Id: <id>            (solo si config los trae)
CF-Access-Client-Secret: <secreto>   (solo si config los trae)
Content-Type: application/json
Content-Length: <n>
```

**Cuerpo de la placa** (`protocolo.armar`, `secador._enviar`; valores ilustrativos):

```json
{
  "fw_version": "1.6.0",
  "lecturas": [
    {
      "th": {"TH1": {"t": 24.1, "hr": 55.0, "ha": 13.71},
             "TH2": {"t": 41.3, "hr": 30.2, "ha": 16.2},
             "TH3": {"t": null, "hr": null, "ha": null}},
      "vent_on": false,
      "motivo": "diferencia_baja",
      "modo": "corrida",
      "estrategia": "humedad",
      "bloque_id": 12,
      "corrida_id": 3,
      "version_parametros": 7,
      "seq": 104233,
      "hora": 1763650000,
      "peso_g": 1830.5,
      "i_vent_a": 0.0,
      "edad_s": 0
    }
  ],
  "pulsos": [
    {"inicio": 1763649000, "fin": 1763649300, "motivo": "humedad",
     "params_usados": {"umbral_g_kg": 2.0, "dur_s": 300, "sensor_interior": "TH3", "ha_int": 16.4, "ha_ext": 13.7},
     "motivo_fin": "fin_duracion", "bloque_id": 12, "estrategia": "humedad", "corrida_id": 3}
  ],
  "estado": {
    "modo": "corrida", "version_parametros": 7, "version_horario": 2, "corrida_id": 3,
    "hora_valida": true, "rssi": -67, "mem_libre": 118000, "uptime_s": 5321,
    "errores_bus": {"TH1": 0, "TH2": 2, "TH3": 31},
    "alarmas": ["sensores_fuera:TH3"], "pendientes": 1, "fw": "1.6.0"
  },
  "comandos_hechos": [{"id": 41, "resultado": "ok"}],
  "eventos": [{"hora": 1763645000, "tipo": "arranque", "detalle": {"fw": "1.6.0", "modo": "corrida"}}],
  "config": {
    "modo": "solarsys", "wifi_ssid": "…", "envio_activo": true, "periodo_envio_s": 10,
    "periodo_consulta_s": 10, "pin_rele": 1, "rele_activo_alto": true, "presion_kpa": 84.0,
    "limite_pulso_s": 600, "max_min_encendido_por_hora": 20, "zona_horaria_h": -6,
    "watchdog_activo": true, "pico": false, "ota_habilitada": true,
    "sensores": [{"nombre": "TH1", "direccion": 1, "posicion": "exterior / entrada de aire"}]
  }
}
```

Detalles:

- Lectura **sin hora válida**: `"hora": null` y `"edad_s"` = segundos desde que se midió (si es del mismo arranque).
  El servidor estima la hora como `recibido − edad_s` y la marca `hora_estimada`
  (`servidor/app/servicios/telemetria.py:26-30`). Una lectura sin hora de un arranque anterior llega con `edad_s=0`.
- `config` solo va mientras el servidor no responda `config_recibida: true` (en la práctica, en el primer envío
  correcto tras cada arranque).
- Hasta 30 lecturas por envío (`MAX_LOTE`); el servidor acepta hasta 500 lecturas, 200 pulsos, 100 hechos y 100
  eventos (`servidor/app/esquemas.py:132-136`).
- Sensores aceptados por el servidor: `TH1`–`TH4`; otros se ignoran (`esquemas.py:10,49-50`).

**Respuesta del servidor** (`servidor/app/esquemas.py:199-207`):

```json
{
  "hora_servidor": 1763650002,
  "ultimo_seq_guardado": 104233,
  "comandos": [
    {"id": 42, "tipo": "pulso_manual", "args": {"dur_s": 120}, "creado": 1763649995},
    {"id": 43, "tipo": "ota", "args": {"version": "1.2.0",
                                       "manifiesto_url": "/api/v1/placa/ota/1.2.0/manifiesto"}, "creado": 1763649998}
  ],
  "parametros": {"version": 8, "estrategia": "humedad", "valores": {"umbral_g_kg": 2.5, "dur_max_s": 240}},
  "horario": {"corrida_id": 3, "version": 2, "bloques": [
    {"bloque_id": 12, "inicio": 1763640000, "fin": 1763647200, "estrategia": "testigo", "valores": {}},
    {"bloque_id": 13, "inicio": 1763647200, "fin": 1763654400, "estrategia": "humedad", "valores": {"umbral_g_kg": 2.0}}
  ]},
  "ota": null,
  "config_recibida": true
}
```

- `parametros` y `horario` solo vienen cuando su versión es más nueva que la que reporta la placa en `estado`.
- `comandos`: los pendientes de la placa creados hace ≤ `max_edad_cmd_s` (120 s) (`telemetria.py:127-131`). Se
  reenvían en cada respuesta hasta que la placa manda su resultado en `comandos_hechos`.
- `ota`: el campo existe en el esquema, pero `ota.pendiente_para` siempre devuelve `None`
  (`servidor/app/servicios/ota.py:66-68`) y la placa **no lo lee**: la OTA llega como comando `ota`, cuyo
  `manifiesto_url` lo agrega el panel (`servidor/app/rutas/panel.py:179-183`).

**Comandos y resultados posibles**

| `tipo` (args) | Quién lo resuelve | Resultados |
|---|---|---|
| `pulso_manual` (`dur_s` 1–600) | `ciclo` | `ok`, `rechazado_detenido`, `ya_en_pulso`, `duracion_invalida`, `vencido` |
| `estrategia` (`clave`) | `estado_placa` | `ok`, `rechazado_detenido`, `rechazado_en_corrida`, `estrategia_desconocida`, `vencido` |
| `detener` | `estado_placa` | `ok`, `vencido` |
| `reanudar` | `estado_placa` | `ok`, `no_detenido`, `vencido` |
| `tara` | `secador` → Pico | `ok`, `sin_pico`, `vencido` |
| `calibrar` (`peso_ref_g`) | `secador` → Pico | `ok`, `sin_pico`, `vencido` |
| `ota` (`version`, `manifiesto_url`) | `secador` → `ota` | `ok_reiniciando`, `error_ota`, `vencido` |
| `reiniciar` | `secador` | `ok`, `vencido` |
| otro | `secador` | `comando_desconocido` |

**Mensajes OTA** (peticiones `GET` con los mismos encabezados):

- `GET /api/v1/placa/ota/{version}/manifiesto` →
  `{"version":"1.2.0","archivos":[{"nombre":"control.py","sha256":"<hex>","bytes":5821},…],"firma":"<hex HMAC>"}`
  (`servidor/app/servicios/ota.py:40-50`).
- `GET /api/v1/placa/ota/{version}/{nombre}` → los bytes del archivo.

**Mensajes con la Pico** (UART2, 115 200 baudios, una línea JSON terminada en `\n`):

- Pico → placa, cada 5 s: `{"peso_g": 1830.5, "i_vent_a": 0.452, "ok": true}` (`firmware_pico/main.py:76-77`).
- Placa → Pico: `{"orden": "tara"}` o `{"orden": "calibrar", "peso_ref_g": 500.0}`.

### 2.14 `enlace.py` — HTTPS propio con verificación de certificado

`firmware_micropython/enlace.py:1-216`. Se escribió en lugar de usar `requests` porque el de MicroPython **no verifica
TLS** y para cerrar siempre el socket sin fugar memoria (`:3-4`).

- Excepciones: `ErrorEnlace`; `ErrorTLS(ErrorEnlace)`; `ErrorHTTP(estado, cuerpo)` (`:17-33`). `ErrorHTTP` usa
  `super().__init__` porque MicroPython no deja llamar `Base.__init__(self, …)` en excepciones: antes la placa se
  reiniciaba con cada error HTTP (prueba `test_enlace_ota.py:197-207`).
- `MAX_CUERPO = 64 KiB` (`:26`): tope de cualquier respuesta (la más grande es un archivo de OTA).
- `_partir_url(url)` (`:36-43`): esquema, host, puerto (443/80 o explícito) y ruta base (p. ej. `/api/v1`).
- `Enlace(url_base, token, cf_id, cf_secreto, certificados, timeout_s=10)` (`:46-55`).
- `_conectar()` (`:58-92`):
  - `http://` → socket simple con timeout de 10 s (pruebas y la red local del secador).
  - `https://` sin certificados → `ErrorTLS("…no se envía nada sin verificar")`: **nunca** se habla HTTPS sin verificar.
  - Prueba las raíces de una en una, empezando por la que funcionó la última vez (`_cert_ok`). Por cada una: abre
    TCP (si el TCP falla en el primer intento, es la red, no el certificado → se relanza el error), crea
    `SSLContext(PROTOCOL_TLS_CLIENT)`, `verify_mode = CERT_REQUIRED`, `load_verify_locations(cadata=raíz)` y
    `wrap_socket(server_hostname=host)` (verifica cadena **y** nombre). Si el error es ENOMEM o tiempo agotado
    (códigos 12, 110, 116, −116 o textos «timed out»/«ENOMEM») no prueba otras raíces. Si ninguna sirve → `ErrorTLS`.
  - Por qué una raíz a la vez: el código no lo explica; probablemente por memoria/limitaciones de `cadata` en
    MicroPython. Recordar la que funcionó evita repetir handshakes fallidos (cada uno cuesta tiempo y RAM).
- `_pedir(metodo, ruta, cuerpo)` (`:102-126`): arma los encabezados (§2.13), envía y lee; el socket se cierra en
  `finally`.
- `post_json` (`:128-132`): estado ≠ 200 → `ErrorHTTP` con los primeros 200 bytes; si no, `json.loads`.
- `get` (`:134-138`): igual, pero devuelve bytes.
- `_Lector` y `_leer_respuesta` (`:146-216`): lector HTTP/1.1 mínimo: línea de estado, encabezados (solo
  `Content-Length` y `Transfer-Encoding: chunked`), cuerpo por largo, por trozos (`chunked`) o hasta que se cierre.
  Rechaza respuestas > 64 KiB (+4 KiB de margen en el búfer).

**Reintentos**: no hay reintentos dentro de `enlace`. El reintento es el **ciclo siguiente** (10 s después); las
lecturas siguen en el buffer de flash, así que nada se pierde mientras quepa.

**Cloudflare Access**: si `CF_ACCESS_CLIENT_ID/SECRET` están en `config.py`, se mandan como service token
(`:111-113`); Access deja pasar la petición sin login de navegador. Además va el `Bearer` propio que valida la API
(por si un día se quita Access). Con la URL de red local (`http://…:8035`) no hay TLS ni Access.

### 2.15 `reloj.py` — hora válida o nada

`firmware_micropython/reloj.py:1-53`.

- `_DESFASE = 946 684 800` si `time.gmtime(0)` es del año 2000 (MicroPython en ESP32 cuenta desde 2000), si no 0
  (`:11`). `epoch()` = `time.time() + _DESFASE`.
- `_TOLERANCIA_S = 5`; hora creíble entre `_MIN_EPOCH = 1 735 689 600` (2025-01-01) y `_MAX_EPOCH = 2 082 758 399`
  (2035-12-31) (`:12-15`): si NTP devuelve su «cero» (2036-02-07) o basura, no se toma por válida.
- `sincronizar_ntp(servidor="pool.ntp.org")` (`:26-39`): pone el RTC con `ntptime.settime()` y valida el rango.
- `ajustar_desde_servidor(epoch)` (`:41-50`): si no hay hora válida, o difiere > 5 s, pone el RTC con la hora del
  servidor; marca `fuente = "servidor"` si antes no había hora. Así la placa tiene hora aunque NTP esté bloqueado
  (red local del secador).
- `hora_local(zona_h)` (`:52-53`): la hora (0–23) local, para el reinicio diario.

**Consecuencias de no tener hora**: `estrategia_vigente` devuelve `testigo` (no hay pulsos automáticos), las lecturas
van con `hora: null` + `edad_s`, se intenta enviar en cada ciclo y aparece la alarma `sin_hora`.

### 2.16 `actuador.py` y `pico_link.py`

- `Ventilador(gpio, activo_alto=True)` (`actuador.py:6-15`): configura el pin como salida **ya** en el nivel de
  apagado; `poner(encender)` traduce a nivel según `activo_alto` y guarda `encendido`.
- `PicoLink(uart, max_edad_ms=20000)` (`pico_link.py:8-48`):
  - `actualizar()`: acumula bytes de la UART (si pasa de 1 024 bytes, conserva los últimos 512), separa por `\n`,
    ignora lo que no sea JSON o no sea un diccionario (ruido), y si trae `"ok": true` guarda `peso_g`, `i_vent_a` y
    la hora de llegada.
  - `valores()`: `(peso, corriente)` o `(None, None)` si la Pico no habla hace > 20 s (4 mensajes perdidos).
  - `enviar(orden)`: escribe la línea JSON; `"sin_pico"` si no hay UART. El `"ok"` solo significa «escrito»: la Pico no
    confirma.

### 2.17 `ota.py` — actualización firmada con regreso automático

`firmware_micropython/ota.py:1-193`. Diseño §7.5.

**Estructura en la flash**: cada versión vive en `/v/<version>/`; `/version.json` =
`{"actual": "1.2.0", "anterior": "base", "pendiente": true, "arranques": 0}` (`:3-6`).

Constantes (`:27-34`): `EXITOS_PARA_CONFIRMAR = 3`, `ARRANQUES_MAX = 3`, `NO_ACTUALIZABLES = ("boot.py", "main.py",
"config.py")`, `EXTENSIONES = (".py", ".json", ".der", ".pem")`, `PREFIJO_MANIFIESTO = "/api/v1/placa/ota/"`,
`MAX_ARCHIVO = 64 KiB`.

**Firma (por qué)**: el manifiesto lleva un HMAC-SHA256 calculado en la PC del operador con `OTA_CLAVE`. La clave
está en `config.py` y en la PC, **nunca en el servidor**: ni un servidor comprometido ni quien controle la cuenta de
Cloudflare puede instalar código junto al relé (`:8-11`). Sin `OTA_CLAVE`, toda OTA se rechaza.

- `_hmac_sha256(clave, mensaje)` (`:37-43`): HMAC (RFC 2104) a mano con `hashlib.sha256` porque MicroPython no
  siempre trae `hmac`: bloque de 64 bytes, `ipad = 0x36`, `opad = 0x5C`. La prueba lo compara con `hmac` estándar.
- `texto_a_firmar(version, archivos)` (`:46-51`): texto exacto que se firma:
  ```
  solarsys-ota-v1
  <version>
  <nombre1> <sha256-1>
  <nombre2> <sha256-2>      (ordenados por nombre, terminando en \n)
  ```
  (los `bytes` del manifiesto no se firman; el SHA-256 ya fija el contenido).
- `firmar(clave_hex, version, archivos)` (`:54-55`), `_iguales` (comparación en tiempo constante, `:63-70`).
- `nombre_valido(nombre)` (`:73-75`): 1–64 caracteres, sin `/`, `\`, `..` ni punto inicial, con extensión permitida.
- `descargar(enlace, manifiesto_url, version, …, clave)` (`:120-156`), en orden:
  1. Versión no vacía, sin `/`, sin punto inicial, ≤ 32 caracteres.
  2. Hay clave.
  3. `manifiesto_url` debe ser exactamente `/api/v1/placa/ota/<version>/manifiesto` (el servidor no puede apuntar a
     otra ruta).
  4. Baja el manifiesto (quitando `/api/v1` porque `Enlace` ya lo antepone), comprueba versión y archivos.
  5. Cada archivo: nombre válido y ≤ 64 KiB.
  6. Verifica la firma.
  7. Borra y recrea `/v/<version>/`; baja cada archivo (saltando `boot.py`, `main.py`, `config.py`), compara su
     SHA-256 y lo escribe. Cualquier error borra la carpeta y relanza.
  8. Solo entonces escribe `version.json` = `{"actual": nueva, "anterior": actual_previa, "pendiente": true,
     "arranques": 0}` (escritura atómica con `.tmp` + rename).
- `Confirmador` (`:159-176`): `secador` llama `exito()` tras cada envío correcto; al tercero, `pendiente=false` y la
  versión queda confirmada.
- `elegir_al_arrancar()` (`:179-193`, lo usa `boot.py`): si la versión está pendiente, suma un arranque; si pasa de 3
  (**el cuarto arranque sin confirmar**), vuelve a `anterior` (o `base`) y guarda `revertida`, que `secador` reporta
  como evento `ota_revertida`. Devuelve `/v/<actual>` o `None` para la base.

```mermaid
sequenceDiagram
    participant Op as Operador (PC)
    participant S as Servidor
    participant P as Placa
    Op->>Op: preparar_ota.sh 1.2.0 → firma.txt y notas.txt (de CAMBIOS.md)
    Op->>S: copia la carpeta a despliegue/ota/1.2.0/
    Op->>S: Panel: comando ota{version}
    P->>S: POST /placa/telemetria
    S-->>P: comandos:[{tipo:"ota", args:{version, manifiesto_url}}]
    Note over P: espera a que no haya pulso
    P->>S: GET /placa/ota/1.2.0/manifiesto
    P->>P: verifica firma HMAC con OTA_CLAVE
    loop cada archivo
        P->>S: GET /placa/ota/1.2.0/<nombre>
        P->>P: compara SHA-256, escribe en /v/1.2.0/
    end
    P->>P: version.json = pendiente, arranques 0
    P->>S: POST (comandos_hechos: ok_reiniciando)
    P->>P: machine.reset → boot.py usa /v/1.2.0
    P->>S: 3 envíos correctos → versión confirmada
    Note over P: si no llega a 3 en 3 arranques: vuelve a la anterior + evento ota_revertida
```

### 2.18 `config_reporte.py` — qué se cuenta de la configuración

`firmware_micropython/config_reporte.py:1-64`. **Lista permitida**: cada valor se nombra a mano; nunca se recorre
`dir(config)`, porque ahí viven la clave del Wi-Fi, el token, el secreto de Access y la clave OTA (`:2-4`).

- `MAX_SENSORES = 8`; `_SIMPLES` (`:9-22`): `modo` (texto ≤ 16), `wifi_ssid` (≤ 32), `envio_activo`,
  `periodo_envio_s`, `periodo_consulta_s`, `pin_rele`, `rele_activo_alto`, `presion_kpa` (num), `limite_pulso_s`,
  `max_min_encendido_por_hora`, `zona_horaria_h`, `watchdog_activo`. Más `pico` (¿hay pines de la Pico?),
  `ota_habilitada` (¿hay `OTA_CLAVE`?, sin revelarla) y `sensores` (`PERMITIDOS`, `:23`).
- `_valor(v, tipo)` (`:26-35`): tipo incorrecto → `None` (un `bool` no cuenta como `int`); textos recortados.
- `_sensores(lista)` (`:38-53`): hasta 8, `{"nombre"[:16], "direccion" (int), "posicion"[:64]}`; entradas raras se saltan.
- `reporte(C)` (`:56-64`).

### 2.19 `herramienta_sensores.py` — configurar sensores desde la placa

`firmware_micropython/herramienta_sensores.py:1-92`. Se usa desde la consola (REPL) con el programa detenido:
`from herramienta_sensores import *`. Al importarse abre la UART del bus (`:28-30`, timeout Modbus 400 ms).

| Función | Qué hace |
|---|---|
| `preguntar_id()` | Lee el registro `0x07D0` con la dirección de difusión `0xFF`: con **un solo** sensor conectado, responde su ID. |
| `buscar(1, 10)` | Prueba direcciones 1–10. |
| `leer(id)` | T y HR (HR = reg0/10, T = int16(reg1)/10). |
| `cambiar_id(actual, nuevo)` | Escribe `0x07D0` (1–254) y comprueba; si no responde, pide desenergizar 5 s. |
| `calibracion(id)` | Lee los ajustes de calibración `0x0050` (T) y `0x0051` (HR), en décimas con signo. |
| `vigilar([1,2,3], 2)` | Lecturas cada 2 s. |

Registros según el manual CWT-THxxS V1.0 (`:3-6`): `0x0000` HR, `0x0001` T, `0x07D0` ID, `0x07D1` baudios
(1 = 4800), `0x0050`/`0x0051` calibración.

### 2.20 Báscula: directa en la Relay-6CH o por la Pico

Desde el 22-11-2026 la báscula (4 celdas de media galga de 50 kg en puente, con un HX711) va **directo a la
Relay-6CH**: `PIN_HX711_DT`/`PIN_HX711_SCK` en `config.py` (13 y 14 propuestos; la consola los edita en
Configurar → Hardware). `secador.crear_bascula()` elige: HX711 directo si están los dos pines; si no, la Pico por
UART (`PIN_PICO_TX/RX`); si tampoco, un `PicoLink(None)` (peso `None`, tara «sin_pico»). Un pin inválido no tumba
la placa: queda sin peso.

**`bascula.py`** (`BasculaLocal`): la misma cara que `PicoLink` (`actualizar`, `valores`, `enviar`, `esperando`,
`resultados`), así que el ciclo no cambia. Cada ciclo promedia 8 lecturas (~0,8 s); tara y calibración, 16, y se
aplican al momento (se confirman por `resultados()` con el evento «Báscula», como con la Pico). La calibración se
guarda en `/calibracion.json` (rename atómico, con respaldo para sistemas de archivos que no reemplazan); si no se
puede guardar, la orden se rechaza y la calibración en memoria no cambia. Sin Pico no hay corriente del
ventilador: `i_vent_a` es `None`. `config_reporte` manda `"bascula": "hx711" | "pico" | null` y el panel lo muestra.

**`hx711.py`** (compartido con la Pico, que lo copia con `cargar_pico.sh`): recibe los pines ya creados
(`crear(dt, sck)` los arma en la placa) para probarlo en la PC. Los 25 pulsos van con las interrupciones apagadas
(si el Wi-Fi alarga un pulso alto más de 60 µs, el chip se apaga). Lecturas saturadas (`0x7FFFFF`, `-0x800000`) son
inválidas. Espera máx. 150 ms por dato y `promedio` se rinde en cuanto ya no puede juntar la mitad: sin chip
conectado cuesta ~0,75 s, no 8 esperas completas.

Lo que sigue describe la versión original en la Pico.

**`hx711.py`** (`firmware_pico/hx711.py:1-38`): el HX711 es un convertidor de 24 bits para celdas de carga.
- `listo()`: el pin DT baja cuando hay dato.
- `leer_crudo(timeout_ms=500)`: espera DT=0 (máx. 500 ms), lee 24 bits por bit-bang (pulsos en SCK, MSB primero),
  da un **pulso 25** para dejar canal A con ganancia 128 en la siguiente lectura, y convierte de complemento a 2.
- `promedio(n=8)`: toma n lecturas; si menos de n/2 son válidas → `None`; ordena y descarta el 25 % de cada extremo
  (vibración, viento), promedia el resto.

**`main.py`** (`firmware_pico/main.py:1-92`):
- Calibración en `/calibracion.json` = `{"tara": crudo_vacío, "factor": cuentas_por_gramo}` (por omisión 0 y 1).
- `Corriente` (`:30-46`): ADC con atenuación 11 dB; 200 muestras.
  - CC: **I = max(0, (V_media − V_cero) / V_por_A)**.
  - CA (`CORRIENTE_ES_CA`): **I = RMS(V − media) / V_por_A**.
  - Ejemplo de configuración (`config.ejemplo.py:9-10`): `V_por_A = 0,185 × 2/3 ≈ 0,123 V/A` (sensibilidad típica de
    un ACS712 de 5 A por un divisor 2/3) y `V_cero = 2,5 × 2/3 ≈ 1,667 V`.
- Bucle (`:49-81`, periodo `PERIODO_S` = 5 s, WDT de 30 s):
  1. Lee órdenes de la UART con `ordenes.leer` (`firmware_pico/ordenes.py`): ignora líneas que no son un objeto JSON
     y líneas de más de `MAX_LINEA` bytes. `ordenes.aplicar` toma `promedio(16)`:
     - `tara` → `tara = crudo`;
     - `calibrar` con `peso_ref_g` válido → **factor = (crudo − tara) / peso_ref_g**, solo si el factor sale positivo
       (si no, la calibración se ignora).
  2. **peso_g = round((crudo − tara) / factor, 1)** (`None` si no hay lectura o factor 0).
  3. Envía `{"peso_g", "i_vent_a", "ok": true}`.
- Ante error, reinicio en 5 s.

Procedimiento implícito: tara con la charola vacía, luego calibrar con un peso conocido encima.

### 2.21 Camino MQTT antiguo: `monitoreo_mqtt.py` y `respaldo.py`

Se conserva por si hace falta volver al sistema de las etapas 5–7 (`MODO = "mqtt"`). **No controla el ventilador**.

**`monitoreo_mqtt.py`** (`:1-297`):
- `EstadoSensor` con contadores separados de CRC, timeout, otros errores y reintentos (`:14-35`); `consultar()` con la
  misma regla de 3 intentos / 3 ciclos (`:38-61`).
- Wi-Fi multi-red (`asegurar_wifi`, `:74-117`): recorre `config.REDES` (red, clave, broker) en orden de preferencia
  entre las visibles; `"puerta"` como broker significa «la IP de la puerta de enlace» (el hotspot de la laptop).
- `poner_hora()` (`:132-150`): NTP al conectar y cada 6 h, timeout 2 s; avisa al respaldo del salto de reloj.
- `publicar()` (`:153-203`): cliente `umqtt.simple` con keepalive 90 s y testamento (LWT) `secador/estado =
  {"en_linea": false}` retenido; publica `secador/TH1…` (resumen por sensor) y `secador/estado` retenido con QoS 1
  (el PUBACK detecta un broker caído). Vuelve a poner timeout de 5 s en cada envío (umqtt lo quita). Con 2 fallos
  seguidos suelta la red y busca otra.
- Bucle (`:223-280`): consulta cada 10 s; publica cada `PERIODO_PUBLICACION_S` (30 s); si falla, guarda en el respaldo
  cada `RESPALDO_PERIODO_S` (60 s); tras publicar bien, manda parte del respaldo a `secador/historico`.
- Con Ctrl+C y WDT activo, un `Timer(0)` lo sigue alimentando para usar la consola (`:285-292`).

**`respaldo.py`** (`:1-158`): archivos `/pend/000001.txt…` de `POR_ARCHIVO = 30` líneas
`s,reloj,t1,hr1,t2,hr2,t3,hr3`. `reloj` es una «época»: sin hora de internet el reloj cuenta desde el encendido; si se
reinicia, cambia de época y esas lecturas ya no se pueden ubicar (`edad = null`). Al enviar, cada registro lleva su
**edad** (`ahora − s`, o corregida con el desfase de la sincronización) y quien recibe calcula la hora. Tope:
`max(2, 30000/30) = 1000` archivos y al menos 200 000 bytes libres; se borra el archivo más viejo si no cabe. Envía
hasta 4 archivos o 12 s por vez con QoS 1.

**`herramientas_pc/registro_mqtt.py`** (`:1-109`): en la laptop, se suscribe a `secador/#` y escribe un CSV por día
(`datos/AAAA-MM-DD.csv`); los registros de `secador/historico` se escriben con su hora real (`ahora − edad`) y
`"diferido": true`.

**Comparación**: el camino nuevo (Solarsys) reemplaza la «época» por `seq` + `hora`/`edad_s` + id de `arranque`, y la
laptop por el servidor; el MQTT antiguo no tiene comandos, OTA ni control.

### 2.22 Herramientas de PC de la placa

- **`placa_simulada.py`** (`herramientas_pc/placa_simulada.py:1-199`): importa `ciclo`, `estado_placa`, `seguridad`,
  `protocolo`, `buffer` y `config_reporte` reales (`:27-36`).
  - `Secador` (`:42-90`): modelo térmico «plausible»: exterior senoidal (T = 17 + 10·sen(π(h−9)/12), HR 25–90 %,
    radiación hasta 950 W/m² entre 6:30 y 18:30); el interior tiende a `T_ext + 0,03·solar`; evaporación
    proporcional al déficit de vapor; el ventilador intercambia aire (0,12 vs 0,004) y enfría. Produce TH1–TH4, peso
    y corriente (0,45 A con ventilador).
  - `CONFIG_SIMULADA` (`:94-100`): configuración sin secretos que reporta como la placa real.
  - `nueva_placa` (`:103-110`): buffer de 50 000, lote de 360, `ContadorSeq` aparte.
  - Modo en línea (`--url`, `--token`, `--historia H`): rellena H horas de historia y luego sigue en tiempo real;
    los comandos externos se responden `"simulado"`. Modo `--offline --dias N --estrategia X`: simula sin servidor e
    imprime pulsos, minutos encendido y agua restante.
  - Diferencia: llama `ciclo.paso` sin `mono_s` (la seguridad usa la hora simulada).
- **`nuevo_token.py`** (`:1-22`): `secrets.token_urlsafe(32)` (≈ 43 caracteres). Imprime el token (va en
  `config.py`) y la entrada `{nombre: {"tipo", "token_sha256"}}` para `SOLARSYS_DISPOSITIVOS`: el servidor solo guarda
  el hash.
- **`firmar_ota.py`** (`:1-64`): `--nueva-clave` imprime `secrets.token_hex(32)` (clave de 256 bits). Con una carpeta
  (su nombre es la versión), toma todos sus archivos salvo `boot.py`, `main.py`, `config.py` y `firma.txt`, exige
  nombres válidos y ≤ 64 KiB, y escribe `firma.txt` con el mismo `ota.firmar` que verifica la placa. La clave se pide
  por `OTA_CLAVE` o `getpass`. También deja fuera `notas.txt` (`firmar_ota.py:24`): es el resumen para el panel y no viaja
  a la placa.
- **`preparar_ota.sh <versión>`** (`:1-47`): arma `despliegue/ota/<versión>/` desde un commit limpio. Se niega si
  `FW_VERSION` de `secador.py` no coincide (`:21-23`), si el firmware tiene cambios sin commit (`:24-26`), si la carpeta ya
  existe (una versión publicada no se reescribe, `:33`) o si `CAMBIOS.md` no tiene la sección «## <versión>» o está vacía
  (`:29-30`). Copia los `.py` salvo `config.py`, `config.ejemplo.py`, `boot.py` y `main.py` (`:35-38`), comprueba que
  compilen, firma (`:43`) y **después** escribe `notas.txt` con la sección de `CAMBIOS.md` (`:45`). Así el panel
  (Placa → Firmware) muestra qué trae cada versión, y las notas quedan **fuera de lo firmado**: se pueden corregir sin
  rehacer la firma, y un texto cambiado no puede hacerse pasar por código.
- **`notas_version.py <versión> [CAMBIOS.md]`** (`:14-43`): imprime las viñetas entre «## <versión>» y el siguiente «## »;
  sale con 1 si no hay sección.
- **`configurar_sensor.py`** (`:1-133`): con pyserial y un adaptador USB-RS485 (adapta pyserial a la interfaz de la
  UART de MicroPython y reusa `modbus_rtu`): `--buscar` (1–247), `--volcar` (registros 0–15), `--leer` (cada 2 s),
  `--cambiar-id A N` (registro `0x07D0`), `--comparar IDs --minutos --csv` (cada 10 s a CSV, para comparar sensores
  en el mismo ambiente).
- **`preparar_certificados.sh`** (`:1-16`): copia en DER `ISRG_Root_X1`, `ISRG_Root_X2`, `GTS_Root_R1`, `GTS_Root_R4`
  del almacén del sistema (no descarga nada). Son las raíces con que Cloudflare emite (Let's Encrypt o Google Trust
  Services).
- **`cargar_placa.sh`** (`:1-46`): exige `config.py` con un Wi-Fi que no sea el de ejemplo; detecta el puerto;
  `soft-reset`; copia todos los `.py` (menos `config.ejemplo.py`), `certs/*.der`, crea `/datos` y reinicia.

---

## 3. El ciclo de vida completo, de corrido

1. **Encendido.** El relé es normalmente abierto y el GPIO arranca en «apagado»: el ventilador no gira.
2. **`boot.py`** elige `/v/<versión>` (o base); si la versión está pendiente, suma un arranque y, al cuarto sin
   confirmar, revierte.
3. **`main.py`** elige `secador` (o MQTT).
4. **Arranque de la aplicación**: buses, relé apagado, estado restaurado (incluido `detenido` y la corrida), uso de
   la última hora sembrado, buffer y `seq` restaurados, `config` lista para reportar, eventos `arranque` (y
   `ota_revertida`).
5. **Red y hora**: WDT 60 s; Wi-Fi hasta 8 s; NTP. Sin hora válida → `testigo` y envío en cada ciclo para obtener
   `hora_servidor`.
6. **Cada 10 s**: leer TH (≤ 3 intentos por sensor), peso y corriente → HA por Magnus a 84 kPa → estrategia del
   modo/bloque vigente con parámetros recortados → seguridad (600 s por pulso, 20 min/h, monótono) → relé +
   temporizador de corte → registro con `seq` en la flash → estado y uso en la flash → línea `@S` por USB.
7. **Envío** (cada `PERIODO_ENVIO_S`): hasta 30 lecturas + pulsos + estado + resultados + eventos (+ config) por
   HTTPS verificado, con Bearer y service token de Access.
8. **Sin red**: el control sigue idéntico; las lecturas se acumulan (hasta 4 000 ≈ 11 h; luego se descartan las más
   viejas y aparece `buffer_lleno`); se reintenta cada ciclo; `tls_invalido` si el certificado falla. Pulsos y
   eventos esperan en RAM (máx. 100/50).
9. **Respuesta**: hora del servidor; borrar del buffer hasta `ultimo_seq_guardado`; aplicar parámetros nuevos (en
   `libre`), horario nuevo (pasa a `corrida`); ejecutar comandos vigentes una sola vez y reportar el resultado en el
   siguiente envío.
10. **Corrida**: la placa rota bloques sola por su reloj, aunque no haya red; al terminar el último bloque vuelve a
    `libre`/`testigo`.
11. **OTA**: al llegar el comando, espera a que no haya pulso; baja, verifica firma y hashes; marca pendiente;
    reporta `ok_reiniciando`; reinicia; con 3 envíos buenos confirma; si no, en el cuarto arranque vuelve atrás.
12. **Reinicio diario** a las 03:00 locales (si lleva > 2 h encendida y no hay pulso), o por comando: apaga,
    reporta, guarda y reinicia.

---

## 4. Cómo se prueba

Todas las pruebas están en `tests/firmware/` (`conftest.py` agrega `firmware_micropython/` al `sys.path`) y corren en
CPython: los módulos «puros» son los mismos que en la placa. Resultado actual: **128 pruebas, todas pasan**.

| Archivo | Qué verifica |
|---|---|
| `test_psicrometria.py` | eₛ(25 °C) ≈ 3,169 kPa; W(25 °C, 50 %) = 9,88 g/kg al nivel del mar y 11,96 a 84 kPa; HR 0 → 0; HR fuera de rango se recorta; −5 °C; datos faltantes → `None`; e ≥ p → `None`; punto de rocío (13,86 °C a 25 °C/50 %). |
| `test_control.py` | Testigo y manual nunca encienden solos; pulso manual sigue en cualquier estrategia; `tiempo` con primer pulso inmediato y luego periódico; `humedad`: diferencia, temperatura, espera, caída, duración, sin datos (al iniciar y durante el pulso), sensor promedio y uno caído; `exploracion` reproducible con semilla, usa su umbral, sin umbral no enciende; ciclo de vida de `EstadoPulso`. |
| `test_seguridad.py` | Corte a 600 s; ventana móvil de 20 min/h incluyendo pulso en curso; reloj que retrocede; poda; vigencia de comandos (parametrizada); recorte de duraciones y valores no numéricos; sembrado tras reinicio y basura; `restante_s` para el corte de hardware. |
| `test_estado_placa.py` | Arranque libre/testigo; parámetros nuevos y viejos; horario → corrida que rota bloques; fin del horario → libre/testigo; hueco antes del primer bloque; sin hora → testigo; detener guarda sin aplicar y reanudar vuelve al bloque por la hora; detener dos veces; reanudar tras acabar la corrida; comando estrategia y rechazos; bloques intervenidos; JSON ida y vuelta y JSON corrupto. |
| `test_ciclo.py` | HA calculada y sensor caído; contexto del registro; pulso manual completo y recortado; comandos vencidos/ajenos; detener corta pulso y manual; manual durante pulso; sin hora no hay pulsos; **simulación de 3 h** con bloques testigo/humedad/exploración (testigo nunca ventila, pulsos con su bloque, espera de 10 min, ≤ 300 s, ≤ 20 min por hora); reinicio a mitad restaura la corrida con el relé apagado. |
| `test_buffer_protocolo.py` | Buffer persiste y confirma; lleno descarta lo más viejo; tolera línea cortada; no guarda lecturas en RAM; confirmar todo vacía; compacta atrasos; recupera el `.tmp`; `seq` continúa y nunca retrocede tras reinicio con buffer vacío; servidor adelantado → `seq` salta; comandos una sola vez y confirmados; externos y vencidos; parámetros y horario; pulsos hasta confirmar; `reiniciar` no se repite tras reiniciar; `edad_s` de otro arranque = 0; `config` hasta confirmación; línea `@S` sin NaN/inf. |
| `test_enlace_ota.py` | Con un servidor HTTP local: POST con `Content-Length` y `chunked`, error HTTP, GET, HTTPS sin certificados no envía. OTA: descarga verifica y marca pendiente (sin bajar `config.py`), hash incorrecto no cambia de versión, versión del manifiesto debe coincidir, versión maliciosa (`../x`), regreso si no se confirma, confirmación tras éxitos, sin `version.json` es base, sin clave/otra clave/sin firma se rechaza, nombres raros, HMAC = biblioteca estándar, `ErrorHTTP` con `super()`. |
| `test_config_reporte.py` | Solo la lista permitida y ningún secreto; un valor nuevo no se cuela; tipos raros; SSID largo; la simulada reporta una config válida para el esquema del servidor; la lista permitida solo cambia a propósito. |
| `test_reloj.py` | NTP en «cero» no cuenta como hora válida; NTP bueno sí. |
| `test_sensores.py` | `errores_bus` por sensor como lo espera el servidor; sensor ausente queda fuera de línea. |

**Lo que no cubren las pruebas** (requiere la placa): `secador.py` completo (bucle, WDT, temporizador de hardware,
Wi-Fi), `modbus_rtu` contra sensores reales, TLS real con mbedTLS de MicroPython, la Pico y `boot.py` en el
dispositivo. Para eso están `placa_simulada.py`, `herramienta_sensores.py`, `configurar_sensor.py` y la consola Rust.

---

## 5. Límites y riesgos conocidos

**Supuestos**
- TH1 es siempre el aire exterior; la Davis no entra al control (diseño §7.3).
- La presión es fija (`PRESION_KPA = 84`); no se mide.
- El GPIO del relé (`PIN_RELE_VENTILADOR = 1`) está marcado «VERIFICAR» en `config.ejemplo.py:69`.
- Un solo ventilador, solo encendido/apagado (sin PWM).

**Cosas frágiles o incompletas**
1. **Eventos con hora inválida** (corregido en el servidor, `013fe57`). `arranque` y `ota_revertida` se siguen creando
   con `reloj.epoch()` antes de tener hora (`secador.py:160-161`), pero el servidor ya no cree horas anteriores a 2025
   ni del futuro: usa la de llegada (`servidor/app/servicios/telemetria.py:23-28`, `:135`).
2. **Primeros comandos tras arrancar sin NTP.** `ahora` se calcula al inicio del ciclo (`secador.py:262`) y se usa
   para `comando_vigente` después de `ajustar_desde_servidor` (`secador.py:337-339`): si la hora aún era inválida,
   los comandos de esa primera respuesta salen `"vencido"`.
3. **Lote «envenenado»** (corregido, `2648a68` y `ab21f98`). Un 400/413/422 de la API parte el lote a la mitad; si
   una lectura sola sigue rechazada se descarta con el evento `lote_descartado` (`protocolo.py:142-166`). Un rechazo
   de un proxy o de Cloudflare (sin `{"detail"`) no borra nada.
4. **OTA bloqueante** (corregido, `2648a68`). La descarga sigue siendo bloqueante, pero `ota.descargar` alimenta el
   watchdog antes del manifiesto y de cada archivo (`ota.py:120-151`, `secador.py:232`). Cada archivo tiene su timeout
   de 10 s.
5. **Firma y `boot.py`/`main.py`** (corregido, `2648a68`). El servidor los deja fuera del manifiesto
   (`servidor/app/servicios/ota.py:19`), igual que `firmar_ota.py` y la placa.
6. **Pulsos y eventos solo en RAM** (`protocolo.py:41-42`): un reinicio (WDT, corte de luz, reinicio diario sin red)
   los pierde. Las lecturas sí persisten (y con `vent_on` y `motivo` se puede reconstruir el pulso).
7. **`FW_VERSION` fijo** (`secador.py:26`): resuelto por proceso; `herramientas_pc/preparar_ota.sh` no arma una versión
   cuyo nombre no coincida con la constante.
8. **Versiones viejas en `/v/`** nunca se borran (`ota.py:137-140` solo limpia la de destino): la flash se va llenando.
9. **Certificados por OTA no surten efecto**: `.der` está permitido en una OTA (`ota.py:32`) pero queda en
   `/v/<versión>/`, mientras `_certificados()` lee solo `/certs` (`secador.py:59-69`). Coincide con el ajuste del
   diseño (§7.5: certificados por cable), pero puede confundir.
10. **Mezcla de versiones**: una OTA parcial usa sus archivos y toma el resto de la raíz (`boot.py:9`).
11. **`buffer_lleno` permanente**: `descartados` nunca vuelve a 0 (`buffer.py:47`), así que la alarma sigue hasta el
    próximo reinicio aunque el buffer ya se haya vaciado.
12. **Desgaste de la flash**: `/datos/uso.txt` se reescribe cada ciclo mientras haya uso en la última hora
    (`secador.py:184-188`) y el buffer escribe cada 10 s (inherente).
13. **Duración real de los pulsos**: se evalúa por ciclo (~10 s) con hora de pared; si un envío tarda, el pulso se
    alarga hasta el siguiente ciclo (el temporizador de hardware solo garantiza el límite de seguridad, no la duración
    de la estrategia).
14. **Valores rancios**: un sensor que falla conserva su último valor hasta 2 ciclos (`sensores.py:37-40`).
15. **Cancelar un horario**: la placa ignora horarios con `bloques` vacíos (`estado_placa.py:75-76`); dejar una corrida
    antes de su fin depende de que el servidor mande una versión nueva con bloques recortados (no se ve en el firmware).
16. **Semilla de exploración no registrada**: el generador se siembra con `os.urandom` (`secador.py:125-130`); el
    diseño pedía registrar la semilla (§7.3). Sí se registran el umbral y la duración de cada pulso.
17. **`tara`/`calibrar` sin confirmación**: `"ok"` solo significa «escrito en la UART» (`pico_link.py:44-48`).
18. **La Pico y el ruido en la UART** (corregido, `2648a68` y `ab21f98`). `ordenes.leer` ignora lo que no sea un
    objeto JSON y `ordenes.aplicar` rechaza calibraciones con peso inválido o factor ≤ 0.
19. **`comandos.json` no atómico** (`protocolo.py:77-78`): un corte en ese instante lo deja corrupto; al cargar se
    ignora y un `reiniciar` reenviado podría ejecutarse otra vez (una vez).
20. Un `tiempo` dispara un pulso **inmediato tras cada reinicio** (el `EstadoPulso` no se guarda).

---

## 6. Preguntas que te pueden hacer

1. **¿Qué pasa si se cae internet en plena corrida?** Nada en el control: la placa sigue rotando bloques con su reloj,
   decide pulsos y guarda cada lectura en la flash (hasta ~11 h). Al volver la red, manda 30 lecturas por envío y en
   unos 23 min se pone al día; el servidor no duplica gracias al `seq`.
2. **¿Cómo garantizan que el ventilador no se quede prendido?** Siete capas: recorte de parámetros, límite de 600 s
   por pulso y 20 min por hora (con tiempo monótono y sembrado tras reinicio), `detener` que gana a todo,
   temporizador de hardware que corta 15 s después del límite si el programa se traba, watchdog de 60 s, relé
   normalmente abierto con el GPIO arrancando en «apagado», y apagado explícito antes de cualquier reinicio.
3. **¿Por qué los límites de seguridad no se cambian desde la web?** Para que ni un error en el panel ni un servidor
   comprometido puedan forzar el ventilador más allá de lo seguro. Solo cambian con un firmware nuevo (`config.py`).
4. **¿Por qué humedad absoluta y no relativa?** La HR baja sola al calentar el aire aunque no salga agua; la HA (g de
   agua/kg de aire seco) solo cambia si entra o sale vapor, así que la diferencia interior-exterior indica si renovar
   el aire realmente saca humedad.
5. **¿De dónde salen las fórmulas?** Magnus con los coeficientes de Alduchov y Eskridge (1996): eₛ = 0,61094·exp(17,625·T/(T+243,04)),
   e = eₛ·HR/100, W = 621,97·e/(p−e), con p = 84 kPa por la altitud de Oaxaca. Validadas contra tablas (3,169 kPa a
   25 °C; 9,88 g/kg ASHRAE) en las pruebas.
6. **¿Cuál es la diferencia entre las estrategias?** `testigo` nunca ventila (control); `tiempo` ventila `dur_s` cada
   `periodo_min`; `humedad` ventila si HA_int − HA_ext ≥ umbral, T ≥ 35 °C y pasaron 10 min, y corta por duración o
   caída de 3 °C; `exploracion` hace lo mismo con umbral y duración al azar para explorar; `manual` solo con botón.
7. **¿Qué pasa si la placa no tiene hora?** Pasa a `testigo` (no hay pulsos automáticos), manda las lecturas con
   `hora: null` y su `edad_s`, y en la primera respuesta toma `hora_servidor`. La hora de NTP solo vale si cae entre
   2025 y 2035.
8. **¿Cómo evitan que un comando se ejecute dos veces o tarde?** Cada comando tiene id y hora de creación: la placa
   recuerda los ids ejecutados (y los guarda antes de reiniciar) y rechaza como `vencido` los de más de 120 s.
9. **¿Y si alguien toma el servidor? ¿Puede meter código en la placa?** No: la OTA exige una firma HMAC-SHA256 con una
   clave que solo están en la placa y en la PC del operador; además, solo acepta la ruta de manifiesto esperada,
   nombres válidos, ≤ 64 KiB y el SHA-256 de cada archivo. `boot.py`, `main.py` y `config.py` nunca se actualizan a distancia.
10. **¿Qué pasa si una OTA sale mal?** Si falla la descarga o un hash, no cambia nada. Si la versión nueva arranca pero
    no logra 3 envíos correctos, al cuarto arranque `boot.py` vuelve a la anterior y se reporta `ota_revertida`.
11. **¿Cómo se protege el token en el Wi-Fi del campo?** Todo va por HTTPS verificando el certificado contra 4 raíces
    guardadas en la placa (ISRG X1/X2, GTS R1/R4) y el nombre del host; sin certificados no se envía nada y un fallo
    enciende `tls_invalido`. Además Cloudflare Access exige su service token.
12. **¿Cómo saben qué estrategia y parámetros estaban activos en cada lectura?** Cada lectura lleva `modo`,
    `estrategia`, `motivo`, `bloque_id`, `corrida_id` y `version_parametros`; cada pulso lleva `params_usados` con
    los valores reales (umbral, duración, HA interior y exterior).
13. **¿Por qué MicroPython y no C?** El diseño (§4) eligió MicroPython porque el código ya estaba probado, se itera
    rápido entre experimentos, la OTA es copiar archivos y la lógica pura se prueba en la PC con pytest. Se mitigan
    sus riesgos con módulos puros, reinicio diario y reporte de memoria libre.
14. **¿Para qué la segunda placa (Pico)?** Lee la báscula (HX711) y la corriente del ventilador sin cargar a la placa
    principal; el peso es la medida real de agua extraída y la corriente confirma que el ventilador giró (alarma
    `ventilador_sin_corriente` si no).
15. **¿Cómo prueban todo esto sin el secador?** 128 pruebas de pytest sobre los módulos puros, incluida una simulación
    de 3 h con bloques, y `placa_simulada.py`, que corre el mismo núcleo con un modelo térmico contra el servidor real.
