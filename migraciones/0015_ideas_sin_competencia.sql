-- Las ideas parten de un artículo del blog: la competencia ya no es obligatoria. Las piezas solo se
-- exigen (al menos dos) cuando la idea no trae artículo, como las ideas anteriores.
-- No hay más restricciones de competencia en `ideas` ni en `angulos`.
alter table fabrica.ideas drop constraint if exists ideas_piezas_check;
alter table fabrica.ideas add constraint ideas_piezas_check
  check (articulo_url is not null or cardinality(piezas) >= 2);
