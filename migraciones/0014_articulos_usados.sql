-- Ideas desde el blog del perfil: cada idea guarda el artículo del que parte y el perfil recuerda
-- qué artículos ya ha usado para no repetirlos. Todo es aditivo: las ideas anteriores no cambian.
alter table fabrica.ideas add column if not exists articulo_url text;
alter table fabrica.ideas add column if not exists articulo_titulo text;
alter table fabrica.ideas add column if not exists articulo_texto text;

create table if not exists fabrica.articulos_usados (
  perfil text not null,
  url text not null,
  run_id text,                                   -- la corrida que produjo una idea de este artículo, si ya hubo
  creado timestamptz not null default now(),
  unique (perfil, url)
);
