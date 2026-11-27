"""Convierte una idea guardada en el «ángulo» que consumen las estaciones de escritura.

Si la idea parte de un artículo del blog, el ángulo lo lleva entero en `articulo` (url, titulo, texto)."""

from fabrica.ideas.repositorio import IdeaGuardada, PiezaRef


def desde_idea(idea: IdeaGuardada, piezas: list[PiezaRef]) -> dict:
    """Las fuentes son el artículo de partida y las piezas de la competencia que inspiran; la
    evidencia, lo que de ellos consta.

    El consejo va en su propio campo: marca la dirección del guion, pero no es evidencia."""
    evidencia = [
        f"{p.autor} publicó «{p.titulo}»"
        + (f" ({p.vistas:,} visitas)".replace(",", ".") if p.vistas else "")
        for p in piezas
    ]
    articulo = None
    if idea.articulo_url and idea.articulo_texto:
        articulo = {
            "url": idea.articulo_url,
            "titulo": idea.articulo_titulo or idea.articulo_url,
            "texto": idea.articulo_texto,
        }
        evidencia.insert(0, f"Artículo de partida: «{articulo['titulo']}» ({articulo['url']})")
    evidencia += [f"Qué funciona: {idea.por_que_funciona}", f"Gancho de partida: {idea.gancho}"]
    return {
        "titulo": idea.titulo,
        "por_que_ahora": idea.por_que_funciona,
        "publico": idea.encaje,
        "evidencia": evidencia,
        "fuentes": ([articulo["url"]] if articulo else []) + [p.url for p in piezas],
        "articulo": articulo,
        "piezas": [{"autor": p.autor, "titulo": p.titulo, "url": p.url} for p in piezas],
        "puntuacion": idea.puntuacion,
        "oferta": idea.oferta,
        "consejo": idea.consejo,
        "idea_id": idea.id,
    }
