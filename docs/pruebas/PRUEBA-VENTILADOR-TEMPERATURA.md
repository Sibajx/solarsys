# Prueba: el ventilador de secador-2 acelera cuando sube la temperatura

Unos 30 minutos. Se hace con la placa ya cargada (ver `docs/ALTA-SECADOR2-PASOS.md`) y el panel web del
proyecto abierto.

## Qué necesitas

- La placa de secador-2 con sus 3 sondas, el MOSFET y el ventilador conectados.
- La fuente de 12 V del ventilador y la alimentación de la placa (USB o 5 V).
- Una secadora de pelo (o un foco incandescente) para calentar una sonda.
- Un celular o laptop con una cuenta **operador** o **admin** en Solarsys.
- Opcional: un termómetro para comparar, y una hoja o el celular para anotar.

**Cuidado:** calienta solo la sonda. No apuntes la secadora a la placa, al MOSFET ni a los cables, y no la acerques a
menos de 15 cm.

## Paso a paso

### 1. Encender

1. Conecta primero la fuente de 12 V del ventilador y luego la alimentación de la placa.
2. Al arrancar, el ventilador gira **al 100 %** unos segundos: es la falla segura mientras la placa hace su primera
   lectura. Después baja a la velocidad que le toca por la temperatura (normalmente al **30 %**, el mínimo).

### 2. Ver que la placa está en línea

1. Entra a el panel web del proyecto con tu cuenta.
2. Arriba, en el selector de secador, elige **secador-2**.
3. Arriba a la derecha debe decir **En línea**, con la última lectura de hace menos de 30 s.
4. Si dice **Placa sin conexión**: revisa el Wi-Fi y la alimentación de la placa, o sigue la tabla «Si algo falla» de
   `docs/ALTA-SECADOR2-PASOS.md`. No sigas hasta que esté en línea.

### 3. Revisar la configuración

En **Placa → Configuración de la placa**, comprueba:

| Dato | Debe decir |
|---|---|
| Firmware | 1.8.0 |
| Ventilador | velocidad variable (PWM) en GPIO 7, 25000 Hz |
| Velocidad mínima | 30 % |
| Sonda que manda | TH2 (la del GPIO 5) |

### 4. Revisar la curva

En **Control → Velocidad del ventilador**, la curva por omisión es:

| Temperatura de TH2 | Velocidad esperada |
|---|---|
| 26 °C o menos | 30 % |
| 27 °C | ≈ 37 % |
| 29 °C | 50 % |
| 32 °C | 70 % |
| 36 °C | 85 % |
| 40 °C o más | 100 % |

**Para que la prueba sea más rápida** (opcional): baja los cortes a **24 / 28 / 32 °C** y pulsa **Guardar curva y
enviar a la placa**. Así la sonda llega antes a cada tramo. Anota los valores originales para dejarlos igual al final
(paso 11).

### 5. Tomar la lectura de partida

En **En vivo**:

1. Anota la temperatura de **TH2** y la velocidad: arriba dice «Ventilador **al N %**».
2. Con la sonda a temperatura ambiente (menos de 26 °C), debe decir **al 30 %**, «según la temperatura».

### 6. Calentar la sonda de control

1. Apunta la secadora a la sonda **TH2 (GPIO 5)**, a unos 20–30 cm.
2. Cada 10 s llega una lectura nueva. Anota la hora, la temperatura de TH2 y la velocidad, y escucha el ventilador.
3. **Resultado esperado:** la velocidad sube con la temperatura, como en la tabla del paso 4, y el ventilador suena
   más fuerte. Arriba de 40 °C (o de 32 °C con la curva rápida) llega al **100 %**.

### 7. Quitar el calor

1. Aparta la secadora y deja que la sonda se enfríe.
2. **Resultado esperado:** la velocidad baja, pero con un pequeño retraso: solo cambia cuando la temperatura baja más
   de 0.5 °C. Es la histéresis, y es normal: evita que el ventilador cambie con cada décima de grado.

### 8. Comprobar que solo manda TH2

1. Calienta la sonda **TH1 (GPIO 4)** o **TH3 (GPIO 6)**.
2. **Resultado esperado:** su temperatura sube en En vivo, pero la velocidad **no cambia**.

### 9. Pulso manual y pausa

1. En **Control → Pulso manual**, pon duración **30 s** y velocidad **80** y manda el pulso.
2. **Resultado esperado:** en 10 s o menos sube al 80 % («pulso en curso»); al terminar vuelve a la curva.
3. Pulsa **Pausar ventilador** y confirma. El ventilador se detiene («control en pausa»).
4. Pulsa **Reanudar ventilador**. Da 1 s al 100 % para arrancar y vuelve a la curva.

### 10. Falla segura (opcional)

1. Desconecta el conector de la sonda **TH2**.
2. **Resultado esperado:** en unos 20 s el ventilador va al **100 %** con «sin lectura de la sonda».
3. Vuelve a conectarla: en el siguiente ciclo regresa a la curva.

### 11. Cerrar la prueba

1. Si cambiaste la curva en el paso 4, regrésala a los valores originales y guárdala.
2. Guarda tus anotaciones. Desde **En vivo → Descargar CSV** bajas las temperaturas del rato de la prueba. La
   velocidad todavía no se guarda por lectura, así que de ella solo tienes tus notas o capturas.

## Hoja para anotar

| Hora | TH2 (°C) | Velocidad (%) | Qué se oye o se ve |
|---|---|---|---|
| | | | |
| | | | |
| | | | |

## Si algo no sale

| Qué pasa | Qué revisar |
|---|---|
| No aparece «Ventilador al N %» | La placa no tiene el firmware 1.8.0 o `VENTILADOR_PWM = True`: revisar «Ventilador» en Placa → Configuración de la placa. |
| La velocidad no cambia al calentar | ¿Estás calentando la sonda del GPIO 5? Calienta otra y mira cuál sube en En vivo. |
| Se queda en 100 % aunque esté frío | Dice «sin lectura de la sonda»: revisa el conector de TH2. |
| A velocidad baja el ventilador zumba o se detiene | Hay que subir `VENT_DUTY_MIN` o cambiar `PWM_FREQ_HZ` a 100 en la config de la placa (eso lo hace quien carga la placa). |
| El botón de pulso o la curva no se puede usar | Tu cuenta es observador: un admin la cambia a operador en Usuarios. |
