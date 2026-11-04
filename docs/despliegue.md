# Despliegue del servicio

La fábrica corre como servicio de launchd (`com.sn4p.fabrica`) y se gestiona con `fabrica servicio instalar` y `fabrica servicio desinstalar`.

## Reglas para actualizar el servicio

- Comprueba antes que no haya corridas esperando aprobación (`fabrica estado`). Una corrida en espera puede quedarse hasta 7 días en el paso de aprobación.
- `VERSION_FLUJO` (en `fabrica/orquestacion/arranque.py`) identifica la versión del flujo. Solo se cambia cuando el flujo se vuelve incompatible con corridas en curso, y entonces una corrida en espera de la versión anterior no se recupera.
- Es seguro añadir pasos nuevos después de la espera de aprobación. Cambiar, quitar o reordenar pasos anteriores a ella exige subir `VERSION_FLUJO`.
- Si el Mac estuvo parado, los días perdidos no se recuperan: solo corre la noche siguiente.
