-- Ideas de contenido propuestas por la fábrica a partir de las piezas de la competencia.
-- `piezas` guarda los ids de fabrica.piezas_vigiladas que respaldan cada idea.
create table fabrica.ideas (
  id bigint generated always as identity primary key,
  titulo text not null,
  gancho text not null,
  por_que_funciona text not null,
  encaje text not null,
  oferta text not null,
  puntuacion int not null check (puntuacion between 1 and 10),
  piezas bigint[] not null check (cardinality(piezas) >= 2),
  estado text not null default 'propuesta' check (estado in ('propuesta', 'guardada', 'descartada')),
  creada_en timestamptz not null default now(),
  decidida_en timestamptz
);
create index ideas_estado_idx on fabrica.ideas (estado, creada_en desc);

alter table fabrica.ideas enable row level security;
revoke all on fabrica.ideas from public, anon, authenticated;
