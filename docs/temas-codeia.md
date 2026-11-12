# Temas de CodeIA

De qué se habla en CodeIA: la fábrica usa este fichero para proponer ideas de contenido en esa línea.
Cada tema es una línea que empieza por `- `; lo demás no se usa. Edítalo libremente.
Generado el 2026-11-12 a partir de los workshops, cursos y artículos publicados en codeia.dev.

## Línea editorial

- Agentes de código en paralelo: Orca, Claude Code y Codex trabajando en git worktrees aislados, con automatizaciones programadas y vigilancia de CPU, RAM y tokens para no saturar el equipo
- Skills y skill packs: crear una skill desde cero, reutilizar y adaptar repos open source que ya las traen y combinarlas en un sistema propio para resolver un caso de uso real
- Ingeniería inversa de aplicaciones con REA: entender cómo funciona una app compilada para reconstruir una versión propia y mejorada, con el debate legal sobre funcionalidad frente a código
- Despliegue y costes: recortar minutos de GitHub Actions, desplegar con imágenes de contenedor o en Cloudflare Workers y autohospedar servicios en un VPS con Docker Compose
- Elegir modelo por tarea: Haiku para explorar, Sonnet para desarrollar y Opus para razonar, OpenRouter para cambiar de proveedor y mods que enseñan qué modelo gasta en cada paso
- Vídeo y contenido producidos por agentes: anuncios, vídeos de lanzamiento y cursos generados con skills, MCP, FilmCraft, ElevenLabs y modelos de vídeo como Kling, Higgsfield o Seedance
- Secretos, privacidad y cumplimiento: credenciales fuera del prompt, Vaultwarden autohospedado, mods que enmascaran datos en pantalla y obligaciones del RGPD sobre consentimiento y exportación
- Proyectos reales construidos en directo: de la idea al prototipo que se enseña al cliente, con agentes conectados por MCP y automatizaciones sobre WhatsApp, Instagram o WordPress

## Workshops recientes

- Ingeniería inversa con REA: se analiza cómo una app compilada resuelve su lógica y habla con su backend para construir una versión propia mejorada sin copiar código (Codeiando Workshop 22, noviembre de 2026)
- Reconstrucción de Xnapper: se estudia la app con REA y se rehace en local con mejoras de rendimiento, y se debate dónde acaba la funcionalidad y empieza el código protegido (Codeiando Workshop 22, noviembre de 2026)
- App de idiomas como propuesta comercial: prototipo con corrección de pronunciación por fonemas con Azure Speech, TTS realista, minijuegos y modelos vía OpenRouter (Codeiando Workshop 22, noviembre de 2026)
- Panel central de servidores y despliegues: una herramienta reúne servidores, repositorios, claves SSH y estado de proyectos, y se despliega con imágenes de contenedor (Codeiando Workshop 22, noviembre de 2026)
- Secretos fuera del chat del agente: Obsidian como índice de credenciales, Vaultwarden autohospedado en un VPS y mods que ocultan las claves antes de llegar al historial (Codeiando Workshop 21, noviembre de 2026)
- De GitHub Actions a Cloudflare Workers: se comparan costes y tiempos de la integración continua y se despliega con Wrangler eligiendo la cuenta por proyecto (Codeiando Workshop 21, noviembre de 2026)
- Worktrees con cabeza: cada worktree duplica node_modules y consume RAM y CPU, así que se limita su número y se encolan tareas al llegar al umbral de procesador (Codeiando Workshop 21, noviembre de 2026)
- Anuncio de vídeo hecho por agentes: se genera con herramientas conectadas por MCP, se edita en FilmCraft con lenguaje natural y se clona la voz con ElevenLabs (Codeiando Workshop 21, noviembre de 2026)
- Un modelo para cada tarea en Claude Code: flags --model y --advisor para trabajar con Sonnet y consultar a Opus solo en revisiones críticas, con Haiku para búsquedas (Codeiando Workshop 20, noviembre de 2026)
- Mods que auditan el gasto: se muestra en tiempo real qué agente y qué modelo ejecuta cada tarea para no usar el modelo caro en trabajo trivial (Codeiando Workshop 20, noviembre de 2026)
- AgentKit frente a gstack: 143 skills cargadas contra 58 con resultados parecidos; el contexto por iteración pesa más que el número de herramientas (Codeiando Workshop 20, noviembre de 2026)
- Cursos grabados con ayuda de agentes: skills que generan temario y guía de grabación, manejan teleprompter y cambios de cámara en OBS Studio y editan en FilmCraft (Codeiando Workshop 20, noviembre de 2026)
- Comandos ELI5, Premortem y Steelman en Claude: explicar sin jerga, dar el proyecto por fracasado para listar riesgos y construir la mejor versión del argumento contrario (Codeiando Workshop 19, noviembre de 2026)
- Mods de Claude como hooks: plugins en TypeScript que interceptan el renderizado; se crea uno que enmascara los correos en pantalla y los revela al pasar el ratón (Codeiando Workshop 19, noviembre de 2026)
- Arquitectura multiagente con MCP: una app de alimentación del hogar reparte menús, inventario con caducidades y compra más barata entre agentes especializados (Codeiando Workshop 19, noviembre de 2026)
- Vídeos promocionales a coste cero y SEO local: se generan vídeos automáticos desde un repositorio y se revisa el peso de las reseñas de Google en el posicionamiento (Codeiando Workshop 19, noviembre de 2026)
- Vídeo con personajes sintéticos: ficha de personaje con hoja de identidad de varios ángulos, fotogramas de referencia y clips con push-in o plano holandés (Codeiando Workshop 18, noviembre de 2026)
- Agente supervisor Jev: filtra cada paso de la generación comprobando consentimientos de imagen y voz y la coherencia del contexto, con acceso protegido por OTP (Codeiando Workshop 18, noviembre de 2026)
- Modelos configurables por API: Gemini, OpenAI y ElevenLabs conviven con modelos locales como Gemma 4, y el sistema elige el más eficiente para texto, imagen o vídeo (Codeiando Workshop 18, noviembre de 2026)
- Subvenciones públicas para formación en IA: convocatorias ligadas al Catálogo Nacional de Estándares de Competencias Profesionales y epígrafes de actividad exigidos (Codeiando Workshop 18, noviembre de 2026)
- Tablero editorial automatizado: fuentes RSS y perfiles de Meta alimentan un flujo de investigación, selección, difusión y publicación con reescritura SEO por canal (Codeiando Workshop 17, octubre de 2026)
- Hermes como centralita de automatización: perfiles separados con sus propias skills y MCP para ahorrar tokens, bots especializados que conversan entre sí y tareas cron (Codeiando Workshop 17, octubre de 2026)
- Investigación con NotebookLM y Whisper: se sintetizan fuentes y se envían al redactor, y unas skills analizan repos de GitHub y transcriben vídeos (Codeiando Workshop 17, octubre de 2026)
- Gestor de eventos open source con FastAPI y Python: organizaciones, ponentes, sedes y gastos, con OCR para tickets y QR para el control de asistencia (Codeiando Workshop 17, octubre de 2026)

## Cursos

- Curso Orca: IDE de escritorio que ejecuta Claude Code, Codex y otros agentes en paralelo, cada tarea en su git worktree con terminal y navegador propios, hasta revisar diffs y abrir la PR
- Automatizaciones en Orca: tareas programadas tipo cron con agente asignado, worktree de destino, periodo de gracia y pre-checks, como auditorías de seguridad que solo documentan hallazgos (Curso Orca, lección 5)
- Recursos bajo control en Orca: panel de actividad, monitor de CPU y RAM, gestión de puertos locales, equipo siempre despierto y limpieza de skills duplicadas entre Home y workspace (Curso Orca, lección 6)
- Modular Core Hub: monorepo real con pnpm, Turborepo y Changesets que publica un registry HTTP propio validado con Zod y un CLI que instala componentes headless en React o Svelte
- Componentes de Modular Core Hub: Media Picker con editor de imagen sobre Canvas y proveedores S3 o Cloudinary, y AI Chat con streaming SSE vía OpenRouter tras un proxy que protege la API key
- Skills & Skill Packs: qué es una skill frente a un prompt, una herramienta o un agente, cómo crearla con Claude Code y Codex y cómo reutilizar repos open source hasta montar un skill pack propio
- Subastas del BOE a Instagram: una skill extrae vehículos subastados con Python, difumina matrículas con un modelo de visión, publica el carrusel y envía un DM con el enlace a quien comenta (Skills & Skill Packs)
- WhatsApp Business autohospedado con Whatomate: despliegue con Docker Compose, coexistencia con la app móvil, empresa verificada en Meta, Chatwoot y plantillas con botones (Skills & Skill Packs)
- Claude webkit: una skill guía con preguntas la creación de una web de viajes en Next.js, Tailwind CSS, shadcn/ui y Framer Motion y genera tres variantes de la portada (Skills & Skill Packs)
- Curso de OpenClaw 2026: instalación en un VPS, configuración básica y avanzada, seguridad y casos de uso, repartidos en cinco lecciones
- Protoweb: SaaS que genera prototipos web de alta fidelidad por sector desde un chat con agentes, pensado como cebo para cualificar leads y vender después el servicio web profesional
- Stack de Protoweb: Next.js 16.2, React 19, Tailwind CSS 4 y FastAPI con LangGraph, desplegado con Docker Compose, GitHub Actions y un subdominio dinámico por prototipo

## Blog reciente

- Biblioteca gratuita de 309 comandos de ChatGPT para imágenes y vídeo en 27 categorías: cómo usarla, qué contiene y qué trampas tiene
- Rea-video: un agente que desmonta cualquier vídeo y devuelve el blueprint necesario para replicarlo
- Floci: emulador local de AWS, Azure, GCP y OCI con skill para agentes de código, que prueban infraestructura sin cuenta, sin credenciales y sin factura
- Motion studio con agentes: 20 repos open source verificados que, encadenados por un agente de código, cubren animación, 3D, física, voz y exportación, con nota de licencias
- Crónica de seguridad: cómo fue el mayor hack de la historia, con 6.300 millones en solo 20 minutos
- PixelRAG: RAG de Berkeley que renderiza webs, PDF e imágenes en capturas y busca sobre los píxeles en lugar de extraer texto, con plugin pixelbrowse para Claude Code
- Siete repos open source verificados para generar vídeo y 3D con código desde agentes, entre ellos img2threejs, Motion2MixamoRig y un plugin de Blender
- Kling 4.0 invocable desde un agente por MCP y CLI: 30 segundos nativos de vídeo, 10 keyframes, 15 referencias y HDR de 10 bits
- El bucle agéntico explicado desde la charla de Karpathy: por qué un LLM es un zip, cómo funciona el bucle y por qué sin herramientas el modelo se inventa los números
- brag: skill open source con licencia MIT que lee el código de un proyecto y genera un vídeo de lanzamiento de 15 a 25 segundos con música, animación y texto para compartir
