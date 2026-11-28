"""Une el generador de ideas con los ajustes, la base y Telegram. Lo usa el CLI."""

import logging

from fabrica.calidad import hechos as calidad_hechos
from fabrica.canales.bots import bot_para_avisos
from fabrica.canales.telegram import ErrorTelegram, Telegram
from fabrica.fuentes import blog, cerebro
from fabrica.ideas import repositorio as repo
from fabrica.ideas import temas
from fabrica.ideas.catalogo import elementos
from fabrica.ideas.generar import IdeaPropuesta, generar
from fabrica.ideas.repositorio import ArticuloYaUsado, PiezaRef
from fabrica.llm.clientes import crear_cliente
from fabrica.perfiles import ficha
from fabrica.senales import repositorio as senales_repo
from fabrica.senales.modelos import SenalRef
from fabrica.settings import Settings, modelo_para

log = logging.getLogger("fabrica.ideas")


CAMPO_MAX = 600  # los textos libres del modelo no pueden empujar las fuentes fuera del mensaje


def _recorte(texto: str) -> str:
    return texto if len(texto) <= CAMPO_MAX else texto[: CAMPO_MAX - 1] + "…"


def texto_idea(
    posicion: int,
    idea: IdeaPropuesta,
    piezas: dict[int, PiezaRef],
    total: int | None = None,
    senales: dict[int, SenalRef] | None = None,
    articulo_url: str | None = None,
) -> str:
    fuentes = "\n".join(
        f"· {piezas[i].autor}: {piezas[i].titulo[:90]}\n  {piezas[i].url}"
        for i in idea.piezas
        if i in piezas
    )
    publico = "\n".join(
        f"· {senales[i].tipo}: {senales[i].tema[:90]}\n  {senales[i].url}"
        for i in idea.senales
        if senales and i in senales
    )
    origen = f"Artículo de partida:\n  {articulo_url}\n\n" if articulo_url else ""
    cabecera = f"Idea {posicion}" + (f" de {total}" if total else "") + f" · {idea.puntuacion}/10"
    return (
        f"{cabecera}\n{idea.titulo}\n\n"
        f"Consejo: {_recorte(idea.consejo)}\n\n"
        f"Gancho: {_recorte(idea.gancho)}\n\n"
        f"Por qué funciona: {_recorte(idea.por_que_funciona)}\n\n"
        f"Cómo encaja contigo: {_recorte(idea.encaje)}\n\n"
        f"Qué se ofrece: {idea.oferta}\n\n"
        f"{origen}"
        + (f"Inspiración (competencia):\n{fuentes}" if fuentes else "")
        + (f"\n\nLo que pide tu público:\n{publico}" if publico else "")
    )


def _bot(a: Settings) -> Telegram | None:
    return bot_para_avisos(ficha.activo())


def generar_ideas(a: Settings, articulo_url: str | None = None) -> str:
    """Genera enfoques desde un artículo del blog, guarda el mejor y lo manda a Telegram con botones.

    Parte del artículo más reciente que el perfil no ha usado, o del indicado en `articulo_url`.
    Si no hay web, ni artículos, ni el artículo se lee, falla (ValueError) antes de llamar a un modelo."""
    perfil_actual = ficha.cargar()
    with blog.crear_cliente() as http:
        articulo = blog.elegir(perfil_actual.web, repo.articulos_usados(), http, articulo_url)
    consulta_cerebro = cerebro.consultar(
        articulo.titulo, getattr(perfil_actual, "cerebro", None), a
    )
    piezas = repo.piezas_candidatas()
    _, llm = crear_cliente(a)
    senales = senales_repo.recientes()
    linea = temas.elementos()
    ideas = generar(
        llm,
        modelo_para("razonamiento", a),
        articulo,
        elementos(),
        repo.titulos_recientes(),
        senales,
        linea,
        calidad_hechos.elementos(),
        piezas,
        notas_cerebro=consulta_cerebro.notas,
    )
    nota_cerebro = f" ({consulta_cerebro.aviso})" if consulta_cerebro.aviso else ""
    if not ideas:
        return (
            f"El modelo no propuso ninguna idea que cumpla las reglas (artículo {articulo.url}, "
            f"catálogo y primera persona); el artículo sigue sin usar{nota_cerebro}"
        )
    # Se piden varios enfoques, pero solo se guarda el mejor: `generar` los devuelve ordenados por
    # la puntuación del modelo y los demás se descartan.
    ideas = ideas[:1]
    por_id = {p.id: p for p in piezas}
    senales_por_id = {s.id: s for s in senales}
    bot = _bot(a)
    sin_enviar = 0
    for posicion, idea in enumerate(ideas, start=1):
        en_linea = "; ".join(_sin_repetir(linea[i].split(":")[0] for i in idea.temas))
        try:
            idea_id = repo.guardar(
                idea.titulo,
                idea.gancho,
                idea.por_que_funciona,
                idea.encaje + (f" En la línea de la comunidad: {en_linea}." if en_linea else ""),
                idea.oferta,
                idea.puntuacion,
                idea.piezas,
                idea.senales,
                idea.consejo,
                (articulo.url, articulo.titulo, articulo.texto),
                articulo_url is not None,
            )
        except ArticuloYaUsado as e:
            return f"{e}; no se guarda ninguna idea"
        if bot is None:
            continue
        try:
            bot.enviar_idea(
                idea_id,
                texto_idea(posicion, idea, por_id, len(ideas), senales_por_id, articulo.url),
            )
        except ErrorTelegram as e:
            sin_enviar += 1
            log.warning("No se pudo enviar la idea %s: %s", idea_id, e)
    resumen = f"{len(ideas)} ideas propuestas"
    if sin_enviar:
        resumen += f"; {sin_enviar} sin enviar a Telegram (`fabrica ideas listar`)"
    if nota_cerebro:
        resumen += nota_cerebro
    return resumen


def _sin_repetir(temas) -> list[str]:
    """Quita los temas repetidos con otra grafía («Skills y skill packs» y «Skills & Skill Packs»)."""
    vistos: set[str] = set()
    unicos: list[str] = []
    for tema in temas:
        clave = "".join(c for c in tema.lower().replace("&", "y") if c.isalnum())
        if clave and clave not in vistos:
            vistos.add(clave)
            unicos.append(tema.strip())
    return unicos
