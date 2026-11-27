# Radar semanal de la competencia

Una vez por semana, y a mano cuando quieras, la fábrica lee lo que han publicado en YouTube los competidores
aprobados del perfil, lo puntúa con Claude (suscripción, nunca una API de pago) según los criterios del perfil y
guarda cada juicio en `fabrica.radar_juicios`. Al bot de Telegram del perfil le llega un único resumen con las
piezas mejor puntuadas: enlace, canal, nota de 0 a 10, categoría y el motivo en una frase. El radar solo informa:
no genera ideas, guiones ni publicaciones.

## Configuración: bloque `[radar]` de `perfil.toml`

```toml
[radar]
activo = true                 # programa la corrida semanal; con false solo se puede lanzar a mano
cron = "0 20 * * 0"           # opcional; por defecto, domingo a las 20:00 (zona horaria de la fábrica)
piezas_resumen = 5            # opcional, de 1 a 20; por defecto 5
tope_corrida_usd = 0.50       # obligatorio: gasto máximo en modelos por corrida (coste estimado a precio de API)
criterios = """
Qué hace valiosa una pieza para este perfil: novedad, profundidad, encaje con sus temas...
"""
categorias = ["tutorial", "noticia", "opinión"]   # el modelo elige una de estas
```

Con `activo = true` hacen falta `criterios`, `categorias` y `tope_corrida_usd`. Los criterios solo viven en la
ficha de cada perfil. El radar tiene además el tope diario de modelos (`tope_diario_usd`) de siempre.

## Uso

```bash
fabrica radar correr [--perfil <perfil>]
```

Lee los vídeos de los últimos 7 días de los canales aprobados (hace falta `YOUTUBE_API_KEY`; sin ella se juzga lo
ya guardado por la vigilancia y el resumen lo avisa), juzga las piezas (título, descripción del vídeo recortada a 1000 caracteres y métricas) que aún no tienen juicio esa semana y manda
el resumen al bot del perfil. Repetir el comando la misma semana no vuelve a llamar al modelo por lo ya juzgado.

La programación `radar-semanal-<perfil>` se crea al arrancar el servicio para cada perfil con bot y
`[radar] activo = true`, y se borra cuando deja de cumplirlo.

## Límites y fallos

- Máximo 10 vídeos por canal y corrida.
- Al alcanzar `tope_corrida_usd` se deja de puntuar, se guarda lo hecho y el resumen lo dice; lo que falte se
  juzga en la siguiente corrida. Si no se puede medir el gasto, no se juzga nada.
- Una respuesta del modelo sin la estructura pedida, con nota fuera de rango o con una categoría que no está en la
  lista se descarta (se cuenta en el resumen) y la corrida sigue. Tres fallos seguidos cortan la corrida.
- El texto de las piezas es contenido ajeno: va al modelo marcado como datos, no como instrucciones.

## Consultar la base

```sql
select j.puntuacion, j.categoria, c.nombre, p.titulo, p.url, j.motivo
from fabrica.radar_juicios j
join fabrica.piezas_vigiladas p on p.id = j.pieza_id
join fabrica.competidores c on c.id = p.competidor_id
where j.perfil = '<perfil>' and j.semana = '<lunes de la semana>'
order by j.puntuacion desc;
```

## Vuelta atrás

Poner `activo = false` (o quitar el bloque) y reiniciar el servicio borra la programación. Como último recurso,
`drop table fabrica.radar_juicios`: ninguna otra tabla depende de ella.
