# 10 · Guía para explicarlo

Este capítulo no agrega técnica nueva: ordena lo de los capítulos 01–09 para que puedas **contarlo** con seguridad,
según el tiempo y el público. Cada afirmación remite al capítulo donde está el detalle.

---

## 1. En 1 minuto (pasillo, presentación rápida)

> Tenemos un secador solar y queremos saber cómo ventilarlo para que seque más rápido. Pusimos sensores de
> temperatura y humedad adentro y afuera, una báscula bajo una charola y un ventilador controlado por una placa
> ESP32. La placa compara cuánta agua lleva el aire de adentro contra el de afuera y, cuando conviene, da un pulso de
> aire: saca el aire húmedo sin perder todo el calor. Todo se registra cada 10 segundos y se manda a un servidor
> (Solarsys), donde se ve en vivo, se controla desde el navegador, se organizan experimentos que comparan
> estrategias contra un testigo, y se exportan los datos. Si algo falla —un sensor, la red, la estación
> meteorológica— llega un aviso por Telegram.

## 2. En 5 minutos (asesor, compañero técnico)

1. **El problema** (cap. 01 §1): el aire caliente se satura de agua; ventilar todo el tiempo pierde calor; no
   ventilar frena el secado y puede condensar. Hipótesis: ventilar **a pulsos** guiados por la humedad absoluta.
2. **Qué se mide** (cap. 02): T y HR en la entrada (TH1), charola inferior (TH2), charola superior (TH3) y salida
   (TH4, opcional); peso de una charola; corriente del ventilador; y del exterior, la estación Davis (radiación
   solar, T, HR, viento).
3. **Cómo decide** (cap. 01 §7, cap. 02): cada 10 s calcula la humedad absoluta con la fórmula de Magnus a la
   presión de Oaxaca (84 kPa). Con la estrategia `humedad`, si adentro hay ≥ 2 g/kg más agua que afuera y el interior
   está a ≥ 35 °C, da un pulso; lo corta si la temperatura cae más de 3 °C. Hay estrategias por tiempo, de
   exploración (parámetros al azar para generar datos) y testigo (nunca ventila).
4. **Por qué es seguro** (cap. 02, seguridad): el control vive en la placa, no en el servidor. Un pulso no pasa de
   10 min, el ventilador no pasa de 20 min por hora, el relé es normalmente abierto y un watchdog reinicia la placa si
   se cuelga. Sin internet sigue controlando y guarda ~11 h de lecturas.
5. **Cómo se experimenta** (cap. 04): una corrida es un plan de bloques alternados de estrategias el mismo día. Cada
   bloque se resume y se compara contra el testigo, normalizando por la energía solar recibida (kWh/m²). La báscula
   da la pérdida real de agua y la velocidad de secado en g/h.
6. **Qué ve la gente** (cap. 07): un panel web con login y roles (admin, operador, observador): En vivo, Control,
   Corridas con su reporte, Comparar, Histórico, Interior y exterior (correlación con el sol y energía por día),
   Placa, Usuarios.
7. **Cómo se opera** (cap. 09): un servidor con Docker (API + PostgreSQL), detrás de Cloudflare; respaldos cifrados
   diarios; la placa se actualiza a distancia con firmas.
8. **Secar sin meter mano** (cap. 01 §5.6): con la fruta puesta no se abre el secador ni se rotan charolas. El panel
   dice antes de iniciar si **conviene arrancar hoy** (sol y lluvia), durante la corrida **a qué hora estará seca**
   (con la báscula y el pronóstico), y al terminar da la **ficha del lote** (temperatura máxima, minutos arriba del
   tope, masa que quedó, color). Para cuidar el color, la placa ventila sola si una charola se acerca al tope de la
   fruta (firmware 1.5.0) y el tope baja al final del secado (1.6.0).

## 3. En 20 minutos (evaluación, defensa)

Usa este guion, con una diapositiva o pizarra por punto:

| # | Tema | Qué mostrar | Capítulo |
|---|---|---|---|
| 1 | Problema y objetivo | Esquema del secador, la idea del pulso | 01 §1 |
| 2 | Hardware | Diagrama de la arquitectura (01 §4): sensores, placas, relé, báscula, Davis | 01, 02 |
| 3 | Humedad absoluta | Por qué no basta la HR; fórmula de Magnus; ejemplo numérico | 04 §12 |
| 4 | El ciclo de 10 s | Leer → calcular → decidir → seguridad → relé → guardar → enviar | 02 §3 |
| 5 | Estrategias | Tabla de 01 §7 | 02 |
| 6 | Seguridad física | Límites de la placa, relé NA, watchdog, qué pasa sin red | 02 |
| 7 | Comunicación | HTTPS iniciado por la placa, lotes con `seq`, idempotencia, comandos en la respuesta | 01 §5.1–5.2, 03 |
| 8 | Datos | 19 tablas, CSV por minuto con diccionario de datos | 03, 04 |
| 9 | Experimentos | Corrida, bloques, testigo, normalización por kWh/m², curva y velocidad de secado | 04 |
| 10 | Panel | Recorrido en vivo por las pantallas | 07 |
| 11 | Alertas | Antirrebote, ejemplos reales (sensor trabado, Davis sin datos) | 05 |
| 12 | Ciberseguridad | Roles, 2FA, tokens de dispositivo con hash, Cloudflare, modelo de amenazas | 06 |
| 13 | Operación | Despliegue, respaldos, OTA con regreso automático | 09, 02 |
| 14 | Pruebas | 1 192 del servidor, 302 del panel, 366 del firmware, 92 de la consola | todos |
| 15 | Secar sin meter mano | Hora estimada de término, «¿conviene arrancar hoy?», ficha del lote, tope de la fruta por etapa | 01 §5.6, 04, 05, 07 |
| 16 | Límites y siguiente paso | Hallazgos pendientes; área del colector para la eficiencia; red neuronal | 11 |

## 4. Glosario

| Término | Explicación corta |
|---|---|
| **Humedad relativa (HR)** | Qué tan cerca está el aire de saturarse, en %. Cambia con la temperatura aunque el agua sea la misma. |
| **Humedad absoluta / razón de humedad** | Gramos de vapor por kg de aire seco (g/kg). No cambia al calentar; sirve para comparar adentro contra afuera. |
| **Punto de rocío** | Temperatura a la que el aire se satura y el agua se condensa. |
| **Margen de condensación** | Temperatura menos punto de rocío; a 0 °C se condensa sobre el producto. Se avisa bajo 2 °C con corrida activa. |
| **VPD** | Déficit de presión de vapor: cuánta «sed» tiene el aire; más VPD, más rápido evapora. |
| **Pulso** | Un intervalo con el ventilador encendido, con inicio, fin, motivo y parámetros. |
| **Estrategia** | Regla que decide los pulsos: testigo, tiempo, humedad, exploración, manual. |
| **Corrida** | Un experimento con nombre, producto y un plan de bloques. |
| **Bloque** | Un tramo de la corrida con una estrategia y parámetros fijos. |
| **Testigo** | Bloque sin ventilar: la referencia contra la que se compara. |
| **kWh/m²** | Energía solar que llegó por metro cuadrado; multiplicada por el área del colector da la energía recibida. |
| **Modbus RTU / RS-485** | Protocolo y cable con que la placa pregunta a cada sensor por su número. |
| **`seq`** | Número consecutivo de cada lectura; evita duplicados y revela huecos. |
| **Idempotencia** | Mandar lo mismo dos veces deja el mismo resultado que mandarlo una vez. |
| **Antirrebote** | Una condición debe durar 180 s para avisarse; evita alertas por un dato suelto. |
| **SSE** | Server-Sent Events: el servidor empuja datos al navegador para la vista En vivo. |
| **OTA** | Actualizar el firmware a distancia, firmado, con regreso automático si falla. |
| **Avance (del secado)** | De 0 a 1: cuánto del peso que la fruta puede perder ya perdió (perder el 80 % es 1). Lo mide la placa con la báscula y el servidor lo repite igual. |
| **Tope de la fruta** | Temperatura de las charolas (55 °C por omisión) arriba de la cual la fruta se oscurece. Puede bajar al final del secado («tope por etapa»). |
| **Sol útil** | Hora con radiación de 200 W/m² o más: el secado va con ese sol, no con el reloj. |
| **Hora estimada de término** | A qué hora el peso llegará al de «seca», según el ritmo de secado y el pronóstico. Sin pronóstico no hay hora. |
| **Ficha del lote** | Resumen del reporte para decidir si el lote se vende: temperatura máxima, minutos arriba del tope, masa y color. |
| **HMAC-SHA256** | Firma con una clave secreta compartida; solo quien la tiene puede firmar. |
| **Watchdog** | Temporizador que reinicia la placa si el programa deja de responder 60 s. |
| **2FA / TOTP** | Segundo factor: un código de 6 dígitos que cambia cada 30 s en una app del teléfono. |
| **Rol** | Nivel de permiso: observador (ve), operador (además controla), admin (además administra personas). |
| **Cloudflare Tunnel / Access** | Publica el servidor sin abrir puertos; Access puede exigir otra identificación antes. |
| **Tailscale** | Red privada entre equipos; por ahí el servidor lee la Raspberry de la Davis. |

## 5. Preguntas difíciles y cómo responderlas

1. **¿Qué pasa si se cae internet en plena corrida?** La placa sigue controlando con su reloj y su horario de
   bloques, guarda hasta ~11 h de lecturas en la flash y las sube al volver la red. Los botones del panel no llegan
   mientras tanto. (cap. 02)
2. **¿Puede alguien desde la web dejar el ventilador prendido para siempre?** No. La seguridad está en la placa:
   10 min máximo por pulso, 20 min por hora, y los comandos viejos (> 120 s) se ignoran. (cap. 02)
3. **¿Cómo saben que una estrategia es mejor y no que ese día hubo más sol?** Se alternan bloques el mismo día, se
   compara contra el testigo y se normaliza por la energía solar medida por la Davis. (cap. 04)
4. **¿Por qué humedad absoluta y no relativa?** Porque la relativa baja sola al calentar el aire aunque no haya
   salido agua; la absoluta mide el agua real. (cap. 04 §12)
5. **¿Qué tan exactos son los sensores?** Miden en pasos de 0.1 °C y 0.1 % HR. TH1 marca ~6 °C menos que la Davis;
   falta calibrarlo poniendo los sensores juntos junto a la Davis 1 h (pendiente en `docs/PREGUNTAS.md`).
6. **¿Cómo evitan datos duplicados o perdidos?** Cada lectura lleva `seq`; el servidor guarda sin duplicar y la
   placa solo borra lo que el servidor confirmó. (cap. 02, 03)
7. **¿Qué pasa si la estación Davis deja de mandar?** Desde el 20 nov llega una alerta tras 30 min. Ya hubo cortes
   de 1 a 60 días en su Raspberry; esos datos no se recuperan. (cap. 05)
8. **¿Quién puede controlar el secador?** Solo operadores y admins con login; los admins deben tener 2FA. Los
   observadores solo ven. (cap. 06)
9. **¿Cómo se actualiza la placa sin ir al sitio?** OTA firmada; si la versión nueva no confirma tras 3 envíos, al
   cuarto arranque vuelve sola a la anterior. En el panel (Placa) se ve si tiene la versión más reciente y qué trae cada
   una. (cap. 02, 07)
10. **¿Por qué MicroPython y no C?** Iteración rápida entre experimentos, OTA simple y lógica probada en PC; las
    partes críticas (seguridad) son simples y están probadas. (cap. 01 §8)
11. **¿Los datos sirven para una red neuronal?** Sí: cada lectura sabe qué estrategia, parámetros y bloque estaban
    activos; la estrategia de exploración genera combinaciones variadas; el CSV por minuto une interior, Davis y
    bitácora con su diccionario de datos. (cap. 04)
12. **¿Cuánta agua se sacó?** La báscula da la pérdida real (g y g/h). Sin báscula, se estima con el caudal del
    ventilador y la diferencia de humedad absoluta durante los pulsos. (cap. 04)
13. **¿Y la eficiencia del colector?** Falta el **área del colector** (pendiente en `docs/PREGUNTAS.md`). La energía
    por m² ya se calcula; con el área sale η = ṁ·cp·ΔT / (G·A).
14. **¿Qué pasa si roban el token de la placa?** Podría mandar lecturas falsas, pero no controlar nada en el
    servidor ni leer datos de personas; el token se guarda como hash y se rota. (cap. 06)
15. **¿Cómo se respaldan los datos?** Respaldo diario cifrado de la base; un segundo equipo jala una copia cada día y se guarda
    180 días. (cap. 09, 11)
16. **¿Por qué no se abre el secador a ver cómo va?** Abrir enfría y pierde calor, y mover charolas cambia el peso. Por
    eso hay una hora estimada de término y avisos: la báscula y el pronóstico dicen cuándo está lista, sin abrir. Es una
    estimación que se equivoca hacia lo temprano (lado seguro para el color), y sin pronóstico no se da. (cap. 05 §6.1)
17. **¿Y si una charola se acerca al tope de la fruta?** Con firmware 1.5.0 o más la placa ventila sola si afuera está
    más fresco; con uno anterior, el panel y Telegram sugieren un pulso. Si la alerta pasa a «muy caliente», el panel dice «No abras
    el secador», sugiere el pulso y, si sigue subiendo, revisar desde afuera que el ventilador gire y avisar a quien
    administra. Nunca se pide abrir ni mover charolas. (cap. 05)

## 6. Demostración en vivo sugerida

1. Abrir **En vivo**: flujo TH1 → TH2 → TH3, margen al rocío bajo TH2/TH3, radiación.
2. **Interior y exterior**: energía solar por día y la relación calor–sol.
3. **Corridas → Reporte** de una corrida: tabla por bloque, comparación contra testigo, curva de peso.
4. **Histórico**: descargar el CSV por minuto y abrir el diccionario de datos.
5. Mostrar una alerta real en Telegram (o la bitácora de eventos).
6. Terminal: la consola de la placa (pestaña En vivo) si hay una placa conectada.
