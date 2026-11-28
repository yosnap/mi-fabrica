-- Descripción del vídeo tal como la da la API de datos de YouTube. Las piezas guardadas antes quedan sin ella.
alter table fabrica.piezas_vigiladas add column if not exists descripcion text;
