-- Guía en PDF alojada en el almacén del perfil (Bunny o Drive) al aprobar la corrida.
-- Una fila por corrida: `url` si la subida salió bien, `error` (sin claves) si falló o faltó configuración.
create table guias_alojadas (
  run_id text primary key references runs(run_id) on delete cascade,
  almacen text not null,
  url text,
  error text,
  actualizado text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
