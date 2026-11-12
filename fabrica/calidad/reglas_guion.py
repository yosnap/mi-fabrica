"""Reglas comprobables de un guion. Son deterministas: no dependen de ningún modelo."""

import re
import unicodedata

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


URL = re.compile(r"https?://[^\s«»\"'<>)]+")
_SIN_PESO = {"para", "como", "desde", "sobre", "entre", "con", "los", "las", "del", "una", "unos"}


def _llano(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in sin_tildes if unicodedata.category(c) != "Mn")


def palabras_de_oferta(oferta: str) -> list[str]:
    """Las palabras con peso de la oferta: las que el cierre tiene que decir, con sus palabras."""
    todas = re.findall(r"[a-zñ0-9]+", _llano(oferta))
    return [p for p in dict.fromkeys(todas) if len(p) >= 3 and p not in _SIN_PESO]


def oferta_sin_decir(cierre: str, oferta: str) -> list[str]:
    """Palabras de la oferta que faltan en el cierre; vacío si dice al menos la mitad.

    Vale la misma raíz: «programar» cuenta si el cierre dice «programando».
    """
    claves, dicho = palabras_de_oferta(oferta), _llano(cierre)
    faltan = [p for p in claves if p[:6] not in dicho]
    return faltan if len(faltan) > len(claves) // 2 else []


def urls(texto: str) -> list[str]:
    return list(dict.fromkeys(u.rstrip(".,;:") for u in URL.findall(texto)))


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
    faltan = oferta_sin_decir(cierre, oferta) if oferta else []
    if faltan:
        problemas.append(
            f"El cierre debe ofrecer «{oferta}» dicho con naturalidad; faltan: {', '.join(faltan)}."
        )
    prohibidas = [f for f in FRASES_PROHIBIDAS if f in completo.lower()]
    if prohibidas:
        problemas.append(f"Promesas exageradas: {', '.join(prohibidas)}.")
    if MULETILLAS.search(completo):
        problemas.append("Quita las muletillas de improvisación («eh», «mmm»).")
    return problemas
