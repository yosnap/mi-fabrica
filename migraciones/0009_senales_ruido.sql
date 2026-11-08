-- Se guarda también lo clasificado como ruido (sin tema) para no pagar por clasificarlo en cada recogida.
alter table fabrica.senales drop constraint senales_tipo_check;
alter table fabrica.senales add constraint senales_tipo_check
  check (tipo in ('aprendizaje', 'necesidad', 'queja', 'tendencia', 'ruido'));
