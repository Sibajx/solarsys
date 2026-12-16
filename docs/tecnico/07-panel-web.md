# 07 · Panel web (React)

**En una frase:** el panel web es una aplicación de una sola página (SPA, *single-page application*: una página que
cambia de pantalla sin recargar) escrita en React + TypeScript, que el mismo servidor FastAPI entrega desde
`servidor/web/dist`, y que deja ver en vivo el secador, controlarlo según el rol de cada persona, armar y comparar
corridas, revisar la placa, descargar datos y administrar cuentas.

**Dónde vive:** todo bajo `servidor/web/`:

- `package.json`, `package-lock.json`, `vite.config.ts`, `vitest.config.ts`, `tsconfig.json`: herramientas.
- `index.html` y `public/` (tema sin parpadeo, manifiesto PWA, íconos, logo).
- `src/`: el código. `src/main.tsx` arranca, `src/App.tsx` es el cascarón; `src/api.ts`, `src/datos.ts`,
  `src/sesion.tsx`, `src/permisos.ts`, `src/formato.ts`, `src/psicrometria.ts`, `src/tema.ts`, `src/imprimir.ts`,
  `src/exportar.ts`, `src/zip.ts` son la lógica compartida; `src/componentes/` las piezas; `src/vistas/` las pantallas;
  `src/estilos.css` todo el estilo; `src/pruebas/` el arnés de pruebas.
- `herramientas/generar_iconos.py`: genera los PNG del ícono.
- `.taste-skill/`: capturas y reportes JSON de una revisión de diseño (antes/después de las pantallas
  En vivo, Control, Corridas y Placa). No forman parte del panel compilado.
- Fuera de `web/`, pero necesarios para entender cómo se sirve: `servidor/Dockerfile:5-11,31` y
  `servidor/app/main.py:31-44,116-171`, `servidor/app/config.py:43`.

---

## 1. Mapa del área

| Archivo | Responsabilidad | Líneas |
|---|---|---|
| `servidor/web/package.json` | Dependencias y scripts (`dev`, `build`, `typecheck`, `test`) | 29 |
| `servidor/web/vite.config.ts` | Compilador Vite: proxy `/api` → `127.0.0.1:8030`, salida `dist` | 12 |
| `servidor/web/vitest.config.ts` | Pruebas: jsdom + `src/pruebas/preparar.ts` | 9 |
| `servidor/web/tsconfig.json` | TypeScript estricto, sin emitir (Vite compila) | 18 |
| `servidor/web/index.html` | Página única, PWA, tema sin parpadeo | 24 |
| `servidor/web/public/tema.js` | Aplica claro/oscuro antes de pintar | 10 |
| `servidor/web/public/manifest.webmanifest` | Manifiesto para instalar el panel como app | 16 |
| `src/main.tsx` | Monta `<App/>` en `#raiz` | 10 |
| `src/App.tsx` | Cascarón: sesión, rutas por hash, menú lateral, barra | 161 |
| `src/sesion.tsx` | Contexto de sesión: entrar, salir, 2FA, sesión vencida, `usePermiso` | 138 |
| `src/permisos.ts` | Roles, comparación de roles, rol efectivo | 23 |
| `src/api.ts` | Tipos de datos y cliente HTTP de `/api/v1` | 481 |
| `src/datos.ts` | `useCarga` (carga + sondeo), flujo en vivo SSE, `useAgrupado`, `useReloj` | 187 |
| `src/formato.ts` | Números, horas en zona de Oaxaca, textos del dominio | 122 |
| `src/psicrometria.ts` | Punto de rocío (Magnus) y margen de condensación | 21 |
| `src/tema.ts` | Preferencia de tema, `colorReal`, `temaTemporal` | 94 |
| `src/imprimir.ts` | Imprimir siempre en tema claro | 29 |
| `src/exportar.ts` | Gráficas a PNG fuera de pantalla, descargar archivos | 158 |
| `src/zip.ts` | Generador de .zip sin compresión, hecho a mano | 105 |
| `src/componentes/comunes.tsx` | Diálogo de confirmación, ciclo de vida de comandos, íconos | 276 |
| `src/componentes/estado.tsx` | `ProveedorEstado`: estado de placa + parámetros al día | 44 |
| `src/componentes/acciones.tsx` | `usePulsoAhora`: pulso manual con confirmación | 55 |
| `src/componentes/Grafica.tsx` | Serie de tiempo con uPlot + franjas de pulsos | 196 |
| `src/componentes/Dispersion.tsx` | Dispersión x–y en SVG con recta de ajuste | 84 |
| `src/componentes/Tarjeta.tsx` | Tarjeta de valor con tendencia y minigráfica | 94 |
| `src/componentes/Alertas.tsx` | Alertas abiertas con «qué hacer» | 73 |
| `src/componentes/BarraSuperior.tsx` | Estado de placa, reloj, tema, menú de perfil | 286 |
| `src/componentes/ConfigPlaca.tsx` | Configuración reportada por la placa (solo lectura) | 92 |
| `src/componentes/DialogoClave.tsx` | Diálogo de contraseña nueva | 115 |
| `src/componentes/SoloLectura.tsx` | Aviso «Solo lectura» con la razón | 12 |
| `src/componentes/Logo.tsx` | Logo SVG | 12 |
| `src/vistas/Vivo.tsx` | En vivo | 510 |
| `src/vistas/Control.tsx` | Control: pausa, pulso, estrategia libre, comandos | 390 |
| `src/vistas/Corridas.tsx` | Lista de corridas y formulario de corrida nueva | 322 |
| `src/vistas/CorridaVista.tsx` | Una corrida: plan, comparación por estrategia, bloques | 345 |
| `src/vistas/ReporteCorrida.tsx` | Reporte imprimible de una corrida | 241 |
| `src/vistas/Comparar.tsx` | Comparar 2–4 corridas | 226 |
| `src/vistas/Historico.tsx` | Rango libre, gráficas, CSV y .zip | 308 |
| `src/vistas/Exterior.tsx` | Interior y exterior (contra la Davis) | 308 |
| `src/vistas/Aprendizaje.tsx` | Aprendizaje: perfil por hora y bloques para aprender | 205 |
| `src/vistas/Placa.tsx` | Salud, firmware, báscula, bitácora | 328 |
| `src/vistas/Usuarios.tsx` | Administración de cuentas (admin) | 278 |
| `src/vistas/Cuenta.tsx` | Mi cuenta: Telegram + 2FA | 226 |
| `src/vistas/DosPasos.tsx` | Verificación en dos pasos | 219 |
| `src/vistas/Entrar.tsx` | Login (contraseña y código) | 209 |
| `src/vistas/ClaveTemporal.tsx` | Cambio obligatorio de contraseña temporal | 77 |
| `src/estilos.css` | Sistema de diseño completo | 661 |
| `src/pruebas/*.ts`, `src/**/*.test.ts(x)` | Arnés y pruebas con Vitest | ~1 400 |

(En adelante `src/` significa `servidor/web/src/`.)

### Flujo principal

```mermaid
flowchart TD
  HTML[index.html + public/tema.js] --> MAIN[main.tsx]
  MAIN --> APP[App: ProveedorSesion]
  APP --> RAIZ{Raiz: fase de la sesión}
  RAIZ -- cargando --> VACIO[pantalla vacía aria-busy]
  RAIZ -- sin-conexion --> REINT[Sin conexión + Reintentar]
  RAIZ -- fuera --> ENTRAR[Entrar: contraseña → código 2FA]
  RAIZ -- dentro + clave_temporal --> TEMP[ClaveTemporal]
  RAIZ -- dentro --> PE[ProveedorEstado: /estado + /parametros]
  PE --> PC[ProveedorComandos: /comandos]
  PC --> CASC[Cascarón: menú + barra + Alertas]
  CASC --> RUTA{hash #/...}
  RUTA --> V1[Vivo] & V2[Control] & V3[Corridas / CorridaVista / Reporte / Comparar]
  RUTA --> V4[Histórico] & V5[Exterior] & V5b[Aprendizaje] & V6[Placa] & V7[Usuarios solo admin] & V8[Cuenta]
  SSE[(EventSource /api/v1/vivo)] -. lectura/pulso/estado/comando/davis/corrida .-> PE & PC & V1 & V3 & V6
```

### Sesión, sondeo y flujo en vivo

```mermaid
sequenceDiagram
  participant N as Navegador (panel)
  participant S as FastAPI
  N->>S: GET /api/v1/yo (cookie __Host-solarsys)
  alt 200
    S-->>N: Persona {usuario, rol, falta_2fa, clave_temporal...}
    N->>S: GET /estado, /parametros, /comandos (en paralelo)
    N->>S: GET /vivo (EventSource, una sola conexión)
    loop cada evento
      S-->>N: event: lectura | pulso | estado | comando | comando_nuevo | davis | corrida
      N->>S: recargas agrupadas con cabecera X-Solarsys-Auto: 1
    end
    S-->>N: event: sesion_vencida (cada 15 s el servidor revisa la sesión)
    N->>N: EVENTO_SESION_VENCIDA → vuelve al login con aviso
  else 401
    N->>N: pantalla Entrar
  else red caída
    N->>N: «Sin conexión con el servidor» + Reintentar
  end
```

---

## 2. Herramientas y compilación

### 2.1 `package.json` — dependencias y por qué

`servidor/web/package.json:1-29`

- **Dependencias de ejecución (solo tres):**
  - `react` y `react-dom` **19.3.1**: la biblioteca de interfaz. Todas las versiones van fijas (sin `^`), así la
    compilación es reproducible; `package-lock.json` fija además las indirectas, y el Dockerfile usa `npm ci`.
  - `uplot` **1.6.32**: gráficas de series de tiempo en `<canvas>`. Es muy ligera (decenas de KB) y rápida con miles
    de puntos; por eso se eligió en vez de librerías más grandes. Se usa en `Grafica.tsx` y `exportar.ts`.
- **Dependencias de desarrollo:** `typescript` 5.9.3, `vite` 6.4.6 + `@vitejs/plugin-react` 5.2.0 (compilador y servidor
  de desarrollo), `vitest` 5.1.0 + `jsdom` 30.1.3 (pruebas en un DOM simulado), `@testing-library/*` (render y clics
  como los haría una persona), `@types/react*`.
- **No hay** enrutador (react-router), ni librería de estado (Redux), ni de estilos (Tailwind), ni de zip, ni de
  fechas. Se resolvió a mano: rutas por hash en `App.tsx`, contextos de React, CSS propio, `zip.ts` propio y
  `Intl.DateTimeFormat`. Decisión: menos dependencias = menos superficie de ataque y menos mantenimiento.
- **Scripts:** `dev` (Vite en :5173), `build` = `tsc -b && vite build` (primero revisa tipos, luego compila),
  `typecheck` = `tsc -b --noEmit`, `preview`, `test` = `vitest run`.

### 2.2 `vite.config.ts`

`servidor/web/vite.config.ts:1-12`

- Plugin de React.
- `server.port: 5173` y `proxy: { "/api": "http://127.0.0.1:8030" }`: en desarrollo el panel corre en Vite y las
  llamadas a `/api` se reenvían al uvicorn local en el puerto 8030, así el navegador ve un solo origen (la cookie de
  sesión y la protección CSRF por origen funcionan igual que en producción). `changeOrigin: false` conserva el
  `Host` original.
- `build: { outDir: "dist", sourcemap: false, chunkSizeWarningLimit: 600 }`: sin mapas de código fuente en
  producción (no se publica el código original); se sube el umbral de aviso de tamaño a 600 KB porque React + uPlot
  van en un solo paquete.

### 2.3 `vitest.config.ts` y `tsconfig.json`

- `servidor/web/vitest.config.ts:1-9` reutiliza la config de Vite y agrega `environment: "jsdom"`,
  `setupFiles: ["./src/pruebas/preparar.ts"]` y `restoreMocks: true` (cada prueba empieza con los *mocks* limpios).
- `servidor/web/tsconfig.json:1-18`: `target ES2022`, `moduleResolution: "bundler"`, `jsx: "react-jsx"`,
  **`strict: true`**, `noUnusedLocals`, `noUnusedParameters`, `noFallthroughCasesInSwitch`, `isolatedModules`,
  `noEmit` (TypeScript solo revisa; Vite traduce). `include: ["src", "vite.config.ts"]`.

### 2.4 `index.html`

`servidor/web/index.html:1-24`

- `lang="es"`, `<meta name="robots" content="noindex">` (el panel no debe aparecer en buscadores),
  `<meta name="color-scheme" content="light dark">`.
- `<script src="/tema.js">` **antes** del CSS y del JS de React: pone el tema correcto en `<html>` antes de pintar
  para que el modo oscuro no «parpadee» en claro.
- Manifiesto PWA con `crossorigin="use-credentials"` (`index.html:11-13`): detrás de Cloudflare Access, la petición
  del manifiesto necesita la cookie de Access; sin ella Access redirige al login y el navegador no reconoce el
  manifiesto. PWA (*progressive web app*) = el panel se puede «instalar» en el teléfono como app.
- `theme-color` distinto para claro (`#5b21b6`) y oscuro (`#0e0b12`).
- `<div id="raiz">` + `<noscript>` + `<script type="module" src="/src/main.tsx">` (Vite lo reemplaza por el paquete
  con huella al compilar).

### 2.5 `public/`

- `public/tema.js:1-10`: lee `localStorage["solarsys.tema"]`; si es `"oscuro"` → oscuro; si es `"claro"` → claro; si
  no hay preferencia, sigue a `prefers-color-scheme` del sistema. Pone `data-theme="dark|light"` y `colorScheme` en
  `<html>`. Es un **archivo aparte y no un script en línea** porque la CSP del servidor solo permite scripts propios
  (`script-src 'self'`, `servidor/app/main.py:33-36`).
- `public/manifest.webmanifest:1-16`: nombre «Solarsys · Secador solar», `display: standalone`, colores, íconos 192,
  512 y 512 *maskable* (recortable por Android).
- `public/logo.svg`, `icono-*.png`, `apple-touch-icon.png`: generados por
  `servidor/web/herramientas/generar_iconos.py:1-51` con Pillow, dibujando la misma figura que `Logo.tsx` (colector
  inclinado con dos charolas y un sol) con sobremuestreo 8× para bordes suaves.

### 2.6 Cómo se compila y cómo lo sirve FastAPI

1. **Local:** `cd servidor/web && npm run build` → `dist/` con `index.html`, `assets/*.js|css` con huella en el
   nombre, y la copia de `public/`. `dist/` y `node_modules/` están en `.gitignore` (no se versionan).
2. **Imagen Docker** (`servidor/Dockerfile:5-11`): una etapa `node:22-alpine` (fijada por *digest*) hace `npm ci` y
   `npm run build`; la etapa de Python copia `/web/dist` a `/app/web` (`servidor/Dockerfile:31`) y fija
   `SOLARSYS_WEB_DIR=/app/web` (`:20`). Sin Docker, `web_dir` vale por omisión `servidor/web/dist`
   (`servidor/app/config.py:43`).
3. **Servir** (`servidor/app/main.py:163-171`): si existe `web_dir`, se monta `StaticFiles(..., html=True)` en `/`. El
   manejador de 404 devuelve `index.html` para cualquier ruta que no empiece por `/api/` (respaldo típico de SPA,
   aunque el panel usa rutas por hash y casi no lo necesita).
4. **Cabeceras** (`servidor/app/main.py:31-44,127-135`): CSP estricta (`default-src 'self'; script-src 'self';
   img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'…`), `X-Frame-Options: DENY`, HSTS, etc.
   Caché: `/assets/*` → `public, max-age=31536000, immutable` (el nombre cambia con cada versión); todo lo demás
   (`index.html`, `tema.js`, manifiesto) → `no-cache`, para que tras un despliegue el panel nuevo aparezca al recargar.
   `img-src data:` es lo que permite mostrar los QR que manda el servidor como `data:` URL.
5. **Protección CSRF** (`servidor/app/main.py:47-60,123-124`): las peticiones que cambian algo y vienen de otro sitio
   (`Sec-Fetch-Site` ajeno u `Origin` distinto del `Host`) se rechazan con 403. El panel siempre llama a su propio
   origen con `credentials: "same-origin"`, así que pasa.
6. **Revisión sin navegador:** `npx tsc -b --noEmit && npx vitest run` (`CLAUDE.md` del proyecto).

---

## 3. Arranque y cascarón

### 3.1 `src/main.tsx`

`src/main.tsx:1-10`: `createRoot(document.getElementById("raiz")!).render(<StrictMode><App/></StrictMode>)` e
importa `estilos.css`. `StrictMode` monta dos veces los efectos en desarrollo para destapar efectos mal limpiados;
el código de datos está escrito para soportarlo (ver contadores de «turno» más abajo).

### 3.2 `src/App.tsx`

**`useRuta()`** (`src/App.tsx:25-37`): lee `window.location.hash`, quita `#/`, por omisión `"vivo"`, y separa por
`/`. Escucha `hashchange` y al cambiar hace `window.scrollTo(0,0)`. **Por qué rutas por hash** (`#/corridas/3`): el
servidor solo tiene que entregar `index.html` en `/`, no hay que configurar rutas en FastAPI ni en Cloudflare, y no
hace falta una librería de rutas.

**`SECCIONES`** (`src/App.tsx:39-47`): menú lateral en este orden: En vivo, Control, Corridas, Histórico, Interior y
exterior, Placa, Usuarios (`soloAdmin: true`). «Mi cuenta» no está en el menú: se abre desde el menú del perfil.
«Comparar» tampoco: vive dentro de Corridas (`enNav`, `:72`).

**Tabla de rutas** (`src/App.tsx:58-70`):

| Hash | Vista |
|---|---|
| `#/vivo` (o vacío, o cualquier ruta desconocida) | `Vivo` |
| `#/control` | `Control` |
| `#/corridas` | `Corridas` |
| `#/corridas/<id>` | `CorridaVista key=id` |
| `#/corridas/<id>/reporte` | `ReporteCorrida key=id` |
| `#/comparar/<id1,id2,...>` | `Comparar ids=leerIds(...)` |
| `#/historico` | `Historico` |
| `#/exterior` | `Exterior` |
| `#/aprendizaje` | `Aprendizaje` |
| `#/placa` | `Placa` |
| `#/usuarios` | `Usuarios` **solo si `esAdmin`**; si no, cae en `Vivo` |
| `#/cuenta` | `Cuenta` |

`key={ruta[1]}` obliga a React a montar de cero la vista al cambiar de corrida (sin arrastrar estado de la anterior).

**Quién ve qué en el cascarón** (`src/App.tsx:52-53`): `esAdmin = puede(rolEfectivo(persona), "admin")`. Con un admin
que no ha activado la verificación en dos pasos, `rolEfectivo` da `"operador"`, así que **no ve Usuarios** y aparece
el aviso `aviso-2fa` (`:114-119`) con enlace a Mi cuenta. Todas las demás secciones se muestran a todos los roles; lo
que cambia es si los botones de acción están activos (ver §5 `usePermiso`).

**Menú móvil** (`src/App.tsx:54-56,97-105`): botón hamburguesa `solo-movil` con `aria-expanded`/`aria-controls`; el
menú se cierra solo al cambiar de sección. El `aria-label` del botón dice en qué sección estás («Menú · Corridas»).

**Barra superior** (`:106-111`): `EstadoPlaca`, `Reloj`, `BotonTema`, `MenuPerfil` (ver §6.6).

**`Raiz`** (`src/App.tsx:128-153`) decide según `fase` de la sesión:
- `"cargando"` → `<main className="entrada" aria-busy>` vacío.
- `"sin-conexion"` → caja con «Sin conexión con el servidor» y botón Reintentar (vuelve a pedir `/yo`).
- `"fuera"` → `<Entrar/>`.
- `persona.clave_temporal` → `<ClaveTemporal/>` (no deja usar el panel hasta cambiarla).
- si no → `ProveedorEstado` > `ProveedorComandos` > `Cascaron`. **Decisión de diseño:** los proveedores (y por tanto
  la conexión en vivo SSE y los sondeos) solo existen con sesión abierta; sin sesión no se pide nada a la API salvo
  `/yo` (`src/App.tsx:145`).

### 3.3 Varios secadores: `src/secador.tsx` (diciembre 2026)

Cada placa es un secador y todas las vistas que son de un secador muestran **el elegido**.

- **`ProveedorSecador`** pide `GET /secadores` y no pinta nada hasta tenerlo (con varios secadores, una consulta sin
  placa daría 422). Si falla (salvo 404 de un servidor viejo), reintenta solo: a los 5 s y cada vez al doble, hasta
  cada minuto (`esperaReintento`); mientras tanto sigue sin placa.
- **Recordado en `localStorage`** con la clave `solarsys.secador` (`CLAVE_SECADOR`). Si el guardado ya no existe,
  se toma el primero de la lista (`placaElegida`).
- **`SelectorSecador`** (`componentes/BarraSuperior.tsx:45`), en la barra superior: solo aparece con más de un
  secador. Cada opción dice el nombre visible (con la placa si dos se llaman igual) y « · ocupado» si tiene la
  corrida activa de otra persona. En el teléfono (≤ 760 px) con el selector a la vista, la pastilla del estado de la
  placa se queda en el punto (el texto va en su `title`; el punto rojo de «sin flujo» se sigue viendo) y el selector
  toma el espacio: el nombre solo se corta si no cabe (`estilos.css`, regla con `:has(.selector-secador)`).
- **Al cambiar de secador se vuelve a montar todo el cascarón** (`PorSecador`, `key` por placa): ningún dato,
  parámetro a medio editar ni comando pendiente de un secador queda a la vista en el otro. Una marca
  (`focoSelector`) devuelve el foco al selector tras el remontaje. Costo: se pierde lo escrito a medias.
- **Consultas**: `conPlaca(ruta, placa)` (`api.ts:606`) agrega `placa=` a toda ruta por secador; sin secadores va
  sin ella. **Flujo en vivo**: `deOtraPlaca` (`datos.ts:140`) descarta los eventos de otra placa (los que no dicen
  placa, como los de la Davis, son de todos).
- **Secador ocupado** (`useOcupado`, `componentes/estado.tsx:66`): con la corrida activa de otra persona, Inicio,
  En vivo, Control, Placa y Corridas dicen «Secador ocupado» sin nombre ni datos de la corrida, y los controles
  (comandos, parámetros, OTA, tara, reinicio) quedan deshabilitados para quien no es admin
  (`SoloLectura.tsx`). Si aun así llega el 409 del servidor, `mensajeError` lo reconoce por su texto
  (`OCUPADO_409`, `api.ts:537`) y explica que solo quien la inició o un admin puede controlarlo.
- **Secador sin humedad** (`con_humedad: false`, p. ej. DS18B20): no aparecen los sensores que no manda; donde iría
  la humedad sale «sin dato»; ninguna gráfica se rompe con series vacías.
- **Corridas**: al crear se elige el secador (por omisión el del selector). Si en el formulario se elige otro que el
  de arriba, se pide su equipo (`api.equipo(placa)`, `GET /equipo?placa=`) para decidir si se ofrecen estrategias con
  aire y el caudal (mientras llega, como con ventilador); el de arriba sale de `/estado`; las listas de Corridas y Papelera
  llevan la columna **Secador** cuando hay más de uno (`useVariosSecadores`) y el admin ve además **Dueño**. La
  tarjeta **«Ya se probó»** (`ConvieneArrancar.tsx:26`) dice «Esta combinación ya se probó N veces: …» con las
  corridas terminadas de todos (sin nombres), con lo que devuelve `/arranque` en `probada`. El campo variedad pide
  no escribir nombres de personas (se ve, anónimo, en el aprendizaje de todos).
- **Reasignar** (solo admin, `CorridaVista.tsx`, sección «Dueño»): elige una persona activa que no sea
  observadora y llama a `PUT /corridas/{id}/dueno`.
- **Placa**: el admin cambia el nombre visible del secador (`PUT /secadores/{placa}`); la página no se rompe si la
  config no trae `sensores`.

Pruebas: `secador.test.tsx`, `vistas/PorSecador.test.tsx`, `vistas/CorridasPropias.test.tsx`,
`componentes/BarraSuperior.test.ts`.

---

## 4. Cliente de la API: `src/api.ts`

### 4.1 Tipos (lo que devuelve el servidor)

Todos los tipos reflejan respuestas del servidor (`servidor/app/rutas/panel.py`, `cuentas.py`, `ota.py`):

- `Estrategia` = `"testigo" | "tiempo" | "humedad" | "exploracion" | "manual"`; `TipoComando` = `pulso_manual,
  estrategia, detener, reanudar, tara, calibrar, ota, reiniciar` (`src/api.ts:4-6`).
- `EstadoPlaca` (`:8-21`): lo que la placa reporta de sí misma: `modo` (libre/corrida/detenido),
  `version_parametros`, `version_horario`, `corrida_id`, `hora_valida`, `rssi` (dBm), `mem_libre` (bytes),
  `uptime_s`, `alarmas[]`, `errores_bus` (errores del bus RS-485 por sensor), `pendientes` (lecturas sin enviar), `fw`.
- `UltimaLectura` (`:23-36`): `hora`, `vent_on`, `modo`, `estrategia`, `motivo` (por qué decidió lo que decidió),
  `bloque_id`, `t1..t4`, `hr1..hr4`, `ha1..ha4` (temperatura °C, humedad relativa %, humedad absoluta g/kg, por sensor
  TH1..TH4), `peso_g`, `i_vent_a` (corriente del ventilador, A).
- `ConfigPlaca` (`:39-55`): configuración **no secreta** que la placa reporta al arrancar (SSID, periodos, pin del
  relé, presión del sitio en kPa, límites de seguridad, zona horaria, watchdog, Pico, OTA, sensores con dirección
  Modbus y posición). Nunca trae contraseñas ni token.
- `AlertaAbierta` (`:57-61`) y `Estado` (`:63-78`): `placa` (nombre, fw, `en_linea`, `ultimo_contacto`, `estado`,
  `config`, `config_recibida`), `corrida_activa`, `alertas`, `ultima_lectura`, `hora_servidor`.
- `Series` (`:80-96`): formato **columnar** (una lista por variable, todas alineadas con `hora` en segundos *epoch*):
  `lecturas` (de la placa), `davis` (de la estación), `pulsos[]` (`inicio`, `fin`, `motivo`, `motivo_fin`,
  `estrategia`, `bloque_id`, `params`). El formato columnar es justo lo que uPlot pide, sin transformar.
- `Correlacion` + `Relacion` (`:98-118`): series por tramos iguales (`paso_s`) de `solar, t_davis, ha_davis, hr_davis,
  t_ext, ha_ext, t_int, ha_int, d_t, d_ha, vent` y cuatro relaciones con `n`, `r` (correlación de Pearson),
  `pendiente`, `desfase`.
- `Parametros`, `Comando`, `PasoPlan`, `Corrida`, `Bloque`, `CorridaDetalle` (`:120-172`).
- `ResumenBloque`, `ResumenEstrategia`, `TotalesCorrida`, `CurvaSecado`, `Resumen`, `ClaveVsTestigo` (`:174-257`):
  métricas que calcula **el servidor** (el panel solo las muestra).
- `EnergiaDia` (`:241-247`): `fecha`, `kwh_m2`, `pico_w_m2`, `cobertura` (0–1), `en_curso`.
- `CorridaComparada`, `Comparacion` (`:259-288`), `Evento`, `Manifiesto` (`:290-300`).
- Cuentas: `Persona` (`:363-374`: `usuario`, `rol`, `falta_2fa`, `clave_temporal`, `dos_pasos`, `nombre_visible`),
  `Reto` (`:377-380`), `DosPasos`, `InicioDosPasos` (`secreto`, `qr`, `uri`), `Usuario`, `MiTelegram`,
  `CodigoTelegram`, `TemaTelegram` (`:382-425`).

### 4.2 `leerIds` y `MAX_COMPARAR`

`src/api.ts:272-282`: `MAX_COMPARAR = 4` (igual que el servidor). `leerIds("1,2,3")` acepta solo enteros positivos sin
ceros a la izquierda (`/^[1-9]\d{0,9}$/`), sin repetir, entre 2 y 4; si no, `null`. Así una dirección manipulada
nunca dispara una petición rara.

### 4.3 `ErrorApi`, `pedir()` y manejo de sesión

- `ErrorApi(estado, mensaje)` (`src/api.ts:302-306`): `estado = 0` significa «no hubo respuesta» (red caída).
- `BASE = "/api/v1"` (`:308`). La sesión viaja en la cookie `__Host-solarsys`, **HttpOnly** (`:1`): el JavaScript del
  panel no puede leerla, así un XSS no podría robarla. El panel no guarda ningún token en `localStorage`.
- **`EVENTO_SESION_VENCIDA`** = `"solarsys:sesion-vencida"` (`:311`): evento de ventana que dispara cualquier 401 y que
  escucha `ProveedorSesion`. **Excepciones** `SIN_AVISO_401 = {/sesion, /sesion/codigo, /yo, /yo/clave}` (`:312`):
  ahí un 401 significa «contraseña mal» o «no hay sesión», no «se te venció».
- **Generación de sesión** (`:314-319`): `generacion` sube en cada login/logout/vencimiento. `pedir` anota la
  generación al salir (`:337`) y solo avisa del 401 si sigue siendo la misma (`:353`). Así un 401 tardío de una
  petición de la sesión anterior no saca a la persona de la sesión nueva.
- **Sondeo automático** (`:321-331`): `enSondeo(fn)` sube un contador mientras corre `fn` **de forma síncrona**; `pedir`
  lee el contador antes de su primer `await` y, si está arriba, manda `X-Solarsys-Auto: 1` (`:336`). El servidor
  (`servidor/app/auth.py:102`) no cuenta esas peticiones como «uso» para el cierre por inactividad
  (`sesion_inactiva_min = 120`, `servidor/app/config.py:24`). **Por qué:** un panel abierto en una pestaña olvidada
  se recarga solo; sin la marca, la sesión nunca vencería.
- **`pedir<T>(ruta, init)`** (`:333-359`):
  1. Pone `Content-Type: application/json` si hay cuerpo.
  2. `fetch(BASE+ruta, {credentials:"same-origin", ...init, headers})`. Si `fetch` lanza → `ErrorApi(0, "Sin conexión
     con el servidor…")`.
  3. Si `!r.ok`: arma el mensaje con `detail` del JSON de FastAPI (texto, o lista de errores de validación unida con
     `; `), si no hay JSON usa `statusText`. Si es 401 válido (misma generación, ruta no exenta) dispara el evento.
     Lanza `ErrorApi(status, detalle)`.
  4. 204 → `undefined` (no intenta leer JSON); si no, `r.json()`.
  - Caso borde: `headers: cabeceras` va **después** de `...init`, así que cualquier `init.headers` de quien llama se
    perdería. Hoy nadie pasa cabeceras propias.
- Ayudantes `json()` (POST), `patch()`, `put()` (`:361,406-407`).

### 4.4 Cada llamada (`api`, `src/api.ts:427-481`)

| Función | Método y ruta | Devuelve | Rol que exige el servidor |
|---|---|---|---|
| `yo` | GET `/yo` | `Persona` | cualquiera con sesión |
| `entrar(usuario, clave)` | POST `/sesion` | `Persona` o `Reto` (si tiene 2FA) | público |
| `entrarConCodigo(reto, codigo)` | POST `/sesion/codigo` | `Persona` | público (con reto) |
| `salir` | DELETE `/sesion` | 204 | — |
| `miDosPasos` | GET `/yo/2fa` | `DosPasos` | observador (si el servidor tiene 2FA encendida) |
| `iniciarDosPasos(clave)` | POST `/yo/2fa/iniciar` | `InicioDosPasos` (secreto, QR) | observador |
| `activarDosPasos(codigo)` | POST `/yo/2fa/activar` | `{codigos}` de respaldo | observador |
| `nuevosRespaldos(clave, codigo)` | POST `/yo/2fa/respaldo` | `{codigos}` | observador |
| `desactivarDosPasos(clave, codigo)` | POST `/yo/2fa/desactivar` | 204 | observador |
| `quitarDosPasos(id)` | POST `/usuarios/{id}/quitar-2fa` | 204 | admin |
| `cambiarMiClave(actual, nueva)` | POST `/yo/clave` | 204 | observador |
| `cambiarMiNombre(nombre)` | PUT `/yo/nombre` | `{nombre}` | observador |
| `miTelegram` / `codigoTelegram` / `temasTelegram` / `desconectarTelegram` / `probarTelegram` | GET/POST/PUT/DELETE/POST `/yo/telegram[...]` | `MiTelegram`, `CodigoTelegram`, 204 | observador |
| `usuarios` / `crearUsuario` / `cambiarUsuario` | GET/POST/PATCH `/usuarios[/id]` | `Usuario[]`, `Usuario` | admin |
| `estado` | GET `/estado` | `Estado` | observador |
| `series(desde, hasta, puntos=1500)` | GET `/series?desde&hasta&puntos` | `Series` | observador |
| `correlacion(desde, hasta, sensor)` | GET `/correlacion?...&sensor=TH2|TH3|promedio` | `Correlacion` | observador |
| `energia(dias=14)` | GET `/energia?dias=` | `{dias: EnergiaDia[]}` | observador |
| `parametros` | GET `/parametros` | `Parametros \| null` | observador |
| `nuevosParametros(est, valores)` | POST `/parametros` | `Parametros` | **operador** |
| `comandos(limite=30)` | GET `/comandos?limite=` | `Comando[]` | observador |
| `comando(tipo, args)` | POST `/comandos` | `Comando` | **operador** |
| `corridas` / `corrida(id)` | GET `/corridas[/id]` | `Corrida[]`, `CorridaDetalle` | observador |
| `crearCorrida` / `iniciarCorrida` / `terminarCorrida` | POST `/corridas[/id/iniciar|terminar]` | `Corrida(Detalle)` | **operador** |
| `resumen(id, curva)` | GET `/corridas/{id}/resumen[?curva=1]` | `Resumen` | observador |
| `comparar(ids)` | GET `/corridas/comparar?ids=..&ids=..` | `Comparacion` | observador |
| `eventos(limite, seguridad)` | GET `/eventos?limite[&seguridad=true]` | `Evento[]` | observador; con `seguridad` **admin** |
| `firmware` | GET `/firmware` | `Manifiesto[]` | observador |
| `urlCsvCorrida(id)` / `urlCsvRango` / `urlCsvMinuto` / `urlDiccionarioMinuto` | enlaces a `/csv`, `/minuto.csv`, `/minuto/diccionario` | (descarga directa) | observador |

Los roles salen de `LectorDep/OperadorDep/AdminDep` en `servidor/app/rutas/panel.py`, `cuentas.py:114-353`,
`ota.py:26-27` y `servidor/app/auth.py:182-184`. Las fechas viajan siempre en ISO UTC (`toISOString()`).

---

## 5. Sesión y permisos

### 5.1 `src/permisos.ts`

- `ROLES = ["observador","operador","admin"]` en orden creciente (`src/permisos.ts:2-3`).
- `NOMBRE_ROL` (`:5-9`): «Observador: ve y descarga CSV», «Operador: además controla el secador», «Admin: además
  administra usuarios».
- `puede(rol, minimo)` (`:11-13`): compara índices en `ROLES`; sin rol → `false`.
- `razonSinPermiso` (`:15-17`): «Solo un admin puede hacer esto» o «Tu rol (observador) solo permite ver».
- `rolEfectivo(p)` (`:20-23`): un admin con `falta_2fa` actúa como **operador**, igual que el servidor.
- **Decisión clave** (`:1`): el servidor exige el rol en cada ruta; el panel **solo** desactiva botones y explica por
  qué. Si alguien manipula el JavaScript, el servidor igual responde 403.

### 5.2 `src/sesion.tsx` — `ProveedorSesion`

Estado: `fase` (`cargando | fuera | dentro | sin-conexion`), `persona`, `aviso` (texto para la pantalla de login).

- **`turno`** (`src/sesion.tsx:28-29`): contador; cada operación toma su número y descarta su resultado si llegó otra
  más nueva. Evita que un `/yo` lento deshaga un login recién hecho (hay prueba: `App.test.tsx:205`).
- **`comprobar()`** (`:31-46`): pone `cargando`, pide `/yo`; éxito → `dentro`; `ErrorApi` con estado 0 →
  `sin-conexion`; cualquier otro error → `fuera`. Se ejecuta al montar y es el `reintentar`.
- **Sesión vencida** (`:50-60`): al recibir `EVENTO_SESION_VENCIDA`: sube el turno, `nuevaGeneracion()`, y si estaba
  dentro pone el aviso «Tu sesión venció o se cerró. Vuelve a entrar.»; vuelve a `fuera`.
- **`entrar(usuario, clave)`** (`:69-76`): si la respuesta trae `reto` (la cuenta tiene 2FA), devuelve el reto y la
  pantalla pide el código; si no, `dentro(persona)`.
- **`entrarConCodigo(reto, codigo)`** (`:78-82`).
- **`refrescarPersona()`** (`:84-92`): vuelve a leer `/yo` sin salir de la pantalla (tras activar 2FA, cambiar nombre o
  la contraseña temporal). Si falla, no hace nada: el siguiente 401 lo avisará.
- **`salir()`** (`:94-106`): llama `DELETE /sesion`; si falla la red avisa con honestidad: «Saliste del panel, pero el
  servidor no respondió: tu sesión se cerrará sola tras 2 h sin uso.»
- **`usePermiso(minimo)`** (`:122-133`): devuelve `{ok, razon}`. Si al admin le falta 2FA y pide algo de admin, la razón
  es «Activa la verificación en dos pasos (Mi cuenta)…». Lo usan todas las vistas para `disabled` y `title` de los
  botones.
- **`useSesionOpcional()`** (`:136-138`): para vistas que también se prueban sin proveedor (Usuarios).

---

## 6. Datos compartidos

### 6.1 `src/datos.ts` — `useCarga`

`useCarga<T>(fn, deps, cadaMs?)` (`src/datos.ts:13-60`) devuelve `{datos, error, cargando, recargar}`.

- `fnRef` guarda la última `fn` (así la función puede leer variables nuevas sin cambiar `deps`).
- `recargar` (`:21-39`): toma un número de `turno`; solo el último en llegar escribe `datos`/`error`/`cargando`. Si
  falla, **conserva los datos anteriores** y solo pone `error` (la pantalla no se vacía por un error pasajero).
- Efecto (`:41-57`): carga al montar y al cambiar `deps`. Si hay `cadaMs`, repite con `setInterval` **solo si la
  pestaña está visible** (`document.visibilityState === "visible"`) y además recarga en cuanto la pestaña vuelve a
  ser visible. Las repeticiones van envueltas en `enSondeo` (cabecera `X-Solarsys-Auto`).

### 6.2 `src/datos.ts` — conexión en vivo (SSE)

SSE (*Server-Sent Events*) = conexión HTTP que el servidor mantiene abierta y por la que empuja eventos de texto;
el navegador la maneja con `EventSource`.

- **Una sola conexión para toda la página** (`src/datos.ts:62-70,136-149`): variables de módulo `oyentes`, `fuente`,
  `conectado`. `useVivo(oyente)` registra un oyente y abre la conexión si no existe; al desmontarse lo quita y, si no
  queda nadie, cierra (`cerrarSiNadie`, `:128-134`). Así cinco componentes escuchando no abren cinco conexiones (el
  servidor limita a `max_vivo = 20`, `servidor/app/config.py:77`, y responde 429 si se pasa).
- **Tipos de evento** (`:62-63`): `lectura`, `pulso`, `estado`, `comando`, `comando_nuevo`, `davis`, `corrida`. Los
  publica el servidor en `servicios/telemetria.py:160-166`, `rutas/panel.py:188,255,267`, `servicios/davis.py:116`,
  `rutas/dispositivos.py:37`. Cada mensaje se `JSON.parse`a; si falla se ignora (`:116-125`). Todos los oyentes se
  llaman dentro de `enSondeo` (lo que provocan son recargas automáticas).
- **`abrir()`** (`:79-126`):
  - `new EventSource("/api/v1/vivo", {withCredentials:true})`.
  - `onopen`: si era una reconexión (`espera > 5000` o no estaba conectado), avisa a todos con un evento sintético
    `"estado"` para que recarguen lo que se perdió mientras no había conexión; reinicia `espera = 5000`.
  - `onerror`: marca desconectado. Si la conexión sigue viva, `EventSource` reintenta solo (el servidor manda
    `retry: 5000`, `rutas/panel.py:129`). Si quedó **CERRADA** (respuesta no 200, p. ej. 401), la reabre con espera
    creciente: 5 s, 10, 20, 40, **máximo 60 s** (`:102-106`). Como `EventSource` no deja ver el código HTTP,
    pregunta `/yo`: si da 401, dispara `EVENTO_SESION_VENCIDA` (`:99-101`).
  - Evento `sesion_vencida` (`:109-114`): el servidor revisa la sesión cada `CHEQUEO_SESION_S = 15` s
    (`rutas/panel.py:115`) y, si ya no vale, manda ese evento y corta; el panel cierra y vuelve al login.
- **`useConexionVivo()`** (`:151-160`): booleano «el panel recibe en vivo», para el punto que late en la barra.
- **`useAgrupado(fn, ms)`** (`:163-177`): «agrupa» ráfagas: la primera llamada programa `fn` a `ms` milisegundos; las
  que llegan mientras tanto se ignoran; al vencer se ejecuta la versión más nueva de `fn`. Envuelve en `enSondeo`.
  Se usa para no recargar `/series` en cada lectura (llegan cada ~10 s).
- **`useReloj(ms)`** (`:180-187`): fuerza un render cada `ms` y devuelve `Date.now()` (para «hace 12 s»).

### 6.3 `src/componentes/estado.tsx` — `ProveedorEstado`

`src/componentes/estado.tsx:14-38`:
- `est = useCarga(api.estado, [], 30_000)` (respaldo cada **30 s**), `par = useCarga(api.parametros, [], 60_000)`
  (cada **60 s**).
- Con eventos `lectura`, `estado`, `corrida` recarga `/estado` agrupado a **1 s**.
- Expone `estado`, `parametros` (`undefined` = aún no llega; `null` = no hay parámetros guardados), `error`,
  `recargar()` (ambos). Lo consumen la barra, Alertas, Vivo, Control, Corridas, CorridaVista, Exterior y Placa, con
  una sola petición compartida.

### 6.4 `src/componentes/comunes.tsx` — confirmación, comandos, pastillas, íconos

- **`useConfirmar()`** (`:15-61`): devuelve `[dialogo, preguntar]`. `preguntar({titulo, texto, si, peligro})` abre un
  `<dialog>` nativo modal y devuelve una `Promise<boolean>`. Si ya había una pregunta abierta, la responde «no» antes
  (`:21`). Esc → `false`. El foco inicial va a «Cancelar» (`autoFocus`), así un Enter accidental no confirma. Botón
  rojo si `peligro`.
- **Ciclo de vida de un comando** (`:64-74`): `fase(c)`:
  - `hecho` si `c.hecho`;
  - si se entregó: `entregado`, o `sin_respuesta` pasados **600 s** (`SIN_RESPUESTA_S`);
  - si no se entregó: `pendiente`, o `vencido` pasados **130 s** (`VENCE_S`; el servidor deja de ofrecerlo a los
    120 s; se dan 10 s de margen).
  - `abierto(c)` = pendiente o entregado.
- `RESULTADO` (`:78-95`): traduce `ok`, `vencido`, `rechazado_detenido`, `rechazado_en_corrida`, `no_detenido`,
  `error_ota`, `ok_reiniciando`, `comando_desconocido`, `simulado`, `estrategia_desconocida`, los de la báscula y
  los dos que pone el servidor al cancelar: `cancelado_otra_corrida` («cancelado: empezó la corrida de otra
  persona») y `cancelado_sin_ventilador`. Uno desconocido se muestra tal cual. `resultadoMalo` = todo lo que no
  sea `ok`, `ok_reiniciando` o `simulado` (`comunes.test.ts`).
- `Pasos` (`:100`): dibuja «pendiente → entregado → hecho» con el paso actual resaltado; o una pastilla de aviso.
- **`ProveedorComandos`** (`:127`):
  - `useCarga(() => api.comandos(30))`; recarga agrupada a **400 ms** con eventos `comando`, `comando_nuevo`, `estado`.
  - Mientras haya algún comando abierto, sondea cada **4 s** (`:131-136`).
  - `enviar(tipo, args)` (`:138-157`): `enVuelo` por **tipo** impide mandar dos veces el mismo tipo por doble clic;
    guarda el id «mío» para el aviso flotante; si falla guarda el error.
  - Aviso flotante (`:176-199`): muestra el comando propio con sus pasos y resultado; se esconde **6 s** después de
    `hecho`; un error de envío se borra a los **10 s** o con «Cerrar».
- `PastillaEstadoCorrida` (`:211-216`): En curso / Terminada / Borrador.
- `Icono` (`:218-276`): íconos SVG de contorno 16 px (vivo, control, corridas, exterior, histórico, placa, usuarios,
  menú, cerrar).

### 6.5 `src/componentes/acciones.tsx` — `usePulsoAhora`

`src/componentes/acciones.tsx:8-55`:
- Constantes copiadas del firmware: `LIMITE_PULSO_S = 600` y `MAX_MIN_POR_HORA = 20`. Comentario explícito: la placa
  aplica sus límites aunque aquí se pida más.
- `pedir(dur_s)`: bloqueo `ocupado` contra doble clic; recorta la duración a **5–600 s** y redondea.
- Si el modo es `detenido`: solo informa «El control está en pausa… Reanuda…» y no envía.
- Si **no** está en «libre + estrategia manual», confirma: en corrida advierte que **el bloque quedará marcado como
  intervenido** y no contará en la comparación; fuera de corrida dice que la estrategia automática sigue activa.
- Envía `pulso_manual {dur_s}`.

### 6.6 `src/componentes/BarraSuperior.tsx`

- `nombreDe(p)` (`:28-30`): `nombre_visible` recortado o el usuario. `iniciales(nombre)` (`:33-38`): primera letra de la
  primera y la última palabra, con `Array.from` para no partir emoji ni acentos; «?» si queda vacío.
- **`EstadoPlaca`** (`:40-64`): «Placa en línea / sin conexión · hace N». Punto verde que **late** solo si la placa
  está en línea **y** el panel recibe en vivo; un punto rojo `sin-flujo` cuando el SSE está caído. Enlaza a `#/placa`.
  Se actualiza cada 10 s.
- **`Reloj`** (`:66-76`): hora de Oaxaca (`America/Mexico_City`) cada segundo; oculto en el teléfono.
- **`BotonTema`** (`:78-94`): sol/luna; alterna entre «claro» y «oscuro» explícitos.
- **`DialogoNombre`** (`:96-166`): PUT `/yo/nombre` (máx. 64 caracteres; vacío = mostrar el usuario).
- **`MenuPerfil`** (`:168-275`): avatar con iniciales; menú con nombre, `@usuario`, rol, nota de «funciona como
  operador hasta activar 2FA», Cambiar nombre, Cambiar contraseña (`DialogoClave` con `pedirActual` →
  POST `/yo/clave`), enlace a Mi cuenta, casilla «Tema del sistema» y Cerrar sesión. Se cierra con clic fuera, Esc
  (devolviendo el foco al avatar) o cambio de ruta.
- `QuienLateral` (`:278-286`): «usuario - rol» al pie de la barra lateral.

### 6.7 `src/componentes/Alertas.tsx`

`src/componentes/Alertas.tsx:1-73`: lista `estado.alertas` (las mismas que van a Telegram) arriba de cada vista.
- `QUE_HACER` (`:10-26`): consejo por tipo (`sin_conexion`, `sensores_fuera`, `ventilador_sin_corriente`,
  `buffer_lleno`, `sin_hora`, `tls_invalido`, `temperatura_alta/baja`, `sensor_trabado`, `sensor_imposible`,
  `sensor_salto`, y los de la fruta: `temperatura_fruta`, `temperatura_fruta_cerca`, `producto_gana_peso`). El de
  «muy caliente» dice «No abras el secador», manda dar un pulso y, si sigue subiendo tras 3 pulsos, «revisa desde afuera
  que el ventilador gire y avisa a quien administra el secador»; el de «cerca del tope» dice que con firmware 1.5.0 o más
  la placa ventila sola y que, si no, se dé un pulso. Ninguno pide abrir el secador ni mover charolas (lo vigila una
  prueba, `Alertas.test.tsx`).
  La clave puede traer sufijo (`sensor_trabado:TH3`); se usa la parte antes de `:`.
- «Entendido» guarda `solarsys.alerta-vista:<clave>:<desde>` en `localStorage` (`:31,48-55`): la oculta **solo en
  ese navegador** y **hasta que cambie** (si la alerta se cierra y vuelve a abrir, `desde` cambia y reaparece). En el
  servidor la alerta sigue abierta hasta que la placa deje de reportarla.
- «hace N» se refresca cada 30 s. `role="alert"` para lectores de pantalla.

### 6.8 `src/componentes/ConfigPlaca.tsx`

`src/componentes/ConfigPlaca.tsx:1-92`: tabla de la configuración reportada (programa, Wi-Fi, señal, periodo de envío
o «apagado (banco de pruebas)», periodo de lectura, relé `CH<n> (GPIO <n>)`, lógica del relé, Pico, presión, pulso
máximo, encendido máximo por hora, zona horaria `UTC±h`, watchdog, OTA) y tabla de sensores (nombre, dirección,
posición). **Decisión** (`:1-2`): solo lectura; se cambia por USB con la consola, porque un Wi-Fi mal escrito desde
la web dejaría la placa sin conexión y los secretos pasarían por el servidor. Si no hay config: «Lo hace al arrancar,
con el firmware 1.1.0 o posterior».

### 6.9 `src/componentes/DialogoClave.tsx`

`src/componentes/DialogoClave.tsx:4-115`: `CLAVE_MIN = 12`, `CLAVE_MAX = 256`; `claveValida` exige ese largo y que no
sea solo espacios. Pide la actual si `pedirActual`. Muestra el primer problema («Las dos contraseñas nuevas no
coinciden»…). No deja cerrar con Esc mientras guarda. Al cerrarse **borra las contraseñas del estado** (`:31-37`).

### 6.10 `SoloLectura.tsx` y `Logo.tsx`

- `SoloLectura` (`src/componentes/SoloLectura.tsx:4-12`): si `usePermiso("operador")` trae razón, muestra la pastilla
  «Solo lectura» y la razón. Aparece en Control, Corridas y Placa.
- `Logo` (`src/componentes/Logo.tsx:3-12`): SVG con `var(--marca)` y `var(--marca-sol)`, así sigue el tema.

---

## 7. Gráficas y cálculos de presentación

### 7.1 `src/componentes/Grafica.tsx` (uPlot)

Props: `x` (epoch s), `series[] {nombre, datos, color, ancho}`, `unidad`, `decimales`, `bandas[] {inicio, fin}`,
`alto` (220 px por omisión), `vacio`, `desde/hasta` (límites del eje x), `ejeHoras`.

- **Creación** (`src/componentes/Grafica.tsx:60-150`): solo se rehace la gráfica entera cuando cambian qué series hay
  (`firma` = nombres+colores), el alto, si hay datos, el **tema** o el modo de eje. Los datos nuevos llegan con
  `setData` (`:152-154`), que es mucho más barato.
- **Colores:** uPlot pinta en `<canvas>` y no entiende `var(--x)`; `colorReal()` (`src/tema.ts:70-73`) lee el valor
  computado. Por eso se rehace al cambiar de tema.
- **Eje y** (`:82-88`): rango `[floor(min − pad), ceil(max + pad)]` con `pad = max(12 % del rango, 0.5)`.
- **Eje x:** zona de Oaxaca (`tzDate`), rango forzado a `desde/hasta` si se dan (para ver el rango pedido completo
  aunque falten datos), leído por *ref* para no rehacer en cada recarga. Etiquetas `hora` («14:05») o `fechaHora`
  («19 nov 14:05») si el rango visible pasa de **36 h**; con `ejeHoras`, `enHoras(h)` = «45 min» por debajo de una
  hora y «1 h», «1,5 h», «1,25 h» después (`:40-41`).
- **Franjas de pulsos** (`:121-135`): en el *hook* `drawClear` pinta un rectángulo `--franja` (rosa translúcido) por
  cada banda, recortado al área, con ancho mínimo 1,5 px × densidad de pantalla (un pulso corto sigue viéndose). Se
  redibujan cuando cambian las bandas (`:157-160`), p. ej. el pulso en curso que crece con el reloj.
- **Leyenda propia** (`:162-194`): la de uPlot se oculta (`.u-legend {display:none}`). Muestra, por serie, el valor
  bajo el cursor o el **último valor no nulo**, y la hora del cursor o «último dato». `aria-live="off"` para no
  saturar lectores de pantalla.
- `ResizeObserver` ajusta el ancho al contenedor. `spanGaps: false`: un hueco de datos se ve como hueco, no como
  línea inventada. Sin datos → caja `.vacio` con el texto `vacio`.

### 7.2 `src/componentes/Tarjeta.tsx`

- **`trazosMini(x, y)`** (`:9-37`): minigráfica SVG en caja 100×30. Submuestrea a **120 puntos** (`paso =
  ceil(n/120)`), escala `px = (t − x0)/dx·100`, `py = 28 − (v − lo)/(hi − lo)·26` (margen de 2 arriba y abajo). Si la
  serie es plana amplía ±1 para dejarla a media altura. Corta el trazo donde hay `null` (un `path` por tramo); sin
  dos puntos válidos no dibuja.
- **`tendencia(x, y, umbral, ventanaS = 900)`** (`:40-51`): busca el último valor, retrocede hasta el valor de hace
  `ventanaS` s; si la historia cubre menos de la mitad de la ventana no opina; si `|Δ| < umbral` → sin flecha; si no
  ▲ «sube» o ▼ «baja».
- `Tarjeta` (`:64-94`): nombre, flecha, valor grande, unidad, detalle y minigráfica. `clave` cambia con cada lectura
  nueva y hace «destellar» el número (animación CSS `destello`, 900 ms).

### 7.3 `src/componentes/Dispersion.tsx`

Dispersión x–y en SVG 520×260 (`:6-8`), márgenes 48/12/10/34.
- Toma solo pares con ambos valores; con **menos de 3** muestra el texto vacío (`:40-41`).
- `escala(lo, hi)` (`:10-17`): ±1 si es plana, más 6 % de margen.
- `marcas(lo, hi, n=5)` (`:19-26`): paso «bonito» de {1, 2, 2,5, 5, 10}×10^k.
- **Recta de ajuste** (`:72-81`): usa la `pendiente` que calcula el servidor y la hace pasar por el punto medio
  (x̄, ȳ) de los pares mostrados: `y = ȳ + m(x − x̄)`, recortada al área (`clipPath`). Es la recta de mínimos cuadrados
  si la pendiente del servidor se calculó con esos mismos pares.

### 7.4 `src/psicrometria.ts`

`src/psicrometria.ts:1-21`: constantes de Magnus **iguales al firmware** (`firmware_micropython/psicrometria.py`):
`A = 17,625`, `B = 243,04 °C`.
- `puntoRocio(t, hr)`: `γ = ln(HR/100) + A·t/(B + t)`; `Td = B·γ/(A − γ)` (°C). HR se recorta a 0–100; con HR = 0 o
  datos faltantes → `null`.
- `margenCondensacion(t, hr) = t − Td`: grados que faltan para que el agua se condense sobre el producto.
- `MARGEN_AVISO_C = 2` °C, igual que `alerta_margen_condensacion_c` del servidor.

### 7.5 `src/formato.ts`

- `ZONA = "America/Mexico_City"` (Oaxaca), `FALTA = "—"` (`:3-4`).
- `num(v, dec=1)` (`:7-15`): `Intl.NumberFormat("es-MX")` con decimales fijos y caché por cantidad de decimales;
  `null`/`NaN` → «—».
- `conSigno(v, dec)` (`:18-23`): «+1,2», «−0,4» (signo menos tipográfico), y **sin signo** si redondea a cero
  (`|v| < 0,5·10^−dec`).
- `hora`, `fechaHora`, `fecha` (`:25-37`): formateadores en zona de Oaxaca; aceptan ISO, `Date` o epoch en **segundos**.
- `duracion(s)` (`:40-52`): «35 s», «1 min 35 s», «2 h 5 min». `haceCuanto(v, ahora)` (`:55-62`): «hace 12 s / 3 min /
  2 h / 1 d».
- Diccionarios del dominio: `NOMBRE_ESTRATEGIA`, `NOMBRE_MODO` (libre / En corrida / En pausa), **`MOTIVO`**
  (`:81-103`: por qué la placa hizo lo que hizo en su último ciclo: `diferencia_baja`, `temperatura_baja`,
  `caida_temperatura`, `limite_pulso`, `limite_hora`, `reloj`…), `NOMBRE_COMANDO`, `SENSOR` (`TH1` Exterior · entrada
  de aire, `TH2` Charola inferior, `TH3` Charola superior, `TH4` Salida de aire).

### 7.6 `src/tema.ts` e `src/imprimir.ts`

- Preferencia `"sistema" | "claro" | "oscuro"` en `localStorage["solarsys.tema"]` (`src/tema.ts:6-20`); «sistema»
  borra la clave. `aplicar` pone `data-theme` y avisa con el evento `solarsys:tema` (`:28-33`); `useTema` escucha ese
  evento y los cambios del sistema operativo (`:46-67`).
- `temaTemporal(r)` (`:77-94`): pone un tema por un rato sin tocar la preferencia; devuelve la función que lo
  restaura (idempotente).
- `useImprimirEnClaro()` (`src/imprimir.ts:9-29`): en `beforeprint` cambia a claro con `flushSync` (fuerza a React a
  re-dibujar ya, para que los canvas de uPlot se rehagan con colores claros antes de que el navegador tome la página);
  en `afterprint` restaura; al desmontar también restaura (Safari móvil a veces no manda `afterprint`).

### 7.7 `src/exportar.ts` y `src/zip.ts`

- **`graficaPNG(g)`** (`src/exportar.ts:35-134`): crea una uPlot fuera de pantalla (`left:-20000px`) de **1400×520**,
  la espera con el *hook* `ready`, y la copia a un canvas final de `1400 × (104 + 520 + 36)` a escala **2×** (nítida
  para imprimir), **siempre en colores claros** (fondo blanco, tinta `#1b1324`). Encabezado: título con unidad,
  «Solarsys · secador solar FASBIT · <rango> (hora de Oaxaca)», leyenda con el **promedio** de cada serie en el
  rango; pie con la fecha de generación y la nota de que la gráfica está promediada y el CSV trae cada lectura. Eje y
  con 10 % de margen.
- `nombreArchivo(t)` (`:137-146`): quita acentos (NFD), minúsculas, solo `[a-z0-9-]`. `descargar(blob, nombre)`
  (`:149-158`): enlace temporal + `revokeObjectURL` a los 10 s.
- **`crearZip(archivos)`** (`src/zip.ts:40-105`): zip **sin compresión** («store», método 0) según PKWARE APPNOTE 6.3:
  cabecera local (firma `0x04034b50`) + datos, directorio central (`0x02014b50`, atributos Unix `0100644`) y fin de
  directorio (`0x06054b50`). Nombres en UTF-8 (bit 11), fecha MS-DOS en hora local (resolución 2 s, desde 1980).
  CRC-32 estándar con tabla (`:13-27`, polinomio `0xEDB88320`). Rechaza nombres vacíos, con `..` o repetidos, y
  archivos o totales ≥ 4 GiB (sin ZIP64). **Por qué hecho a mano:** CSV y PNG se comprimen poco o ya vienen
  comprimidos, y así no se agrega una librería.

---

## 8. Las vistas, una por una

### 8.1 En vivo — `src/vistas/Vivo.tsx`

**Pregunta que responde** (`:1`): «¿el secador está sacando agua sin enfriarse?».

**Datos:**
- `useEstado()` → `ultima_lectura`, `placa`, `corrida_activa`, `parametros`.
- `api.series(ahora − rango, ahora, 1200)` (`:129-136`), con respaldo cada **60 s** y recarga agrupada por eventos
  `lectura`, `pulso`, `davis`: cada **10 s** si el rango es ≤ 6 h, cada **30 s** si es mayor (`:137-140`).
- Rangos `6 h, 24 h, 3 días, 7 días` (`:13-18`); métricas `HA` (g/kg, 2 decimales), `T` (°C, 1), `HR` (%, 0)
  (`:21-25`). Rango y métrica se recuerdan en `localStorage` (`vivo.rango`, `vivo.metrica`).

**Cálculos en el navegador:**
- **Sensor interior** = `parametros.valores.sensor_interior` (TH3 por omisión; puede ser TH2 o `promedio`)
  (`:157-158`). `interiorDe(l, sensor, campo)` (`:52-59`): promedio de TH2 y TH3 con los que existan, o el sensor.
- **Humedad por sacar** `ΔHA = HA_interior − HA1` (g/kg) y **Calor ganado** `ΔT = T_interior − T1` (°C)
  (`:159-162`). TH1 es el aire exterior que entra. Un ΔHA positivo y alto significa que el aire del secador cargó agua
  del producto y vale la pena ventilar.
- Series completas `serieDHa`, `serieDT` punto a punto con `serieInterior` y `resta` (`:76-92,197-198`), para la
  minigráfica y la tendencia.
- **Lectura vieja**: si la última lectura tiene más de **120 s** muestra el aviso «la placa no está enviando»
  (`:163-164,243-248`).
- **Texto del umbral** (`:166-172`): con estrategia `humedad` «umbral X g/kg» (por omisión 2); con `exploracion»
  «umbral sorteado min–max». Si el motivo es `diferencia_baja` agrega el ΔHA actual y el umbral a la frase.
- **Franjas de pulsos** `bandas()` (`:62-74`): los pulsos cerrados del servidor **más** el pulso en curso, que se
  deduce de las lecturas: si `vent_on` está encendido ahora, retrocede mientras las lecturas anteriores tengan
  `vent_on` y dibuja desde ahí hasta el reloj del navegador.
- `minOn` = suma de duraciones de pulsos cerrados / 60 (`:186`). Peso: primer y último valor del rango y su diferencia.
- **Tendencias** (▲/▼, ventana 15 min salvo el peso): ΔHA umbral **0,2 g/kg**, ΔT **0,5 °C**, peso **5 g** en
  ventana de **30 min**, radiación **25 W/m²** (`:258,271,279,287`).
- **Margen de rocío** por charola (TH2, TH3): `MargenRocio` (`:106-116`) muestra «a X °C del rocío»; si hay **corrida
  activa** y el margen < 2 °C, lo resalta «Riesgo de condensar». Sin corrida no avisa (charolas vacías, igual que la
  alerta del servidor).

**Qué muestra:**
1. Título con frase: ventilador encendido/apagado, modo, estrategia, enlace a la corrida activa y el motivo de la
   última decisión en palabras.
2. Botones: «Descargar CSV» del rango visible y **«Pulso de 1 min»** (60 s; requiere operador y que exista placa). El
   pulso es una prueba o un apoyo manual: con firmware 1.5.0 o más la placa ventila sola si una charola se acerca al
   tope de la fruta, y el aviso de Telegram de «cerca del tope» ya no lo pide a esas placas; el panel lo condiciona al firmware
   (ver `05`, «La cola del aviso según el firmware»).
   Junto a la corrida activa sale **a qué hora estará seca** (`<HoraSeca>`, `Vivo.tsx:222`).
3. Cinco tarjetas: Humedad por sacar (principal), Calor ganado, Peso de la charola, Radiación solar (con temperatura
   exterior y viento de la Davis), Ventilador (pulsos en el rango y corriente en A).
4. **Recorrido del aire TH1 → TH2 → TH3** (`:307-356`): un nodo por sensor declarado en la config de la placa (si no
   hay config, los tres), con T, HR y HA; tubos con flecha entre nodos que se pintan **rosa** cuando el ventilador
   está encendido (clase `on`); el sensor interior elegido va en morado; pie con «Ventilador encendido hace N»,
   corriente y hora de la lectura. En el teléfono los nodos se apilan y los tubos se ocultan.
5. Gráfica principal (HA/T/HR) con interruptores por sensor, rango y franjas rosas de pulsos. Orden de dibujo: TH3
   encima (`ORDEN_DIBUJO`).
6. Lista de pulsos (más recientes primero, máximo 300): hora, estrategia o «Manual», ΔHA que lo disparó
   (`params.ha_int − params.ha_ext`), motivo de fin y duración; pastilla «En curso desde…».
7. Gráficas de peso y de radiación solar de la Davis.

**Rol:** todos ven; solo **operador** pide el pulso.

### 8.2 Control — `src/vistas/Control.tsx`

**Datos:** `useEstado()` (estado + parámetros), `useComandos()`; no hace peticiones propias salvo al guardar.

- **`CAMPOS`** (`:36-55`), con los valores por omisión del firmware (`control.py`):
  - `tiempo`: `periodo_min` 30 (1–1440), `dur_s` 60 (5–600).
  - `humedad`: `umbral_g_kg` 2 (0,1–30), `dur_max_s` 300 (5–600) + comunes.
  - `exploracion`: `umbral_min_g_kg` 1, `umbral_max_g_kg` 4, `dur_min_s` 30, `dur_max_s` 240 + comunes.
  - Comunes de humedad (`:30-35`): `espera_min_min` 10 (0–240), `t_min_c` 35 °C (0–90, paso 0,5), `caida_max_c`
    3 °C (0,5–20), `sensor_interior` (TH3, TH2 o promedio).
  - `testigo` y `manual`: sin parámetros.
- `DESCRIPCION` (`:57-63`) explica cada estrategia en una línea.
- `CamposEstrategia` (`:70-114`): formulario reutilizado también en el plan de una corrida (`useId` para que los ids
  no se repitan entre pasos). `erroresDe` (`:123-131`) valida rangos y, en exploración, que mínimo ≤ máximo.
- Carga inicial (`:147-154`): la primera vez que llegan los parámetros, el formulario toma la estrategia y valores
  vigentes (mezclados con los por omisión).
- **«aplicados en la placa»** (`:159`): `estado.version_parametros ≥ parametros.version`.
- Acciones (todas con `disabled` si no hay placa o el rol no alcanza):
  - **Pausar** (confirma) → `detener`; **Reanudar control** → `reanudar` (sin confirmación).
  - **Detener todo** (`:188-209`, confirmación roja): primero `detener`; **solo si la pausa salió**, termina la
    corrida activa (si no, la placa volvería a la estrategia libre y podría pulsar).
  - **Pulso manual** con duración 5–600 s, paso 5 (`usePulsoAhora`).
  - **Guardar y enviar a la placa** (`:163-177`): manda solo las claves de la estrategia elegida (`limpio`) a
    POST `/parametros`; mensaje «Guardados como versión N. La placa los toma en su próximo envío (unos 10 s).»
- **Tabla de comandos** (últimos 15): tipo (con duración o versión), hora y quién, pasos y resultado (pastilla
  verde/roja).

**Rol:** observador ve todo con `SoloLectura`; **operador** controla.

### 8.3 Corridas — `src/vistas/Corridas.tsx`

Una **corrida** es un experimento de secado: un plan de pasos (estrategia + duración) que se repite N veces; cada
repetición de cada paso es un **bloque**.

- **Datos:** `useCarga(api.corridas)`, recarga con evento `corrida`; `useEstado()` para la activa.
- **Nueva corrida** (`NuevaCorrida`, `:20-185`): nombre (obligatorio, ≤ 120), producto, masa inicial (g, opcional, ≥ 0),
  caudal del ventilador (m³/h, opcional, > 0; «sin caudal no se estiman gramos de agua»), notas (≤ 5000).
  Plan inicial: Testigo 60 min → Por humedad 60 min (`:15-18`); hasta **20 pasos**; las estrategias de un paso
  excluyen «manual». Repeticiones 1–200 (por omisión 3). Duración por paso: entero 1–1440 min.
  Validación de **`MAX_BLOQUES = 48`** (`:13,41`, igual que `servidor/app/esquemas.py:20`): pasos × repeticiones ≤ 48,
  porque el horario completo viaja a la placa y se guarda en su flash. Muestra «N bloques · duración total».
  Al guardar → POST `/corridas` (queda en **borrador**) y navega a la corrida.
- **¿Conviene arrancar hoy?** (`<ConvieneArrancar>`, `Corridas.tsx:284`, y en el diálogo «¿Iniciar…?» de la corrida,
  `CorridaVista.tsx:159`). Un recuadro corto que pregunta a `GET /arranque` con el producto, la variedad y el grosor
  escritos (espera 500 ms a que dejen de teclear; se refresca cada 10 min): sol útil de hoy y de mañana, lo que tardaron
  corridas parecidas y, si hoy queda poco sol o hay lluvia, un aviso suave («Mejor arrancar mañana temprano»). Es
  consejo: nunca impide crear ni iniciar. Si falta el pronóstico, dice «Sin pronóstico» y no falla (la tarea periódica
  del servidor lo mantiene aunque no haya corrida activa, ver `05` §6.1); si hay corridas parecidas pero ninguna se
  puede medir, lo dice (`arranque.SIN_MEDIR`); sin respuesta no se muestra.
- **Lista** (`:238-318`): casilla para comparar (solo corridas no borrador; tope `MAX_COMPARAR = 4`), nombre y
  producto, estado, plan («Testigo 60 min → Por humedad 60 min»), bloques = pasos × repeticiones, masa, inicio, fin.
  Toda la fila enlaza a la corrida. Botón «Comparar (n)» activo con ≥ 2 marcadas → `#/comparar/1,2`.

**Rol:** todos ven y comparan; **operador** crea.

### 8.4 Una corrida — `src/vistas/CorridaVista.tsx`

- **Datos** (`:118-127`): `api.corrida(id)` (recarga con evento `corrida`), `api.resumen(id)` cada **120 s**,
  `api.corridas` (para el selector «Comparar con…»), `useEstado()`, reloj cada 30 s.
- **A qué hora estará seca** (`CorridaVista.tsx:239`, `Inicio.tsx:33`, `Vivo.tsx:222`): `<HoraSeca>` pide
  `GET /estimacion` cada 2 min y muestra el texto que arma el servidor («Lista hacia las 15:30 (hoy)», «Casi lista…»,
  «Sin pronóstico: no se puede calcular la hora»); solo si esa es la corrida activa. No calcula nada en el navegador.
  Con hora (`estado` «estimada») agrega «· espera el aviso de seca para sacarla» (`HoraSeca.tsx:14-15`): la hora es
  un cálculo y en corridas de varios días sale temprano (ver `11`, R5-27).
- **Acciones** (`:132-160`): **Iniciar corrida** (solo borrador; confirma «La placa recibe el horario de N bloques…
  Pesa la charola antes»; desactivado si hay **otra** corrida activa) y **Terminar** (roja; «No se puede reanudar»).
  Ambas requieren operador. Enlaces a **Reporte** (no borrador) y **Descargar CSV** de la corrida.
- **Cálculos:** `t0`, `t1` = inicio del primer bloque y fin del último; `actual` = bloque cuyo intervalo contiene
  ahora; intervenidos; `hayOtraActiva`.
- **Barra del plan** (`:231-246`): un `div` por bloque con `flex = duración/total`; testigo con su color, el actual en
  morado, los pasados con texto más fuerte; etiqueta solo si el bloque ocupa > 6 % del ancho.
- **Comparación por estrategia** (`Comparacion`, `:18-114`): métricas disponibles (`METRICAS`, `:11-16`): pérdida de
  peso por energía solar `g/(kWh/m²)`, pérdida por hora `g/h`, índice de agua extraída por hora `g/kg·min/h`
  (más es mejor) y caída de temperatura por pulso °C (menos es mejor). Barras con ancho `|v| / max|v|`, la mejor
  resaltada (solo si hay ≥ 2 valores). Cuenta de bloques intervenidos que no cuentan. Tabla por estrategia: bloques
  (+excluidos, +sin datos), pulsos/h, min encendido/h, T interior, ΔT vs exterior, caída T/pulso, pérdida g/h,
  g por kWh/m². Todo calculado por el servidor.
- **Tabla de bloques** (`:280-333`): #, estrategia, horario, pulsos, encendido, ΔT, ΔHA, índice de agua, pérdida,
  sol (Wh/m²), pastilla «intervenido» o «en curso». Los bloques futuros muestran «—».
- Notas.

### 8.5 Reporte de corrida — `src/vistas/ReporteCorrida.tsx`

Pensado para leer o **imprimir / guardar como PDF** con el diálogo del navegador (sin librería de PDF).
- **Datos** (`:33-45`): `api.corrida(id)`, `api.resumen(id, curva=true)` (agrega la curva de secado),
  `api.series(inicio, fin o ahora, 600)` (`PUNTOS_CURVA = 600`), repetida cada **120 s** si la corrida sigue activa.
  No pide series si la corrida no ha empezado.
- **Tira de totales** (`:89-102`): duración y bloques/lecturas; agua perdida por báscula (g, peso inicial → final, %
  de la masa, velocidad media g/h); ventilador encendido (tiempo, % del tiempo, pulsos); agua estimada por el aire
  (g; «Falta el caudal» si no hay); energía solar Wh/m² y T interior media/máx.
- **Cada estrategia contra el testigo** (`:104-149`): por estrategia, las tres métricas comparables y, entre
  paréntesis, la diferencia **en % del testigo** (`vs_testigo`, verde si +, rojo si −); fila testigo «(base)». Si no
  hay testigo lo explica.
- **Curva de secado** (`:151-181`): peso de la charola con franjas de pulsos; velocidad de secado (`secado.hora`,
  `velocidad_g_h`); temperatura exterior TH1 vs **charola superior TH3**.
- **Ficha del lote** (`FichaDelLote`, `:33-80`, arriba del reporte; se imprime): producto y variedad, grosor, inicio y
  fin, masa al inicio y final **de la báscula** (la anotada al cargar va en su propio renglón), lo que quedó (%), el color
  calificado y su nota, temperatura máxima de las charolas, minutos arriba del tope (con el tope de cada etapa) y cuántos
  avisos de «muy caliente» y «cerca del tope» hubo. Lo que no se pudo medir sale «—» con su motivo (p. ej. «la báscula se
  taró o calibró a media corrida»). Los datos son `ficha` de `GET /corridas/{id}/resumen?curva=1` (ver `04`).
- Tabla de bloques y notas; pie «generado el … (hora de Oaxaca)».
- `useImprimirEnClaro()`; botones con clase `no-imprimir`.

### 8.6 Comparar — `src/vistas/Comparar.tsx`

- **Datos** (`:55-66`): `api.comparar(ids)`; si alguna corrida está activa, se repite cada **120 s**. Si `ids` es
  `null` (dirección inválida) no pide nada y explica cómo marcar corridas.
- `COLORES` por corrida (`:11`): `--dato`, `--aire-linea`, `--serie-tinta`, `--gris-serie`, iguales en tabla y curva.
- **Cálculos en el navegador** (`:20-27`):
  - agua perdida por hora = `agua_perdida_g / (duracion_min / 60)` (g/h);
  - por energía solar = `agua_perdida_g / (energia_solar_wh_m2 / 1000)` (g por kWh/m²).
- **Tabla de totales** (`FILAS`, `:29-44`): duración, agua perdida (% y g), por hora, por energía, ventilador
  encendido (y %), pulsos, energía solar, T interior. **`mejorDe`** (`:47-53`): marca en verde la mejor de cada fila
  con criterio «alto» (no marca si hay < 2 valores o si hay empate en el mejor).
- **Cada estrategia contra su testigo**: «% por energía / % por hora» de cada corrida.
- **Curva superpuesta**: % del peso inicial que queda vs horas desde el inicio de cada corrida, en tramos de
  `paso_min` (la arma el servidor); `Grafica` con `ejeHoras`.
- Imprimible en claro.

### 8.7 Histórico — `src/vistas/Historico.tsx`

- **Variables** (`VARIABLES`, `:28-36`): Temperatura, HR, HA (TH1–TH3), Peso, Corriente del ventilador (lecturas);
  Radiación solar y Temperatura exterior (Davis). Cada una con su color en pantalla y un color fijo para el PNG
  (siempre claro). Elección guardada en `localStorage["solarsys.historico.variables"]` (por omisión t, hr, ha).
- **Rango:** atajos 24 h, 7, 30 y **62 días** (`MAX_DIAS = 62`, «el servidor no da más en una sola consulta»), o dos
  campos `datetime-local` (hora **del dispositivo**). Se redondea al minuto. `validarRango` (`:59-64`): ambas fechas,
  desde < hasta, y ≤ 62 días (+ 60 s de tolerancia). El botón «Ver este rango» solo se activa si cambió algo.
- **Datos:** `api.series(desde, hasta, 1500)` al cambiar el rango pedido. Muestra el rango en hora de Oaxaca y cuántos
  puntos hay.
- **Descargas:** CSV de lecturas (`/csv?desde&hasta`), CSV por minuto (`/minuto.csv`: interior + Davis + bitácora una
  fila por minuto) y **.zip** (`bajarZip`, `:134-198`): descarga los dos CSV y el diccionario con `fetch` (con la
  cookie), dibuja un PNG por variable elegida **que tenga datos** (`graficaPNG`), escribe `LEEME.txt` explicando cada
  archivo y columna, y arma `solarsys_<desde>_a_<hasta>.zip` con carpeta `graficas/01-temperatura.png`, etc. Va
  informando el progreso («Dibujando gráficas (2 de 4)…»).
- Una `Grafica` de 240 px por variable elegida.

**Rol:** observador o más (todo es lectura).

### 8.8 Interior y exterior — `src/vistas/Exterior.tsx`

Compara el secador con la estación Davis: cuánto calor y humedad gana el aire con el sol, y si TH1 (exterior del
secador) marca lo mismo que la Davis.
- **Datos:** `api.correlacion(ahora − rango, ahora, sensor)` cada **5 min** (`:116-123`); rangos 24 h, 7 días
  (por omisión) y 30 días (`exterior.rango` en `localStorage`); sensor interior TH3/TH2/promedio (por omisión el de
  los parámetros). `EnergiaPorDia` pide `api.energia(14)` cada 5 min.
- **Tarjetas** (`:177-223`):
  - «Calor por el sol»: `r` de ΔT contra radiación, y `pendiente × 100` → «+X °C por cada 100 W/m²» (`porCien`,
    `:51-54`).
  - «Humedad por el sol»: igual con ΔHA (g/kg).
  - «TH1 contra la Davis» en temperatura y en humedad: `desfase` = TH1 − Davis en promedio, con su `r`.
  - `fuerza(r)` (`:26-31`): |r| ≥ 0,7 fuerte, ≥ 0,4 moderada, si no débil; con ≥ 0,4 agrega «suben juntas» o «una sube
    y otra baja».
- **Energía solar por día** (`:73-106`): barra por día proporcional al máximo; `dia()` da «mar 17 nov» (formatea al
  mediodía con `-06:00`, `:58-63`); `notaDia` (`:66-71`): «sin datos de la Davis», «hasta ahora» (hoy), «solo N % del
  día con datos» si cobertura < 90 %, o el pico W/m². Días incompletos con color suave. El texto aclara que son
  kWh/m² y que hay que multiplicar por el área del colector.
- Dos **dispersiones** (calor ganado y humedad por sacar contra radiación) con su recta, y dos gráficas de tiempo
  (temperatura exterior TH1 vs Davis; HA exterior TH1 vs Davis «con la misma presión (84 kPa)»).
- Aviso si no hay ningún dato de radiación en el rango («Revisa que la Raspberry esté encendida y conectada a
  Tailscale»).

### 8.8 bis Aprendizaje — `src/vistas/Aprendizaje.tsx`

Dos preguntas: ¿a qué hora hay más humedad?, y ¿ya hay bloques de corridas suficientes para aprender de ellos?
- **Datos:** `api.perfil(dias)` cada 10 min, con selector 7 / 14 (por omisión) / 30 días (`aprendizaje.dias` en
  `localStorage`, dentro de `try/catch`); `api.bloquesAprendizaje(60)` cada 5 min.
- **«¿A qué hora hay más humedad?»:** `Grafica` con tres series del p50 de cada hora 0-23: Interior (`ha_int`),
  Exterior y «Diferencia (interior − TH1, lo que usa la placa)» (`delta_ha` del servidor es contra TH1, no contra la
  Davis). El eje x son los epoch de las 24 horas de hoy en Oaxaca (`epochsDelDia`), para que `Grafica` rotule «13:00»;
  la tarjeta dice «Hora del día en Oaxaca». El exterior es la Davis; si toda la serie viene nula se usa TH1 y se
  llama «Exterior (TH1, sin calibrar)». Los p10 y p90 no se dibujan (las `bandas` de `Grafica` son tramos del eje x).
  Debajo, `fraseHoraPico`: la hora de mayor `delta_ha.p50`, con «día» en singular, «(pocos días: todavía no es un
  patrón)» si esa hora tiene menos de 3 días, y «Todavía no hay una hora en que el aire de dentro tenga más agua que
  el de fuera» si el máximo es ≤ 0. Si la Davis tuvo datos menos días que la placa a esa hora (`dias_con_davis` <
  `dias_con_datos`), añade, en su propia frase, «Ojo: la Davis solo tuvo datos N días a esa hora» (con 0 días: «la Davis no tuvo datos a esa hora»; `Aprendizaje.tsx:45`).
- **«Bloques para aprender»:** «Bloques comparables: N de 20 necesarios (en D días; hacen falta 3)», con 20 y 3
  tomados de `necesarios` y `dias_necesarios`; N es `utiles` del servidor, que solo cuenta los bloques útiles que no
  son testigo y tienen % vs testigo (los que sirven para entrenar). Tabla con fecha, hora, estrategia, g/h, % vs
  testigo, T máx. y motivo de exclusión en palabras (`motivosLegibles`: `bascula_sin_calibrar` → «báscula sin
  calibrar», `bascula_ajustada` → «se taró o calibró la báscula durante el bloque»; `notaBloque` pone «Útil» si no hay
  motivos y añade «se pasó de temperatura o casi condensa» si `rompe_limites`; los no útiles salen en gris). `sensor_trabado` → «un sensor de charola repitió el mismo valor todo el bloque». **Interruptor «Solo útiles / Todos»**
  (`Aprendizaje.tsx:591` el estado, `:608` el filtro, `:690-693` los botones): dos botones `aria-pressed` sobre la tabla, con «Solo útiles» por omisión;
  filtra en el cliente por `util` sin otra petición, y si hay bloques pero ninguno útil dice «Ningún bloque es útil
  todavía; con «Todos» ves por qué se excluyó cada uno». El estado no se guarda (vuelve a «Solo útiles» al recargar).
  Botón «Descargar CSV» (`api.urlBloquesCsv`, enlace con `download` como las demás exportaciones).
- Sin bloques: «Todavía no hay bloques terminados. Corre una corrida con bloques testigo alternados.»

### 8.8 ter Modelo (etapa 2) — sección de `src/vistas/Aprendizaje.tsx`

Tercera tarjeta de la vista de Aprendizaje (`aria-labelledby="a-modelo"`, `:741`), debajo de los bloques.
- **Datos:** `api.modeloAprendizaje()` (`GET /aprendizaje/modelo`, `api.ts:658`; tipo `ModeloAprendizaje`, `api.ts:547`)
  con `useCarga` cada 10 min (`:594`). El modelo cambia una vez por noche; no hace falta más seguido.
- **Sin modelo** (`estado: "sin_modelo"`): «Aún no hay modelo: faltan N bloques comparables y M días», solo con las partes
  que no valen cero y con singular y plural; si las dos valen cero, «Ya hay datos suficientes: el modelo se entrena
  esta noche». Los números vienen del servidor, que cuenta con la misma regla que el contador de bloques (y solo
  los calcula mientras no hay modelo).
- **Con modelo** (`estado: "entrenado"`): «Modelo elegido: …; se equivoca en promedio ±X % contra el testigo» con el
  error del elegido, y los nombres en lenguaje llano (`NOMBRE_MODELO`, `:72`: media por estrategia, regresión lineal,
  árboles pequeños, proceso gaussiano). Si `supera_base` es falso: «Ningún modelo le ganó a la media simple por
  estrategia; se usa la media.».
  - Tabla de candidatos con su error (±%); el elegido lleva «(elegido)» y los demás salen en gris.
  - «Lo que aprendió»: solo si el modelo elegido es la regresión lineal (con otro elegido, esos coeficientes no son
    del modelo en uso). Hasta 5 coeficientes, ya ordenados por el servidor de mayor a menor efecto.
    `fraseCoeficiente` (`:97`) los dice en un paso legible y con su incertidumbre, p. ej. «+2.0 % de velocidad por cada
    100 Wh/m² más de sol (±0.5)»: el valor y el ± se multiplican por el paso de `VARIABLES` (`:82`; 100 Wh/m², un
    minuto de pulso, 5 min de espera, 10 % de carga restante, una hora, 1 g/kg o 1 °C). Si el valor queda en 0.0 dice
    «casi sin efecto»; para una estrategia, «… si la estrategia es X».
  - «Entrenado con N bloques de D días»: para que se vea cuánta evidencia hay (con pocos días el resultado puede ser
    azar; ver `04-datos-y-analisis.md`, sección 8 ter).
- Si la carga falla: «No se pudo cargar el modelo: …»; mientras llega, «Cargando…».

### 8.8 quater Propuesta (etapa 3) — sección de `src/vistas/Aprendizaje.tsx`

Tarjeta «Propuesta» (`Propuesta`, `:415`; `aria-labelledby="a-propuesta"`), encima de las demás tarjetas de la vista. Muestra la
corrida que dejó el proceso nocturno y deja aceptarla, editarla o rechazarla.
- **Datos:** `api.recomendacion()` (`GET /aprendizaje/recomendacion`, `api.ts:662`; tipos `PropuestaAprendizaje` y
  `RecomendacionRespuesta`, `api.ts:574` y `:590`) con `useCarga` cada 5 min (`:416`).
- **Sin propuesta:** «Aún no hay propuesta; el proceso nocturno la deja cada noche».
- **Con propuesta** (`PropuestaVigente`, `:194`, con `key={propuesta.id}`: una propuesta nueva empieza sin ediciones).
  - Título «Corrida propuesta», o «Corrida para juntar datos» si es el plan frío (`tipo: "frio"`), y la «Hora sugerida:
    HH:MM a HH:MM» con su motivo.
  - Tabla de bloques: número, papel, umbral, pulso máximo (min:s), espera, T mínima y esperado. Los papeles se dicen en
    llano (`PAPEL`, `:137`): sin ventilar, el mejor conocido, para aprender, para juntar datos; el testigo siempre es «sin
    ventilar». En la exploración del plan frío el umbral sale como «sorteado entre 0.5 y 6.0 g/kg». «Esperado» dice
    «+X % ± Y contra el testigo» (`esperado`, `:161`), o un guion donde no hay predicción. Si la persona cambió los valores de un bloque, ese
    bloque dice «editado: sin estimación»: la predicción original ya no aplica a lo que se va a correr.
  - **Editar** (solo operador, `usePermiso("operador")`): vuelve editables los valores de los bloques que no son testigo,
    con los límites de la malla (`MALLA`, `:120`, copia de `RANGOS` del servidor). El botón pasa a «Descartar cambios».
    El panel no valida: el servidor revisa el plan al aceptar y sus errores se muestran tal cual (lista «Bloque N: …»).
  - **Aceptar** (operador): pide un nombre, la fruta y la masa inicial (opcionales) y crea la corrida en borrador.
    Solo manda el plan si la persona lo cambió (`:229`). Al terminar dice «Corrida creada en borrador» y repite la hora
    sugerida con su motivo (la propuesta ya no está vigente), con un enlace a Corridas.
  - **Rechazar** (operador): pide un motivo de al menos 3 letras.
  - Si el servidor contesta 404 o 409 (otra persona la resolvió o venció) se recarga la tarjeta.
- **Pie:** «Propuestas aceptadas: N, rechazadas: M.» y el seguimiento: «El mejor conocido le ganó al testigo en X de Y
  bloques (media +Z %)»; sin corridas aceptadas, «Aún sin corridas aceptadas.»; con aceptadas pero sin bloques
  comparados, «Aún sin bloques del mejor conocido comparados con un testigo.».
- Si la carga falla: «No se pudo cargar la propuesta: …»; mientras llega, «Cargando…». Cómo se arma la propuesta y qué
  decisiones tiene: `04-datos-y-analisis.md`, sección 8 quater.

### 8.8 quinquies Sitio y modelo heredado (etapa 4) — secciones de `src/vistas/Aprendizaje.tsx`

La vista de Aprendizaje gana una tarjeta «Sitio» y el Modelo y la Propuesta aprenden a decir lo que pasó con lo
heredado. Cómo funciona por dentro (sitios, herencia, descarte, ficha): `04-datos-y-analisis.md`, sección 8 quinquies.
- **Tarjeta «Sitio»** (`SeccionSitio`, `Aprendizaje.tsx:467`; `aria-labelledby="a-sitio"`; se dibuja arriba de la
  Propuesta, `:625`). **Datos:** `api.sitios()` (`GET /sitios`, `api.ts:659`; tipos `Sitio` y `SitiosRespuesta`,
  `api.ts:603` y `:613`) con `useCarga` cada 10 min. Dice «Nombre: desde FECHA» (y «, a N m de altitud» si la hay) del
  sitio activo, o «Aún no hay un sitio registrado.». Debajo, «Sitios anteriores» con los demás y sus fechas.
  - **Descargar ficha** (todos los roles): enlace a `api.urlFicha()` (`api.ts:661`, `GET /aprendizaje/ficha`), como las
    demás descargas.
  - **Mudar el secador** (solo admin, `usePermiso("admin")`, `:469`): abre un formulario con nombre, latitud, longitud
    y altitud (`api.mudarSitio`, `POST /sitios`, `api.ts:660`). Avisa que el aprendizaje empieza de nuevo con lo del
    sitio anterior como punto de partida y que el nombre sale en la ficha, así que no se pongan nombres de personas.
    El panel solo exige el nombre y que lo demás sean números; un campo vacío viaja como `null` (`:480`). Los errores
    del servidor (409: corrida activa o nombre repetido; 422: rangos) se muestran tal cual. Al terminar, recarga.
- **Modelo** (la tarjeta de `:741`). Con `estado: "heredado_descartado"` dice «Se probó lo aprendido en el sitio
  anterior y aquí predijo peor que el promedio; se descartó.» antes de la frase de cuánto falta. Con un modelo
  entrenado, si `heredado` es `"sin_comprobar"`: «Usa lo aprendido en el sitio anterior (aún sin comprobar aquí)»; si
  es `"comprobado"`: «… comprobado con N días de aquí» (`datos.dias_propios`, con singular y plural; `:763-770`). El
  tipo `ModeloAprendizaje` (`api.ts:548-562`) trae el estado nuevo y la clave `heredado`.
- **Propuesta.** Si la propuesta vigente trae `motivo` (por ejemplo, que salió fría porque se descartó lo heredado),
  se muestra bajo la hora sugerida (`Aprendizaje.tsx:271-272`); solo en estado `propuesta`, porque al resolverse el
  servidor reescribe ese campo.
- **Corridas: T máxima de la fruta** (`src/vistas/Corridas.tsx:104`). Un campo nuevo en el formulario de corrida, con
  60 °C sugerido (`:24`), de 30 a 90 °C (`:47`); se envía como `t_max_fruta_c` (`:66`). Es el tope que la tabla de
  bloques usa para marcar «se pasó de temperatura».
- **Pruebas.** `pruebas/servidor.ts` simula `/sitios` y `POST /sitios`; `Aprendizaje.test.tsx` cubre la tarjeta, la
  mudanza solo para admin y los textos de heredado.

### 8.9 Placa — `src/vistas/Placa.tsx`

- **Datos:** `useEstado()`, `api.firmware()` (versiones publicadas), `api.eventos(40)` (bitácora, recarga agrupada
  a 3 s con eventos `estado`/`corrida`), reloj cada 5 s.
- **Salud** (`:131-168`): señal Wi-Fi en dBm con calificación (`senal`, `:27-32`: ≥ −60 buena, ≥ −72 regular, si no
  débil), memoria libre en KB (`mem_libre/1024`), tiempo encendida, lecturas sin enviar, hora válida o no.
- `ConfigPlaca` (§6.8).
- **Alarmas** (`:172-194`): textos para `ventilador_sin_corriente`, `sin_hora`, `buffer_lleno`, `tls_invalido` y
  `sensores_fuera:TH2,TH3` → «Sensores sin respuesta: TH2, TH3. Revisa el cable RS485.» Errores del bus por sensor.
- **Firmware** (OTA = *over the air*, actualización a distancia, `Placa.tsx:218-285`):
  - **¿Está al día?** La cabecera dice «al día» o «hay 1.6.0» comparando por números (`firmwareAlDia`, `formato.ts:194`;
    1.10.0 va después de 1.9.0). Si hay una versión más nueva y la persona es operador o admin, sale ahí mismo el botón
    «Actualizar a 1.6.0» (`:132-140`). Sin versiones publicadas dice «sin versiones publicadas».
  - **Qué trae cada versión.** La lista muestra las 3 más nuevas (y siempre la instalada; «Ver N más antiguas», o
    «Ver la más antigua» si es una, `Placa.tsx:257`), cada
    una con sus viñetas en palabras simples (`notas` de `GET /firmware`, `lineasDeNotas`, `formato.ts:209`: texto plano,
    nunca HTML). Sin resumen dice «Sin resumen».
  - Elegir versión (la instalada aparece desactivada) → confirmación con el resumen de la versión y el aviso de que si
    la nueva no logra enviar datos, vuelve sola a la anterior → comando `ota {version}`. El botón se apaga, con su
    razón, si la placa está sin conexión o no acepta OTA (`ota_habilitada` falso).
  - Aclara que `boot.py`, `main.py`, `config.py` y los certificados no se actualizan a distancia.
- **Báscula** (`componentes/Bascula.tsx`, datos de `/estado` → `bascula`):
  - **Estado:**
    - **Conectada**, con el peso.
    - **Responde a ratos**: alguna de las 3 últimas lecturas llegó sin peso.
    - **No responde**: configurada, pero ninguna lectura reciente trae peso. Dice qué cables revisar.
    - **No configurada**: dice cómo poner los pines con la consola.
    - **Sin datos**: la placa está fuera de línea.
  - **Calibración:** muestra la fecha de la última calibración y de la última tara, o «Sin calibrar».
  - **Asistente en 3 pasos:**
    1. **Tara** con la charola vacía.
    2. **Peso conocido**, con `0 < g ≤ 50 000` (`PESO_MAX_G`) → `calibrar {peso_ref_g}`.
    3. **Comprobar** con otro objeto de peso conocido. «Lista» si el error es ≤ 2 % (`ERROR_ACEPTABLE_PCT`).
  - **Reglas del asistente:**
    - Avanza solo cuando la placa confirma la orden. Si el servidor la da por perdida (`expirado`, 2 min), lo dice.
    - El paso 3 solo juzga lecturas posteriores a la confirmación.
    - Con una corrida en curso, pregunta antes de mandar la orden.
    - Al volver a la vista retoma en el paso 2 si la última tara es posterior a la última calibración.
- **Reiniciar placa** (roja): «El ventilador se apaga y la placa tarda unos 20 s en volver».
- **Bitácora** (8 últimos, nombres en `EVENTO`, `Placa.tsx:31-45`): arranque, actualización descargada/revertida,
  parámetros nuevos, corrida iniciada/terminada, aviso de seca, hora estimada avisada, pérdida de noche medida, config
  inválida, secador renombrado, comandos pendientes cancelados (`comandos_cancelados`), con su detalle.

**Rol:** todos ven; **operador** reinicia, actualiza, tara y calibra.

### 8.10 Usuarios — `src/vistas/Usuarios.tsx` (solo admin)

- **Datos:** `api.usuarios()` y `api.eventos(30, seguridad=true)` (bitácora de seguridad).
- **Tabla** (`:203-237` aprox.): usuario, **selector de rol** (cambia al instante con PATCH, sin confirmación),
  estado (Desactivado, «Bloqueado hasta…» si `bloqueado_hasta` es futuro, o Activo), último ingreso, y botones
  **Restablecer contraseña** (`DialogoClave` sin pedir la actual → PATCH `{clave}`; el servidor la marca temporal),
  **Quitar 2FA** (solo si la tiene y no eres tú; confirmación «solo si perdió el teléfono y sus códigos de
  respaldo») y **Desactivar** (no a ti mismo; confirmación roja) / **Activar**.
- **Nuevo usuario** (`NuevoUsuario`, `:22-90`): nombre `^[a-z0-9._-]{3,32}$` (se pasa a minúsculas), contraseña
  inicial 12–256, rol (observador por omisión).
- **Bitácora de seguridad** (`:243-274`): Entró, Intento fallido, Cerró sesión, Usuario creado/cambiado, Cuenta
  bloqueada 15 min; usuario y origen (IP o quién lo hizo).
- La frase del título recuerda que cambiar contraseña o desactivar **cierra sus sesiones al momento**.

### 8.11 Mi cuenta — `src/vistas/Cuenta.tsx`

- Título con el usuario y la descripción de su rol.
- **`DosPasos`** si el servidor tiene 2FA encendida (`persona.dos_pasos !== false`).
- **Avisos por Telegram:** cada persona conecta **su propio** Telegram.
  - Sin bot configurado en el servidor → lo explica.
  - `Conectar` (`:20-88`): «Conectar Telegram» → POST `/yo/telegram/codigo` → enlace de un solo uso (dura 15 min) y
    su **QR**; mientras el enlace esté vigente pregunta cada **3 s** si ya se conectó (el bot lo registra al recibir
    `/start`).
  - `Conectado` (`:90-167`): temas que quiere recibir (`alertas`, `corridas`, `placa`, `seguridad`, con `QUE_TRAE`
    explicando cada uno), «Mandar prueba», «Desconectar» (confirmación). Mientras está conectado, revisa cada **60 s**
    por si se desconectó desde Telegram (`:174-183`).

### 8.12 Verificación en dos pasos — `src/vistas/DosPasos.tsx`

2FA = además de la contraseña, un código de 6 dígitos que genera una app del teléfono (TOTP).
- **Datos:** `api.miDosPasos()`: activa, desde, códigos de respaldo restantes, obligatoria (admins).
- **Activar** (`:81-96`): pide la contraseña → `iniciarDosPasos` → muestra QR y la clave en grupos de 4 → pide el
  código → `activarDosPasos` → muestra **códigos de respaldo** (`Codigos`, `:11-46`) con Copiar, Descargar `.txt` y «Ya
  los guardé»; refresca la persona (un admin recupera su rol completo).
- **Nuevos respaldos** (`:98-104`) y **Desactivar** (`:106-110`) piden contraseña + código (de la app o de respaldo).
  Desactivar cierra todas las sesiones en el servidor; el panel dispara `EVENTO_SESION_VENCIDA` para volver al login.
- Si quedan ≤ 2 códigos de respaldo, sugiere generar otros.

### 8.13 Entrar — `src/vistas/Entrar.tsx`

- Formulario usuario (≤ 64) + contraseña (≤ 256). La contraseña se borra del campo tras cada intento (`:24,37`).
  Un 422 se muestra como «Usuario o contraseña incorrectos»; otros errores con el `detail` del servidor (p. ej.
  «demasiados intentos»).
- Si la respuesta es un reto → pantalla del código (≤ 32). Si el reto venció, se gastó o hubo demasiados intentos
  (429, o 401 cuyo mensaje no empieza por «Código»), vuelve a pedir la contraseña; si solo el código estaba mal, deja
  reintentar (`:54-60`).
- Muestra el `aviso` de la sesión (sesión vencida, cerraste sesión) en un `role="status"` siempre montado.
- Pie «by Energías Alternas».

### 8.14 Contraseña temporal — `src/vistas/ClaveTemporal.tsx`

Cuando un admin crea o restablece una cuenta, la contraseña es temporal (`persona.clave_temporal`); el servidor
rechaza todo lo demás hasta cambiarla. Pide temporal, nueva (12–256, distinta de la temporal) y repetida
(`:16-23`) → POST `/yo/clave` → `refrescarPersona()` y entra. Botón Salir.

---

## 9. Tabla «pantalla → ruta del API → rol mínimo»

| Pantalla (hash) | Rutas del API que usa | Rol mínimo para ver | Acciones y rol que exigen |
|---|---|---|---|
| Entrar | POST `/sesion`, POST `/sesion/codigo` | público | — |
| Contraseña temporal | POST `/yo/clave`, GET `/yo`, DELETE `/sesion` | sesión con clave temporal | — |
| Cascarón (barra, alertas, menú) | GET `/yo`, `/estado`, `/parametros`, `/comandos`, SSE `/vivo`, PUT `/yo/nombre`, POST `/yo/clave`, DELETE `/sesion` | observador | — |
| En vivo `#/vivo` | `/estado`, `/parametros`, `/series`, `/csv`, `/estimacion`, SSE `/vivo` | observador | Pulso de 1 min → POST `/comandos` (**operador**) |
| Control `#/control` | `/estado`, `/parametros`, `/comandos` | observador | Pausar/Reanudar/Detener todo/Pulso → POST `/comandos`; Detener todo → POST `/corridas/{id}/terminar`; Guardar → POST `/parametros` (**operador**) |
| Corridas `#/corridas` | GET `/corridas`, `/estado`, `/arranque` | observador | Nueva corrida → POST `/corridas` (**operador**); comparar: observador |
| Corrida `#/corridas/{id}` | GET `/corridas/{id}`, `/corridas/{id}/resumen`, `/corridas`, `/csv?corrida_id`, `/estimacion`, `/arranque` | observador | Iniciar / Terminar → POST `/corridas/{id}/iniciar|terminar` (**operador**) |
| Reporte `#/corridas/{id}/reporte` | GET `/corridas/{id}`, `/corridas/{id}/resumen?curva=1` (con la ficha del lote), `/series` | observador | imprimir (local) |
| Comparar `#/comparar/a,b` | GET `/corridas/comparar?ids=` | observador | — |
| Histórico `#/historico` | GET `/series`, `/csv`, `/minuto.csv`, `/minuto/diccionario` | observador | descargas (observador) |
| Interior y exterior `#/exterior` | GET `/correlacion`, `/energia`, `/parametros` | observador | — |
| Aprendizaje `#/aprendizaje` | GET `/aprendizaje/perfil`, `/aprendizaje/bloques`, `/aprendizaje/bloques.csv`, `/aprendizaje/modelo`, `/aprendizaje/recomendacion`, `/sitios`, `/aprendizaje/ficha` | observador | Aceptar / Rechazar la propuesta → POST `/aprendizaje/recomendacion/{id}/aceptar|rechazar` (**operador**); Mudar el secador → POST `/sitios` (**admin**) |
| Placa `#/placa` | `/estado`, GET `/firmware` (con `notas`), GET `/eventos` | observador | Reiniciar, OTA, Tara, Calibrar → POST `/comandos` (**operador**) |
| Usuarios `#/usuarios` | GET/POST/PATCH `/usuarios`, POST `/usuarios/{id}/quitar-2fa`, GET `/eventos?seguridad=true` | **admin** (con 2FA activa) | todas **admin** |
| Mi cuenta `#/cuenta` | `/yo/telegram*`, `/yo/2fa*`, GET `/yo` | observador | todas sobre la propia cuenta (observador) |

Notas: «observador» = cualquier persona con sesión. El admin sin 2FA cuenta como operador (no ve Usuarios). El rol lo
impone el servidor; el panel solo refleja.

---

## 10. Estilos: `src/estilos.css`

### 10.1 Sistema de diseño

Cabecera (`src/estilos.css:1-8`): estructura parecida al dashboard de la estación Davis (paneles translúcidos de
esquinas amplias, tarjetas con minigráfica), con la **paleta morado y rosa** propia de Solarsys, donde cada color
significa algo:
- **morado `--dato`** (`#6d28d9` claro / `#a78bfa` oscuro): el dato principal, la charola superior, el botón primario.
- **rosa `--aire`** (`#be185d` / `#f472b6`) y `--aire-linea` (`#db2777` / `#f472b6`): el aire del ventilador
  (franjas de pulsos `--franja`, tubos encendidos, «ventilador encendido», pulso en curso).
- gris `--gris-serie` para TH1 (el exterior), `--dato-suave` para TH2.
- `--warning` para la radiación solar y el riesgo de condensar; `--positive/--negative` para estados.

**Tokens** (`:10-81`, variables CSS en `:root`): fondos (`--ground`, `--panel` translúcido, `--surface`, `--raised`),
bordes (`--border`, `--rule`, `--control`), texto (`--text`, `--muted`), marca (`--primary`, `--marca`,
`--marca-sol`, `--firma` degradado), pastillas (`--pill-*-bg/ink` para positivo, negativo, aviso, neutro, dato,
aire), sombras y «brillo» de botones; medidas: radios 16 px (tarjeta) y 10 px (control), fila 44 px, barra lateral
240 px, gap 12 px, padding 32 px, control 36 px, tipografías 24/16/30/15/12 px, fuente del sistema
(`system-ui…`), monoespaciada, y una curva de animación `--ease`. Comentarios `taste-skill-ignore` marcan que el
morado se mantuvo por pedido del equipo.

**Tema oscuro** (`:83-137`): `:root[data-theme="dark"]` redefine todos los tokens (fondo `#0e0b12`, panel
`rgba(22,18,28,.8)`, morado más claro para contraste, etc.). El atributo lo ponen `tema.js` y `tema.ts`.

### 10.2 Piezas

- Base (`:139-153`): `box-sizing`, `tabular-nums` en números y tablas (las cifras no «bailan»), foco visible morado,
  `.oculto` (solo para lectores de pantalla).
- Cascarón (`:155-244`): rejilla `barra lateral | columna`, barra lateral pegajosa, barra superior pegajosa con
  `backdrop-filter: blur`, menú del perfil animado.
- Rejilla de 12 columnas (`:254-255`) con clases `s12/s8/s6/s4`; `.panel` translúcido con desenfoque; `.panel.ajustado`
  (lista de pulsos que toma la altura de la vecina con `height:0; min-height:100%`).
- Tarjetas (`:271-285`) con `destello`; dispersión (`:288-292`); **recorrido del aire** (`:295-319`): nodos con tubos
  dibujados con bordes y una flecha rotada 45°, rosas con `.aire.on`.
- Tira de KPI (`:322-326`), gráficas y leyenda (`:329-337`), botones (`.primario`, `.peligro`, `.borde`, `.chico`;
  elevación al pasar el ratón), segmentos, interruptores, campos, tablas con desplazamiento horizontal, pastillas,
  pasos de comando, vacío/aviso/error, puntos de estado con animación `late`, secciones de ajustes en dos columnas,
  barra del plan, barras de comparación, diálogos, aviso flotante, login, alertas, 2FA, energía por día.

### 10.3 Responsivo, accesibilidad e impresión

- **≤ 1100 px** (`:520-526`): barra lateral de 208 px, todo a ancho completo (`s8/s6/s4` → 12), secciones a una
  columna; la lista de pulsos con `max-height: 420px`.
- **≤ 760 px, teléfono** (`:528-565`): sin barra lateral (se abre a pantalla completa con el botón de menú), padding
  16 px, recorrido del aire apilado sin tubos, tarjetas en 2 columnas (la última impar a lo ancho), tira de KPI 2×N,
  plan sin etiquetas, aviso flotante a lo ancho, rango del histórico en una columna. `.solo-ancho` se oculta (reloj,
  palabra «Placa»).
- `(hover: none)`: sin elevación en pantallas táctiles; **`prefers-reduced-motion: reduce`**: sin animaciones ni
  transiciones (`:567-576`).
- **Impresión** (`:599-616`): márgenes 14 mm, fondo blanco, oculta barra lateral, barra, botones (`.no-imprimir`) y
  aviso flotante; paneles sin cortarse (`break-inside: avoid`); canvas de uPlot limitados al ancho de la hoja.
- QR siempre sobre blanco, también en oscuro, para que la cámara lo lea (`:623-624`).

---

## 11. Cómo se prueba

Herramientas: **Vitest** + **jsdom** + **Testing Library** (`servidor/web/vitest.config.ts`). Comando:
`cd servidor/web && npx tsc -b --noEmit && npx vitest run`.

**Arnés:**
- `src/pruebas/preparar.ts:1-13`: activa los *matchers* de jest-dom, limpia el DOM tras cada prueba y simula
  `matchMedia` y `<dialog>.showModal/close` (jsdom no los trae).
- `src/pruebas/servidor.ts:20-74`: **servidor falso**. Reemplaza `fetch` y responde por `"MÉTODO /ruta"` o `"/ruta"`
  (respuestas fijas o funciones del cuerpo; `red: true` simula red caída; `espera` simula lentitud), y anota cada
  petición con método, ruta, cuerpo y **cabeceras** (para verificar `X-Solarsys-Auto`). Reemplaza `EventSource` por
  `FuenteFalsa` con `emitir(tipo, datos)` para disparar eventos en vivo. `BASE` trae respuestas mínimas para que el
  cascarón cargue.

**Qué verifica cada archivo:**

| Archivo | Verifica |
|---|---|
| `src/App.test.tsx` | Login sin sesión no abre SSE; entrar; errores del servidor y «demasiados intentos»; sesión vencida → login con aviso; cerrar sesión; perfil y rol; cambiar nombre; sol/luna. Permisos: observador con botones desactivados y razón; operador controla; solo admin ve Usuarios. Bordes: `sesion_vencida` por SSE; recargas por SSE llevan `X-Solarsys-Auto: 1`; logout sin red; sin conexión → Reintentar; un `/yo` tardío no deshace un login. 2FA: pide código tras la contraseña; reto vencido vuelve a la contraseña; admin sin 2FA no ve Usuarios. Contraseña temporal obligatoria. |
| `src/api.test.ts` | 401 dispara sesión vencida; login fallido o `/yo` sin sesión no; sondeos marcados; 204 sin leer JSON; 401 tardío de otra generación no saca. |
| `src/permisos.test.ts` | Orden de roles, sin persona no puede, razón. |
| `src/psicrometria.test.ts` | Punto de rocío de Magnus y margen. |
| `src/zip.test.ts` | CRC-32 estándar; cabeceras, directorio central y fin byte a byte; rechaza `..` y repetidos. |
| `src/componentes/Tarjeta.test.ts` | `trazosMini` corta en huecos, no dibuja con < 2 puntos, serie plana a media altura; `tendencia` a 15 min y sin historia. |
| `src/componentes/BarraSuperior.test.ts` | Iniciales (emoji, vacío), nombre visible. |
| `src/componentes/Alertas.test.tsx` | Muestra alerta con «qué hacer», «Entendido» la oculta; sin alertas no ocupa lugar. |
| `src/componentes/ConfigPlaca.test.tsx` | Muestra config y cómo se cambia; sin reporte; valores faltantes. |
| `src/componentes/DialogoClave.test.tsx` | No coinciden; error del servidor sin cerrar; no se cancela mientras guarda; Esc. |
| `src/vistas/Comparar.test.tsx` | `mejorDe`, `leerIds`, `enHoras`; totales lado a lado; corrida en curso; error; dirección inválida no pide nada; Corridas: marcar 2–4, no borradores; CorridaVista: selector «Comparar con». |
| `src/vistas/Historico.test.tsx` | `validarRango`; carga, variables y CSV del mismo rango; atajo vuelve a pedir series. |
| `src/vistas/Aprendizaje.test.tsx` | `motivosLegibles` (incl. `sensor_trabado`); interruptor «Solo útiles / Todos»; frase de la hora pico (y aviso de días con Davis), serie TH1 si la Davis es nula, contador de útiles, motivo legible, estado vacío y enlace del CSV. |
| `src/vistas/Exterior.test.tsx` | `notaDia`, `fuerza`; relaciones, desfase TH1 y cambio de sensor. |
| `src/vistas/ReporteCorrida.test.tsx` | Totales y vs testigo; sin testigo; no pide curva sin inicio; impresión en claro y regreso; desmontar sin `afterprint`; error de curva. |
| `src/vistas/Usuarios.test.tsx` | Lista y crea; valida contraseña; cambia rol y desactiva; error «último admin»; restablecer; quitar 2FA solo a quien la tiene. |
| `src/vistas/Cuenta.test.tsx` | Sin bot; pedir enlace, QR y esperar conexión; temas, prueba, desconectar; prueba fallida; 2FA apagada en el servidor no se ofrece. |
| `src/vistas/DosPasos.test.tsx` | Activar completo con códigos de respaldo; código erróneo; nuevos respaldos. |

**Sin prueba propia:** `Vivo.tsx` (cálculos de ΔHA/ΔT, bandas, recorrido del aire), `Control.tsx` (solo vía permisos
en `App.test.tsx`), `Placa.tsx`, `Grafica.tsx`, `Dispersion.tsx`, `exportar.ts`. El `CLAUDE.md` del proyecto
describe además la revisión manual con el login real en `http://localhost:8031` (temas claro/oscuro y 375 px).

---

## 12. Límites y riesgos conocidos

1. **Los permisos del panel son cosméticos**; la seguridad real está en el servidor (cada ruta exige rol). Es la
   decisión correcta, pero conviene decirlo ante un evaluador.
2. **Cálculos duplicados:** ΔHA, ΔT, punto de rocío y los límites de pulso (`LIMITE_PULSO_S = 600`,
   `MAX_MIN_POR_HORA = 20`, `MAX_BLOQUES = 48`, valores por omisión de estrategias) se copian a mano del firmware y
   del servidor. Si cambian allá, hay que cambiarlos aquí.
3. **Sensor interior fijo en algunos textos:** `ReporteCorrida` grafica siempre TH3 (`ReporteCorrida.tsx:175`) y la
   tabla de bloques dice «charola superior menos exterior» (`CorridaVista.tsx:283`) aunque `sensor_interior` sea TH2 o
   promedio.
4. **Pulso en curso aproximado** en Vivo: se deduce de lecturas submuestreadas (1200 puntos); en rangos largos el
   inicio de la franja puede correrse unos minutos.
5. **Histórico mezcla zonas horarias:** los campos `datetime-local` usan la hora del dispositivo, pero los textos y el
   nombre del zip usan la de Oaxaca (`Historico.tsx:48-57` vs `exportar.ts:33`). Fuera de esa zona el rango
   «parece» corrido.
6. **Rendimiento de gráficas** (corregido, `8596ba2`): `Grafica` compara las columnas por referencia
   (`Grafica.tsx:58-64`) y solo llama `setData` si cambiaron.
7. **Zip en memoria y sin compresión:** el CSV de 62 días y los PNG se juntan en la RAM del navegador; en un
   teléfono modesto puede ser pesado. Límite duro 4 GiB (sin ZIP64).
8. **Alertas «Entendido»** dejan claves en `localStorage` que nunca se borran.
9. **Una sola conexión SSE por pestaña**, pero el servidor limita a 20 en total (`max_vivo`): muchas pestañas abiertas
   pueden dar 429 y el panel caería a los sondeos de respaldo (30–60 s).
10. **Dependencia de Cloudflare Access** para el manifiesto PWA (`crossorigin="use-credentials"`).
11. **Fuente Geist** se nombra en las gráficas y PNG, pero el panel no la carga; se usa la fuente del sistema.
12. No se ve en el código ninguna internacionalización: todo está en español de México.
13. **Sin ESLint**: las reglas de hooks de React no se comprueban de forma automática; solo `tsc` y Vitest (pendiente
    en el doc 11).
14. **Cambiar de secador no cancela peticiones en curso** (sin `AbortController`): el remontaje descarta sus
    resultados, pero una descarga ya empezada termina igual.

---

## 13. Preguntas que te pueden hacer

1. **¿Por qué React y no algo más simple?** Hay muchas pantallas con estado compartido (sesión, estado de placa,
   comandos, flujo en vivo); React con contextos lo ordena sin librerías extra. Solo hay tres dependencias de
   ejecución: React, React DOM y uPlot.
2. **¿Cómo se entera el panel de una lectura nueva?** Por una única conexión SSE (`/api/v1/vivo`); cada evento dispara
   recargas agrupadas (1 s para el estado, 10–30 s para las series). Si se cae, reintenta con espera de 5 s a 60 s y,
   además, hay sondeos de respaldo cada 30–60 s.
3. **¿Dónde se guarda la sesión? ¿Puede robarla un script?** En la cookie `__Host-solarsys`, HttpOnly, que el
   JavaScript no puede leer. El panel no guarda tokens. La CSP solo permite scripts propios.
4. **¿Qué impide que un observador mande un pulso modificando el navegador?** El servidor: POST `/comandos` exige
   `OperadorDep`. El panel solo desactiva el botón y explica la razón.
5. **¿Por qué un admin a veces «funciona como operador»?** Si no tiene activa la verificación en dos pasos, el servidor
   lo degrada; el panel replica la regla con `rolEfectivo` y le muestra cómo activarla.
6. **¿Por qué la sesión no se mantiene viva con el panel abierto toda la noche?** Las recargas automáticas mandan
   `X-Solarsys-Auto: 1` y el servidor no las cuenta como uso; tras 2 h sin interacción real la sesión se cierra.
7. **¿Qué es la «Humedad por sacar»?** ΔHA = humedad absoluta del interior (TH3, TH2 o su promedio) menos la del aire
   exterior TH1, en g/kg. Es el criterio de la estrategia «por humedad»: si supera el umbral, vale la pena ventilar.
8. **¿Cómo sé que un comando llegó a la placa?** Cada comando pasa por pendiente → entregado → hecho; vence a los
   ~2 min si la placa no lo recoge, y se marca «sin respuesta» si a los 10 min no contestó.
9. **¿Qué pasa si pido un pulso durante una corrida?** El panel avisa que el bloque quedará **intervenido** y no
   contará en la comparación de estrategias; si el control está en pausa, ni lo envía.
10. **¿Por qué la configuración de la placa no se puede editar desde la web?** Un Wi-Fi mal escrito la dejaría
    incomunicada, y los secretos pasarían por el servidor. Se cambia por USB con la consola.
11. **¿Cómo se compara una estrategia de forma justa si el sol cambia?** Normalizando: gramos perdidos por kWh/m² de
    energía solar (Davis), y en % contra los bloques testigo de la misma corrida. Los bloques intervenidos se excluyen.
12. **¿Cómo se generan los PDF y el .zip?** El PDF lo hace el navegador al imprimir (siempre en tema claro). El .zip lo
    arma el propio navegador con un generador sin compresión de ~100 líneas, con los CSV del servidor, PNG dibujados
    con uPlot y un LEEME.
13. **¿Funciona en el teléfono?** Sí: diseño responsivo (pliegues a 1100 y 760 px), menú desplegable, y se puede
    instalar como app (PWA). Respeta «reducir movimiento».
14. **¿Cómo se prueba sin servidor?** Con un servidor falso que reemplaza `fetch` y `EventSource` en jsdom; 85
    pruebas cubren sesión, permisos, 2FA, comparación, histórico, reporte, usuarios y utilidades.
15. **¿Por qué rutas con `#`?** Para no configurar rutas en FastAPI ni en Cloudflare: el servidor siempre entrega el
    mismo `index.html` y el panel decide qué pantalla mostrar.
