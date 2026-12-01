"""Estación de reel: elige UNA idea del carrusel y la explica en un guion hablado partido en escenas.

El texto entero se lee como un solo discurso con hilo. Cada escena dice qué se ve mientras suena su
tramo (rótulo, titular y elementos) y cada elemento indica con qué palabras del tramo aparece. La voz
vive en `fabrica.voz.elevenlabs` y el montaje animado en `fabrica.produccion.reel_animado`.
"""

import ipaddress
import logging
import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from fabrica import perfil as ficha_perfil
from fabrica.calidad import hechos as calidad_hechos
from fabrica.calidad import herramientas as calidad_herramientas
from fabrica.calidad.exigencia import exigir
from fabrica.estaciones.articulo import bloque_articulo, instruccion_caso_practico
from fabrica.estilo import bloque_estilo
from fabrica.ideas.catalogo import NO_DESCARGABLE, Herramienta, herramientas_propias
from fabrica.llm.clientes import ClienteLLM
from fabrica.marca import WEB
from fabrica.perfil import PERFIL
from fabrica.voz.elevenlabs import Palabra
from fabrica.voz.pronunciacion import para_voz, restaurar

log = logging.getLogger("fabrica.reel")

PALABRAS_MIN = 130
PALABRAS_MAX = 175
ESCENAS_MIN = 6
ESCENAS_MAX = 9
PALABRAS_TITULO = (3, 10)
GANCHOS = 3
# Elementos que admite cada tipo de escena (mínimo, máximo).
ELEMENTOS = {
    "gancho": (0, 0),
    "titular": (0, 0),
    "lista": (2, 4),
    "tarjetas": (2, 2),
    "pasos": (1, 3),
    "cifra": (0, 0),
    "nombres": (2, 4),
    "interfaz": (2, 4),
    "captura": (0, 0),
    "terminal": (1, 5),
    "cierre": (0, 0),
}
TIPOS = tuple(ELEMENTOS)
LISTAS_MAX = 1  # como mucho una escena de lista por reel: varias seguidas cansan
LARGO_URL = 200
LARGO_LINEA = 44  # una línea de terminal: más ancha no cabe a un tamaño legible
TIPOS_UI = ("calendario", "panel", "terminal", "chat")
FILTRO = (1, 3)  # elementos de cada columna «es para ti» / «no es para ti»
# Largo máximo en caracteres de cada texto en pantalla: por encima no cabe o no da tiempo a leerlo.
LARGO = {
    "rotulo": 32,
    "titular": 60,
    "nota": 50,
    "sello": 20,
    "elemento": 48,
    "detalle": 16,
    "etiqueta": 12,
    "herramienta": 24,
    "publico": 40,
    "clic": 60,
    "marca": 60,
}
LARGO_CIFRA = 4


@dataclass(frozen=True)
class Fuente:
    """Lo que el montaje puede enseñar de la fuente del reel: su dirección y si trae código."""

    url: str = ""
    codigo: bool = False


SIN_FUENTE = Fuente()


def fuente_de(articulo: dict | None) -> Fuente:
    if not articulo:
        return Fuente()
    texto = str(articulo.get("texto") or "")
    codigo = "```" in texto or bool(re.search(r"^\s*(\$|>) ?\S", texto, re.MULTILINE))
    return Fuente(str(articulo.get("url") or "").strip(), codigo)


def _misma_url(a: str, b: str) -> bool:
    def norma(u: str) -> tuple[str, str, str]:
        p = urlparse(u.strip())
        return p.scheme.lower(), p.netloc.lower().removeprefix("www."), p.path.rstrip("/")

    return norma(a) == norma(b)


def _host_publico(url: str) -> bool:
    """False si la dirección apunta a esta máquina o a una red privada (localhost, loopback, privada, link-local)."""
    host = (urlparse(url.strip()).hostname or "").lower().rstrip(".")
    if not host or host == "localhost" or host.endswith(".localhost"):
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return True  # un nombre de dominio normal
    return not (
        ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_unspecified or ip.is_reserved
    )


class Elemento(BaseModel):
    texto: str = Field(description="Lo que se lee en pantalla: corto, sin punto final")
    detalle: str = Field(
        default="",
        description="Solo en «tarjetas»: la condición breve que precede a la etiqueta («Si puedes»)",
    )
    etiqueta: str = Field(
        default="", description="Solo en «tarjetas»: una palabra con el veredicto («delega»)"
    )
    positivo: bool = Field(
        default=True,
        description="True (verde) para lo seguro o lo que se delega; False (magenta o rojo) para lo "
        "que exige cuidado o hace la persona",
    )
    cuando: str = Field(
        description="Una o dos palabras seguidas, copiadas tal cual del texto de su escena, con las "
        "que el elemento aparece en pantalla"
    )


class Escena(BaseModel):
    tipo: Literal[
        "gancho",
        "titular",
        "lista",
        "tarjetas",
        "pasos",
        "cifra",
        "nombres",
        "interfaz",
        "captura",
        "terminal",
        "cierre",
    ]
    rotulo: str = Field(default="", description="Antetítulo corto en mayúsculas («QUÉ ES»)")
    titular: str = Field(
        default="",
        description="Frase grande de la escena, con la palabra clave entre asteriscos; en «cifra» es "
        "el número o la palabra muy corta que se ve en grande",
    )
    elementos: list[Elemento] = Field(default_factory=list)
    nota: str = Field(default="", description="Línea de apoyo bajo el titular o los elementos")
    sello: str = Field(
        default="", description="Solo en «pasos»: aviso rotundo de dos o tres palabras"
    )
    ui: Literal["calendario", "panel", "terminal", "chat"] = Field(
        default="panel", description="Solo en «interfaz»: qué tarjeta de pantalla se dibuja"
    )
    para_ti: list[str] = Field(
        default_factory=list,
        description="Solo en «cierre»: de 1 a 3 frases cortas de quien sí saca partido a la idea",
    )
    no_para_ti: list[str] = Field(
        default_factory=list,
        description="Solo en «cierre»: de 1 a 3 frases cortas de quien no lo necesita todavía",
    )
    url: str = Field(
        default="",
        description="Solo en «captura»: la dirección de la fuente (la del bloque <articulo>), tal cual",
    )
    clic: str = Field(
        default="",
        description="Solo en «captura»: texto visible de la página donde el cursor hace clic "
        "(un titular, un botón); si no aparece, el clic va al titular de la página",
    )
    marca: str = Field(
        default="",
        description="Solo en «captura»: texto de la página que se resalta con un marcador",
    )
    momento: str = Field(
        default="",
        description="Solo en «captura»: una o dos palabras seguidas, copiadas tal cual del texto de "
        "la escena, al decir las cuales el cursor hace clic",
    )
    barra: int = Field(
        default=0,
        ge=0,
        le=100,
        description="Solo en «cifra»: de 0 a 100, lo que llena la barra bajo el número "
        "(el porcentaje, o la proporción si no lo es); 0 sin barra",
    )
    texto: str = Field(description="Lo que dice la voz mientras se ve esta escena")


class TextoReel(BaseModel):
    titulo: str = Field(
        description="Título del reel: pregunta o afirmación corta que nombra la idea y engancha; "
        "es lo primero que dice la voz"
    )
    ganchos: list[str] = Field(
        default_factory=list,
        description="Tres ganchos distintos de apertura (pregunta, dato que sorprende, afirmación que "
        "rompe una creencia); el título es el mejor de los tres, copiado tal cual",
    )
    herramienta: str = Field(
        default="",
        description="Nombre de la skill o herramienta que se destaca («usando esta skill hacemos "
        "esto»), tal cual lo dice el guion; vacío si el reel no gira sobre ninguna",
    )
    publico: str = Field(
        default="",
        description="Lo fija el perfil, no el modelo: déjalo vacío",
    )
    escenas: list[Escena] = Field(
        default_factory=list,
        description="Escenas en orden; al unir sus textos se lee un único discurso continuo",
    )

    @property
    def fragmentos(self) -> list[str]:
        return [e.texto for e in self.escenas]


def texto_hablado(t: TextoReel) -> str:
    return " ".join(f.strip() for f in t.fragmentos)


def clave(palabra: str) -> str:
    """La palabra sin signos ni mayúsculas, para comparar el guion con lo que devuelve la voz."""
    return re.sub(r"[^\w]", "", palabra.lower())


def posicion(frase: str, texto: str, desde: int = 0) -> int | None:
    """Índice de la palabra de `texto` donde empieza `frase` (a partir de `desde`); None si no está."""
    buscadas = [c for c in map(clave, frase.split()) if c]
    palabras = [clave(p) for p in texto.split()]
    if not buscadas:
        return None
    for i in range(desde, len(palabras) - len(buscadas) + 1):
        if palabras[i : i + len(buscadas)] == buscadas:
            return i
    return None


def _largos(n: int, e: Escena) -> list[str]:
    campos = [("rotulo", e.rotulo), ("nota", e.nota), ("sello", e.sello)]
    if e.tipo != "cifra":
        campos.append(("titular", e.titular))
    campos += [("elemento", f) for f in (*e.para_ti, *e.no_para_ti)]
    for el in e.elementos:
        campos += [("elemento", el.texto), ("detalle", el.detalle), ("etiqueta", el.etiqueta)]
    return [
        f"Escena {n}: «{valor}» pasa de {LARGO[campo]} caracteres ({campo}); acórtalo."
        for campo, valor in campos
        if len(valor.replace("*", "")) > LARGO[campo]
    ]


def _revisar_captura_y_terminal(n: int, e: Escena, fuente: Fuente) -> list[str]:
    """Reglas de «captura», «terminal» y «cifra» y de los campos que solo llevan ellas."""
    problemas = []
    if e.tipo == "captura":
        url = e.url.strip()
        parsed = urlparse(url)
        if len(url) > LARGO_URL or parsed.scheme not in ("http", "https") or not parsed.netloc:
            problemas.append(
                f"Escena {n} (captura): «url» debe ser una dirección http(s) completa."
            )
        elif not _host_publico(url) or (fuente.url and not _host_publico(fuente.url)):
            log.warning("Captura rechazada: la dirección %s apunta a una red local o privada", url)
            problemas.append(
                f"Escena {n} (captura): «url» no puede apuntar a esta máquina ni a una red privada."
            )
        elif not fuente.url:
            problemas.append(f"Escena {n} (captura): la fuente no tiene dirección que capturar.")
        elif not _misma_url(url, fuente.url):
            problemas.append(
                f"Escena {n} (captura): «url» es la de la fuente ({fuente.url}), copiada tal cual."
            )
        for campo in ("clic", "marca"):
            valor = getattr(e, campo)
            if len(valor) > LARGO[campo]:
                problemas.append(
                    f"Escena {n}: «{valor}» pasa de {LARGO[campo]} caracteres ({campo})."
                )
    elif e.url or e.clic or e.marca or e.momento:
        problemas.append(
            f"Escena {n} ({e.tipo}): «url», «clic», «marca» y «momento» solo van en la captura."
        )
    if e.tipo == "terminal":
        for el in e.elementos:
            if len(el.texto) > LARGO_LINEA:
                problemas.append(
                    f"Escena {n} (terminal): «{el.texto}» pasa de {LARGO_LINEA} caracteres; "
                    "divide la orden en líneas más cortas."
                )
    if e.barra and e.tipo != "cifra":
        problemas.append(f"Escena {n} ({e.tipo}): «barra» solo va en la cifra.")
    return problemas


def _revisar_escena(n: int, e: Escena, estricto: bool, fuente: Fuente = SIN_FUENTE) -> list[str]:
    problemas = _largos(n, e) + _revisar_captura_y_terminal(n, e, fuente)
    if not e.texto.strip():
        problemas.append(f"Escena {n}: el texto hablado está vacío.")
    minimo, maximo = ELEMENTOS[e.tipo]
    if not minimo <= len(e.elementos) <= maximo:
        problemas.append(
            f"Escena {n} ({e.tipo}): lleva entre {minimo} y {maximo} elementos; tiene {len(e.elementos)}."
        )
    if e.tipo in ("titular", "lista", "nombres") and not e.titular.strip():
        problemas.append(f"Escena {n} ({e.tipo}): falta el titular.")
    if e.tipo == "cifra" and not 0 < len(e.titular.strip()) <= LARGO_CIFRA:
        problemas.append(
            f"Escena {n} (cifra): el titular es el número grande, de {LARGO_CIFRA} caracteres como mucho."
        )
    if e.tipo == "tarjetas" and any(not el.etiqueta.strip() for el in e.elementos):
        problemas.append(f"Escena {n} (tarjetas): cada tarjeta necesita su etiqueta.")
    if e.tipo == "cierre":
        for nombre, columna in (("para_ti", e.para_ti), ("no_para_ti", e.no_para_ti)):
            if not FILTRO[0] <= len(columna) <= FILTRO[1]:
                problemas.append(
                    f"Escena {n} (cierre): «{nombre}» lleva entre {FILTRO[0]} y {FILTRO[1]} "
                    f"frases; tiene {len(columna)}."
                )
    elif e.para_ti or e.no_para_ti:
        problemas.append(f"Escena {n} ({e.tipo}): «para_ti» y «no_para_ti» solo van en el cierre.")
    if (
        estricto
        and e.tipo == "captura"
        and e.momento.strip()
        and posicion(e.momento, e.texto) is None
    ):
        problemas.append(
            f"Escena {n} (captura): «{e.momento}» no aparece tal cual en el texto de la escena."
        )
    desde = 0
    # Sin el modo estricto no se exige: el montaje reparte por la escena lo que no encuentre.
    for el in e.elementos if estricto else []:
        pos = posicion(el.cuando, e.texto, desde)
        if pos is None:
            problemas.append(
                f"Escena {n}: «{el.cuando}» no aparece tal cual en el texto de la escena después "
                "del elemento anterior; copia una o dos palabras seguidas del texto, en su orden."
            )
        else:
            desde = pos + 1
    return problemas


def _revisar_destacados(t: TextoReel) -> list[str]:
    problemas = []
    herramienta = t.herramienta.strip()
    if len(herramienta) > LARGO["herramienta"]:
        problemas.append(f"La herramienta destacada pasa de {LARGO['herramienta']} caracteres.")
    elif herramienta and not (
        calidad_herramientas.nombradas(herramienta, herramientas_propias())
        or calidad_herramientas.nombradas(texto_hablado(t), [Herramienta(herramienta, "")])
    ):
        problemas.append(
            f"La herramienta «{herramienta}» debe ser una de las herramientas propias o decirse "
            "tal cual en el texto hablado."
        )
    if len(t.publico) > LARGO["publico"]:
        problemas.append(f"La etiqueta de público pasa de {LARGO['publico']} caracteres.")
    return problemas


def acotar(t: TextoReel) -> TextoReel:
    """Recorta los elementos que sobran en cada escena, en vez de perder el reel por uno de más."""
    escenas = [
        e.model_copy(update={"elementos": e.elementos[: ELEMENTOS[e.tipo][1]]}) for e in t.escenas
    ]
    return t.model_copy(update={"escenas": escenas})


def _revisar_variedad(tipos: list[str], fuente: Fuente) -> list[str]:
    problemas = []
    if tipos.count("lista") > LISTAS_MAX:
        problemas.append(
            f"Hay {tipos.count('lista')} escenas de «lista»; como mucho {LISTAS_MAX} por reel: "
            "cambia las demás por tarjetas, titular, terminal o captura."
        )
    if (fuente.url or fuente.codigo) and not {"captura", "terminal"} & set(tipos):
        problemas.append(
            "La fuente tiene "
            + ("dirección" if fuente.url else "código")
            + ": incluye al menos una escena «captura» (la página) o «terminal» (el código)."
        )
    return problemas


def revisar(t: TextoReel, estricto: bool = True, fuente: Fuente = SIN_FUENTE) -> list[str]:
    """Problemas comprobables del guion por escenas; vacío si cumple.

    Con `estricto` también se exige que cada elemento aparezca con palabras de su escena.
    `fuente` dice si el reel puede mostrar una captura (tiene URL) o un terminal (trae código)."""
    problemas: list[str] = []
    n_titulo = len(t.titulo.split())
    if not PALABRAS_TITULO[0] <= n_titulo <= PALABRAS_TITULO[1]:
        problemas.append(
            f"El título debe tener entre {PALABRAS_TITULO[0]} y {PALABRAS_TITULO[1]} palabras; "
            f"tiene {n_titulo}."
        )
    if len(t.ganchos) != GANCHOS or t.titulo.strip() not in [g.strip() for g in t.ganchos]:
        problemas.append(
            f"Escribe {GANCHOS} ganchos distintos y usa como título uno de ellos, copiado tal cual."
        )
    if not ESCENAS_MIN <= len(t.escenas) <= ESCENAS_MAX:
        problemas.append(
            f"Escribe entre {ESCENAS_MIN} y {ESCENAS_MAX} escenas; hay {len(t.escenas)}."
        )
    tipos = [e.tipo for e in t.escenas]
    if tipos[:1] != ["gancho"] or tipos.count("gancho") != 1:
        problemas.append("La primera escena, y solo ella, es de tipo «gancho».")
    elif t.escenas[0].texto.strip() != t.titulo.strip():
        problemas.append("El texto de la escena «gancho» es el título, copiado tal cual.")
    if tipos[-1:] != ["cierre"] or tipos.count("cierre") != 1:
        problemas.append("La última escena, y solo ella, es de tipo «cierre».")
    if "pasos" not in tipos:
        problemas.append("Falta el caso práctico: al menos una escena de tipo «pasos».")
    problemas += _revisar_variedad(tipos, fuente) + _revisar_destacados(t)
    if t.herramienta.strip() and "interfaz" not in tipos:
        problemas.append("Si destacas una herramienta, una escena «interfaz» tiene que mostrarla.")
    for n, e in enumerate(t.escenas, 1):
        problemas += _revisar_escena(n, e, estricto, fuente)
    palabras = len(texto_hablado(t).split())
    if not PALABRAS_MIN <= palabras <= PALABRAS_MAX:
        problemas.append(
            f"El texto debe tener entre {PALABRAS_MIN} y {PALABRAS_MAX} palabras; tiene {palabras}."
        )
    if re.search(
        rf"(?<=[\w./@—–-]){re.escape(WEB)}|{re.escape(WEB)}(?=[\w/@—–-])",
        texto_hablado(t).lower(),
    ):
        problemas.append(f"Escribe {WEB} solo, sin ruta, sin «www.» ni pegado a otras letras.")
    hablado = texto_hablado(t)
    dichas = restaurar([Palabra(p, 0.0, 0.0) for p in para_voz(hablado).split()])
    if len(dichas) != len(hablado.split()):
        problemas.append(
            "Hay palabras pegadas con rayas o signos que la voz separa: escribe cada término "
            f"({WEB}, los nombres propios) entre espacios, con la puntuación normal."
        )
    if t.escenas and WEB not in t.escenas[-1].texto.lower():
        problemas.append(f"La última escena debe invitar a la comunidad con {WEB}.")
    return problemas


def _con_url_de_la_fuente(t: TextoReel, fuente: Fuente) -> TextoReel:
    """Las capturas apuntan siempre a la dirección de la fuente, nunca a la que escribió el modelo."""
    if not fuente.url:
        return t
    escenas = [
        e.model_copy(update={"url": fuente.url}) if e.tipo == "captura" else e for e in t.escenas
    ]
    return t.model_copy(update={"escenas": escenas})


def _con_publico(t: TextoReel) -> TextoReel:
    """La etiqueta de público es fija por perfil: nunca la elige el modelo."""
    return t.model_copy(update={"publico": ficha_perfil.PUBLICO})


def _problemas(
    llm: ClienteLLM,
    modelo_revision: str,
    texto: TextoReel,
    hechos: list[str] | None,
    estricto: bool = True,
    fuente: Fuente = SIN_FUENTE,
) -> list[str]:
    """Reglas del texto, herramientas de Paulo bien explicadas y, si se dan los hechos, primera
    persona sin respaldo en lo que dirá la voz."""
    problemas = revisar(texto, estricto, fuente)
    problemas += calidad_herramientas.revisar(llm, modelo_revision, texto_hablado(texto))
    if hechos is not None:
        problemas += calidad_hechos.revisar(llm, modelo_revision, texto_hablado(texto), hechos)
    return problemas


def _paso(consejo: str) -> str:
    """El paso final: probar hoy, salvo que el consejo gire sobre algo que no se descarga."""
    sin_descarga = [
        h.nombre
        for h in calidad_herramientas.nombradas(consejo, herramientas_propias())
        if NO_DESCARGABLE in h.descripcion.lower()
    ]
    if not sin_descarga:
        return "UN paso concreto para probarlo hoy"
    nombres = " ni ".join(sin_descarga)
    return (
        "UN paso concreto para aplicar la idea en su propio trabajo, sin pedirle que instale ni "
        f"descargue {nombres}, que no se ofrece para descargar"
    )


def _bloque_consejo(consejo: str | None) -> str:
    """Con consejo, el reel lo enseña a él; sin consejo, elige una idea del carrusel."""
    if not consejo:
        return (
            "Escribe el guion hablado de un reel vertical de alrededor de un minuto que explique "
            "UNA sola idea del carrusel, la más fácil de entender para alguien que no sabe del "
            "tema. Deja fuera el resto aunque sea interesante: no hace falta cubrir el carrusel. "
        )
    limpio = " ".join(consejo.replace("<", " ").replace(">", " ").split())
    return (
        f"Consejo del día, el que enseña este reel:\n<consejo>\n{limpio}\n</consejo>\n\n"
        "Escribe el guion hablado de un reel vertical de alrededor de un minuto que parte de ese "
        "consejo y enseña solo eso. Estructura: en los primeros segundos, lo que se gana con el "
        "consejo (una cifra solo si la dice el guion); después, el consejo enseñado con claridad; "
        f"luego, {_paso(consejo)}. Sin saludos a mitad del vídeo y sin ejemplos genéricos de relleno: todo "
        "sirve para entender o aplicar el consejo. El guion y el carrusel solo dan contexto. "
    )


def _orden(consejo: str | None) -> str:
    if consejo:
        return (
            "Cómo explicarlo, en este orden: el gancho, con lo que se gana con el consejo; el "
            "consejo, dicho con palabras llanas, y por qué la mayoría no lo hace; UN caso "
            "práctico contado paso a paso que enseña a aplicarlo; "
            f"{_paso(consejo)}; "
        )
    return (
        "Cómo explicarlo, en este orden: el gancho; qué es, con tres o cuatro ejemplos concretos "
        "de lo que permite hacer; la idea o el criterio que hay que quedarse; UN caso práctico "
        "contado paso a paso, de principio a fin, que cualquiera pueda copiar; qué hacer ahora "
        "(una acción pequeña para esta semana); "
    )


def redactar_reel(
    llm: ClienteLLM,
    modelo: str,
    teleprompter: str,
    diapositivas: list[str],
    hechos: list[str] | None = None,
    modelo_revision: str | None = None,
    consejo: str | None = None,
    articulo: dict | None = None,
) -> TextoReel:
    """Elige la idea y escribe lo que dirá la voz; si incumple las reglas, reintenta con los motivos.

    `hechos` activa el revisor de primera persona (None lo omite; [] bloquea toda vivencia).
    `consejo` es el de la idea de la corrida: si llega, el reel se construye sobre él."""
    listado = "\n".join(f"{i}. {d}" for i, d in enumerate(diapositivas, 1))
    base = (
        f"{PERFIL}\n{bloque_estilo()}{calidad_hechos.bloque_prompt(hechos)}"
        f"{calidad_herramientas.bloque_prompt()}\nGuion del vídeo largo:\n{teleprompter}\n\n"
        f"Diapositivas del carrusel:\n{listado}\n{bloque_articulo(articulo)}\n\n"
        + _bloque_consejo(consejo)
        + f"Entre {PALABRAS_MIN} y {PALABRAS_MAX} palabras en total.\n\n"
        "Primero los ganchos: escribe tres distintos para abrir (una pregunta, un dato que "
        "sorprende, una afirmación que rompe una creencia), de 3 a 8 palabras cada uno, y quédate "
        "con el mejor como título, copiado tal cual. En los primeros tres segundos tiene que "
        "quedar claro de qué va y por qué le importa a quien lo oye. El guion arranca con ese "
        "gancho dicho en voz alta y, en la frase siguiente, explica con palabras llanas qué es "
        "eso antes de nada más.\n\n"
        + _orden(consejo)
        + "y el cierre corto y natural en dos frases: primero "
        "una pregunta que diga lo que gana quien sigue, que nombre los trucos, las guías y Claude "
        "(«¿Quieres más trucos y guías para usar Claude en tus desarrollos?»; no la acortes) y "
        f"luego la invitación: pásate por {WEB} y únete a nuestra comunidad en Discord (di "
        "«Discord» sin dar ningún enlace). Sin presumir de comunidad ni de actividad. El caso "
        "práctico va en segunda persona («tus clientes», «lo activas tú»): no lo cuentes como "
        "algo que haya hecho Paulo. Si el guion del vídeo nombra herramientas concretas con las "
        "que hacerlo, dilas en una frase justo antes del cierre; no añadas ninguna que no esté en "
        "el guion. La primera vez que uses un término técnico (worktree, merge, prompt...) "
        "explícalo en media frase. Si la noticia no es la idea, resúmela en una sola frase o "
        "déjala fuera.\n\n"
        f"El guion va partido en escenas, entre {ESCENAS_MIN} y {ESCENAS_MAX}. Es UN solo discurso "
        "con hilo: el texto de cada escena es el tramo que suena mientras se ve, y unidos se leen "
        "seguidos. Lo que se ve en cada escena resume lo que se dice en ella, con muy pocas "
        "palabras. Tipos de escena:\n"
        "- gancho: la primera; su texto es el título tal cual y nada más.\n"
        "- titular: rótulo y una frase grande; la nota es una segunda línea opcional. Sirve para "
        "presentar el caso práctico.\n"
        "- lista: rótulo, titular y de 2 a 4 elementos que se van marcando. Sirve para «qué es»; como "
        "mucho UNA por reel.\n"
        "- tarjetas: rótulo, titular y 2 tarjetas; en cada una el texto es una pregunta o un caso, "
        "el detalle la condición («Si puedes») y la etiqueta el veredicto en una palabra.\n"
        "- pasos: rótulo y de 1 a 3 pasos numerados (la numeración sigue de una escena de pasos a la "
        "siguiente); nota y sello opcionales. El caso práctico ocupa una o dos escenas de pasos.\n"
        "- cifra: rótulo, un número o palabra muy corta en grande (el titular), que se cuenta hasta él, "
        "y la nota debajo; «barra» (0 a 100) llena una barra bajo el número.\n"
        "- nombres: rótulo, titular y de 2 a 4 nombres propios (herramientas).\n"
        "- interfaz: rótulo, titular y de 2 a 4 filas (elementos) dentro de una tarjeta de pantalla; "
        "«ui» elige cuál: calendario (citas), panel (métricas), terminal (órdenes; la primera fila "
        "es la orden con la herramienta) o chat (mensajes). Úsala al menos una vez para que se vea "
        "la herramienta trabajando.\n"
        "- captura: una captura real de la página de la fuente en un marco de navegador, con el "
        "cursor que hace clic. Rellena «url» (la del bloque <articulo>, tal cual), «clic» (texto "
        "visible donde pulsa), «marca» (texto que se resalta) y «momento» (palabras del texto de "
        "la escena al decir las cuales hace clic). Sin elementos. Úsala si la fuente tiene dirección.\n"
        "- terminal: de 1 a 5 líneas (elementos) que se escriben solas con color de sintaxis; las "
        "órdenes empiezan por «$ », las demás son salida o comentario («# ...»); máximo "
        f"{LARGO_LINEA} caracteres por línea. Úsala si la fuente trae código u órdenes.\n"
        "- cierre: la última; el texto es la invitación y lleva además «para_ti» y «no_para_ti», "
        "de 1 a 3 frases cortas cada una (quién saca partido a la idea y quién no lo necesita "
        "todavía), sin tono de reproche.\n"
        "En cada elemento, «cuando» son una o dos palabras seguidas copiadas tal cual del texto de "
        "su escena: el elemento aparece al decirlas, así que van en el mismo orden que los "
        "elementos. Rodea con asteriscos la palabra clave de cada titular. Cada escena debe "
        "sostener una sola idea de unos 3 a 4 segundos de voz.\n"
        "Si el reel enseña a usar una skill o herramienta concreta, rellena «herramienta» con su "
        "nombre tal cual lo dice el guion («usando esta skill hacemos esto»); si no, déjalo vacío. "
        "Deja «publico» vacío: lo pone el perfil.\n\n"
        "Ritmo para la voz: escribe como se habla, no como se escribe. Frases cortas, de 6 a 15 "
        "palabras, una idea por frase, con algún punto y aparte que deje respirar; alterna alguna "
        "frase muy corta («Pasa más de lo que crees.») con otras más largas. El ritmo lo marcan "
        "los puntos, las comas y las preguntas retóricas: la voz no entiende etiquetas de pausa ni "
        "indicaciones, así que no las escribas. Evita las frases largas con muchas subordinadas.\n\n"
        "Escribe siempre «agentes», sin mezclar con anglicismos sueltos. En este reel háblale al "
        "espectador en singular («revisa», «pásate», «si quieres»). Tono "
        "de Paulo hablando, sin muletillas de improvisación, solo lo que dice el guion: no "
        "inventes datos ni cifras. Sin emojis ni indicaciones escénicas: es texto para leer en "
        "voz alta." + instruccion_caso_practico(articulo)
    )
    revisor = modelo_revision or modelo
    texto = _con_publico(llm.estructurado(base, TextoReel, modelo, max_tokens=4000))
    fuente = fuente_de(articulo)
    problemas = _problemas(llm, revisor, texto, hechos, fuente=fuente)
    if not problemas:
        return _con_url_de_la_fuente(texto, fuente)
    if problemas:
        log.warning("Texto del reel con problemas, se reintenta: %s", problemas)
        texto = llm.estructurado(
            base
            + "\n\nLa versión anterior incumplía esto, corrígelo:\n- "
            + "\n- ".join(problemas),
            TextoReel,
            modelo,
            max_tokens=4000,
        )
        # Tras el reintento se arregla lo que tiene arreglo y solo tumba el reel lo que no lo tiene.
        texto = acotar(_con_publico(texto))
        finales = _problemas(llm, revisor, texto, hechos, False, fuente)
        if finales:
            log.warning("Texto del reel rechazado tras reintentar: %s", finales)
        exigir("El texto del reel", finales)
    return _con_url_de_la_fuente(texto, fuente)
