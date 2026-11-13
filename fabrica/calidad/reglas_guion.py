"""Reglas comprobables de un guion. Son deterministas: no dependen de ningún modelo."""

import re
import unicodedata

from fabrica.calidad.herramientas import patron_de_nombre
from fabrica.ideas.catalogo import Herramienta, herramientas_propias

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


# Con esquema, con «www.» o un dominio con una terminación habitual: «claude.ai/install.sh» cuenta.
URL = re.compile(
    r"(?:https?://|www\.)[^\s«»\"'<>)]+"
    r"|\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|dev|ai|io|org|net|es|app)\b(?:/[^\s«»\"'<>)]*)?",
    re.IGNORECASE,
)
_SIN_PESO = {
    "para", "como", "desde", "sobre", "entre", "con", "los", "las", "del", "una", "unos", "que",
    "por", "codeia", "dev",
}  # fmt: skip


def _llano(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in sin_tildes if unicodedata.category(c) != "Mn")


def palabras_de_oferta(oferta: str) -> list[str]:
    """Las palabras con peso de la oferta: las que el cierre tiene que decir, con sus palabras."""
    todas = re.findall(r"[a-zñ0-9]+", _llano(oferta))
    return [p for p in dict.fromkeys(todas) if len(p) >= 3 and p not in _SIN_PESO]


def _raiz(palabra: str) -> str:
    """Patrón de la palabra al principio de otra: entera si es corta, sin la última letra si no."""
    if len(palabra) <= 5:
        return rf"\b{re.escape(palabra)}\b"
    return rf"\b{re.escape(palabra[:-1])}"


def nombre_de_herramienta(oferta: str, herramientas: list[Herramienta] | None = None) -> str | None:
    """El nombre de la herramienta propia si la oferta es su línea del catálogo; None si no lo es."""
    nombre = oferta.partition(":")[0].strip()
    lista = herramientas_propias() if herramientas is None else herramientas
    for h in lista:
        if h.nombre == nombre and h.descripcion in oferta:
            return h.nombre
    return None


def oferta_sin_decir(
    cierre: str, oferta: str, herramientas: list[Herramienta] | None = None
) -> list[str]:
    """Lo que falta de la oferta en el cierre; vacío si la dice.

    Basta con más de la mitad de sus palabras con peso, y vale la misma raíz: «programar» cuenta
    si el cierre dice «programando», pero «code» no cuenta por «codeia». Una oferta sin palabras con peso
    («IA») tiene que aparecer tal cual. Si la oferta es una herramienta propia, basta con su nombre:
    la descripción del catálogo no se recita en el cierre.
    """
    nombre = nombre_de_herramienta(oferta, herramientas)
    if nombre:
        # Vale cualquier variante que acepta el detector («Cost Guard», «cost-guard»…).
        return (
            [] if patron_de_nombre(nombre).search(cierre) else oferta_sin_decir(cierre, nombre, [])
        )
    claves, dicho = palabras_de_oferta(oferta), _llano(cierre)
    if not claves:
        literal = rf"\b{re.escape(_llano(oferta).strip())}\b"
        return [] if re.search(literal, dicho) else [oferta]
    faltan = [p for p in claves if not re.search(_raiz(p), dicho)]
    return faltan if len(faltan) > (len(claves) - 1) // 2 else []


def url_llana(url: str) -> str:
    """La dirección sin esquema, sin «www.» ni barra final y en minúsculas, para compararla."""
    return re.sub(r"^(https?://)?(www\.)?", "", url.strip().rstrip(".,;:").lower()).rstrip("/")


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
