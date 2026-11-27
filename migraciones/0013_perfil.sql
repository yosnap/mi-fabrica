-- Base por perfil: cada corrida, idea, publicación, competidor, señal, pieza vigilada, cuenta y consumo
-- sabe a qué perfil pertenece. El default rellena lo anterior con 'codeia', que era el único perfil.
alter table fabrica.runs add column if not exists perfil text not null default 'codeia';
alter table fabrica.ideas add column if not exists perfil text not null default 'codeia';
alter table fabrica.publicaciones add column if not exists perfil text not null default 'codeia';
alter table fabrica.competidores add column if not exists perfil text not null default 'codeia';
alter table fabrica.senales add column if not exists perfil text not null default 'codeia';
alter table fabrica.piezas_vigiladas add column if not exists perfil text not null default 'codeia';
alter table fabrica.cuentas add column if not exists perfil text not null default 'codeia';
alter table fabrica.consumo_llm add column if not exists perfil text not null default 'codeia';

-- Las claves únicas pasan a llevar el perfil delante: el mismo identificador puede existir en dos perfiles.
alter table fabrica.competidores drop constraint if exists competidores_plataforma_identificador_key;
alter table fabrica.competidores drop constraint if exists competidores_perfil_plataforma_identificador_key;
alter table fabrica.competidores
  add constraint competidores_perfil_plataforma_identificador_key unique (perfil, plataforma, identificador);

alter table fabrica.piezas_vigiladas drop constraint if exists piezas_vigiladas_plataforma_id_externo_key;
alter table fabrica.piezas_vigiladas drop constraint if exists piezas_vigiladas_perfil_plataforma_id_externo_key;
alter table fabrica.piezas_vigiladas
  add constraint piezas_vigiladas_perfil_plataforma_id_externo_key unique (perfil, plataforma, id_externo);

alter table fabrica.senales drop constraint if exists senales_fuente_id_externo_key;
alter table fabrica.senales drop constraint if exists senales_perfil_fuente_id_externo_key;
alter table fabrica.senales
  add constraint senales_perfil_fuente_id_externo_key unique (perfil, fuente, id_externo);

alter table fabrica.cuentas drop constraint if exists cuentas_red_handle_key;
alter table fabrica.cuentas drop constraint if exists cuentas_perfil_red_handle_key;
alter table fabrica.cuentas
  add constraint cuentas_perfil_red_handle_key unique (perfil, red, handle);

-- Índices por perfil donde se filtra.
create index if not exists runs_perfil_idx on fabrica.runs (perfil, iniciado desc);
create index if not exists ideas_perfil_estado_idx on fabrica.ideas (perfil, estado);
create index if not exists publicaciones_perfil_idx on fabrica.publicaciones (perfil);
create index if not exists competidores_perfil_estado_idx on fabrica.competidores (perfil, estado);
create index if not exists senales_perfil_idx on fabrica.senales (perfil, capturada_en desc);
create index if not exists piezas_vigiladas_perfil_idx on fabrica.piezas_vigiladas (perfil);
create index if not exists consumo_llm_perfil_idx on fabrica.consumo_llm (perfil, creado);
