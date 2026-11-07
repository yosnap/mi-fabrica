-- Una idea guardada pasa a «producida» cuando una corrida la toma para su vídeo; `run_id` dice cuál.
alter table fabrica.ideas drop constraint ideas_estado_check;
alter table fabrica.ideas add constraint ideas_estado_check
  check (estado in ('propuesta', 'guardada', 'descartada', 'producida'));
alter table fabrica.ideas add column run_id text;
alter table fabrica.ideas add column producida_en timestamptz;
