# Prueba en el laboratorio: ventilador de velocidad variable (secador-2)

Guía corta para probar el control de velocidad por temperatura con el aire acondicionado y el calentador.
Diseño completo: `docs/superpowers/specs/2026-12-14-ventilador-pwm-secador2-design.md`.

## 1. Qué subir a la placa

Firmware **1.8.0** de la rama `claude/ventilador-pwm-secador2` (todo `firmware_micropython/*.py`; el archivo nuevo
es `velocidad.py`). Con la placa en USB:

```bash
CONFIG_PLACA=~/ruta/a/tu/config-secador-2.py herramientas_pc/cargar_placa.sh
```

Agrega estas líneas al `config.py` de secador-2 (no hace falta tocar nada más; la placa de relé no las lleva):

```python
TIPO_SENSORES = "ds18b20"
SENSORES = [
    ("TH1", 4, "referencia GPIO 4"),
    ("TH2", 5, "control GPIO 5"),
    ("TH3", 6, "referencia GPIO 6"),
]
VENTILADOR_PWM = True
PIN_PWM_VENTILADOR = 7
PWM_FREQ_HZ = 25000
VENT_SENSOR = "TH2"     # la sonda del GPIO 5 manda
VENT_DUTY_MIN = 35      # provisional: cámbialo por el que salga en la calibración (paso 2)
WATCHDOG_ACTIVO = False # solo en el laboratorio, para poder parar con Ctrl+C; vuelve a True al terminar
```

Para el panel (curva editable, velocidad del pulso manual, «Ventilador al N %») el servidor también tiene que correr
esta rama. Sin eso, la placa funciona igual con la curva por omisión (26 / 32 / 40 °C) y los pulsos van al 100 %.

Al arrancar, la placa imprime por USB en cada ciclo (cada 10 s) una línea así:

```
PWM duty=35% curva TH2=24.31
```

El ventilador arranca al **100 %** y lo mantiene el primer ciclo (el DS18B20 aún no tiene lectura); luego baja a la curva.

## 2. Calibrar el duty mínimo

Objetivo: el duty más bajo al que el ventilador **arranca solo desde parado** y gira estable. Por debajo se para y no
mueve aire, así que la curva nunca baja de `VENT_DUTY_MIN`.

**Opción A, por USB (sin servidor).** Detén el programa con Ctrl+C (`mpremote connect /dev/ttyACM0 repl`) y prueba
a mano:

```python
from machine import Pin, PWM
import time
p = PWM(Pin(7), freq=25000, duty_u16=0)
for d in (60, 50, 45, 40, 35, 30, 25, 20):
    p.duty_u16(0); time.sleep(3)             # parado
    p.duty_u16(65535 * d // 100); time.sleep(5)
    print(d, "%: ¿arrancó solo y gira parejo?")
    input()
p.duty_u16(65535)
```

**Opción B, desde el panel.** Control → Pulso manual: duración 30 s y «Velocidad» 50, 40, 30, 25… (el pulso va
exactamente a esa velocidad aunque sea menor que la curva). Pon antes la estrategia libre en **testigo**.

Con el número que salga (p. ej. se para en 25 % y arranca en 30 %), pon `VENT_DUTY_MIN` = ese valor **+ 5** (35) y
vuelve a cargar `config.py`.

**Si a duty bajo zumba, chilla o gira a tirones:** cambia `PWM_FREQ_HZ = 100` (o 50) y repite la calibración. Los
ventiladores de PC de 2 hilos a veces se comportan mejor a baja frecuencia; a 100 Hz se oye un leve tic, es normal.

## 3. Prueba con aire acondicionado y calentador

Deja la estrategia libre en **testigo** (no hay pulsos automáticos). La curva por omisión es:

| Sonda TH2 (GPIO 5) | Duty esperado (con mínimo 35 %) |
|---|---|
| ≤ 26 °C | 35 % |
| 29 °C | 53 % |
| 32 °C | 70 % |
| 36 °C | 85 % |
| ≥ 40 °C | 100 % |

1. **Normal (aire acondicionado, 20–26 °C):** el ventilador nunca se para; queda en el mínimo.
2. **Calentador acercándose a TH2:** el duty sube con la temperatura en cada ciclo (10 s). Al subir sigue al
   instante.
3. **Quitar el calentador:** baja, pero solo cuando la temperatura cae más de 0,5 °C desde la última usada
   (histéresis): no debe oscilar entre dos valores en cada ciclo.
4. **Falla segura:** desconecta el cable de datos de la sonda del GPIO 5. Tras unos 30 s (3 ciclos sin lectura) el
   duty va a **100 %** con `falla_sensor`. Reconéctala: vuelve a la curva.
5. **Las sondas de los GPIO 4 y 6** (TH1 y TH3) se reportan pero no cambian la velocidad: caliéntalas y el duty no
   debe moverse.
6. **Pausa:** Control → Pausar. El ventilador se apaga. Reanudar: 1 s al 100 % y vuelve a la curva.

Anota por ciclo la hora, TH1/TH2/TH3 y el duty (las líneas `PWM duty=…` y `@S {...}` del USB sirven de registro:
`mpremote connect /dev/ttyACM0 repl | tee prueba-lab.log`). El duty todavía no se guarda en la base del servidor.

## 4. Ajustar la curva

Desde el panel (Control → «Velocidad del ventilador»): normal hasta, alta desde, al 100 % desde, velocidad normal,
velocidad al entrar en alta e histéresis. La placa los toma en su siguiente envío (~10 s); el panel muestra la curva
resultante y no deja guardar temperaturas fuera de orden.

## 5. Volver atrás

Quita `VENTILADOR_PWM = True` del `config.py` (o ponlo en `False`) y recarga: la placa vuelve al relé de siempre.
Al terminar el laboratorio, `WATCHDOG_ACTIVO = True`.
