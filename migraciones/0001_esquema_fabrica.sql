-- Esquema de dominio de la fábrica.
-- DBOS guarda "por dónde va el flujo" en su propio esquema; aquí vive lo que se produce.
-- El esquema no se expone por la API REST de Supabase y todas las tablas llevan RLS
-- activado sin políticas: solo la conexión directa de la fábrica puede leerlas.

create schema if not exists fabrica;
revoke all on schema fabrica from public, anon, authenticated;

-- ── Corridas y estaciones ───────────────────────────────────────────────────

create table fabrica.runs (
  run_id text primary key,                       -- fabrica-YYYY-MM-DD, clave de idempotencia
  fecha date not null,
  nicho text,
  estado text not null default 'programada'
    check (estado in ('programada','investigando','produciendo','esperando_aprobacion',
                      'publicando','midiendo','completada','archivada','fallida','caducada')),
  coste_usd numeric(10,4) not null default 0,
  iniciado timestamptz not null default now(),
  terminado timestamptz
);

create table fabrica.estaciones (
  id bigint generated always as identity primary key,
  run_id text not null references fabrica.runs(run_id) on delete cascade,
  nombre text not null,
  intento int not null default 1,
  estado text not null default 'en_curso' check (estado in ('en_curso','ok','fallida','omitida')),
  iniciado timestamptz not null default now(),
  terminado timestamptz,
  error text,
  tokens_in bigint not null default 0,
  tokens_out bigint not null default 0,
  tokens_cache bigint not null default 0,
  coste_usd numeric(10,4) not null default 0,
  unique (run_id, nombre, intento)
);

-- ── Datos de entrada: cuentas, posts, hooks ────────────────────────────────

create table fabrica.cuentas (
  id bigint generated always as identity primary key,
  red text not null,
  handle text not null,
  propia boolean not null default false,
  nicho text,
  activa boolean not null default true,
  creada timestamptz not null default now(),
  unique (red, handle)
);

create table fabrica.posts_origen (
  id bigint generated always as identity primary key,
  cuenta_id bigint not null references fabrica.cuentas(id) on delete cascade,
  id_externo text not null,
  url text,
  formato text,
  texto text,
  transcripcion text,
  publicado_en timestamptz,
  fuente text not null,                          -- business_discovery | apify | graph_api
  raw jsonb,
  unique (cuenta_id, id_externo)
);

create table fabrica.metricas_post_origen (
  post_origen_id bigint not null references fabrica.posts_origen(id) on delete cascade,
  capturado_en timestamptz not null default now(),
  vistas bigint, likes bigint, comentarios bigint, compartidos bigint, guardados bigint,
  primary key (post_origen_id, capturado_en)
);

create table fabrica.seguidores (
  cuenta_id bigint not null references fabrica.cuentas(id) on delete cascade,
  capturado_en timestamptz not null default now(),
  seguidores bigint not null,
  primary key (cuenta_id, capturado_en)
);

create table fabrica.hooks (
  id bigint generated always as identity primary key,
  post_origen_id bigint references fabrica.posts_origen(id) on delete set null,
  texto text not null unique,
  patron text,                                   -- pregunta, cifra, error común...
  tema text,
  puntuacion numeric,                            -- vistas normalizadas por seguidores
  creado timestamptz not null default now()
);

-- ── Razonamiento: ángulos, enfoques, guion ─────────────────────────────────

create table fabrica.angulos (
  id bigint generated always as identity primary key,
  run_id text not null references fabrica.runs(run_id) on delete cascade,
  titulo text not null,
  evidencia jsonb not null,
  fuentes jsonb not null default '[]',
  puntuacion numeric,
  elegido boolean not null default false,
  unique (run_id, titulo)
);

create table fabrica.enfoques (
  id bigint generated always as identity primary key,
  run_id text not null references fabrica.runs(run_id) on delete cascade,
  angulo_id bigint not null references fabrica.angulos(id) on delete cascade,
  titulo text not null,
  resumen text,
  estado text not null default 'banco' check (estado in ('hoy','banco','usado')),
  usado_en_run text references fabrica.runs(run_id)
);

create table fabrica.guiones (
  id bigint generated always as identity primary key,
  run_id text not null references fabrica.runs(run_id) on delete cascade,
  enfoque_id bigint not null references fabrica.enfoques(id),
  version int not null default 1,
  hook text not null,
  bloques jsonb not null,
  teleprompter text not null,
  qc jsonb not null default '{}',                -- reglas, puntuación del juez, nota humana 1-5
  aprobado_qc boolean not null default false,
  creado timestamptz not null default now(),
  unique (run_id, version)
);

-- ── Producción, aprobación y publicación ───────────────────────────────────

create table fabrica.artefactos (
  id bigint generated always as identity primary key,
  run_id text not null references fabrica.runs(run_id) on delete cascade,
  tipo text not null,                            -- carrusel, guia_pdf_1, reel, youtube, miniatura...
  ruta text not null,                            -- relativa a la carpeta de artefactos
  sha256 text not null,
  bytes bigint not null,
  meta jsonb not null default '{}',
  unique (run_id, tipo, ruta)
);

create table fabrica.aprobaciones (
  id bigint generated always as identity primary key,
  run_id text not null references fabrica.runs(run_id) on delete cascade,
  canal text not null default 'telegram',
  decision text not null check (decision in ('aprobado','rechazado','aprobado_sin_video','caducado')),
  motivo text,
  decidido_por text,
  decidido_en timestamptz not null default now()
);

create table fabrica.publicaciones (
  id bigint generated always as identity primary key,
  run_id text not null references fabrica.runs(run_id) on delete cascade,
  red text not null,
  formato text not null,
  texto text not null,
  estado text not null default 'borrador'
    check (estado in ('borrador','esperando_aprobacion','aprobada','programada',
                      'publicada','fallida','cancelada')),
  requiere_aprobacion boolean not null default true,   -- true para vídeo, false para textos
  aprobado_en timestamptz,
  programado_para timestamptz,
  publicado_en timestamptz,
  id_externo text,
  url_externa text,
  proveedor text,                                -- socialbu | nativo
  error text,
  unique (run_id, red, formato)
);
create index on fabrica.publicaciones (estado, programado_para);

-- ── Medición y aprendizaje ──────────────────────────────────────────────────

create table fabrica.metricas (
  publicacion_id bigint not null references fabrica.publicaciones(id) on delete cascade,
  horizonte_horas int not null,                  -- 48, 168...
  capturado_en timestamptz not null default now(),
  vistas bigint, alcance bigint, likes bigint, comentarios bigint,
  compartidos bigint, guardados bigint, segundos_medios numeric,
  raw jsonb,
  primary key (publicacion_id, horizonte_horas)
);

create table fabrica.predicciones (
  publicacion_id bigint primary key references fabrica.publicaciones(id) on delete cascade,
  creada timestamptz not null default now(),
  vistas_previstas bigint,
  engagement_previsto numeric,
  razonamiento text,
  error_vistas numeric,                          -- se rellena al medir
  error_engagement numeric
);

create table fabrica.comentarios (
  id bigint generated always as identity primary key,
  publicacion_id bigint not null references fabrica.publicaciones(id) on delete cascade,
  id_externo text not null,
  autor text,
  texto text not null,
  obtenido_en timestamptz not null default now(),
  borrador_respuesta text,
  estado_respuesta text not null default 'ninguna'
    check (estado_respuesta in ('ninguna','borrador','aprobada','enviada')),
  respondido_en timestamptz,
  unique (publicacion_id, id_externo)
);

-- ── RLS en todas las tablas del esquema, sin políticas ─────────────────────

do $$
declare t record;
begin
  for t in select tablename from pg_tables where schemaname = 'fabrica' loop
    execute format('alter table fabrica.%I enable row level security', t.tablename);
  end loop;
end $$;
