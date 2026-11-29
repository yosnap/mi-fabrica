-- Competencia vigilada: quién es (propuesto por la fábrica, aprobado o descartado por Paulo) y las
-- piezas que publica, con sus métricas en cada captura.
create table fabrica.competidores (
  id bigint generated always as identity primary key,
  plataforma text not null check (plataforma in ('youtube', 'reddit', 'tiktok', 'x', 'instagram')),
  identificador text not null,
  nombre text not null,
  url text not null,
  descripcion text,
  seguidores bigint,
  estado text not null default 'propuesto' check (estado in ('propuesto', 'aprobado', 'descartado')),
  motivo text,
  propuesto_en timestamptz not null default now(),
  decidido_en timestamptz,
  unique (plataforma, identificador)
);
create index competidores_estado_idx on fabrica.competidores (estado);

create table fabrica.piezas_vigiladas (
  id bigint generated always as identity primary key,
  competidor_id bigint not null references fabrica.competidores(id) on delete cascade,
  plataforma text not null,
  id_externo text not null,
  url text not null,
  titulo text not null,
  publicado timestamptz,
  vistas bigint,
  likes bigint,
  comentarios bigint,
  capturado_en timestamptz not null default now(),
  unique (plataforma, id_externo)
);
create index piezas_vigiladas_competidor_idx on fabrica.piezas_vigiladas (competidor_id, publicado desc);

alter table fabrica.competidores enable row level security;
alter table fabrica.piezas_vigiladas enable row level security;
revoke all on fabrica.competidores, fabrica.piezas_vigiladas from public, anon, authenticated;
