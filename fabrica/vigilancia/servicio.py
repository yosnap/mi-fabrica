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
from fabrica.vigilancia.enlaces import REDES, cuentas_enlazadas
from fabrica.vigilancia.modelos import Candidato, ErrorFuente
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


def proponer_cuentas_enlazadas(a: Settings) -> str:
    """Propone las cuentas que enlazan los canales de YouTube vigilados (a Telegram para aprobar)."""
    from fabrica.vigilancia import repositorio

    if not a.youtube_api_key:
        return "Cuentas enlazadas omitidas: falta YOUTUBE_API_KEY"
    canales = [c for c in repositorio.por_estado("aprobado") if c.plataforma == "youtube"]
    nuevas, fallos = cuentas_enlazadas(
        canales,
        YouTube(a.youtube_api_key).textos_de_canal,
        TikTok().piezas_recientes if a.tiktok_activo else None,
        {red: repositorio.conocidos(red) for red in REDES},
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
    partes = [f"{propuestas} cuentas propuestas desde los enlaces de YouTube"]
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


class CuentaYaExiste(ErrorFuente):
    """La cuenta ya estaba en la lista, en cualquier estado."""


def anadir_cuenta(plataforma: str, usuario: str) -> str:
    """Da de alta a mano una cuenta de X o Instagram como competidor ya aprobado.

    No se comprueba que exista: esas redes aún no se pueden leer. Se valida solo que el usuario tenga forma de usuario.
    """
    from fabrica.vigilancia import repositorio
    from fabrica.vigilancia.cuentas_web import URL_CUENTA, usuario_de_url

    if plataforma not in ("x", "instagram"):
        raise ErrorFuente("Solo se pueden añadir a mano cuentas de X o Instagram")
    limpio = usuario.strip().removeprefix("@")
    url = URL_CUENTA[plataforma].format(limpio)
    # Debe ser exactamente un usuario: «ana/otra» o «ana?x» darían «ana» y no es lo que se escribió.
    if len(limpio) < 2 or usuario_de_url(plataforma, url) != limpio:
        raise ErrorFuente("Ese usuario no es válido")
    candidato = Candidato(
        plataforma=plataforma, identificador=limpio.lower(), nombre=f"@{limpio}", url=url
    )
    competidor_id = repositorio.proponer(candidato, "añadido a mano por Paulo", aprobado=True)
    if competidor_id is None:
        raise CuentaYaExiste(f"{candidato.nombre} ya estaba en la lista (puede estar descartado)")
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

    partes = [proponer_competidores(a), proponer_cuentas_enlazadas(a)]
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
