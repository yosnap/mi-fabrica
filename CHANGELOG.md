# Cambios

## 0.22.0

- Panel por perfil: rutas `/p/<perfil>/` con selector validado contra las fichas, consultas, decisiones y autor de la
  aprobación por perfil (una corrida de otro perfil se rechaza). Rediseño con tema claro por defecto y oscuro opcional,
  color de marca desde `[marca]` de `perfil.toml`, navegación de cinco entradas (Inicio, Por aprobar, Corridas, Radar y
  Ajustes) y portada con lo pendiente, la salud del servicio, el gasto contra el tope y el radar.

## 0.21.0

- Radar semanal de la competencia: puntúa con Claude (suscripción) las piezas de YouTube de los competidores
  aprobados de cada perfil y manda al bot del perfil un resumen con las mejores. Bloque `[radar]` en
  `perfil.toml`, comando `fabrica radar correr [--perfil]`, programación `radar-semanal-<perfil>` y tabla
  `fabrica.radar_juicios` (migración 0016). Ver `docs/radar-competencia.md`.
