# Despliegue del servicio

La fábrica corre como servicio de launchd (`com.sn4p.fabrica`) y se gestiona con `fabrica servicio instalar` y `fabrica servicio desinstalar`.

## Reglas para actualizar el servicio

- Comprueba antes que no haya corridas esperando aprobación (`fabrica estado`). Una corrida en espera puede quedarse hasta 7 días en el paso de aprobación.
- `VERSION_FLUJO` (en `fabrica/orquestacion/arranque.py`) identifica la versión del flujo. Solo se cambia cuando el flujo se vuelve incompatible con corridas en curso, y entonces una corrida en espera de la versión anterior no se recupera.
- Es seguro añadir pasos nuevos después de la espera de aprobación. Cambiar, quitar o reordenar pasos anteriores a ella exige subir `VERSION_FLUJO`. La versión 3 añadió, antes de la aprobación, la producción del reel con voz y su vista previa en Telegram; las corridas en espera de la versión 2 no se recuperan al actualizar.
- El reel es un paso no fatal: si ElevenLabs, ffmpeg o la cuota fallan, la corrida avisa por Telegram y sigue sin reel. Se previsualiza en Telegram y, tras aprobar, se envía a SocialBu como borrador en Instagram, Facebook, X, YouTube (Shorts) y TikTok (con «aprobar sin vídeo» no se envía). La voz se guarda en `voz.json` junto al reel, así que un reintento o `fabrica reel` no vuelve a gastar créditos de ElevenLabs.
- La corrida nocturna está **en pausa** (`CORRIDA_NOCTURNA_ACTIVA=false`, el valor por defecto) hasta tener una investigación de competencia y una redacción publicables. Al arrancar se quita la programación guardada. `fabrica correr` sigue funcionando a mano; para reactivar la de las 01:00, pon `CORRIDA_NOCTURNA_ACTIVA=true` y reinstala el servicio.
- Si el Mac estuvo parado, los días perdidos no se recuperan: solo corre la noche siguiente.

## Vídeo largo

- Deja el `.mp4` en `VIDEO_LARGO_DIR` (por defecto `/Volumes/EVO990/Video Projects/Codeia/Para editar`). A las 02:30 (`CRON_VIDEO_LARGO`) la fábrica revisa la carpeta y edita, de uno en uno, los vídeos que lleven al menos 5 minutos quietos. Para no esperar a esa hora: `fabrica video-largo encargar <ruta>`.
- La edición la hace la skill `directos-codeia` (`DIRECTOS_SKILL_DIR`, por defecto `~/.claude/skills/directos-codeia`) con `FC_SIN_APP=1`: FilmCraft trabaja con su motor de línea de comandos y no hace falta abrir la app. Necesita `filmcraft-cli`, `ffmpeg`, `whisper-cli` y `tesseract` en el PATH del servicio.
- El mapa de contenido (capítulos, rótulos, demos, prescindibles y esperas) lo escribe el modelo de texto. Del vocabulario solo se aplican las reglas ya guardadas; las palabras dudosas salen en el aviso.
- Los secretos vistos en pantalla (claves, tokens, IBAN, tarjetas) se cortan solos; correos, teléfonos e IPs solo se avisan. El vídeo se sube a YouTube **privado** con su miniatura y Telegram avisa con el enlace. Publicarlo es cosa tuya.
- Al terminar, el original y todo lo generado quedan en `publicados/<título> <fecha>/`, dentro de la carpeta vigilada. Si algo falla, el vídeo sigue en la carpeta y llega un aviso; se repite con `fabrica video-largo encargar`.
- Los shorts del vídeo largo están **desactivados** (`SHORTS_AUTOMATICOS=false`): en la primera prueba real inventaron opiniones en primera persona y no sonaban a Paulo. El código sigue ahí. Con `SHORTS_AUTOMATICOS=true`, tras subir el vídeo un modelo elige de 3 a 5 ideas de la transcripción y se produce un short explicativo de cada una (voz de ElevenLabs, unos 700 caracteres por short). Llegan a Telegram con sus botones y esperan aprobación 7 días; si se aprueban, quedan como borrador en YouTube Shorts y TikTok.
- El coste de los modelos del vídeo largo no se anota en el registro de coste de las corridas.

## Coste de los modelos

- El coste de cada corrida se ve en `fabrica estado` y en el resumen de Telegram. Los precios por modelo están en `fabrica/llm/consumo.py` y hay que cotejarlos con la factura de OpenRouter.
- No hay tope diario dentro de la fábrica. El límite de gasto se pone en OpenRouter, en la configuración de la clave (límite de crédito), para que ninguna corrida desbocada pueda gastar más de lo previsto.
