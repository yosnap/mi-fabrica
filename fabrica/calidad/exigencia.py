"""Qué hacer cuando una estación sigue incumpliendo sus reglas tras el reintento."""


class ErrorCalidad(RuntimeError):
    pass


def exigir(estacion: str, problemas: list[str]) -> None:
    """Lanza un error con los motivos si quedan problemas; así la corrida avisa en vez de usar un resultado malo."""
    if problemas:
        raise ErrorCalidad(
            f"{estacion} sigue incumpliendo tras reintentar: " + " | ".join(problemas)
        )
