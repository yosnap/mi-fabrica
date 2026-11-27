"""Estación de carrusel: condensa el guion en diapositivas (texto) y comprueba que caben y se leen.

El renderizado a imagen vive en `fabrica.produccion.carrusel_png`.
"""

import logging
from typing import Literal

from pydantic import BaseModel, Field

from fabrica.calidad import hechos as calidad_hechos
from fabrica.calidad import herramientas as calidad_herramientas
from fabrica.calidad.exigencia import exigir
from fabrica.estaciones.articulo import bloque_articulo, instruccion_caso_practico
from fabrica.llm.clientes import ClienteLLM
from fabrica.marca import WEB
from fabrica.perfil import PERFIL

log = logging.getLogger("fabrica.carrusel")

DIAPOSITIVAS_MIN = 6
DIAPOSITIVAS_MAX = 9
ANTETITULO_MAX = 28
TITULO_MAX = 40
ACENTO_MAX = 32
PUNTO_MAX = 90
PUNTOS_MAX = 3
TEXTO_MAX = 170
VISUAL_LINEAS_MAX = 5
VISUAL_LINEA_MAX = 46
VISUAL_ETIQUETA_MAX = 24
CHAT_LINEAS_MAX = 4  # con 5 burbujas no cabe en la diapositiva
MISMO_VISUAL_MAX = 2  # más diapositivas con la misma plantilla hacen el carrusel monótono
APOYO_PORTADA_MAX = 90
CIFRA_MAX = 10  # el dato grande («200.000», «3 pasos») debe caber en una línea


class Visual(BaseModel):
    """Gráfico que ilustra la idea de la diapositiva y ocupa su mitad inferior."""

    tipo: Literal["codigo", "chat", "antes_despues", "cifra", "lista", "pasos"] = Field(
        description="codigo: ventana de editor con reglas, comandos o texto de un fichero; chat: conversación "
        "corta (línea 1 la persona, línea 2 la IA, y así); antes_despues: exactamente 2 líneas (lo malo y lo "
        "bueno); cifra: línea 1 un número o dato corto y línea 2 lo que significa; lista: ideas o ejemplos "
        "sueltos, cada uno con su visto; pasos: un procedimiento en orden, numerado (cada línea puede "
        "empezar por quién lo hace en mayúsculas, «AGENTE: redacta el correo»)"
    )
    etiqueta: str = Field(
        default="",
        description=f"Nombre del fichero (codigo) o título de la tarjeta, máximo {VISUAL_ETIQUETA_MAX} caracteres",
    )
    lineas: list[str] = Field(
        description=f"Hasta {VISUAL_LINEAS_MAX} líneas de máximo {VISUAL_LINEA_MAX} caracteres, "
        "con datos que salgan del guion y nada inventado"
    )


class Diapositiva(BaseModel):
    antetitulo: str = Field(
        default="",
        description=f"Etiqueta corta sobre el título, máximo {ANTETITULO_MAX} caracteres",
    )
    titulo: str = Field(description=f"Primera línea del titular, máximo {TITULO_MAX} caracteres")
    acento: str = Field(
        default="",
        description=f"Segunda línea del titular, la que se resalta de color, máximo {ACENTO_MAX} caracteres",
    )
    puntos: list[str] = Field(
        default_factory=list,
        description=f"Hasta {PUNTOS_MAX} pasos concretos y accionables, máximo {PUNTO_MAX} caracteres cada uno",
    )
    texto: str = Field(
        default="", description=f"Solo si no hay puntos; máximo {TEXTO_MAX} caracteres"
    )

    visual: Visual | None = Field(
        default=None,
        description="Gráfico que ilustra la idea; las diapositivas interiores lo llevan",
    )

    def visual_dibujado(self) -> Visual | None:
        """Visual que se pinta: el que pidió el modelo o, si no hay, los pasos o el texto."""
        if self.visual and self.visual.lineas:
            return self.visual
        if self.puntos:
            return Visual(tipo="pasos" if len(self.puntos) > 1 else "lista", lineas=self.puntos)
        return Visual(tipo="lista", lineas=[self.texto]) if self.texto else None

    def resumen(self) -> str:
        """Todo el texto de la diapositiva en una línea, para alt y para otras estaciones."""
        partes = [f"{self.titulo} {self.acento}".strip(), *self.puntos, self.texto]
        return ". ".join(p for p in partes if p)


class Carrusel(BaseModel):
    diapositivas: list[Diapositiva]
    pie_de_post: str = Field(description="Texto que acompaña al carrusel en la red social")


def _problemas_visual(i: int, v: Visual) -> list[str]:
    problemas: list[str] = []
    if not v.lineas or len(v.lineas) > VISUAL_LINEAS_MAX:
        problemas.append(f"Diapositiva {i}: el visual lleva de 1 a {VISUAL_LINEAS_MAX} líneas.")
    if any(len(x) > VISUAL_LINEA_MAX for x in v.lineas):
        problemas.append(
            f"Diapositiva {i}: las líneas del visual no pasan de {VISUAL_LINEA_MAX} caracteres."
        )
    if len(v.etiqueta) > VISUAL_ETIQUETA_MAX:
        problemas.append(
            f"Diapositiva {i}: la etiqueta del visual no pasa de {VISUAL_ETIQUETA_MAX} caracteres."
        )
    if v.tipo == "chat" and len(v.lineas) > CHAT_LINEAS_MAX:
        problemas.append(f"Diapositiva {i}: el chat lleva como mucho {CHAT_LINEAS_MAX} líneas.")
    if v.tipo == "antes_despues" and len(v.lineas) != 2:
        problemas.append(f"Diapositiva {i}: antes_despues lleva exactamente 2 líneas.")
    if v.tipo == "cifra":
        if len(v.lineas) != 2:
            problemas.append(f"Diapositiva {i}: cifra lleva 2 líneas (el dato y su significado).")
        elif len(v.lineas[0]) > CIFRA_MAX:
            problemas.append(
                f"Diapositiva {i}: el dato de la cifra no pasa de {CIFRA_MAX} caracteres."
            )
    return problemas


def monotonia(c: Carrusel) -> list[str]:
    """Aviso si demasiadas diapositivas repiten la misma plantilla de visual."""
    # Solo las interiores llevan visual, y cuenta lo que se pinta, también los pasos de respaldo.
    dibujados = [d.visual_dibujado() for d in c.diapositivas[1:-1]]
    tipos = [v.tipo for v in dibujados if v]
    repetidos = sorted(t for t in set(tipos) if tipos.count(t) > MISMO_VISUAL_MAX)
    return [
        f"El visual «{t}» se repite en {tipos.count(t)} diapositivas; como mucho "
        f"{MISMO_VISUAL_MAX} con la misma plantilla: varía los tipos."
        for t in repetidos
    ]


# Tras el reintento, un texto algo más largo no tumba el carrusel: el dibujo baja el tamaño de
# letra hasta que cabe y, si no cabe, simplifica la diapositiva.
HOLGURA = 1.35


def revisar(c: Carrusel, holgura: float = 1.0) -> list[str]:
    """Problemas comprobables del carrusel; vacío si cumple.

    `holgura` multiplica los límites de longitud de los pasos, el texto y la frase de apoyo. No
    toca los de cantidad ni los del titular: un titular largo obligaría a quitar lo demás.
    """
    problemas: list[str] = []
    n = len(c.diapositivas)
    if not DIAPOSITIVAS_MIN <= n <= DIAPOSITIVAS_MAX:
        problemas.append(
            f"Debe tener entre {DIAPOSITIVAS_MIN} y {DIAPOSITIVAS_MAX} diapositivas; tiene {n}."
        )
    for i, d in enumerate(c.diapositivas, 1):
        for nombre, valor, maximo in (
            ("antetítulo", d.antetitulo, ANTETITULO_MAX),
            ("título", d.titulo, TITULO_MAX),
            ("acento", d.acento, ACENTO_MAX),
        ):
            if len(valor) > maximo:
                problemas.append(
                    f"Diapositiva {i}: el {nombre} tiene {len(valor)} caracteres (máx. {maximo})."
                )
        if len(d.puntos) > PUNTOS_MAX or any(len(x) > PUNTO_MAX * holgura for x in d.puntos):
            problemas.append(
                f"Diapositiva {i}: como mucho {PUNTOS_MAX} puntos de {PUNTO_MAX} caracteres."
            )
        if d.puntos and d.texto:
            problemas.append(
                f"Diapositiva {i}: usa puntos o texto, no los dos a la vez (el texto no se vería)."
            )
        if d.visual:
            problemas += _problemas_visual(i, d.visual)
        if len(d.texto) > TEXTO_MAX * holgura:
            problemas.append(
                f"Diapositiva {i}: el texto tiene {len(d.texto)} caracteres (máx. {TEXTO_MAX})."
            )
    if c.diapositivas and len(c.diapositivas[0].texto) > APOYO_PORTADA_MAX * holgura:
        problemas.append(f"Portada: la frase de apoyo no pasa de {APOYO_PORTADA_MAX} caracteres.")
    if c.diapositivas and WEB not in c.diapositivas[-1].resumen().lower():
        problemas.append(f"La última diapositiva debe invitar a la comunidad con {WEB}.")
    return problemas


def _sin_visuales_invalidos(c: Carrusel) -> Carrusel:
    """Un visual mal formado se quita (se dibujan los pasos de respaldo) en vez de tumbar el carrusel."""
    return c.model_copy(
        update={
            "diapositivas": [
                d.model_copy(update={"visual": None})
                if d.visual and _problemas_visual(i, d.visual)
                else d
                for i, d in enumerate(c.diapositivas, 1)
            ]
        }
    )


def _acotar(c: Carrusel) -> Carrusel:
    """Si sobran diapositivas, quita las de en medio y conserva el gancho y la invitación final."""
    if len(c.diapositivas) <= DIAPOSITIVAS_MAX:
        return c
    return c.model_copy(
        update={"diapositivas": [*c.diapositivas[: DIAPOSITIVAS_MAX - 1], c.diapositivas[-1]]}
    )


def texto_visible(c: Carrusel) -> str:
    """Todo lo que el carrusel afirma, una frase por línea: titulares, pasos, gráficos y pie de post."""
    lineas: list[str] = []
    for d in c.diapositivas:
        lineas += [f"{d.titulo} {d.acento}".strip(), *d.puntos, d.texto]
        if d.visual:
            lineas += d.visual.lineas
    lineas.append(c.pie_de_post)
    return "\n".join(x for x in lineas if x)


def _problemas_totales(
    llm: ClienteLLM,
    modelo_revision: str,
    c: Carrusel,
    hechos: list[str] | None,
    holgura: float = 1.0,
) -> list[str]:
    problemas = revisar(c, holgura)
    problemas += calidad_herramientas.revisar(llm, modelo_revision, texto_visible(c))
    if hechos is not None:
        problemas += calidad_hechos.revisar(llm, modelo_revision, texto_visible(c), hechos)
    return problemas


def redactar_carrusel(
    llm: ClienteLLM,
    modelo: str,
    teleprompter: str,
    hechos: list[str] | None = None,
    modelo_revision: str | None = None,
    articulo: dict | None = None,
) -> Carrusel:
    """Resume el guion en un carrusel; si incumple las reglas, lo reintenta una vez con los motivos.

    `hechos` activa el revisor de primera persona (None lo omite; [] bloquea toda vivencia)."""
    base = (
        f"{PERFIL}{calidad_hechos.bloque_prompt(hechos)}{calidad_herramientas.bloque_prompt()}"
        f"\nGuion del vídeo largo:\n{teleprompter}\n{bloque_articulo(articulo)}\n\n"
        f"Convierte el guion en un carrusel de {DIAPOSITIVAS_MIN} a {DIAPOSITIVAS_MAX} diapositivas "
        "para redes. La primera es el gancho (una promesa concreta, no un título genérico). Cada "
        "una defiende una sola idea. La última invita a la comunidad con "
        f"{WEB}. Mismo tono de Paulo, tuteo en singular («revisa», «tu agente», nunca «revisad» ni «vuestro»), sin promesas exageradas, solo lo que dice el "
        "guion.\n\nFormato de cada diapositiva, pensado para leerse en un segundo: "
        f"un antetítulo en mayúsculas de máximo {ANTETITULO_MAX} caracteres (p. ej. «QUE NO SE TE "
        f"ACABE»), un título de máximo {TITULO_MAX} y un acento de máximo {ACENTO_MAX} que completa "
        f"la frase («Gasta menos» + «en cada mensaje»), y como mucho {PUNTOS_MAX} puntos concretos "
        f"(qué hacer exactamente) de máximo {PUNTO_MAX} caracteres, sin párrafos. La portada y la "
        "última no llevan puntos; la portada lleva en `texto` una frase de apoyo de máximo "
        f"{APOYO_PORTADA_MAX} caracteres que diga qué se lleva quien deslice. Añade también el pie "
        "de post, que termine pidiendo comentar con una palabra o frase, no solo emojis.\n\n"
        "Visual: las diapositivas interiores (ni la portada ni la última) llevan además un `visual` "
        "que ilustra lo que se cuenta y ocupa media diapositiva. Elige el tipo que mejor lo enseñe: "
        "codigo (ventana de editor con las reglas, comandos o texto exacto de un fichero, etiqueta = "
        "su nombre, p. ej. CLAUDE.md), chat (la conversación persona/IA que pasa), antes_despues (2 "
        "líneas: lo que se hace mal y lo que se hace bien), cifra (un número o dato del guion y qué "
        "significa), lista (ideas o ejemplos sueltos) o pasos (un procedimiento en orden; si lo "
        "hacen personas distintas, empieza cada línea por quién en mayúsculas: «AGENTE: redacta el "
        "correo», «TÚ: lo revisas»). Varía: cada diapositiva con una plantilla distinta si puedes, "
        f"y nunca más de {MISMO_VISUAL_MAX} con el mismo tipo. Incluye un caso práctico contado por "
        "pasos. Solo con datos que salgan del guion, nada inventado, y no repitas literalmente el "
        "titular." + instruccion_caso_practico(articulo)
    )
    revisor = modelo_revision or modelo
    carrusel = llm.estructurado(base, Carrusel, modelo, max_tokens=4000)
    problemas = _problemas_totales(llm, revisor, carrusel, hechos)
    monotono = monotonia(carrusel)
    if problemas or monotono:
        log.warning("Carrusel con problemas, se reintenta: %s", problemas + monotono)
        segundo = llm.estructurado(
            base
            + "\n\nLa versión anterior incumplía esto, corrígelo:\n- "
            + "\n- ".join(problemas + monotono),
            Carrusel,
            modelo,
            max_tokens=4000,
        )
        segundo = _sin_visuales_invalidos(_acotar(segundo))
        pendientes = _problemas_totales(llm, revisor, segundo, hechos, HOLGURA)
        if pendientes and not problemas:
            # El primero solo era monótono: mejor repetitivo que perderlo por un reintento peor.
            log.warning("El reintento por monotonía salió peor; se conserva el primero")
            return carrusel
        solo_largo = problemas == revisar(carrusel)  # sin problemas de hechos ni de herramientas
        if pendientes and solo_largo and not revisar(carrusel, HOLGURA):
            # El primero solo se pasaba un poco de largo: se pinta igual, con la letra más pequeña.
            log.warning("El reintento salió peor; se conserva el primero, que cabe con holgura")
            return carrusel
        exigir("El carrusel", pendientes)
        carrusel = segundo
    return carrusel
