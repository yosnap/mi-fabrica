# Cambios

## 0.21.0 (sin publicar)

- Radar semanal de la competencia: puntúa con Claude (suscripción) las piezas de YouTube de los competidores
  aprobados de cada perfil y manda al bot del perfil un resumen con las mejores. Bloque `[radar]` en
  `perfil.toml`, comando `fabrica radar correr [--perfil]`, programación `radar-semanal-<perfil>` y tabla
  `fabrica.radar_juicios` (migración 0016). Ver `docs/radar-competencia.md`.
