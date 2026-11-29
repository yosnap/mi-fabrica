-- Señales del mercado: lo que dice la gente del nicho (preguntas de quien aprende, peticiones de quien
-- busca desarrollo o automatización, quejas y tendencias). Solo texto público y su enlace; nunca el autor.
create table fabrica.senales (
  id bigint generated always as identity primary key,
  fuente text not null check (fuente in ('youtube', 'web')),
  id_externo text not null,
  url text not null,
  origen text not null default '',
  texto text not null,
  tipo text not null check (tipo in ('aprendizaje', 'necesidad', 'queja', 'tendencia')),
  tema text not null,
  publicado timestamptz,
  capturada_en timestamptz not null default now(),
  unique (fuente, id_externo)
);
create index senales_tipo_idx on fabrica.senales (tipo, capturada_en desc);

-- Las ideas pueden apoyarse también en señales del público (opcional).
alter table fabrica.ideas add column senales bigint[] not null default '{}';

alter table fabrica.senales enable row level security;
revoke all on fabrica.senales from public, anon, authenticated;
