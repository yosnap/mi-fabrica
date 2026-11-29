-- Estados propios para el envío a SocialBu: `enviando` (la petición está en vuelo) e `incierta`
-- (no consta si el post llegó a crearse; se revisa a mano en SocialBu antes de reenviar).
alter table fabrica.publicaciones drop constraint publicaciones_estado_check;
alter table fabrica.publicaciones add constraint publicaciones_estado_check
  check (estado in ('borrador','esperando_aprobacion','aprobada','programada','publicada',
                    'fallida','cancelada','enviando','incierta'));
