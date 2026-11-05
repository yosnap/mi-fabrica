# Despliegue del servicio

La fábrica corre como servicio de launchd (`com.sn4p.fabrica`) y se gestiona con `fabrica servicio instalar` y `fabrica servicio desinstalar`.

## Reglas para actualizar el servicio

- Comprueba antes que no haya corridas esperando aprobación (`fabrica estado`). Una corrida en espera puede quedarse hasta 7 días en el paso de aprobación.
- `VERSION_FLUJO` (en `fabrica/orquestacion/arranque.py`) identifica la versión del flujo. Solo se cambia cuando el flujo se vuelve incompatible con corridas en curso, y entonces una corrida en espera de la versión anterior no se recupera.
- Es seguro añadir pasos nuevos después de la espera de aprobación. Cambiar, quitar o reordenar pasos anteriores a ella exige subir `VERSION_FLUJO`. La versión 3 añadió, antes de la aprobación, la producción del reel con voz y su vista previa en Telegram; las corridas en espera de la versión 2 no se recuperan al actualizar.
- El reel es un paso no fatal: si ElevenLabs, ffmpeg o la cuota fallan, la corrida avisa por Telegram y sigue sin reel. Se previsualiza en Telegram y, tras aprobar, se envía a SocialBu como borrador en Instagram, Facebook, X, YouTube (Shorts) y TikTok (con «aprobar sin vídeo» no se envía). La voz se guarda en `voz.json` junto al reel, así que un reintento o `fabrica reel` no vuelve a gastar créditos de ElevenLabs.
- Si el Mac estuvo parado, los días perdidos no se recuperan: solo corre la noche siguiente.

## Coste de los modelos

- El coste de cada corrida se ve en `fabrica estado` y en el resumen de Telegram. Los precios por modelo están en `fabrica/llm/consumo.py` y hay que cotejarlos con la factura de OpenRouter.
- No hay tope diario dentro de la fábrica. El límite de gasto se pone en OpenRouter, en la configuración de la clave (límite de crédito), para que ninguna corrida desbocada pueda gastar más de lo previsto.
