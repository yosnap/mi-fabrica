# Despliegue del servicio

La fábrica corre como servicio de launchd (`com.sn4p.fabrica`) y se gestiona con `fabrica servicio instalar` y `fabrica servicio desinstalar`.

## Base de datos

- Todo vive en dos ficheros SQLite de `~/.config/mi-fabrica/`: `fabrica.sqlite` (datos de la fábrica) y `dbos.sqlite` (estado de DBOS: flujos, cola y programación). Se crean solos al arrancar; no hay que instalar ni configurar ninguna base de datos. `SQLITE_RUTA` y `DBOS_SQLITE_RUTA` los cambian de sitio.
- El fichero de la fábrica va en modo WAL y cada operación usa una conexión corta: el servicio escribe y el panel lee a la vez sin bloquearse. El de DBOS lo gestiona DBOS con su propio modo de diario.
- `scripts/copiar_de_supabase.py` es de una sola vez: traspasó los datos que quedaron en Supabase el 29/11/2026. No se usa en una instalación nueva. Para repetirlo, con el servicio parado: `pg_dump` del esquema `fabrica` con el binario de la misma versión mayor que el servidor, restaurarlo en un Postgres local, y `uv run --with "psycopg[binary]" python scripts/copiar_de_supabase.py --origen <dsn> --destino ~/.config/mi-fabrica/fabrica.sqlite.nuevo --informe <ruta>`. El script no escribe si el destino tiene filas y compara los recuentos por tabla y por perfil antes de dar la copia por buena. El respaldo de Supabase está en `~/.config/mi-fabrica/respaldos/supabase-2026-11-29.dump`.
- `migraciones/postgres_historico/` es histórico: el esquema vigente es `fabrica/estado/esquema/0001_inicial.sql`.

## Reglas para actualizar el servicio

- El esquema de la base SQLite (`fabrica/estado/esquema/`) se aplica solo al abrirla: no hay migraciones que ejecutar a mano. Las migraciones de Postgres antiguas quedan como histórico en `migraciones/postgres_historico/`.
- Comprueba antes que no haya corridas esperando aprobación (`fabrica estado`). Una corrida en espera puede quedarse hasta 7 días en el paso de aprobación.
- `VERSION_FLUJO` (en `fabrica/orquestacion/arranque.py`) identifica la versión del flujo. Solo se cambia cuando el flujo se vuelve incompatible con corridas en curso, y entonces una corrida en espera de la versión anterior no se recupera.
- Es seguro añadir pasos nuevos después de la espera de aprobación. Cambiar, quitar o reordenar pasos anteriores a ella exige subir `VERSION_FLUJO`. La versión 3 añadió, antes de la aprobación, la producción del reel con voz y su vista previa en Telegram; las corridas en espera de la versión 2 no se recuperan al actualizar. La versión 4 cambió el primer paso (la idea guardada sustituye a la investigación web): una corrida en espera de aprobación con la versión 3 no se recupera, así que conviene resolver las pendientes antes de actualizar.
- El reel es un paso no fatal: si ElevenLabs, ffmpeg o la cuota fallan, la corrida avisa por Telegram y sigue sin reel. Se previsualiza en Telegram; al enviarse, va a SocialBu como borrador en Instagram, Facebook, X, YouTube (Shorts) y TikTok (con «aprobar sin vídeo» no se envía). La voz se guarda en `voz.json` junto al reel, así que un reintento o `fabrica reel` no vuelve a gastar créditos de ElevenLabs.
- Desde la 0.11.0 el reel es un vídeo animado de alrededor de un minuto: el guion va por escenas y Chromium pinta cada fotograma, así que el montaje tarda unos ocho minutos por minuto de vídeo. La voz guardada de un reel anterior (de diapositivas) no sirve: `fabrica reel <corrida>` avisa y hay que repetirlo con `--nueva-voz`. Si hay pistas (mp3, m4a o wav) en `~/.config/mi-fabrica/musica/`, se mezcla una de fondo por debajo de la voz; sin pistas, el reel sale solo con la voz.
- La corrida nocturna está **en pausa** (`CORRIDA_NOCTURNA_ACTIVA=false`, el valor por defecto) hasta tener una investigación de competencia y una redacción publicables. Al arrancar se quita la programación guardada. `fabrica correr` sigue funcionando a mano; para reactivar la de las 01:00, pon `CORRIDA_NOCTURNA_ACTIVA=true` y reinstala el servicio.
- Si el Mac estuvo parado, los días perdidos no se recuperan: solo corre la noche siguiente.

## Vídeo largo

- Deja el `.mp4` en `VIDEO_LARGO_DIR` (por defecto `/Volumes/EVO990/Video Projects/Codeia/Para editar`). A las 02:30 (`CRON_VIDEO_LARGO`) la fábrica revisa la carpeta y edita, de uno en uno, los vídeos que lleven al menos 5 minutos quietos. Para no esperar a esa hora: `fabrica video-largo encargar <ruta>`.
- La edición la hace la skill `directos-codeia` (`DIRECTOS_SKILL_DIR`, por defecto `~/.claude/skills/directos-codeia`) con `FC_SIN_APP=1`: FilmCraft trabaja con su motor de línea de comandos y no hace falta abrir la app. Necesita `filmcraft-cli`, `ffmpeg`, `whisper-cli` y `tesseract` en el PATH del servicio.
- El mapa de contenido (capítulos, rótulos, demos, prescindibles y esperas) lo escribe el modelo de texto. Del vocabulario solo se aplican las reglas ya guardadas; las palabras dudosas salen en el aviso.
- Los secretos vistos en pantalla (claves, tokens, IBAN, tarjetas) se cortan solos; correos, teléfonos e IPs solo se avisan. El vídeo se sube a YouTube **privado** con su miniatura y Telegram avisa con el enlace. Publicarlo es cosa tuya.
- Al terminar, el original y todo lo generado quedan en `publicados/<título> <fecha>/`, dentro de la carpeta vigilada. Si algo falla, el vídeo sigue en la carpeta y llega un aviso; se repite con `fabrica video-largo encargar`.
- Los shorts del vídeo largo están **desactivados** (`SHORTS_AUTOMATICOS=false`): en la primera prueba real inventaron opiniones en primera persona y no sonaban a Paulo. El código sigue ahí. Con `SHORTS_AUTOMATICOS=true`, tras subir el vídeo un modelo elige de 3 a 5 ideas de la transcripción y se produce un short explicativo de cada una (voz de ElevenLabs, unos 700 caracteres por short). Llegan a Telegram con sus botones y esperan aprobación 7 días; si se aprueban, quedan como borrador en YouTube Shorts y TikTok.
- El coste de los modelos del vídeo largo no se anota en el registro de coste de las corridas.

## Competencia

- Hace falta `YOUTUBE_API_KEY` en `~/.config/mi-fabrica/env` (YouTube Data API v3, gratuita: 10.000 unidades al día; buscar canales cuesta 100 y leer vídeos 1). Sin ella, YouTube se omite y `fabrica estado` lo avisa.
- Los lunes a las 05:00 (`CRON_DESCUBRIMIENTO`) la fábrica busca candidatos a competidor en YouTube y Reddit y te los manda a Telegram con los botones «Vigilar» y «Descartar». Solo se vigila a los que apruebas. Un descartado no vuelve a proponerse. A mano: `fabrica competencia descubrir`, `listar`, `aprobar <id>` y `descartar <id>`.
- Cada madrugada a las 04:00 (`CRON_VIGILANCIA`) se guardan los vídeos y publicaciones recientes de los vigilados, con sus métricas. A mano: `fabrica competencia vigilar`. Cada fuente y cada competidor fallan por separado: los fallos llegan por Telegram y no paran el resto.
- Reddit está apagado por defecto (`REDDIT_ACTIVO=false`): sus listados públicos devuelven 403 desde algunas conexiones y la fábrica no intenta saltarse ese bloqueo. Se reactivará cuando haya acceso por OAuth.
- Para dejar de vigilar a uno ya aprobado: `fabrica competencia dejar <id>` (ids con `fabrica competencia listar`).
- Estos flujos son nuevos y no cambian `VERSION_FLUJO`.

## Ideas con fuente

- `fabrica ideas generar` cruza las piezas recientes de los competidores aprobados (las que más superan la media de su autor) con el catálogo de lo que ofreces, y manda el ranking a Telegram con los botones «Guardar» y «Descartar». Cuesta unos céntimos de modelo por ejecución.
- Cada idea cita al menos dos piezas vigiladas reales y una oferta que conste literalmente en `docs/catalogo-codeia.md`; el código descarta las que no cumplan. **Edita ese catálogo**: es la única fuente de «qué se ofrece a la comunidad» y la fábrica no inventa nada fuera de él.
- `fabrica ideas listar` muestra las propuestas y guardadas; `guardar <id>` y `descartar <id>` son el respaldo de los botones.
- No cambia `VERSION_FLUJO`.

## Redacción publicable

- **Tema de cada corrida:** la corrida nocturna toma la idea guardada con mejor puntuación que aún no se haya producido (pasa a «producida»). Sus fuentes son las piezas de la competencia que la respaldan. Si no queda ninguna idea guardada no se produce nada y llega un aviso a Telegram. Si la corrida falla antes de publicar, o caduca la aprobación, la idea vuelve a «guardada»; si la rechazas, queda consumida. Ya no se hace la investigación web diaria.
- **Aprobar no envía nada (desde la 0.14.0):** aprobar en Telegram deja la corrida en «aprobada». Nada llega a SocialBu hasta que revises el contenido en `artefactos/<corrida>/` y lo envíes tú con `fabrica enviar <corrida>`, que pregunta antes de enviar y solo admite corridas aprobadas. `fabrica publicar-reel` también pregunta y solo admite corridas aprobadas. Lo mismo vale para los shorts. Si el envío se corta a mitad, la corrida vuelve a «aprobada» y se relanza con el mismo comando; una corrida «fallida» también se puede relanzar, y solo se reenvían las redes que no salieron. Antes de actualizar, comprueba que ninguna corrida esté en «publicando».
- **Primera persona:** solo se admite lo que conste en `docs/hechos-paulo.md` (una línea por hecho, con `- `). Un revisor clasifica cada frase en primera persona del guion; una vivencia u opinión sin hecho que la respalde, o una «narración» con cifras o marcas de experiencia, hace que el guion no pase el control de calidad. **Edita ese fichero**; con solo las 4 líneas de partida casi todo saldrá en tercera persona.
- **Guía de estilo:** `docs/guia-estilo.md` es el borrador de cómo escribes. Aún no se lee desde el código (el prompt usa `fabrica/estilo.py`); cuando la corrijas hay que pasar su contenido a ese módulo.
- **Cierre:** cada idea rota entre cinco estilos de cierre, menciona codeia.dev y ofrece lo que diga su oferta del catálogo dicho con naturalidad (se comprueba que aparecen sus palabras clave).
- **Consejos que aportan (desde la 0.15.0):** cada idea lleva un consejo concreto y el guion, el reel y el juez giran a su alrededor. El consejo marca la dirección, pero no es evidencia: una cifra suya que no conste en las piezas baja `sin_humo`. Las herramientas propias del catálogo se nombran siempre explicadas (también en el carrusel). Solo puede ser la oferta del cierre lo que se descarga (hoy, CostGuard); Central y Presupuestos de Central pueden ser el consejo o el ejemplo, pero no la oferta. Si la oferta es una herramienta, al cierre le basta con decir su nombre. Las ideas guardadas antes no traen consejo: se producen después de las que sí lo traen y el juez puntúa lo que aporta el guion en sí. No cambia `VERSION_FLUJO`.
- **Modelos con la suscripción de Claude (desde la 0.15.0):**
  - El proveedor por defecto es `claude_sdk`. Usa la suscripción de Claude a través del CLI de Claude Code, que tiene que estar instalado y con la sesión iniciada en la cuenta del servicio.
  - Para activarlo hay que poner `LLM_PROVEEDOR=claude_sdk` en `~/.config/mi-fabrica/env`, porque un valor explícito (por ejemplo `kie_gpt`) manda sobre el de por defecto.
  - Los modelos son Sonnet 5.5 (`claude-sonnet-5-5`) para razonamiento y texto, y Haiku 5.5 (`claude-haiku-5-5`) para lo simple.
  - El consumo gasta la cuota de la suscripción, compartida con el uso interactivo de Claude Code. Si se agota, la llamada falla sin reintentar y lo dice; un 429 normal se reintenta como mucho 3 veces.
  - Cada consulta tiene un límite de 300 s y no guarda la sesión en `~/.claude/projects`.
  - El consumo se anota como `suscripcion/<modelo>` con sus tokens, pero el coste aparece vacío porque no es dinero: no suma en el coste de la corrida ni en el del día.
- **Rechazos:** al rechazar una corrida por Telegram el bot pregunta el motivo. Para que cuente, **responde (con «Responder») a ese aviso**: el motivo se asigna a esa corrida y se pasa a los siguientes guiones (los ocho últimos). Los mensajes sueltos se ignoran.
- **Pronunciación:** la voz recibe 14 términos técnicos (worktree, GitHub, API, Claude...) escritos como se pronuncian y los subtítulos conservan la grafía original. La lista está en `fabrica/voz/pronunciacion.py`; hay que afinarla escuchando el resultado.
- La corrida nocturna sigue en pausa (`CORRIDA_NOCTURNA_ACTIVA=false`) hasta que des por publicables varias piezas seguidas.

## Coste de los modelos

- El coste de cada corrida se ve en `fabrica estado` y en el resumen de Telegram. Los precios por modelo están en `fabrica/llm/consumo.py` y hay que cotejarlos con la factura de OpenRouter.
- No hay tope diario dentro de la fábrica. El límite de gasto se pone en OpenRouter, en la configuración de la clave (límite de crédito), para que ninguna corrida desbocada pueda gastar más de lo previsto.

## Perfiles: bot, publicación y voz (desde la 0.18.0)

- Cada perfil lee sus claves de `~/.config/mi-fabrica/perfiles/<perfil>/env` (permisos 600): token y chat de su
  propio bot de Telegram, clave de SocialBu y voz de ElevenLabs. Ningún perfil recae en las claves de otro.
- El servicio de publicación se elige con `servicio` en `destinos.toml` de la ficha o desde Ajustes: `socialbu`
  (por defecto) o `linkpost` (ver `docs/publicacion-linkpost.md`); un valor desconocido se rechaza. Los envíos van como borrador.
- Un perfil sin `destinos.toml` o sin clave del servicio produce y se aprueba igual, pero lo aprobado se queda en
  `artefactos/<perfil>/` para subirlo a mano, y el aviso recomienda configurar un servicio.
- La programación nocturna es `fabrica-nocturna-<perfil>`; los perfiles corren en serie y el fallo de uno no
  frena a los demás.
