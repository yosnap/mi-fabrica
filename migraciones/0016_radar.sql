-- Radar semanal de la competencia: el juicio de la fábrica sobre cada pieza vigilada (nota de 0 a 10,
-- categoría y motivo) en la semana en que se juzgó. Una pieza se juzga una sola vez por semana y perfil.
create table fabrica.radar_juicios (
  id bigint generated always as identity primary key,
  perfil text not null,
  pieza_id bigint not null references fabrica.piezas_vigiladas(id) on delete cascade,
  semana date not null,
  puntuacion smallint not null check (puntuacion between 0 and 10),
  categoria text not null,
  motivo text not null,
  coste_usd numeric(12, 6),
  creado_en timestamptz not null default now(),
  unique (perfil, pieza_id, semana)
);
create index radar_juicios_perfil_semana_idx on fabrica.radar_juicios (perfil, semana, puntuacion desc);

alter table fabrica.radar_juicios enable row level security;
revoke all on fabrica.radar_juicios from public, anon, authenticated;
