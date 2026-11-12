"""Cierres variables del vídeo largo: cada idea invita a la comunidad con una oferta concreta del
catálogo y un estilo distinto, para que los vídeos no acaben todos igual."""

ESTILOS = (
    "Invitación directa: di qué tiene la comunidad para quien quiera seguir con este tema y dónde encontrarla.",
    "Siguiente paso: propón lo primero que el espectador puede hacer hoy con lo aprendido y di dónde seguir con ayuda.",
    "Pregunta abierta: termina con una pregunta que invite a contestar en los comentarios y menciona la comunidad.",
    "Honesto con los límites: reconoce lo que el vídeo no cubre y señala dónde se profundiza.",
    "Cuenta atrás: resume en una frase lo esencial y cierra con la invitación, sin prisa ni presión.",
)


def estilo_para(angulo: dict) -> str:
    """Estilo estable para cada idea (no cambia entre reintentos) y rotativo entre ideas."""
    return ESTILOS[int(angulo.get("idea_id") or 0) % len(ESTILOS)]


def instruccion(angulo: dict) -> str:
    oferta = angulo.get("oferta")
    base = f"Estilo del cierre: {estilo_para(angulo)} Menciona codeia.dev."
    if oferta:
        base += (
            f" Ofrece esto y nada más: «{oferta}». Dilo con naturalidad, como lo diría Paulo "
            "hablando, pero usando sus palabras para que se reconozca."
        )
    return base
