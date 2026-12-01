# Cambios

## 0.28.0 (01/12/2026)

- Reel animado con un estilo nuevo, inspirado en Signalcore: una plantilla con la etiqueta de público y un titular en
  degradado, subtítulos en forma de píldora, la mascota con una insignia distinta en cada escena y un recuadro para el
  avatar («tú a cámara») abajo a la derecha.
- Escenas nuevas: de captura real (se fotografía la página de la fuente en un marco de navegador, con un cursor que
  hace clic y el texto clave resaltado), de terminal (las órdenes se escriben solas, con color) y de cifra (un número
  grande con contador y barra). Si una captura falla, esa escena sale como titular y el reel se monta igualmente.
- El guion sigue reglas de variedad: no repite el mismo tipo de escena seguido y, si la fuente tiene dirección o código,
  incluye al menos una captura o un terminal.
- Las capturas usan siempre la dirección de la fuente, nunca la que escriba el modelo, y se rechazan las direcciones
  que apuntan a esta máquina o a una red privada. Una caché de captura dañada se borra y se vuelve a capturar; la
  captura tiene tiempos máximos y los avisos se registran en el momento en que ocurren.

## 0.27.2 (30/11/2026)

- Linkpost recibe el texto alternativo de las fotos de los carruseles (`alt`, un texto por foto, hasta 1000
  caracteres). La documentación de Linkpost solo lo describe junto a `files[]`; con `upload_ids` no está confirmado y,
  si lo ignorase, el post sale sin texto alternativo. El título de documento de LinkedIn no existe en la API de Linkpost
  (muestra el nombre del fichero) y no se envía.
- Guardar Guías o el servicio de publicación es todo o nada: si falla el último paso, se restauran la cuenta de
  servicio de Drive, el `env`, `perfil.toml` y `destinos.toml` a como estaban.

## 0.27.1 (30/11/2026)

- Un formulario de Guías o de Servicio de publicación que supera el límite de tamaño (64 KB y 16 KB) ya no se toma por
  vacío: se registra el rechazo (ruta y tamaño, sin contenido), se responde 413 con el mensaje «El formulario es
  demasiado grande» y no se toca la configuración guardada.
- Tras un error de validación en Guías, la página conserva que la clave de Bunny o la cuenta de Drive ya estaban
  configuradas, en lugar de decir «Aún no hay clave».
- La subida a Linkpost da un error claro cuando la respuesta de `/uploads` no trae `id` o `upload_url`.
- Los shorts piden el formato `short` en YouTube cuando la cuenta de Linkpost lo admite; reel y carrusel no cambian.

## 0.27.0 (30/11/2026)

- Linkpost como servicio de publicación alternativo a SocialBu, elegible por perfil. Se elige en Ajustes
  (`/p/<perfil>/ajustes/publicacion`), donde también se guarda la clave y hay un botón para probar la conexión; el
  servicio queda escrito en `servicio` de `destinos.toml` (con copia `.bak` previa) y la clave, en el `env` del perfil
  como `LINKPOST_API_KEY`. Los detalles están en `docs/publicacion-linkpost.md`.
- Los envíos a Linkpost van siempre como borrador: nada sale hasta que se aprueba en Linkpost. Con Linkpost, el tipo de
  cuenta de `destinos.toml` es su `platform` (instagram, tiktok, youtube, linkedin, x, facebook...).
- La subida de medios lee la respuesta envuelta en `data` como la devuelve la API real; los tests simulan ahora esa forma.

## 0.26.0 (30/11/2026)

- Guías alojadas por perfil en Bunny Storage o Google Drive: la guía se sube al aprobar la entrega y su enlace se
  muestra en la ficha. Drive tolera respuestas que no son JSON, reutiliza el fichero existente y borra el subido si
  falla el permiso; Bunny exige https en la URL pública.
- Llamada a la acción de la guía por red, con marcadores que se resuelven al enviar. La línea de la guía va antes de la
  cola, la longitud se ajusta con la URL real y, sin guía alojada, una entrega aprobada no muestra el pendiente.
- El almacén de guías se configura desde Ajustes del panel, y la lista de publicaciones enseña el texto con la guía
  resuelta. Se arregla además que la sección de guías apareciera duplicada en Ajustes.
- Desplegable propio y accesible en lugar de los `select` nativos del panel.
- Los errores con rutas locales se guardan con un mensaje genérico para no filtrar rutas.
- `CLAUDE.md` con los criterios del proyecto y aclaración de dónde están las migraciones.

## 0.25.1 (30/11/2026)

- La programación nocturna y la del radar semanal vuelven a ajustarse al arrancar: DBOS 3.4 devuelve las programaciones
  como diccionarios y la fábrica las leía como atributos, así que el ajuste fallaba en cada arranque. Los tests simulan
  ahora la forma real.

## 0.25.0 (30/11/2026)

- Panel: «Corridas» pasa a llamarse «Entregas». Las rutas son `/p/<perfil>/entregas/...` y las antiguas `/corridas/...`
  redirigen (301 en GET, 308 en POST) conservando la consulta. La base y la línea de comandos no cambian.
- La guía en PDF se hojea dentro de la ficha (antes se forzaba la descarga) con un botón de descarga explícita; el PDF se
  sirve con una política de seguridad propia que solo permite enmarcarlo en el panel.
- Vista previa por red: maquetas propias de X, Instagram, Facebook, LinkedIn, YouTube y TikTok con el texto, la imagen o
  el reel, sin recursos externos y con la advertencia de que es una aproximación.
- Coste detallado por estación en la ficha: peticiones, modelos, tokens de entrada y salida y coste, con el total y la
  marca de dato parcial o ausente para no confundir un nulo con un cero. En pantallas estrechas la tabla se apila.
- Rediseño de la guía en PDF: portada con fecha, perfil e índice, folios, retícula y escala tipográfica.
- La ficha se organiza como mesa de revisión, con foco visible y tablas legibles en el móvil.

## 0.24.0 (29/11/2026)

- La fábrica usa SQLite como única base: `~/.config/mi-fabrica/fabrica.sqlite` para los datos y `dbos.sqlite` para el
  estado de DBOS (flujos, cola y programación). Se instala sin Postgres, sin Supabase y sin ninguna `DATABASE_URL`. El
  esquema se aplica solo al abrir la base, va en WAL con `busy_timeout` y claves foráneas, y las 18 migraciones de
  Postgres quedan como histórico en `migraciones/postgres_historico/`. Las lecturas que van en transacción diferida no
  piden el bloqueo de escritura, así que el panel lee mientras el servicio escribe.
- Los datos de Supabase se copiaron con `scripts/copiar_de_supabase.py`: `pg_dump` del esquema `fabrica` restaurado en un
  Postgres temporal, copia en una sola transacción con los tipos convertidos (importes REAL, fechas ISO UTC, JSON en
  texto), ids y secuencias conservados, y recuentos por tabla y por perfil comparados antes de mover la base. `psycopg`
  sale de las dependencias del proyecto (DBOS la sigue trayendo como transitiva).
- Tests de integración contra un SQLite temporal, sin saltarse y sin red, y uno nuevo de concurrencia con dos procesos
  escribiendo a la vez (servicio y panel). `fabrica estado` y el panel leen la misma base; se avisa en el registro
  cuando se crea una base nueva.

## 0.23.0 (28/11/2026)

- Cerebro de AgoraOne por MCP: la fábrica consulta en solo lectura las notas del vault de cada perfil y las usa como
  conocimiento de respaldo en las ideas y en el guion. Bloque `[cerebro]` en `perfil.toml` con las carpetas permitidas;
  los resultados de otras carpetas se descartan antes de leer la nota o pasarla al modelo. Solo las frases en primera
  persona de las notas permitidas cuentan como respaldo de vivencias. Si AgoraOne no está configurado o no responde,
  la fábrica avisa y sigue sin él. Comandos `fabrica cerebro estado` y `fabrica cerebro buscar`, estado del cerebro en
  los ajustes del panel y ajustes `CEREBRO_MCP_*`. Ver `docs/cerebro-mcp.md`.

## 0.22.0

- Panel por perfil: rutas `/p/<perfil>/` con selector validado contra las fichas, consultas, decisiones y autor de la
  aprobación por perfil (una corrida de otro perfil se rechaza). Rediseño con tema claro por defecto y oscuro opcional,
  color de marca desde `[marca]` de `perfil.toml`, navegación de cinco entradas (Inicio, Por aprobar, Corridas, Radar y
  Ajustes) y portada con lo pendiente, la salud del servicio, el gasto contra el tope y el radar.

## 0.21.0

- Radar semanal de la competencia: puntúa con Claude (suscripción) las piezas de YouTube de los competidores
  aprobados de cada perfil y manda al bot del perfil un resumen con las mejores. Bloque `[radar]` en
  `perfil.toml`, comando `fabrica radar correr [--perfil]`, programación `radar-semanal-<perfil>` y tabla
  `fabrica.radar_juicios` (migración 0016). Ver `docs/radar-competencia.md`.
