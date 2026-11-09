"""Une las fuentes con los ajustes y avisa por Telegram. Lo usan el CLI y los flujos programados."""

import logging

from fabrica.canales.telegram import ErrorTelegram, Telegram
from fabrica.llm.clientes import crear_cliente
from fabrica.settings import Settings, modelo_para
from fabrica.vigilancia.descubrir import Buscar, descubrir
from fabrica.vigilancia.modelos import Candidato
from fabrica.vigilancia.reddit import Reddit
from fabrica.vigilancia.tiktok import TikTok
from fabrica.vigilancia.vigilar import Obtener, ResultadoVigilancia, vigilar
from fabrica.vigilancia.youtube import YouTube

log = logging.getLogger("fabrica.competencia")


def _bot(a: Settings) -> Telegram | None:
    if not a.telegram_bot_token or a.telegram_chat_id is None:
        return None
    return Telegram(a.telegram_bot_token, a.telegram_chat_id)


def fuentes_busqueda(a: Settings) -> dict[str, Buscar]:
    """Búsquedas de candidatos por plataforma. YouTube solo con clave; Reddit solo si está activo."""
    fuentes: dict[str, Buscar] = {}
    if a.reddit_activo:
        fuentes["reddit"] = Reddit().buscar_subreddits
    if a.youtube_api_key:
        fuentes["youtube"] = YouTube(a.youtube_api_key).buscar_canales
    return fuentes


def fuentes_piezas(a: Settings) -> dict[str, Obtener]:
    fuentes: dict[str, Obtener] = {}
    if a.reddit_activo:
        fuentes["reddit"] = Reddit().piezas_recientes
    if a.youtube_api_key:
        fuentes["youtube"] = YouTube(a.youtube_api_key).piezas_recientes
    if a.tiktok_activo:
        fuentes["tiktok"] = TikTok().piezas_recientes
    return fuentes


def _texto_candidato(c: Candidato, motivo: str) -> str:
    seguidores = f"{c.seguidores:,}".replace(",", ".") if c.seguidores else "?"
    return (
        f"Competidor propuesto en {c.plataforma}: {c.nombre}\n"
        f"{c.url}\nSeguidores: {seguidores}\n\n{motivo}\n\n¿Lo vigilo?"
    )


def proponer_competidores(a: Settings) -> str:
    """Descubre candidatos nuevos y los manda a Telegram con botones. Devuelve un resumen."""
    _, llm = crear_cliente(a)
    propuestos, fallos = descubrir(llm, modelo_para("razonamiento", a), fuentes_busqueda(a))
    bot = _bot(a)
    sin_enviar = 0
    if bot is not None:
        for competidor_id, c, motivo in propuestos:
            try:
                bot.enviar_competidor(competidor_id, _texto_candidato(c, motivo))
            except ErrorTelegram as e:
                sin_enviar += 1
                log.warning("No se pudo enviar el competidor %s: %s", competidor_id, e)
    partes = [f"{len(propuestos)} competidores propuestos"]
    if sin_enviar:
        partes.append(
            f"{sin_enviar} sin enviar a Telegram (siguen propuestos: `fabrica competencia listar`)"
        )
    if not a.youtube_api_key:
        partes.append("YouTube omitido: falta YOUTUBE_API_KEY")
    partes += [f"fallo: {f}" for f in fallos]
    return "; ".join(partes)


ENCABEZADO_FALLOS = "Fallos:"


def resumen_vigilancia(res: ResultadoVigilancia) -> str:
    texto = f"Vigilancia: {res.competidores} competidores, {res.piezas} piezas guardadas"
    if res.fallos:
        texto += f"\n{ENCABEZADO_FALLOS}\n" + "\n".join(f"- {f}" for f in res.fallos)
    return texto


def vigilar_competidores(a: Settings) -> ResultadoVigilancia:
    return vigilar(fuentes_piezas(a))


def anadir_tiktok(usuario: str) -> str:
    """Da de alta una cuenta de TikTok como competidor ya aprobado (la elige Paulo, no hay que preguntar)."""
    from fabrica.vigilancia import repositorio

    candidato = TikTok().candidato(usuario)
    competidor_id = repositorio.proponer(candidato, "añadido a mano por Paulo")
    if competidor_id is None:
        return f"{candidato.nombre} ya estaba en la lista (puede estar descartado: `fabrica competencia listar`)"
    repositorio.decidir(competidor_id, "aprobado")
    return f"{candidato.nombre} añadido y aprobado (id {competidor_id})"
