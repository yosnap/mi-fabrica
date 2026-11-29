-- Esquema de dominio de la fábrica en SQLite: estado final de las migraciones históricas de Postgres
-- (migraciones/postgres_historico). Convenciones: fechas y horas en TEXT ISO 8601 UTC, JSON y listas
-- en TEXT, booleanos como INTEGER 0/1, importes como REAL.
-- La clave foránea solo se aplica con `pragma foreign_keys = on`, que activa `conexion()`.

-- ── Corridas y estaciones ───────────────────────────────────────────────────

create table runs (
  run_id text primary key,                       -- fabrica-YYYY-MM-DD, clave de idempotencia
  fecha text not null,
  nicho text,
  estado text not null default 'programada'
    check (estado in ('programada','investigando','produciendo','esperando_aprobacion','aprobada',
                      'publicando','midiendo','completada','archivada','fallida','caducada')),
  coste_usd real not null default 0,
  iniciado text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  terminado text,
  perfil text not null default 'codeia'
);
create index runs_perfil_idx on runs (perfil, iniciado desc);

create table estaciones (
  id integer primary key autoincrement,
  run_id text not null references runs(run_id) on delete cascade,
  nombre text not null,
  intento integer not null default 1,
  estado text not null default 'en_curso' check (estado in ('en_curso','ok','fallida','omitida')),
  iniciado text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  terminado text,
  error text,
  tokens_in integer not null default 0,
  tokens_out integer not null default 0,
  tokens_cache integer not null default 0,
  coste_usd real not null default 0,
  unique (run_id, nombre, intento)
);

-- ── Datos de entrada: cuentas, posts, hooks ────────────────────────────────

create table cuentas (
  id integer primary key autoincrement,
  red text not null,
  handle text not null,
  propia integer not null default 0,
  nicho text,
  activa integer not null default 1,
  creada text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  perfil text not null default 'codeia',
  constraint cuentas_perfil_red_handle_key unique (perfil, red, handle)
);

create table posts_origen (
  id integer primary key autoincrement,
  cuenta_id integer not null references cuentas(id) on delete cascade,
  id_externo text not null,
  url text,
  formato text,
  texto text,
  transcripcion text,
  publicado_en text,
  fuente text not null,                          -- business_discovery | apify | graph_api
  raw text,                                      -- JSON
  unique (cuenta_id, id_externo)
);

create table metricas_post_origen (
  post_origen_id integer not null references posts_origen(id) on delete cascade,
  capturado_en text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  vistas integer, likes integer, comentarios integer, compartidos integer, guardados integer,
  primary key (post_origen_id, capturado_en)
);

create table seguidores (
  cuenta_id integer not null references cuentas(id) on delete cascade,
  capturado_en text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  seguidores integer not null,
  primary key (cuenta_id, capturado_en)
);

create table hooks (
  id integer primary key autoincrement,
  post_origen_id integer references posts_origen(id) on delete set null,
  texto text not null unique,
  patron text,                                   -- pregunta, cifra, error común...
  tema text,
  puntuacion real,                               -- vistas normalizadas por seguidores
  creado text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

-- ── Razonamiento: ángulos, enfoques, guion ─────────────────────────────────

create table angulos (
  id integer primary key autoincrement,
  run_id text not null references runs(run_id) on delete cascade,
  titulo text not null,
  evidencia text not null,                       -- JSON
  fuentes text not null default '[]',            -- JSON
  puntuacion real,
  elegido integer not null default 0,
  unique (run_id, titulo)
);

create table enfoques (
  id integer primary key autoincrement,
  run_id text not null references runs(run_id) on delete cascade,
  angulo_id integer not null references angulos(id) on delete cascade,
  titulo text not null,
  resumen text,
  estado text not null default 'banco' check (estado in ('hoy','banco','usado')),
  usado_en_run text references runs(run_id)
);

create table guiones (
  id integer primary key autoincrement,
  run_id text not null references runs(run_id) on delete cascade,
  enfoque_id integer not null references enfoques(id),
  version integer not null default 1,
  hook text not null,
  bloques text not null,                         -- JSON
  teleprompter text not null,
  qc text not null default '{}',                 -- JSON: reglas, puntuación del juez, nota humana 1-5
  aprobado_qc integer not null default 0,
  creado text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  unique (run_id, version)
);

-- ── Producción, aprobación y publicación ───────────────────────────────────

create table artefactos (
  id integer primary key autoincrement,
  run_id text not null references runs(run_id) on delete cascade,
  tipo text not null,                            -- carrusel, guia_pdf_1, reel, youtube, miniatura...
  ruta text not null,                            -- relativa a la carpeta de artefactos
  sha256 text not null,
  bytes integer not null,
  meta text not null default '{}',               -- JSON
  unique (run_id, tipo, ruta)
);

create table aprobaciones (
  id integer primary key autoincrement,
  run_id text not null references runs(run_id) on delete cascade,
  canal text not null default 'telegram',
  decision text not null check (decision in ('aprobado','rechazado','aprobado_sin_video','caducado')),
  motivo text,
  decidido_por text,
  decidido_en text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

create table publicaciones (
  id integer primary key autoincrement,
  run_id text not null references runs(run_id) on delete cascade,
  red text not null,
  formato text not null,
  texto text not null,
  estado text not null default 'borrador'
    check (estado in ('borrador','esperando_aprobacion','aprobada','programada','publicada',
                      'fallida','cancelada','enviando','incierta')),
  requiere_aprobacion integer not null default 1,      -- 1 para vídeo, 0 para textos
  aprobado_en text,
  programado_para text,
  publicado_en text,
  id_externo text,
  url_externa text,
  proveedor text,                                -- socialbu | nativo
  error text,
  perfil text not null default 'codeia',
  unique (run_id, red, formato)
);
create index publicaciones_estado_programado_idx on publicaciones (estado, programado_para);
create index publicaciones_perfil_idx on publicaciones (perfil);

-- ── Medición y aprendizaje ──────────────────────────────────────────────────

create table metricas (
  publicacion_id integer not null references publicaciones(id) on delete cascade,
  horizonte_horas integer not null,              -- 48, 168...
  capturado_en text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  vistas integer, alcance integer, likes integer, comentarios integer,
  compartidos integer, guardados integer, segundos_medios real,
  raw text,                                      -- JSON
  primary key (publicacion_id, horizonte_horas)
);

create table predicciones (
  publicacion_id integer primary key references publicaciones(id) on delete cascade,
  creada text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  vistas_previstas integer,
  engagement_previsto real,
  razonamiento text,
  error_vistas real,                             -- se rellena al medir
  error_engagement real
);

create table comentarios (
  id integer primary key autoincrement,
  publicacion_id integer not null references publicaciones(id) on delete cascade,
  id_externo text not null,
  autor text,
  texto text not null,
  obtenido_en text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  borrador_respuesta text,
  estado_respuesta text not null default 'ninguna'
    check (estado_respuesta in ('ninguna','borrador','aprobada','enviada')),
  respondido_en text,
  unique (publicacion_id, id_externo)
);

-- ── Consumo de modelos de lenguaje ──────────────────────────────────────────
-- Una fila por llamada. run_id es null fuera de una corrida (panel, pruebas a mano); tokens y coste
-- son null cuando el proveedor no informa del uso o el modelo no tiene precio.

create table consumo_llm (
  id integer primary key autoincrement,
  run_id text references runs(run_id) on delete cascade,
  estacion text not null,
  modelo text not null,
  tokens_entrada integer,
  tokens_salida integer,
  coste_usd real,
  creado text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  perfil text not null default 'codeia'
);
create index consumo_llm_run_idx on consumo_llm (run_id);
create index consumo_llm_creado_idx on consumo_llm (creado);
create index consumo_llm_perfil_idx on consumo_llm (perfil, creado);
create index consumo_llm_perfil_estacion_idx on consumo_llm (perfil, estacion, creado);

-- ── Competencia vigilada ────────────────────────────────────────────────────

create table competidores (
  id integer primary key autoincrement,
  plataforma text not null check (plataforma in ('youtube', 'reddit', 'tiktok', 'x', 'instagram')),
  identificador text not null,
  nombre text not null,
  url text not null,
  descripcion text,
  seguidores integer,
  estado text not null default 'propuesto' check (estado in ('propuesto', 'aprobado', 'descartado')),
  motivo text,
  propuesto_en text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  decidido_en text,
  perfil text not null default 'codeia',
  constraint competidores_perfil_plataforma_identificador_key unique (perfil, plataforma, identificador)
);
create index competidores_estado_idx on competidores (estado);
create index competidores_perfil_estado_idx on competidores (perfil, estado);

create table piezas_vigiladas (
  id integer primary key autoincrement,
  competidor_id integer not null references competidores(id) on delete cascade,
  plataforma text not null,
  id_externo text not null,
  url text not null,
  titulo text not null,
  publicado text,
  vistas integer,
  likes integer,
  comentarios integer,
  capturado_en text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  perfil text not null default 'codeia',
  descripcion text,
  constraint piezas_vigiladas_perfil_plataforma_id_externo_key unique (perfil, plataforma, id_externo)
);
create index piezas_vigiladas_competidor_idx on piezas_vigiladas (competidor_id, publicado desc);
create index piezas_vigiladas_perfil_idx on piezas_vigiladas (perfil);

-- ── Señales del mercado ─────────────────────────────────────────────────────
-- Solo texto público y su enlace; nunca el autor. El ruido se guarda (sin tema) para no pagar por
-- clasificarlo en cada recogida.

create table senales (
  id integer primary key autoincrement,
  fuente text not null check (fuente in ('youtube', 'web')),
  id_externo text not null,
  url text not null,
  origen text not null default '',
  texto text not null,
  tipo text not null check (tipo in ('aprendizaje', 'necesidad', 'queja', 'tendencia', 'ruido')),
  tema text not null,
  publicado text,
  capturada_en text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  perfil text not null default 'codeia',
  constraint senales_perfil_fuente_id_externo_key unique (perfil, fuente, id_externo)
);
create index senales_tipo_idx on senales (tipo, capturada_en desc);
create index senales_perfil_idx on senales (perfil, capturada_en desc);

-- ── Ideas de contenido ──────────────────────────────────────────────────────
-- `piezas` y `senales` son listas JSON de ids de piezas_vigiladas y de senales. Una idea necesita al
-- menos dos piezas salvo que parta de un artículo del blog.

create table ideas (
  id integer primary key autoincrement,
  titulo text not null,
  gancho text not null,
  por_que_funciona text not null,
  encaje text not null,
  oferta text not null,
  puntuacion integer not null check (puntuacion between 1 and 10),
  piezas text not null,                          -- JSON
  estado text not null default 'propuesta'
    check (estado in ('propuesta', 'guardada', 'descartada', 'producida')),
  creada_en text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  decidida_en text,
  run_id text,
  producida_en text,
  senales text not null default '[]',            -- JSON
  consejo text,
  perfil text not null default 'codeia',
  articulo_url text,
  articulo_titulo text,
  articulo_texto text,
  constraint ideas_piezas_check check (articulo_url is not null or json_array_length(piezas) >= 2)
);
create index ideas_estado_idx on ideas (estado, creada_en desc);
create index ideas_run_idx on ideas (run_id) where run_id is not null;
create index ideas_perfil_estado_idx on ideas (perfil, estado);

create table articulos_usados (
  perfil text not null,
  url text not null,
  run_id text,                                   -- la corrida que produjo una idea de este artículo, si ya hubo
  creado text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  unique (perfil, url)
);

-- ── Radar semanal de la competencia ─────────────────────────────────────────

create table radar_juicios (
  id integer primary key autoincrement,
  perfil text not null,
  pieza_id integer not null references piezas_vigiladas(id) on delete cascade,
  semana text not null,
  puntuacion integer not null check (puntuacion between 0 and 10),
  categoria text not null,
  motivo text not null,
  coste_usd real,
  creado_en text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  unique (perfil, pieza_id, semana)
);
create index radar_juicios_perfil_semana_idx on radar_juicios (perfil, semana, puntuacion desc);
