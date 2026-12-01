"""Tiempos del reel animado: a qué instante entra cada escena y cada elemento según la voz."""

from dataclasses import dataclass

from fabrica.estaciones.reel import Escena, TextoReel, posicion
from fabrica.produccion.reel_captura import Captura
from fabrica.produccion.reel_mp4 import ErrorMontaje
from fabrica.voz.elevenlabs import Palabra

ANTICIPO_ESCENA = 0.1  # la escena entra un poco antes de su primera palabra
ANTICIPO = 0.1  # y cada elemento, justo antes de la palabra que lo trae
MARGEN_FINAL = 0.9  # lo último que entra en una escena se ve al menos este tiempo antes del cambio


@dataclass(frozen=True)
class _Tramo:
    escena: Escena
    palabras: list[Palabra]
    inicio: float
    fin: float
    herramienta: str = ""  # la herramienta destacada, solo en la escena que la muestra
    captura: Captura | None = None  # la imagen de la página, solo en las escenas «captura»

    def momento(self, frase: str, desde: int = 0) -> tuple[float, int] | None:
        """Instante y posición de la palabra del tramo con la que empieza `frase`."""
        pos = posicion(frase, " ".join(p.texto for p in self.palabras), desde)
        if pos is None:
            return None
        return max(self.inicio, self.palabras[pos].inicio - ANTICIPO), pos

    def tope(self, instante: float) -> float:
        """El instante, dentro de la escena y con tiempo de verse antes de que acabe."""
        return max(self.inicio, min(instante, self.fin - MARGEN_FINAL))

    def en(self, instante: float, fx: str = "") -> str:
        """Atributos de un elemento animado que entra en `instante`."""
        return f' data-in="{self.tope(instante):.2f}"' + (f' data-fx="{fx}"' if fx else "")

    def elementos(self) -> list[tuple[float, int]]:
        """Instante de cada elemento; si su `cuando` no está en la voz, se reparten por la escena."""
        n, desde, antes, salida = len(self.escena.elementos), 0, self.inicio, []
        for i, el in enumerate(self.escena.elementos):
            m = self.momento(el.cuando, desde)
            if m is None:
                # Entre el elemento anterior y el final, dejando sitio a los que faltan.
                instante, pos = antes + (self.fin - antes) / (n - i + 1), desde
            else:
                # Nunca antes que el anterior: los pasos se ven en su orden.
                instante, pos, desde = max(m[0], antes), m[1], m[1] + 1
            salida.append((instante, pos))
            antes = instante
        return salida


def tramos(
    texto: TextoReel,
    palabras: list[Palabra],
    total: float,
    capturas: dict[int, Captura] | None = None,
) -> list[_Tramo]:
    """Un tramo por escena; `capturas` da la imagen de cada escena «captura» por su posición."""
    cuentas = [len(e.texto.split()) for e in texto.escenas]
    if sum(cuentas) != len(palabras):
        raise ErrorMontaje(
            f"Las escenas suman {sum(cuentas)} palabras y la voz trae {len(palabras)}"
        )
    cortes, indice = [], 0
    for n in cuentas:
        cortes.append((indice, indice + n))
        indice += n
    inicios = [
        0.0 if i == 0 else max(0.0, palabras[a].inicio - ANTICIPO_ESCENA)
        for i, (a, _) in enumerate(cortes)
    ]
    # La última escena no se desvanece: su fin queda más allá del vídeo.
    fines = [*inicios[1:], total + 1]
    return [
        _Tramo(e, palabras[a:b], ini, fin, texto.herramienta, (capturas or {}).get(i))
        for i, (e, (a, b), ini, fin) in enumerate(
            zip(texto.escenas, cortes, inicios, fines, strict=True)
        )
    ]
