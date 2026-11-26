"""Hechos sugeridos desde las memorias de Hermes. Nada entra en `hechos.md` sin aprobación.

Las memorias de Hermes mezclan preferencias del asistente con correos, rutas y claves: el modelo
propone solo hechos publicables y, además, el código descarta cualquier línea con datos sensibles."""

import re

from pydantic import BaseModel, Field

from fabrica.llm.clientes import ClienteLLM
from fabrica.perfiles import ficha, hermes

SUGERIDOS = "hechos-sugeridos.md"
SENSIBLE = re.compile(
    r"[\w.+-]+@[\w-]+\.[\w.]+|(?:^|\s)[~/][\w./-]+|https?://|\b(api[_ -]?key|token|contraseña|password"
    r"|secret|clave|auth)\b|\b[A-Za-z0-9_-]{32,}\b"
    r"|\+?\d[\d \-]{7,}\d"  # teléfonos y números de cuenta
    r"|\b[A-Z]{2}\d{2}[A-Z0-9 ]{10,30}\b"  # IBAN
    r"|\b\d{1,3}(?:\.\d{1,3}){3}\b",  # IP
    re.IGNORECASE,
)


class Hechos(BaseModel):
    hechos: list[str] = Field(
        description="Hechos verificables sobre la persona o su proyecto, una frase cada uno"
    )


def _prompt(memorias: str, existentes: list[str]) -> str:
    ya = "\n".join(f"- {h}" for h in existentes) or "(ninguno)"
    return f"""Estas son notas de memoria de un asistente, separadas por «§». Extrae solo hechos sobre la
persona o su proyecto que podría contar en primera persona en un vídeo público: experiencia, proyectos,
herramientas que usa, cifras de su comunidad. Descarta preferencias sobre cómo debe responder el
asistente, correos, rutas de ficheros, claves, nombres de terceros y cualquier dato privado.
No repitas hechos que ya estén en la lista. Escribe cada hecho en español de España, una frase.

Hechos ya aprobados:
{ya}

Notas:
{memorias}"""


def ruta(perfil: str | None = None):
    return ficha.carpeta(perfil) / SUGERIDOS


def limpias(candidatas: list[str], existentes: list[str]) -> list[str]:
    vistas = {e.strip().lower() for e in existentes}
    salida = []
    for c in (" ".join(c.split()).removeprefix("- ").strip() for c in candidatas):
        if c and not SENSIBLE.search(c) and c.lower() not in vistas:
            vistas.add(c.lower())
            salida.append(c)
    return salida


def sugerir(llm: ClienteLLM, modelo: str, perfil: str | None = None) -> list[str]:
    datos = ficha.cargar(perfil)
    memorias = hermes.memorias(datos.hermes)
    if not memorias.strip():
        return []
    hechos = ficha.fichero("hechos.md", perfil)
    existentes = _lineas(hechos.read_text(encoding="utf-8")) if hechos.is_file() else []
    pendientes = pendientes_de(perfil)
    nuevas = limpias(
        llm.estructurado(_prompt(memorias, existentes), Hechos, modelo).hechos,
        existentes + pendientes,
    )
    if nuevas:
        _escribir(ruta(perfil), "".join(f"- {h}\n" for h in pendientes + nuevas))
    return nuevas


def _lineas(texto: str) -> list[str]:
    return [
        linea[2:].strip()
        for linea in texto.splitlines()
        if linea.startswith("- ") and linea[2:].strip()
    ]


def _escribir(destino, texto: str) -> None:
    temporal = destino.with_suffix(".tmp")
    temporal.write_text(texto, encoding="utf-8")
    temporal.replace(destino)


def pendientes_de(perfil: str | None = None) -> list[str]:
    r = ruta(perfil)
    return _lineas(r.read_text(encoding="utf-8")) if r.is_file() else []


def aprobar(numeros: list[int], perfil: str | None = None) -> list[str]:
    """Pasa a `hechos.md` las sugerencias indicadas (numeradas desde 1) y las quita de pendientes."""
    pendientes = pendientes_de(perfil)
    elegidas = [pendientes[n - 1] for n in sorted(set(numeros)) if 1 <= n <= len(pendientes)]
    if not elegidas:
        return []
    hechos = ficha.fichero("hechos.md", perfil)
    texto = hechos.read_text(encoding="utf-8") if hechos.is_file() else ""
    if texto and not texto.endswith("\n"):
        texto += "\n"
    resto = [p for p in pendientes if p not in elegidas]
    _escribir(ruta(perfil), "".join(f"- {h}\n" for h in resto))
    _escribir(hechos, texto + "".join(f"- {h}\n" for h in elegidas))
    return elegidas
