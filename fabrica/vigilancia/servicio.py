"""Une las fuentes con los ajustes y avisa por Telegram. Lo usan el CLI y los flujos programados."""

import logging
from datetime import UTC, datetime
from statistics import median

from fabrica.busqueda.brave import BuscadorBrave
from fabrica.canales.telegram import ErrorTelegram, Telegram
from fabrica.llm.clientes import crear_cliente
from fabrica.settings import Settings, modelo_para
from fabrica.vigilancia.cuentas_web import CuentasWeb
from fabrica.vigilancia.descubrir import Buscar, descubrir
from fabrica.vigilancia.enlaces import tiktok_enlazados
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
    """Búsquedas de candidatos por plataforma. YouTube y las redes (por búsqueda web) solo con clave; Reddit solo si está activo."""
    fuentes: dict[str, Buscar] = {}
    if a.reddit_activo:
        fuentes["reddit"] = Reddit().buscar_subreddits
    if a.youtube_api_key:
        fuentes["youtube"] = YouTube(a.youtube_api_key).buscar_canales
    if a.brave_api_key:
        cuentas = CuentasWeb(
            BuscadorBrave(a.brave_api_key),
            TikTok().piezas_recientes if a.tiktok_activo else None,
        )
        for red in ("tiktok", "x", "instagram"):
            if red != "tiktok" or a.tiktok_activo:
                fuentes[red] = cuentas.buscar(red)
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


def proponer_tiktok_enlazados(a: Settings) -> str:
    """Propone las cuentas de TikTok que enlazan los canales de YouTube vigilados (a Telegram para aprobar)."""
    from fabrica.vigilancia import repositorio

    if not a.tiktok_activo or not a.youtube_api_key:
        return "TikTok por enlaces omitido: falta YOUTUBE_API_KEY o está desactivado"
    canales = [c for c in repositorio.por_estado("aprobado") if c.plataforma == "youtube"]
    nuevas, fallos = tiktok_enlazados(
        canales,
        YouTube(a.youtube_api_key).textos_de_canal,
        TikTok().piezas_recientes,
        repositorio.conocidos("tiktok"),
    )
    bot = _bot(a)
    propuestas = sin_enviar = 0
    for candidato, motivo in nuevas:
        competidor_id = repositorio.proponer(candidato, motivo)
        if competidor_id is None:
            continue
        propuestas += 1
        if bot is None:
            continue
        try:
            bot.enviar_competidor(competidor_id, _texto_candidato(candidato, motivo))
        except ErrorTelegram as e:
            sin_enviar += 1
            log.warning("No se pudo enviar el competidor %s: %s", competidor_id, e)
    partes = [f"{propuestas} cuentas de TikTok propuestas desde los enlaces de YouTube"]
    if sin_enviar:
        partes.append(f"{sin_enviar} sin enviar a Telegram (siguen propuestas)")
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


MIN_PIEZAS_PARA_JUZGAR = 3
DIAS_SIN_PUBLICAR = 60
FRACCION_DE_LA_MEDIANA = 0.25


def cuentas_flojas(filas: list, hoy: datetime) -> list[tuple[str, str]]:
    """Cuentas aprobadas que ya no merecen la vigilancia, con el motivo.

    Se compara cada una con la mediana de su plataforma (media de vistas) y se mira cuándo publicó por
    última vez. Las que aún no tienen piezas suficientes no se juzgan.
    """
    medias: dict[str, list[float]] = {}
    for _, plataforma, _, n, media, _ in filas:
        if n >= MIN_PIEZAS_PARA_JUZGAR and media is not None:
            medias.setdefault(plataforma, []).append(media)
    medianas = {p: median(v) for p, v in medias.items()}
    flojas: list[tuple[str, str]] = []
    for _, plataforma, nombre, n, media, ultima in filas:
        if n < MIN_PIEZAS_PARA_JUZGAR:
            continue
        if ultima is not None and (hoy - ultima).days > DIAS_SIN_PUBLICAR:
            flojas.append((nombre, f"lleva {(hoy - ultima).days} días sin publicar"))
        elif (
            media is not None
            and len(medias.get(plataforma, [])) >= 3
            and media < medianas[plataforma] * FRACCION_DE_LA_MEDIANA
        ):
            flojas.append(
                (
                    nombre,
                    f"media de {f'{round(media):,}'.replace(',', '.')} vistas, muy por debajo del resto",
                )
            )
    return flojas


def revisar_competidores(a: Settings) -> str:
    """Actualiza la lista: busca cuentas nuevas (a Telegram para aprobar) y avisa de las que flojean.

    No quita ninguna cuenta sola: dejar de vigilar una es decisión de Paulo (`fabrica competencia dejar`).
    """
    from fabrica.vigilancia import repositorio

    partes = [proponer_competidores(a), proponer_tiktok_enlazados(a)]
    flojas = cuentas_flojas(repositorio.rendimiento(), datetime.now(UTC))
    if flojas:
        lineas = "\n".join(f"- {n}: {m}" for n, m in flojas)
        aviso = (
            f"Cuentas que flojean (puedes dejarlas con `fabrica competencia dejar <id>`):\n{lineas}"
        )
        partes.append(aviso)
        bot = _bot(a)
        if bot is not None:
            try:
                bot.enviar_texto(aviso)
            except ErrorTelegram as e:
                log.warning("No se pudo enviar el aviso de cuentas flojas: %s", e)
    else:
        partes.append("Ninguna cuenta vigilada flojea")
    return "\n".join(partes)
