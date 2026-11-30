<!-- init-project:inicio -->
# Criterios del proyecto — mi-fabrica

## Capa 1 · Reglas universales

### 2.1 Comunicación
- Respuestas directas, sin conversación de relleno. Cuando proceda, se aporta la solución o el
  procedimiento completo, no solo el diagnóstico.
- Siempre en español de España.
- Cuando haya que decidir, se da una recomendación, no un catálogo de opciones. Nunca se ofrece
  «dejarlo aquí» como opción del siguiente paso.

### 2.2 Puertos y procesos
- Cada servicio del proyecto tiene un **puerto fijo**, asignado en el arranque y registrado (panel: 8742) en
  el `CLAUDE.md`. Ese puerto es del proyecto.
- Si al arrancar el puerto está ocupado por otro proceso (de otro proyecto o un proceso viejo de
  este), **se para ese proceso y se arranca el servicio en su puerto**. Se informa al usuario de qué
  proceso se paró (nombre, PID y proyecto si se conoce). Primero parada limpia (`SIGTERM`); forzada
  solo si no responde.
- **Nunca se cambia el puerto del proyecto, ni se arranca en otro, sin preguntar antes.**
- No se dejan procesos huérfanos: todo proceso en segundo plano que se arranca se registra
  (comando, PID, puerto) y se para al terminar la tarea. Antes de arrancar un servicio se comprueba
  si ya hay uno del mismo proyecto corriendo, para reutilizarlo en lugar de duplicarlo.

### 2.3 Sesión y autenticación
- Cuando la sesión o el token caducan, la aplicación lo detecta en un único punto (interceptor de
  peticiones o middleware) y no en cada pantalla por separado.
- Ante un 401 por caducidad: se limpia la sesión local, se avisa al usuario con un aviso (toast)
  que explica que la sesión ha caducado y se le redirige al login **conservando la URL de retorno**,
  para volver donde estaba tras identificarse.
- Si hay renovación de token, se intenta una sola vez antes de cerrar la sesión.
- Ningún formulario pierde lo escrito por una caducidad silenciosa: si la sesión caduca al enviar,
  el usuario lo sabe antes de perder su trabajo.

### 2.4 Interfaz: prohibiciones
- **Prohibidos los diálogos nativos del navegador**: `alert()`, `confirm()`, `prompt()` y similares.
  Se sustituyen por el `<dialog>` de confirmación y los avisos `.aviso` definidos en la capa 2.
- **Prohibidos los controles nativos antiguos**: `<select>` nativo y desplegables sin estilo. Se usa
  el desplegable propio `fabrica/panel/estaticos/desplegable.js` (atributo `data-desplegable`).
- **Prohibidos los emoticonos** en la interfaz. Se usan iconos Lucide en SVG en línea.
- **Prohibido el borde de acento lateral** (por ejemplo `border-l-4` con esquinas redondeadas) en
  avisos, banners, tarjetas o cualquier contenedor. El nivel de un aviso se distingue por fondo,
  color de texto, icono o borde completo uniforme. Si aparece en código existente, se quita.
- Estas prohibiciones se copian en el encargo de cualquier agente que toque interfaz.

### 2.5 Accesibilidad (verificable)
Objetivo: **WCAG 2.2 nivel AA**. Una pantalla no se da por terminada sin cumplir esta lista:
- **Foco visible** en todo elemento interactivo (`:focus-visible` con contraste suficiente); nunca
  `outline: none` sin sustituto.
- **Estados** hover, focus, active y disabled definidos en botones, enlaces, campos y controles.
- **Cursor** `pointer` en todo lo clicable, sin excepciones: enlaces, botones, disparadores y
  elementos de menús desplegables, pestañas, filas o tarjetas clicables, interruptores, casillas y
  opciones de selects. `not-allowed` en lo deshabilitado. Muchas librerías de componentes (Base UI,
  Radix, shadcn) dejan el cursor por defecto en los elementos de menú: se corrige una sola vez en el
  componente base (por ejemplo `cursor-pointer` en `DropdownMenuItem`), no en cada uso. Se
  comprueba pasando el ratón por cada elemento interactivo nuevo antes de dar la pantalla por
  terminada.
- **Contraste** mínimo 4.5:1 en texto normal y 3:1 en texto grande e iconos funcionales.
- **Teclado**: todo se puede usar sin ratón, en un orden lógico; los modales atrapan el foco, se
  cierran con Escape y devuelven el foco al elemento que los abrió.
- **Objetivos táctiles** de al menos 44×44 px en móvil.
- **Etiquetas**: cada campo tiene `<label>` asociado; los botones solo con icono llevan
  `aria-label`; las imágenes informativas llevan `alt`.
- **Movimiento**: las animaciones respetan `prefers-reduced-motion`.
- **Comprobación**: auditoría con Lighthouse o axe sin errores de accesibilidad antes de cerrar la
  pantalla, más una pasada manual solo con teclado.

### 2.6 Formularios
- Validación en cliente y en servidor con el mismo esquema cuando el stack lo permita.
- Cada error se muestra **junto al campo que lo provoca**, con un mensaje que dice qué está mal y
  cómo corregirlo. Nunca solo un «Error» o «Algo ha ido mal».
- Si el servidor rechaza el envío, el detalle del rechazo llega al formulario y se muestra; el
  usuario no pierde lo escrito.
- **Móvil**: campos de URL con `type="url"`, de email con `type="email"`, de teléfono con
  `type="tel"`, y `autoCapitalize="off"` / `autoCorrect="off"` donde la mayúscula automática rompa
  el valor (URLs, emails, usuarios, códigos). En servidor se normaliza (por ejemplo, el esquema de
  una URL sin distinguir mayúsculas).

### 2.7 Manejo de errores y observabilidad
El manejo de errores es parte central del producto, no un añadido final.
- **Todo error se registra.** También los de validación (400): un rechazo silencioso sin log es un
  bug invisible.
- Cada error registrado lleva contexto suficiente para reproducirlo: ruta o acción, usuario si lo
  hay, datos de entrada relevantes (sin secretos ni datos personales sensibles) y el detalle.
- Al usuario se le muestra un mensaje concreto y útil; el detalle técnico va al registro.
- Las validaciones y llamadas externas van dentro del manejo de errores: ninguna excepción se
  escapa sin capturar hacia una respuesta 500 genérica.
- No hay servicio externo de errores: los errores van a los logs locales de `~/Library/Logs/mi-fabrica/`.
- Antes de diagnosticar un fallo en un entorno desplegado, se leen sus logs reales.

### 2.8 Fechas y zonas horarias
- Las fechas se **guardan en UTC**.
- Se muestran en la zona horaria del usuario, formateadas en el cliente o con la zona explícita.
- En exportaciones (calendarios ICS, APIs, feeds) se emiten en UTC salvo que el formato exija otra
  cosa y esté probado en los clientes reales (Google, Outlook, Apple).

### 2.9 Multiidioma
- Este proyecto es solo en español; si algún día fuera multiidioma, se prepara desde el primer día: textos de interfaz fuera del
  código y modelo de datos preparado para traducciones.
- El idioma principal es el origen de los datos. En listados, selectores y pestañas de idiomas, el
  idioma por defecto del sitio va siempre primero.
- Si el proyecto empezó sin multiidioma y se añade después, **lo primero al empezar esa
  implementación es preguntar** idioma principal, idiomas, origen de los datos y alcance, antes de
  tocar código.

### 2.10 Entornos y base de datos
Se concreta en la capa 3 (Entornos y base de datos). Mínimos comunes:
- El desarrollo local nunca apunta a la base de datos de producción.
- **Copia de seguridad antes de cualquier cambio** de esquema o de datos (migración, borrado,
  actualización masiva).
- Ninguna herramienta de migración que pueda resetear datos se ejecuta contra una base real.
- Las migraciones destructivas (borrar tablas o columnas) se aplican **después** de desplegar el
  código que ya no las usa, nunca antes.
- Toda tabla, rol o permiso nuevo revisa los permisos de los roles de base de datos que la usan.
- Operación destructiva sobre producción: solo con confirmación explícita del usuario.

### 2.11 Git y versiones
- El flujo de ramas, versiones, revisión e integración lo define la skill **`branching-avanzado`**.
  No se duplican aquí sus reglas.
- Complementos que no cubre la skill:
  - Cada push o integración en `develop` o en la principal lleva su entrada en el changelog del
    proyecto.
  - Nunca se usa el CI remoto como primera verificación: primero se verifica en local.
  - Commits convencionales, sin referencias a IA ni secretos.

### 2.12 Infraestructura
- Se trabaja con servidores y plataformas de despliegue distintos según el proyecto; la plataforma
  de este proyecto es launchd local (`com.sn4p.fabrica`), sin servidor remoto.
- No se toca la infraestructura de otros proyectos (servidores, bases de datos, almacenamiento,
  contenedores) ni se levanta infraestructura nueva sin pedirlo.
- Excepción expresa: parar el proceso que ocupa el puerto del proyecto (2.2).
- Todo lo que establezca o cambie una ruta operativa (despliegue, logs, credenciales, DNS, copias)
  se documenta.

### 2.13 Trabajo con agentes
- Antes de lanzar un agente se dice qué modelo va a usar. Los modelos se indican con su ID
  explícito, nunca con alias.
- Un solo agente pesado a la vez (suites completas de tests, builds); en paralelo saturan el equipo.
- Antes de relanzar un encargo, se comprueba que no siga en marcha (procesos y `git status`).
- Los planes se validan (predicción, debate o red team) antes de implementar.
- Antes de declarar una fase completa, se repasan sus criterios de aceptación uno a uno.
- Los agentes nunca hacen push, merge ni despliegue si no se les encargó expresamente.

---

### 2.14 Navegación y URLs
- **Toda vista navegable tiene su propia URL**: pestañas, subsecciones, pasos de un asistente,
  filtros y paginación de listados. Al cambiar de pestaña se actualiza la URL (ruta o parámetro de
  búsqueda) sin recargar la página, y al abrir esa URL directamente se llega a esa misma pestaña.
- **URLs amigables**: en minúsculas, con palabras separadas por guiones y en el idioma de la
  interfaz (`/admin/configuracion/correo`, `?pestana=datos`), nunca con índices numéricos ni
  identificadores internos (`?tab=2`, `#panel-3`).
- Las URLs funcionan con los botones de atrás y adelante del navegador, se pueden compartir y
  guardar en favoritos, y una pestaña inexistente en la URL lleva a la pestaña por defecto sin error.
- En proyectos multiidioma (2.9), el segmento de la pestaña se traduce con el resto de la ruta de
  cada idioma (`/admin/settings/email` en inglés).
- Excepción: las pestañas de idioma dentro de un formulario de edición (por ejemplo ES/EN de un
  mismo contenido) no cambian la URL, porque no son vistas distintas sino campos del mismo
  formulario.

### 2.15 Gestores de paquetes
- **npm está prohibido**: ni `npm install`, ni `npm run`, ni `npx`, ni `package-lock.json`, tampoco
  en documentación, scripts, CI ni Dockerfile.
- **JavaScript y TypeScript**: se pregunta al usuario entre:
  - **Bun** (recomendado cuando el stack lo admite): Next.js, Vite, React, Astro, Hono, Elysia,
    Express, NestJS y la mayoría de proyectos web. Bun se usa como gestor de paquetes y para
    ejecutar scripts aunque el runtime de producción siga siendo Node; cambiar también el runtime a
    Bun es una decisión aparte que se pregunta.
  - **pnpm**: cuando alguna pieza no se lleva bien con Bun (dependencias con módulos nativos que
    fallan al instalarse, herramientas que exigen el ciclo de vida de npm, plataformas de
    despliegue o CI sin soporte para Bun) o si el usuario lo prefiere.
  - Si hay dudas de compatibilidad, se comprueba con la documentación actual del framework antes
    de recomendar, y se explica el motivo en la pregunta.
- Equivalencias: `npx` pasa a `bunx` o `pnpm dlx`; `npm run x` pasa a `bun run x` o `pnpm x`.
- Un solo gestor y un solo lockfile por repositorio (`bun.lock` o `pnpm-lock.yaml`), declarado en
  el campo `packageManager` de `package.json`, y el mismo en local, CI, Dockerfile y documentación.
- **Otros lenguajes** (Bun no aplica): Rust con `cargo`, Python con `uv` (nunca `pip` directo ni
  sin entorno virtual), Go con módulos de Go, PHP con `composer`, Ruby con `bundler`.
- **Proyecto existente con npm**: se propone migrar (borrar `package-lock.json`, instalar con el
  gestor elegido, actualizar scripts, CI, Dockerfile y documentación) y se pregunta antes de hacerlo;
  nunca se migra en silencio a mitad de otra tarea.

## Capa 2 · Stack y componentes
- Stack: Python gestionado con `uv`; backend y panel con FastAPI y plantillas Jinja (`fabrica/panel/`); SQLite (`fabrica.sqlite` para los datos, `dbos.sqlite` para DBOS 3.4.0). Sin frontend con framework ni app móvil; repositorio simple.
- Buenas prácticas del stack:
  - Todo se ejecuta con `uv run` (nunca `pip` ni entorno sin gestionar).
  - `uv run ruff check .` y `uv run ruff format --check .` limpios antes de commitear.
  - `uv run pytest -q` en verde; los tests usan bases temporales, jamás la base real.
  - Migraciones SQLite numeradas en `fabrica/estado/migraciones.py` (las SQL de `migraciones/postgres_historico/` son solo históricas), con copia previa de la base antes de aplicarlas.
  - Autoescape de Jinja siempre activo; nunca `|safe` con datos que no sean propios.
  - Rutas POST protegidas con el filtro de origen del panel (`fabrica/panel/app.py`).
  - Ficheros de menos de 1000 líneas: se fragmentan en módulos o parciales más pequeños.
  - Sin secretos ni claves en logs, mensajes de error ni plantillas.
- Avisos (toasts): clases CSS `.aviso aviso-ok` y `.aviso aviso-error` de `fabrica/panel/estaticos/panel.css` (con `role="status"` o `role="alert"`).
- Modal / confirmación: `<dialog>` con estilo propio; aún no existe. Cuando haga falta se crea como macro Jinja reutilizable. Hasta entonces, las confirmaciones son páginas de confirmación del panel (`confirmar*.html`). Nunca `alert`, `confirm` ni `prompt`.
- Select / combobox: desplegable propio sin dependencias, `fabrica/panel/estaticos/desplegable.js` (cargado en `plantillas/base.html`). Uso: añadir `data-desplegable` al `<select>`; sigue enviando su valor en el formulario, funciona sin JS y lanza `change` al elegir. Todo `<select>` nuevo debe llevar ese atributo (lo comprueba `tests/test_panel_desplegable.py`).
- Iconos: Lucide como SVG en línea mediante una macro Jinja. La ubicación de la macro aún no está decidida (no existe); al crearla, anotarla aquí.

## Capa 3 · Decisiones del proyecto
- Puertos:
  | Servicio | Puerto |
  |----------|--------|
  | Panel (`Settings.puerto_panel`) | 8742 |
- Entornos y base de datos: solo entorno local, en este Mac. La base real vive en `~/.config/mi-fabrica`; los tests usan bases temporales. Las migraciones se aplican al arrancar. Las copias (bundles y `.sqlite`) van a `~/Backups/mi-fabrica`.
- Idiomas: solo español, sin multiidioma.
- Autenticación: acceso propio del panel: contraseña única fijada en la terminal (`fabrica panel-clave`), guardada como resumen scrypt, y sesión por cookie firmada que se invalida al cambiar la contraseña (`fabrica/panel/acceso.py`).
- Observabilidad: sin servicio externo de errores; logs locales en `~/Library/Logs/mi-fabrica/`.
- Despliegue: launchd local `com.sn4p.fabrica`; reinicio con `launchctl kickstart -k gui/$(id -u)/com.sn4p.fabrica`.
- Git: `branching-avanzado`; ramas `main` y `develop`; remoto en GitHub. Los merges se hacen en local, sin PR ni CI remoto.

## Registro de decisiones
- 2026-11-30: Arranque del proyecto con init-project.
<!-- init-project:fin -->
