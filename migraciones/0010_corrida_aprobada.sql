-- «aprobada»: Paulo aprobó la corrida pero no se ha enviado nada a SocialBu. El envío lo lanza él,
-- tras revisar el contenido, con `fabrica enviar <corrida>`.
alter table fabrica.runs drop constraint runs_estado_check;
alter table fabrica.runs add constraint runs_estado_check
  check (estado in ('programada','investigando','produciendo','esperando_aprobacion','aprobada',
                    'publicando','midiendo','completada','archivada','fallida','caducada'));
