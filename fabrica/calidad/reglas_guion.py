"""Reglas comprobables de un guion. Son deterministas: no dependen de ningún modelo."""

import re

PALABRAS_MIN = 700
PALABRAS_MAX = 1400
HOOK_MAX_PALABRAS = 25
BLOQUES_MIN = 3
BLOQUES_MAX = 8
PALABRAS_POR_MINUTO = 150  # ritmo de habla natural en castellano

FRASES_PROHIBIDAS = (
    "revolucionario",
    "increíble",
    "nunca antes visto",
    "garantizado",
    "el secreto que",
    "hazte rico",
    "100% seguro",
    "cambiará tu vida",
)
# «¿eh?» es una coletilla interrogativa normal; solo se marcan los «eh» de duda.
MULETILLAS = re.compile(r"(?<!¿)\b(e+h+|e+hm+|mmm+)\b(?!\?)", re.IGNORECASE)


def contar_palabras(texto: str) -> int:
    return len(texto.split())


def minutos_estimados(texto: str) -> float:
    return contar_palabras(texto) / PALABRAS_POR_MINUTO


def revisar(hook: str, bloques: list[str], cierre: str, oferta: str | None = None) -> list[str]:
    """Devuelve la lista de problemas; vacía si el guion cumple todas las reglas."""
    problemas: list[str] = []
    completo = "\n".join([hook, *bloques, cierre])
    palabras = contar_palabras(completo)

    if contar_palabras(hook) > HOOK_MAX_PALABRAS:
        problemas.append(
            f"El gancho tiene {contar_palabras(hook)} palabras; máximo {HOOK_MAX_PALABRAS}."
        )
    if not BLOQUES_MIN <= len(bloques) <= BLOQUES_MAX:
        problemas.append(
            f"Debe haber entre {BLOQUES_MIN} y {BLOQUES_MAX} bloques; hay {len(bloques)}."
        )
    if palabras < PALABRAS_MIN:
        problemas.append(f"Demasiado corto: {palabras} palabras; mínimo {PALABRAS_MIN}.")
    if palabras > PALABRAS_MAX:
        problemas.append(f"Demasiado largo: {palabras} palabras; máximo {PALABRAS_MAX}.")
    if "codeia" not in cierre.lower():
        problemas.append("El cierre debe invitar a la comunidad mencionando codeia.dev.")
    if oferta and oferta.lower() not in cierre.lower():
        problemas.append(f"El cierre debe ofrecer, tal cual, «{oferta}».")
    prohibidas = [f for f in FRASES_PROHIBIDAS if f in completo.lower()]
    if prohibidas:
        problemas.append(f"Promesas exageradas: {', '.join(prohibidas)}.")
    if MULETILLAS.search(completo):
        problemas.append("Quita las muletillas de improvisación («eh», «mmm»).")
    return problemas
