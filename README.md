<p align="center">
  <img src="docs/img/banner.png" alt="Solarsys: monitoreo y control de secadores solares de fruta" width="100%">
</p>

<p align="center">
  <b>Un secador solar que se mide, se controla y se entiende desde el navegador.</b><br>
  Sensores, una placa ESP32, un ventilador que acelera con el calor y un panel web en vivo.
</p>

<p align="center">
  <img alt="ESP32-S3" src="https://img.shields.io/badge/ESP32--S3-MicroPython-2b7489?style=for-the-badge&logo=espressif&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/API-FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white">
  <img alt="PostgreSQL" src="https://img.shields.io/badge/datos-PostgreSQL-336791?style=for-the-badge&logo=postgresql&logoColor=white">
  <img alt="React" src="https://img.shields.io/badge/panel-React-61dafb?style=for-the-badge&logo=react&logoColor=black">
  <img alt="Docker" src="https://img.shields.io/badge/despliegue-Docker-2496ed?style=for-the-badge&logo=docker&logoColor=white">
</p>

<p align="center">
  <img alt="Pruebas en este repo" src="https://img.shields.io/badge/pruebas_en_este_repo-140_pasan-22c55e?style=flat-square">
  <img alt="Pruebas del sistema completo" src="https://img.shields.io/badge/pruebas_del_sistema-%2B2100-22c55e?style=flat-square">
  <img alt="Firmware" src="https://img.shields.io/badge/firmware-1.8.0-7c3aed?style=flat-square">
  <img alt="Secadores" src="https://img.shields.io/badge/secadores_en_l%C3%ADnea-2-f59e0b?style=flat-square">
  <img alt="Licencia MIT" src="https://img.shields.io/badge/licencia-MIT-blue?style=flat-square">
</p>

<p align="center">
  <a href="#-qué-es">Qué es</a> ·
  <a href="#-el-panel">El panel</a> ·
  <a href="#-cómo-funciona">Cómo funciona</a> ·
  <a href="#-el-ventilador-de-velocidad-variable">Ventilador PWM</a> ·
  <a href="#-el-hardware">Hardware</a> ·
  <a href="#-historia">Historia</a> ·
  <a href="#-documentos">Documentos</a> ·
  <a href="#-probarlo">Probarlo</a> ·
  <a href="#-proyectos-relacionados">Relacionados</a> ·
  <a href="#-créditos">Créditos</a>
</p>

---

## ☀️ Qué es

Un **secador solar** es un pequeño invernadero: el sol calienta el aire y ese aire le saca el agua a la fruta. Pero
el aire se satura de humedad y deja de secar, así que hay que cambiarlo con un ventilador… sin enfriar la fruta.

**Solarsys** resuelve ese equilibrio. Mide lo que pasa dentro del secador, decide cómo mover el aire y lo muestra
todo en vivo en una página web, para secar mejor y para **comparar estrategias con datos**.

<table>
<tr>
<td width="33%" valign="top">

### 🌡️ Mide
Tres sondas por secador (entrada de aire, charola de abajo y charola de arriba), báscula para el peso de la
fruta y una estación meteorológica Davis para el clima de afuera y la radiación solar.

</td>
<td width="33%" valign="top">

### 🧠 Decide
La placa ESP32 sigue su propio programa: **pulsos de aire** en el secador-1 y **velocidad variable** en el
secador-2. Si se cae el internet, sigue controlando sola y guarda más de 11 h de lecturas.

</td>
<td width="33%" valign="top">

### 📊 Muestra
Panel web con vista en vivo, control del ventilador, corridas de secado, histórico, aprendizaje, exportación a
CSV y avisos por Telegram.

</td>
</tr>
</table>

> [!NOTE]
> Este repositorio **documenta y muestra** nuestra parte del proyecto Solarsys, con el código de los módulos que
> escribimos y que funcionan por sí solos. El sistema completo vive en el repositorio privado del proyecto.
> Aquí no hay contraseñas, direcciones ni configuración de producción.

---

## 🖥️ El panel

<p align="center">
  <img src="docs/img/en-vivo-claro.png" alt="Vista En vivo del secador-2 con el ventilador al 50 %" width="100%">
  <br><sub><b>En vivo</b> · secador-2: el ventilador gira según la temperatura, con su barra de velocidad y el aire fluyendo entre las sondas.</sub>
</p>

<table>
<tr>
<td width="50%"><img src="docs/img/en-vivo-oscuro.png" alt="En vivo en tema oscuro"><br><sub>Tema oscuro</sub></td>
<td width="50%"><img src="docs/img/inicio-oscuro.png" alt="Inicio en tema oscuro"><br><sub>Inicio: un saludo según la hora y lo pendiente</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/img/control-curva.png" alt="Curva del ventilador en Control"><br><sub><b>Control</b>: la curva temperatura → velocidad se edita y se envía a la placa</sub></td>
<td width="50%"><img src="docs/img/error-voltaje.png" alt="Error y voltaje del ventilador"><br><sub><b>Error y voltaje</b>: qué tan lejos está la temperatura de la referencia y cuánto voltaje recibe el ventilador</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/img/placa.png" alt="Vista Placa con la configuración reportada"><br><sub><b>Placa</b>: la configuración que reporta la ESP32</sub></td>
<td width="50%"><img src="docs/img/calculo-voltaje.png" alt="Cálculo del voltaje y comprobación en vivo"><br><sub>Cálculo del voltaje y comprobación contra la placa</sub></td>
</tr>
</table>

<details>
<summary><b>📱 También en el celular</b></summary>
<p align="center"><img src="docs/img/movil-en-vivo.png" alt="En vivo en un celular" width="320"></p>
</details>

<sub>Capturas del panel real, corriendo en una computadora local con una placa simulada: los datos son de prueba.</sub>

---

## ⚙️ Cómo funciona

```mermaid
flowchart LR
  subgraph S1["🏠 Secador-1"]
    A1["Sondas TH1·TH2·TH3"] --> P1["ESP32-S3<br/>pulsos con relé"]
  end
  subgraph S2["🏠 Secador-2"]
    A2["Sondas TH1·TH2·TH3"] --> P2["ESP32-S3<br/>ventilador PWM"]
  end
  D["🌦️ Estación Davis<br/>+ Raspberry Pi"]
  subgraph SV["🖧 Servidor (Docker)"]
    API["API FastAPI"] --> DB[("PostgreSQL")]
  end
  P1 <-- "lecturas cada 10 s<br/>y órdenes" --> API
  P2 <-- "lecturas cada 10 s<br/>y órdenes" --> API
  D -- "clima cada minuto" --> API
  API <--> WEB["💻 Panel web<br/>React"]
  API --> TG["📨 Telegram<br/>avisos"]
```

### El viaje de un dato, cada 10 segundos

```mermaid
sequenceDiagram
  autonumber
  participant T as 🌡️ Sonda TH2
  participant P as 🧠 Placa ESP32
  participant S as 🖧 Servidor
  participant W as 💻 Panel
  T->>P: 31.2 °C
  P->>P: curva → ventilador al 65 %
  P->>S: lectura + estado del ventilador
  S->>S: guarda en la base de datos
  S-->>P: órdenes pendientes (pausa, pulso, curva nueva)
  W->>S: ¿qué hay de nuevo?
  S-->>W: temperatura, velocidad y motivo
```

> [!TIP]
> **La decisión la toma la placa, no el servidor.** Así, si se cae el internet, el secador sigue funcionando bien
> y las lecturas se envían cuando vuelve la conexión.

---

## 🌀 El ventilador de velocidad variable

En el secador-1 el ventilador solo **prende o apaga** (como un apagador). En el secador-2 está **siempre
encendido** y su velocidad sigue la temperatura (como un *dimmer*), gracias a una señal **PWM** de 25 kHz.

```mermaid
xychart-beta
  title "Velocidad del ventilador según la temperatura de TH2"
  x-axis "Temperatura (°C)" [20, 22, 24, 26, 28, 30, 32, 34, 36, 38, 40, 42]
  y-axis "Velocidad (%)" 0 --> 100
  line [30, 30, 30, 30, 43, 57, 70, 78, 85, 93, 100, 100]
```

| Regla | Qué hace | Por qué |
|---|---|---|
| 🔻 **Mínimo de 30 %** | Nunca baja de ahí | Con menos, el motor se frena (medido en laboratorio) |
| 〰️ **Histéresis de 0,5 °C** | Al bajar, espera medio grado más | Para que no acelere y frene a cada décima |
| 🛟 **Falla segura** | Sin lectura de la sonda → 100 % | Mejor ventilar de más que cocer la fruta |
| 🚀 **Empujón de arranque** | 1 s al 100 % al salir de 0 % | Para vencer la inercia del motor |
| ⏱️ **Límites fijos** | Pulsos de 10 min máx., 20 min por hora, órdenes caducan a los 2 min | No se pueden cambiar desde la web |
| 🐕 **Watchdog** | Reinicia la placa si se traba 60 s | Para que nunca se quede colgada |

<details>
<summary><b>🔌 El circuito</b></summary>

<p align="center"><img src="docs/img/circuito.png" alt="Etapa de potencia del ventilador PWM" width="80%"></p>

- **MOSFET IRLZ44N**: la «llave electrónica» que deja pasar la corriente de 12 V cuando la placa lo pide.
- **Diodo de rueda libre**: absorbe el pico de voltaje del motor al cortar la corriente.
- **Pull-down**: mantiene el ventilador apagado mientras la placa arranca.
- **Voltaje promedio** = duty × 12 V → al 30 % son 3,6 V; al 100 %, 12 V.

</details>

El código está en [`firmware/velocidad.py`](firmware/velocidad.py) (placa) y [`panel/src/velocidad.ts`](panel/src/velocidad.ts)
(panel). **Los dos se prueban contra los mismos valores**, para que lo que muestra la página coincida con lo que hace el
ventilador.

---

## 🔧 El hardware

<table>
<tr>
<td width="50%"><img src="docs/img/placa-esp32-relay.jpg" alt="Placa Waveshare ESP32-S3-Relay-6CH"><br><sub><b>ESP32-S3-Relay-6CH</b>: el cerebro del secador</sub></td>
<td width="50%"><img src="docs/img/sensores.jpg" alt="Sensores de temperatura y humedad"><br><sub><b>Sensores</b> de temperatura y humedad</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/img/modelo-secador.jpg" alt="Modelo del secador solar tipo invernadero"><br><sub><b>Secador solar tipo invernadero</b> (1 m × 1 m)</sub></td>
<td width="50%"><img src="docs/img/fuente.jpg" alt="Fuente de poder" width="60%"><br><sub><b>Fuente</b> de 24 V para riel DIN</sub></td>
</tr>
</table>

<details>
<summary><b>📐 Diagrama eléctrico completo</b></summary>
<p align="center"><img src="docs/img/diagrama-electrico.png" alt="Diagrama eléctrico del sistema"></p>
</details>

---

## 🗓️ Historia

```mermaid
timeline
  title De un sensor a dos secadores controlados
  Noviembre, primera quincena : Firmware que lee los sensores : Banco de prueba : Envío por MQTT y Grafana : Puente de la estación Davis
  19 de noviembre : Control con pulsos de aire : Servidor Solarsys y panel web : En producción
  19 – 20 de noviembre : Login con roles y 2FA : Avisos por Telegram : Consola en Rust : Clima de la Davis en el panel
  Diciembre : Cuidar el color de la fruta : Hora estimada de término : ¿Conviene arrancar hoy?
  14 de diciembre : Varios secadores : Ventilador PWM (firmware 1.8.0)
  15 de diciembre : Secador-2 en línea : Error y voltaje en el panel
```

<details>
<summary><b>✨ Todo lo que hace el sistema</b></summary>

| Área | Funciones |
|---|---|
| 🌡️ **Medición** | Temperatura y humedad en 3 puntos, peso de la charola, clima y radiación de la Davis, humedad absoluta y punto de rocío calculados |
| 🌬️ **Control** | Estrategias de pulsos (testigo, por periodo, por humedad, de exploración), velocidad variable por curva, pausa, pulsos manuales |
| 🧪 **Experimentos** | Corridas por secador y por persona, bloques comparables, «lo ya probado», aprendizaje de la mejor estrategia |
| 🍑 **Cuidado de la fruta** | Tope de temperatura por corrida, aviso de color, aviso «puede que ya esté seco», aviso si la fruta gana peso |
| 📈 **Datos** | Histórico hasta 62 días, CSV por minuto, .zip con todas las gráficas, energía solar por día |
| 📨 **Avisos** | Telegram al dueño de la corrida y al administrador |
| 🔐 **Seguridad** | Login con roles y 2FA, token propio por placa, órdenes validadas dos veces, respaldos cifrados diarios, dos auditorías |
| 🛠️ **Operación** | Actualización del firmware por Wi-Fi (OTA), salud de cada placa, monitoreo, regreso a la versión anterior en un minuto |

</details>

---

## 📚 Documentos

| | Documento | Para quién |
|---|---|---|
| 📄 | [**Reporte del trabajo realizado**](docs/reporte.pdf) | El resumen formal de la etapa de diciembre, con diagramas y capturas |
| 📘 | [**Guía para entender el sistema**](docs/guia.pdf) | Explicada sin lenguaje técnico, con ejemplos de la vida diaria, preguntas frecuentes y glosario |
| 🧭 | [Visión general](docs/tecnico/01-vision-general.md) | Mapa completo del sistema |
| 🔩 | [Firmware](docs/tecnico/02-firmware.md) · [Servidor y API](docs/tecnico/03-servidor-api.md) · [Datos y análisis](docs/tecnico/04-datos-y-analisis.md) | Detalle técnico de cada pieza |
| 📨 | [Alertas y Telegram](docs/tecnico/05-alertas-y-telegram.md) · [Panel web](docs/tecnico/07-panel-web.md) | Detalle técnico |
| 🎤 | [Guía para explicarlo](docs/tecnico/10-guia-para-explicarlo.md) | Para presentar el proyecto |
| 🧪 | [Prueba de laboratorio del PWM](docs/pruebas/LAB-VENTILADOR-PWM.md) · [Prueba por temperatura](docs/pruebas/PRUEBA-VENTILADOR-TEMPERATURA.md) | Protocolos de prueba |

<sub>Los documentos técnicos citan rutas del repositorio completo del proyecto; aquí solo está una parte del código.
Los PDF se generan con LaTeX desde <a href="docs/latex"><code>docs/latex</code></a>.</sub>

---

## 🚀 Probarlo

```text
solarsys/
├── firmware/     🧠 módulos de la placa: curva PWM, estrategias de pulsos, psicrometría
├── tests/        ✅ 126 pruebas de esos módulos (pytest)
├── panel/        💻 curva del panel y ventilador animado (TypeScript + React), 14 pruebas (vitest)
└── docs/         📚 reporte, guía, documentación técnica, pruebas e imágenes
```

**Firmware** (Python 3.10 o más reciente; los módulos son MicroPython puro y también corren en la PC):

```bash
pip install pytest
pytest tests
```

**Panel** (Node 20 o más reciente):

```bash
cd panel
npm install
npm test
```

**Documentos** (con [Tectonic](https://tectonic-typesetting.github.io)):

```bash
cd docs/latex
tectonic -X compile reporte.tex
```

---

## 🔗 Proyectos relacionados

| Repositorio | Qué es |
|---|---|
| 📡 **[davis-sdr-greenhouse-v2](https://github.com/Sibajx/davis-sdr-greenhouse-v2)** | El receptor de la estación Davis con radio SDR que le da a Solarsys el clima de afuera ([panel en vivo](https://davis.s-dev.win)) |
| 📄 **[davis-sdr-greenhouse](https://github.com/Sibajx/davis-sdr-greenhouse)** | La versión 1.0 de ese receptor, la del artículo en *IJSAMI* (2026) |

---

## 🙌 Créditos

- **Sol** ([@solcruzmartinez19-code](https://github.com/solcruzmartinez19-code)) es la dueña del proyecto y creó el
  sistema original: lectura de sensores por Modbus, banco de prueba, MQTT con Grafana, puente de la estación Davis,
  diagrama eléctrico, modelo del secador y fotos del hardware. Este repositorio usa ese material con su permiso.
- **Equipo del proyecto FASBIT**: control con pulsos, servidor y panel web, varios secadores, ventilador de
  velocidad variable, seguridad, despliegue, pruebas y documentación (desde el 19 de noviembre de 2026).
- **Claude** (Anthropic) colaboró como asistente de programación: código, pruebas, documentación e imágenes,
  siempre con la guía y revisión del equipo.

## 📄 Licencia

[MIT](LICENSE): puedes usar, copiar y modificar el código y los documentos, siempre que conserves el aviso de
licencia y des crédito.
