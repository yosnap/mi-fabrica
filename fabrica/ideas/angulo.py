"""Convierte una idea guardada en el «ángulo» que consumen las estaciones de escritura."""

from fabrica.ideas.repositorio import IdeaGuardada, PiezaRef


def desde_idea(idea: IdeaGuardada, piezas: list[PiezaRef]) -> dict:
    """Las fuentes son las URLs de las piezas de la competencia; la evidencia, lo que de ellas consta.

    El consejo va en su propio campo: marca la dirección del guion, pero no es evidencia."""
    evidencia = [
        f"{p.autor} publicó «{p.titulo}»"
        + (f" ({p.vistas:,} visitas)".replace(",", ".") if p.vistas else "")
        for p in piezas
    ]
    evidencia += [f"Qué funciona: {idea.por_que_funciona}", f"Gancho de partida: {idea.gancho}"]
    return {
        "titulo": idea.titulo,
        "por_que_ahora": idea.por_que_funciona,
        "publico": idea.encaje,
        "evidencia": evidencia,
        "fuentes": [p.url for p in piezas],
        "piezas": [{"autor": p.autor, "titulo": p.titulo, "url": p.url} for p in piezas],
        "puntuacion": idea.puntuacion,
        "oferta": idea.oferta,
        "consejo": idea.consejo,
        "idea_id": idea.id,
    }
