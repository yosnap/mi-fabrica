"""Flujo nocturno. Solo encadena pasos y decide; todo el trabajo real vive en los pasos."""

import logging
import re
import shutil
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

from dbos import DBOS
from dbos._error import DBOSAwaitedWorkflowCancelledError, DBOSWorkflowCancelledError

from fabrica.calidad import hechos as calidad_hechos
from fabrica.canales.bots import bot_para_avisos
from fabrica.canales.telegram import Telegram
from fabrica.estaciones.carrusel import redactar_carrusel
from fabrica.estaciones.competencia import con_estudio, estudiar
from fabrica.estaciones.guia import redactar_guia
from fabrica.estaciones.guion import producir_guion
from fabrica.estaciones.miniatura import redactar_miniaturas
from fabrica.estaciones.textos_redes import redactar_textos
from fabrica.estado import repositorio as repo
from fabrica.fuentes import cerebro
from fabrica.guia import cta as cta_guia
from fabrica.guia.alojar import alojar_al_aprobar
from fabrica.ideas import repositorio as ideas_repo
from fabrica.ideas.angulo import desde_idea
from fabrica.llm.clientes import crear_cliente
from fabrica.llm.consumo import TopeDiarioSuperado, atribuir, formatear_usd, no_reintentar_tope
from fabrica.orquestacion.eventos import TEMA_APROBACION, carpeta_de_corrida, perfil_de_run_id
from fabrica.orquestacion.serie import produccion_en_serie
from fabrica.perfiles import ficha, instantanea
from fabrica.produccion.carrusel_png import renderizar, sha256
from fabrica.produccion.fotos import expresiones_disponibles, foto_para
from fabrica.produccion.guia_pdf import renderizar as renderizar_guia
from fabrica.produccion.miniatura_png import ESTILOS
from fabrica.produccion.miniatura_png import renderizar as renderizar_miniatura
from fabrica.produccion.reel import producir_reel as montar_reel
from fabrica.publicacion.carrusel import proxima_publicacion, publicar_carrusel
from fabrica.publicacion.destinos import SinDestinos, destinos_de, motivo_sin_servicio
from fabrica.publicacion.publicador import publicador_de
from fabrica.publicacion.reel import publicar_reel, textos_reel
from fabrica.settings import cargar, modelo_para
from fabrica.vigilancia.transcripciones import transcripcion

log = logging.getLogger("fabrica.flujo")

# Cancelar un flujo desde fuera no es un fallo de la corrida: se deja pasar tal cual.
CANCELACIONES = (DBOSWorkflowCancelledError, DBOSAwaitedWorkflowCancelledError)


def _limpiar(ajustes, run_id: str, carpeta: str, *tipos: str) -> None:
    """Borra lo producido por un intento anterior (filas y ficheros) para no mezclar versiones."""
    repo.borrar_artefactos(run_id, list(tipos))
    shutil.rmtree(carpeta_de_corrida(ajustes.artefactos_dir, run_id) / carpeta, ignore_errors=True)


@DBOS.step()
def tomar_instantanea(run_id: str) -> None:
    # Sin ficha completa ni voz de Hermes no se empieza: se para antes de gastar en modelos.
    # Sin reintentos: si falta algo, repetir no lo arregla.
    instantanea.tomar(carpeta_de_corrida(cargar().artefactos_dir, run_id))


@DBOS.step(retries_allowed=True, max_attempts=5, interval_seconds=5, backoff_rate=2)
def registrar_run(run_id: str, fecha: str) -> None:
    repo.crear_run(run_id, date.fromisoformat(fecha))


@DBOS.step(retries_allowed=True, max_attempts=5, interval_seconds=5, backoff_rate=2)
def marcar_estado(run_id: str, estado: str, terminado: bool = False) -> None:
    repo.actualizar_estado(run_id, estado, terminado)


def _hechos_con_articulo(articulo: dict | None) -> list[str]:
    """Hechos del perfil más lo que su artículo de partida cuenta en primera persona."""
    extra = calidad_hechos.del_articulo(articulo["texto"]) if articulo else []
    return [*calidad_hechos.elementos(), *extra]


@DBOS.step()
def elegir_idea(run_id: str) -> dict | None:
    """Reserva la mejor idea guardada de Paulo como tema del día. None si no queda ninguna."""
    idea = ideas_repo.tomar_para_produccion(run_id)
    if idea is None:
        return None
    angulo = desde_idea(idea, ideas_repo.piezas_de(idea.piezas))
    repo.guardar_angulos(run_id, [angulo])
    return angulo


VIDEOS_A_ESTUDIAR = 3
PIEZAS_A_PROBAR = 5
SEGUNDOS_PARA_TRANSCRIBIR = 240  # si YouTube va lento, el guion no espera más que esto


@DBOS.step()
def estudiar_competencia(run_id: str, angulo: dict) -> dict:
    """Lee los vídeos en los que se apoya la idea y añade al ángulo qué cuentan y qué les falta.

    Nunca tumba la corrida: sin transcripciones, o si algo falla, el ángulo sigue como estaba.
    """
    try:
        ajustes, limite, videos = cargar(), time.monotonic() + SEGUNDOS_PARA_TRANSCRIBIR, []
        for pieza in angulo.get("piezas", [])[:PIEZAS_A_PROBAR]:
            if len(videos) == VIDEOS_A_ESTUDIAR or time.monotonic() > limite:
                break
            texto = transcripcion(pieza["url"])
            if texto:
                videos.append((pieza["autor"], pieza["titulo"], texto))
        if not videos:
            return angulo
        _, llm = crear_cliente(ajustes)
        with atribuir(run_id, "competencia"):
            estudio = estudiar(llm, modelo_para("razonamiento", ajustes), angulo, videos)
        return con_estudio(angulo, estudio)
    except Exception as e:  # noqa: BLE001 - es un apoyo: cualquier fallo deja el ángulo como estaba
        log.warning("No se pudo estudiar la competencia de %s: %r", run_id, e)
        return angulo


@DBOS.step()
def devolver_idea(run_id: str) -> int:
    return ideas_repo.devolver(run_id)


@DBOS.step(
    retries_allowed=True, max_attempts=2, interval_seconds=30, should_retry=no_reintentar_tope
)
def escribir_guion(run_id: str, angulo: dict) -> dict:
    """Elige el enfoque, escribe el guion con la voz de Paulo y lo pasa por calidad. Guarda todo."""
    ajustes = cargar()
    consulta_cerebro = cerebro.consultar(angulo["titulo"], ficha.cargar().cerebro, ajustes)
    hechos_cerebro = [
        frase
        for nota in consulta_cerebro.notas
        for frase in calidad_hechos.del_articulo(nota.texto)
    ]
    hechos = [*_hechos_con_articulo(angulo.get("articulo")), *hechos_cerebro]
    _, llm = crear_cliente(ajustes)
    with atribuir(run_id, "guion"):
        r = producir_guion(
            llm,
            modelo_para("razonamiento", ajustes),
            modelo_para("texto", ajustes),
            angulo,
            hechos=hechos,
            motivos=repo.motivos_de_rechazo(),
            notas_cerebro=consulta_cerebro.notas,
        )
    id_enfoque = repo.guardar_enfoques(
        run_id,
        angulo["titulo"],
        [e.model_dump() for e in r.enfoques.enfoques],
        r.enfoques.elegido,
    )
    final = r.final
    for v in r.versiones:
        repo.guardar_guion(
            run_id,
            id_enfoque,
            v.numero,
            v.guion.hook,
            [b.model_dump() for b in v.guion.bloques],
            v.guion.teleprompter(),
            {
                "problemas": v.problemas,
                "notas": v.veredicto.notas(),
                "mejoras": v.veredicto.mejoras,
                "por_verificar": v.guion.por_verificar,
                # La versión con la que sigue la corrida: es la que leen las demás estaciones.
                "elegida": v is final,
            },
            v.aprobado,
        )
    return {
        "hook": final.guion.hook,
        "por_verificar": final.guion.por_verificar,
        "aprobado": final.aprobado,
        "version": final.numero,
        "notas": final.veredicto.notas(),
        "problemas": final.problemas,
        "enfoque": r.enfoque_elegido.titulo,
        # Se lee aquí, dentro del paso, y queda registrada: cambiar el interruptor con la corrida a medias
        # no cambia el camino que sigue al recuperarse.
        "producir_aunque_no_pase": ajustes.producir_aunque_no_pase,
    }


@DBOS.step(
    retries_allowed=True, max_attempts=2, interval_seconds=30, should_retry=no_reintentar_tope
)
def producir_carrusel(run_id: str) -> dict:
    """Condensa el guion en un carrusel, lo renderiza a PNG y registra los ficheros."""
    ajustes = cargar()
    _limpiar(ajustes, run_id, "carrusel", "carrusel")
    _limpiar(ajustes, run_id, "carrusel_reel", "carrusel_reel")
    articulo = repo.articulo_elegido(run_id)
    _, llm = crear_cliente(ajustes)
    with atribuir(run_id, "carrusel"):
        carrusel = redactar_carrusel(
            llm,
            modelo_para("texto", ajustes),
            repo.teleprompter_final(run_id),
            hechos=_hechos_con_articulo(articulo),
            modelo_revision=modelo_para("razonamiento", ajustes),
            articulo=articulo,
        )
    carpeta = carpeta_de_corrida(ajustes.artefactos_dir, run_id) / "carrusel"
    rutas = renderizar(carrusel, carpeta)
    for i, ruta in enumerate(rutas):
        repo.registrar_artefacto(
            run_id,
            "carrusel",
            str(ruta.relative_to(ajustes.artefactos_dir)),
            sha256(ruta),
            ruta.stat().st_size,
            {
                "pagina": i + 1,
                "pie_de_post": carrusel.pie_de_post,
                "alt": carrusel.diapositivas[i].resumen(),
            },
        )
    return {
        "diapositivas": len(rutas),
        "rutas": [str(r) for r in rutas],
        "pie_de_post": carrusel.pie_de_post,
        "textos": [d.resumen() for d in carrusel.diapositivas],
    }


@DBOS.step(
    retries_allowed=True, max_attempts=2, interval_seconds=30, should_retry=no_reintentar_tope
)
def producir_miniaturas(run_id: str, titulo: str) -> dict:
    """Propone dos miniaturas A/B, las renderiza con la foto adecuada y registra los ficheros."""
    ajustes = cargar()
    if not ajustes.miniaturas_activas:
        return {"rutas": [], "resumen": ""}
    _limpiar(ajustes, run_id, "miniaturas", "miniatura_A", "miniatura_B")
    _, llm = crear_cliente(ajustes)
    with atribuir(run_id, "miniatura"):
        # Con nivel de texto el modelo incumple el límite de palabras de forma sistemática.
        miniaturas = redactar_miniaturas(
            llm,
            modelo_para("razonamiento", ajustes),
            titulo,
            repo.teleprompter_final(run_id),
            expresiones_disponibles(ajustes.fotos_dir),
        )
    rutas: list[str] = []
    textos: list[str] = []
    for nombre, variante, estilo in (
        ("A", miniaturas.a, ESTILOS[0]),
        ("B", miniaturas.b, ESTILOS[1]),
    ):
        foto = foto_para(variante.expresion, f"{run_id}-{nombre}", ajustes.fotos_dir)
        destino = (
            carpeta_de_corrida(ajustes.artefactos_dir, run_id)
            / "miniaturas"
            / f"miniatura-{nombre}.png"
        )
        ruta = renderizar_miniatura(variante, foto, estilo, destino)
        repo.registrar_artefacto(
            run_id,
            f"miniatura_{nombre}",
            str(ruta.relative_to(ajustes.artefactos_dir)),
            sha256(ruta),
            ruta.stat().st_size,
            {"texto": variante.texto, "expresion": variante.expresion, "estilo": estilo},
        )
        rutas.append(str(ruta))
        textos.append(f"{nombre}: {variante.texto}")
    return {"rutas": rutas, "resumen": "Miniaturas para probar (A/B)\n" + "\n".join(textos)}


_FECHA_EN_RUN_ID = re.compile(r"-(\d{4}-\d{2}-\d{2})(?:-[a-z0-9]+)?")


def _fecha_de_run_id(run_id: str) -> date | None:
    """Fecha de la corrida: la lleva el `run_id` en el formato antiguo y en el de perfiles."""
    m = _FECHA_EN_RUN_ID.search(run_id)
    try:
        return date.fromisoformat(m[1]) if m else None
    except ValueError:
        return None


def _nombre_visible(perfil: str) -> str:
    """Nombre del perfil para mostrar; si no se puede leer la ficha, el propio identificador."""
    try:
        return ficha.cargar(perfil).nombre
    except ficha.FichaInvalida:
        return perfil


@DBOS.step(
    retries_allowed=True, max_attempts=2, interval_seconds=30, should_retry=no_reintentar_tope
)
def producir_guia(run_id: str, titulo: str, fuentes: list[str]) -> dict:
    """Escribe la guía descargable (con su checklist), la convierte en PDF y la registra."""
    ajustes = cargar()
    _limpiar(ajustes, run_id, "guia", "guia_pdf_1")
    _, llm = crear_cliente(ajustes)
    with atribuir(run_id, "guia"):
        guia = redactar_guia(
            llm, modelo_para("texto", ajustes), titulo, repo.teleprompter_final(run_id)
        )
    ruta = renderizar_guia(
        guia,
        fuentes,
        carpeta_de_corrida(ajustes.artefactos_dir, run_id) / "guia" / "guia.pdf",
        _fecha_de_run_id(run_id),
        _nombre_visible(perfil_de_run_id(run_id)),
    )
    repo.registrar_artefacto(
        run_id,
        "guia_pdf_1",
        str(ruta.relative_to(ajustes.artefactos_dir)),
        sha256(ruta),
        ruta.stat().st_size,
        {"titulo": guia.titulo, "casillas": len(guia.checklist)},
    )
    return {"ruta": str(ruta), "titulo": guia.titulo}


@DBOS.step(
    retries_allowed=True, max_attempts=2, interval_seconds=30, should_retry=no_reintentar_tope
)
def producir_textos(run_id: str, titulo: str, pie: str, diapositivas: list[str]) -> dict:
    """Escribe el texto de cada red social y lo deja pendiente de aprobación."""
    ajustes = cargar()
    enlace = (repo.articulo_elegido(run_id) or {}).get("url")
    _, llm = crear_cliente(ajustes)
    with atribuir(run_id, "textos_redes"):
        textos = redactar_textos(
            llm, modelo_para("texto", ajustes), titulo, pie, diapositivas, enlace
        )
    por_red = textos.model_dump()
    for red, texto in por_red.items():
        repo.guardar_texto_publicacion(run_id, red, "carrusel", texto)
    return por_red


def _registrador(run_id: str, formato: str, borrador: bool, publicar_en: datetime):
    """Anota cada red al terminar, para no repetirla en un reintento."""

    def registrar(res: dict) -> None:
        if res["ok"]:
            estado = "borrador" if borrador else "programada"
            ids = ",".join(str(i) for i in res["ids"]) or None
            repo.marcar_publicacion(run_id, res["red"], formato, estado, ids, publicar_en)
        elif res.get("incierta"):  # sigue 'en vuelo': puede existir el post
            repo.marcar_publicacion(
                run_id, res["red"], formato, "incierta", error="incierto: " + res["error"]
            )
        else:
            repo.marcar_publicacion(run_id, res["red"], formato, "fallida", error=res["error"])

    return registrar


# Todo envío a SocialBu va como borrador, para todos los perfiles: lo lanzas tú desde SocialBu.
MODO_ENVIO = "borrador"


def _resumen_envio(resultados: list[dict], en_vuelo: dict[str, str | None]) -> dict:
    return {
        "modo": MODO_ENVIO,
        "ok": [r["red"] for r in resultados if r["ok"]],
        "fallidas": {r["red"]: r["error"] for r in resultados if not r["ok"] and not r["incierta"]},
        "inciertas": [*en_vuelo, *(r["red"] for r in resultados if r.get("incierta"))],
    }


def _pendientes(run_id: str, formato: str) -> dict[str, str]:
    """Textos por enviar con la línea de la guía resuelta (enlace guardado o línea quitada)."""
    return cta_guia.resolver_todos(
        repo.publicaciones_pendientes(run_id, formato), repo.guia_alojada(run_id)
    )


def _enviar_carrusel(run_id: str, titulo: str, ajustes, publicar_en: datetime) -> dict:
    en_vuelo = list(repo.publicaciones_en_vuelo(run_id, "carrusel"))
    pendientes = _pendientes(run_id, "carrusel")
    if not pendientes:
        return {"modo": MODO_ENVIO, "ok": [], "fallidas": {}, "inciertas": en_vuelo}
    perfil = perfil_de_run_id(run_id)
    destinos = destinos_de(perfil, "carrusel")
    sb = publicador_de(perfil)
    artefactos = repo.artefactos_de(run_id, "carrusel")
    borrador = True
    resultados = publicar_carrusel(
        sb,
        pendientes,
        [ajustes.artefactos_dir / ruta for ruta, _ in artefactos],
        [meta.get("alt", "") for _, meta in artefactos],
        titulo,
        publicar_en,
        borrador,
        carpeta_de_corrida(ajustes.artefactos_dir, run_id) / "publicacion",
        destinos,
        registrar=_registrador(run_id, "carrusel", borrador, publicar_en),
        antes_de_enviar=lambda red: repo.marcar_publicacion(run_id, red, "carrusel", "enviando"),
    )
    return _resumen_envio(resultados, en_vuelo)


def enviar_reel(
    run_id: str,
    ajustes,
    publicar_en: datetime,
    formato: str = "reel",
) -> dict | None:
    """Envía el vídeo (reel o short) a SocialBu como borrador si hay uno pendiente; None si no hay nada."""
    pendientes = _pendientes(run_id, formato)
    en_vuelo = list(repo.publicaciones_en_vuelo(run_id, formato))
    if not pendientes and not en_vuelo:
        return None
    if not pendientes:
        return {"modo": MODO_ENVIO, "ok": [], "fallidas": {}, "inciertas": en_vuelo}
    artefactos = repo.artefactos_de(run_id, formato)
    if not artefactos:
        raise RuntimeError(f"La corrida {run_id} tiene texto de {formato} pero no el vídeo")
    perfil = perfil_de_run_id(run_id)
    destinos = destinos_de(perfil, formato)
    resultados = publicar_reel(
        publicador_de(perfil),
        pendientes,
        ajustes.artefactos_dir / artefactos[0][0],
        publicar_en,
        True,
        destinos,
        registrar=_registrador(run_id, formato, True, publicar_en),
        antes_de_enviar=lambda red: repo.marcar_publicacion(run_id, red, formato, "enviando"),
        formato=formato,
    )
    return _resumen_envio(resultados, en_vuelo)


def _reintentable_al_publicar(e: BaseException) -> bool:
    """Un perfil sin destinos o sin clave no se arregla repitiendo el envío."""
    return no_reintentar_tope(e) and not isinstance(e, SinDestinos)


@DBOS.step(
    retries_allowed=True,
    max_attempts=2,
    interval_seconds=60,
    should_retry=_reintentable_al_publicar,
)
def publicar(run_id: str, titulo: str) -> dict:
    """Envía a SocialBu el carrusel y el reel con el texto de cada red: borrador o programado.

    Una red cuyo envío empezó y no consta cómo acabó no se reenvía: se devuelve en `inciertas`
    para revisarla a mano en SocialBu.
    """
    ajustes = cargar()
    publicar_en = proxima_publicacion(
        datetime.now(UTC), ajustes.hora_publicacion, ajustes.zona_horaria
    )
    resultado = _enviar_carrusel(run_id, titulo, ajustes, publicar_en)
    try:
        resultado["reel"] = enviar_reel(run_id, ajustes, publicar_en)
    except Exception as e:  # el carrusel ya está en SocialBu: un fallo del reel no tumba la corrida
        log.exception("No se pudo enviar el reel")
        resultado["reel"] = {
            "modo": MODO_ENVIO,
            "ok": [],
            "inciertas": {},
            "fallidas": {"reel": f"{type(e).__name__}: {e}"},
        }
    return resultado


@DBOS.step(
    retries_allowed=True, max_attempts=2, interval_seconds=30, should_retry=no_reintentar_tope
)
def producir_reel(run_id: str, consejo: str | None = None) -> dict:
    """Locución, voz, subtítulos y montaje del reel. Reutiliza la voz ya guardada si un intento
    anterior llegó a generarla, así que un reintento no vuelve a gastar créditos de ElevenLabs.
    El reel se construye sobre el consejo de la idea, si lo trae."""
    r = montar_reel(run_id, consejo=consejo)
    return {
        "ruta": str(r.ruta),
        "duracion": round(r.duracion, 1),
        "caracteres_voz": r.caracteres_voz,
        "avisos": r.avisos,
        "titulo": r.titulo,
    }


@DBOS.step()
def linea_coste(run_id: str) -> str:
    """Línea de resumen con el coste de la corrida; vacía si no se puede consultar."""
    try:
        return (
            f"Coste de la corrida: {formatear_usd(sum(repo.coste_por_estacion(run_id).values()))}"
        )
    except Exception as e:  # noqa: BLE001 - el coste informativo nunca tumba la corrida
        log.warning("No se pudo consultar el coste de %s: %s: %s", run_id, type(e).__name__, e)
        return ""


def _bot() -> Telegram | None:
    return bot_para_avisos(ficha.activo())


@DBOS.step(retries_allowed=True, max_attempts=3, interval_seconds=5)
def enviar_mensaje(run_id: str, texto: str) -> bool:
    """Manda un texto a Telegram."""
    bot = _bot()
    if bot is None:
        return False
    bot.enviar_texto(texto[:4000])
    return True


@DBOS.step(retries_allowed=True, max_attempts=3, interval_seconds=5)
def enviar_documento(run_id: str, ruta: str, texto: str) -> bool:
    """Manda un fichero (la guía en PDF) a Telegram para revisarlo."""
    bot = _bot()
    if bot is None:
        return False
    bot.enviar_documento(Path(ruta), texto)
    return True


@DBOS.step(retries_allowed=True, max_attempts=3, interval_seconds=5)
def enviar_video(run_id: str, ruta: str, texto: str) -> bool:
    """Manda el vídeo del reel a Telegram para verlo antes de aprobar."""
    bot = _bot()
    if bot is None:
        return False
    bot.enviar_video(Path(ruta), texto)
    return True


@DBOS.step(retries_allowed=True, max_attempts=3, interval_seconds=5)
def enviar_album(run_id: str, rutas: list[str]) -> bool:
    """Manda unas imágenes a Telegram como álbum."""
    bot = _bot()
    if bot is None:
        return False
    bot.enviar_album([Path(r) for r in rutas])
    return True


@DBOS.step(retries_allowed=True, max_attempts=3, interval_seconds=5)
def pedir_aprobacion(run_id: str, resumen: str, con_video: bool = False) -> bool:
    """Envía el paquete a Telegram. Devuelve False si Telegram no está configurado."""
    bot = _bot()
    if bot is None:
        log.warning("Telegram sin configurar; aprueba con: fabrica aprobar %s", run_id)
        return False
    bot.enviar_aprobacion(run_id, resumen, con_video)
    return True


def _aviso(paso: Callable[..., bool], *args: object) -> bool:
    """Ejecuta un paso de aviso. Si agota sus reintentos, se anota y la corrida sigue: un mensaje
    que no llega no debe tirar un paquete ya producido."""
    try:
        return paso(*args)
    except CANCELACIONES:
        raise
    except Exception as e:  # noqa: BLE001 - un aviso fallido nunca tumba la corrida
        log.warning(
            "No se pudo avisar por Telegram (%s): %s: %s", paso.__name__, type(e).__name__, e
        )
        return False


def _reel_no_fatal(run_id: str, consejo: str | None = None) -> dict | None:
    """Produce el reel. Si falla se anota y se avisa; la corrida sigue sin reel."""
    try:
        return producir_reel(run_id, consejo)
    except CANCELACIONES:
        raise
    except Exception as e:  # noqa: BLE001 - el reel es opcional: nunca tumba un paquete ya producido
        log.warning("No se pudo producir el reel de %s: %s: %s", run_id, type(e).__name__, e)
        _aviso(
            enviar_mensaje,
            run_id,
            f"El reel no se ha podido producir ({type(e).__name__}); el resto del paquete sigue "
            "adelante. Para rehacerlo: fabrica reel " + run_id,
        )
        return None


@DBOS.step(retries_allowed=True, max_attempts=3, interval_seconds=5)
def guardar_textos_reel(run_id: str, titulo: str) -> dict:
    """Deja el texto del reel pendiente de aprobación en cada red de vídeo."""
    try:
        redes = destinos_de(perfil_de_run_id(run_id), "reel")
    except SinDestinos as e:
        # La corrida se produce igual; al enviar, SocialBu avisa de que el perfil no publica.
        log.warning("Sin textos de reel por red: %s", e)
        return {}
    textos = textos_reel(titulo, redes, (repo.articulo_elegido(run_id) or {}).get("url"))
    for red, texto in textos.items():
        repo.guardar_texto_publicacion(run_id, red, "reel", texto)
    return textos


def _linea_reel(reel: dict) -> str:
    voz = f", voz: {reel['caracteres_voz']} caracteres" if reel["caracteres_voz"] else ""
    return f"Reel de {_minutos_segundos(reel['duracion'])} listo{voz}."


def _minutos_segundos(segundos: float) -> str:
    return f"{int(segundos) // 60}:{int(segundos) % 60:02d}"


@DBOS.step(retries_allowed=True, max_attempts=5, interval_seconds=5, backoff_rate=2)
def guardar_aprobacion(run_id: str, decision: str, canal: str, por: str | None) -> None:
    repo.registrar_aprobacion(run_id, decision, canal, por)


@DBOS.step()
def alojar_guia_aprobada(run_id: str) -> str | None:
    """Sube la guía al almacén del perfil. Sin reintentos de DBOS y sin lanzar: el fallo queda anotado."""
    return alojar_al_aprobar(run_id)


@DBOS.step(retries_allowed=True, max_attempts=3, interval_seconds=5)
def anadir_cta_guia(run_id: str) -> None:
    """Añade a los textos pendientes la línea de la guía de su red (comenta GUÍA o enlace)."""
    cta_guia.anadir_cta(run_id)


@DBOS.step(retries_allowed=True, max_attempts=5, interval_seconds=5, backoff_rate=2)
def descartar_publicaciones(run_id: str, formato: str | None = None) -> None:
    repo.cancelar_publicaciones(run_id, formato)


def _resumen_publicacion(pub: dict) -> str:
    donde = (
        "Borradores creados en SocialBu"
        if pub["modo"] == "borrador"
        else "Publicaciones programadas"
    )
    texto = f"{donde}: {', '.join(pub['ok']) or 'ninguna red'}." + _detalle_envio(pub)
    if pub.get("reel"):
        texto += f"\nReel en SocialBu: {', '.join(pub['reel']['ok']) or 'ninguna red'}."
        texto += _detalle_envio(pub["reel"], "del reel")
    return texto


def _detalle_envio(pub: dict, de: str = "") -> str:
    texto = ""
    if pub["fallidas"]:
        texto += f"\nFallaron {de}: ".replace(" :", ":") + "; ".join(
            f"{r} ({e})" for r, e in pub["fallidas"].items()
        )
    if pub["inciertas"]:
        texto += f"\nResultado incierto {de}, revísalo en SocialBu antes de reenviar: ".replace(
            " ,", ","
        ) + ", ".join(pub["inciertas"])
    return texto


def _publicacion_fallida(pub: dict) -> bool:
    """No salió ninguna red y hubo al menos un fallo o una duda."""
    return not pub["ok"] and bool(pub["fallidas"] or pub["inciertas"])


def _mensaje_de_fallo(run_id: str, e: Exception) -> str:
    if isinstance(e, TopeDiarioSuperado):
        return (
            f"La corrida {run_id} se ha parado: se ha alcanzado el tope diario del perfil "
            f"{e.perfil} ({formatear_usd(e.gastado)} de {formatear_usd(e.tope)}). "
            "No se llama a más modelos hoy; para repetir el día: fabrica correr --forzar"
        )
    return (
        f"La corrida {run_id} falló: {type(e).__name__}: {str(e)[:300]}\n"
        "Para repetir el día: fabrica correr --forzar"
    )


@DBOS.workflow()
def corre_la_fabrica(run_id: str, fecha: str) -> str:
    # Todo lo que lea el perfil activo (ficha, claves, base) usa el de esta corrida.
    with ficha.en_perfil(perfil_de_run_id(run_id)):
        return _corrida_vigilada(run_id, fecha)


def _corrida_vigilada(run_id: str, fecha: str) -> str:
    try:
        return _corrida(run_id, fecha)
    except CANCELACIONES:
        try:
            devolver_idea(run_id)
        except Exception:  # cancelada: no hay que impedir que termine
            log.exception("No se pudo devolver la idea de %s", run_id)
        raise
    except Exception as e:
        log.error("La corrida %s falló: %s: %s", run_id, type(e).__name__, e)
        try:
            devolver_idea(run_id)
        except Exception:  # la idea se podrá recuperar a mano; no tapa el error original
            log.exception("No se pudo devolver la idea de %s", run_id)
        try:
            marcar_estado(run_id, "fallida", terminado=True)
        except Exception:  # no se pierde el error original por no poder anotarlo
            log.exception("No se pudo marcar %s como fallida", run_id)
        _aviso(enviar_mensaje, run_id, _mensaje_de_fallo(run_id, e))
        raise


def _parar_si_no_pasa(run_id: str, guion: dict) -> str:
    """El guion no pasó el control tras los reintentos: no se produce nada más ni se pide aprobación.
    La idea vuelve a «guardada» para poder reintentarla."""
    notas = guion["notas"]
    media = sum(notas.values()) / len(notas)
    flojas = ", ".join(f"{k} {v}" for k, v in sorted(notas.items(), key=lambda kv: kv[1])[:2])
    devolver_idea(run_id)
    marcar_estado(run_id, "archivada", terminado=True)
    pendientes = "; ".join(guion["problemas"]) or "sin problemas de reglas, solo notas bajas"
    _aviso(
        enviar_mensaje,
        run_id,
        f"El guion v{guion['version']} no pasó el control de calidad (nota media {media:.1f}/10; "
        f"lo más flojo: {flojas}). No he producido carrusel, reel ni textos y no hay nada que aprobar.\n"
        f"Pendiente: {pendientes[:600]}\n"
        "La idea sigue guardada. Para verlo igualmente: PRODUCIR_AUNQUE_NO_PASE=true y "
        "`fabrica correr --forzar`.",
    )
    return "guion_no_paso"


def _corrida(run_id: str, fecha: str) -> str:
    tomar_instantanea(run_id)
    registrar_run(run_id, fecha)
    marcar_estado(run_id, "investigando")
    elegido = elegir_idea(run_id)
    if elegido is None:
        marcar_estado(run_id, "archivada", terminado=True)
        _aviso(
            enviar_mensaje,
            run_id,
            "No hay ideas guardadas, así que hoy no produzco nada. Genera nuevas con "
            "`fabrica ideas generar` y guarda las que te gusten; después, `fabrica correr --forzar`.",
        )
        return "sin_ideas"
    # Solo la producción va de una en una; la espera de aprobación no ocupa el turno.
    with produccion_en_serie():
        marcar_estado(run_id, "produciendo")
        elegido = estudiar_competencia(run_id, elegido)
        guion = escribir_guion(run_id, elegido)
        if not guion["aprobado"] and not guion.get("producir_aunque_no_pase", False):
            return _parar_si_no_pasa(run_id, guion)
        carrusel = producir_carrusel(run_id)
        _aviso(enviar_album, run_id, carrusel["rutas"])
        _aviso(enviar_mensaje, run_id, f"Pie de post para {run_id}:\n\n{carrusel['pie_de_post']}")
        marcar_estado(run_id, "produciendo")
        textos = producir_textos(
            run_id, elegido["titulo"], carrusel["pie_de_post"], carrusel["textos"]
        )
        miniaturas = producir_miniaturas(run_id, elegido["titulo"])
        if miniaturas["rutas"]:
            _aviso(enviar_album, run_id, miniaturas["rutas"])
            _aviso(enviar_mensaje, run_id, miniaturas["resumen"])
        guia = producir_guia(run_id, elegido["titulo"], elegido["fuentes"])
        _aviso(enviar_documento, run_id, guia["ruta"], f"Guía en PDF: {guia['titulo']}")
        reel = _reel_no_fatal(run_id, elegido.get("consejo"))
        if reel:
            _aviso(
                enviar_video,
                run_id,
                reel["ruta"],
                f"Vista previa del reel ({_minutos_segundos(reel['duracion'])}). "
                "No se envía a SocialBu hasta que lo revises y lo envíes tú.",
            )
        textos_del_reel = guardar_textos_reel(run_id, reel["titulo"]) if reel else {}
        anadir_cta_guia(run_id)
        textos = cta_guia.para_aviso(textos)
        textos_del_reel = cta_guia.para_aviso(textos_del_reel)
        secciones = [f"{red.upper()}\n{texto}" for red, texto in textos.items()]
        if reel and not textos_del_reel:
            log.warning(
                "El mensaje de %s sale sin la sección REEL: el perfil no tiene textos de reel",
                run_id,
            )
        if textos_del_reel:
            secciones.append(
                f"REEL (Instagram, Facebook, X, YouTube y TikTok)\n{next(iter(textos_del_reel.values()))}"
            )
        _aviso(
            enviar_mensaje,
            run_id,
            "Textos por red (nada sale hasta que los revises y los envíes tú):\n\n"
            + "\n\n".join(secciones),
        )
    marcar_estado(run_id, "esperando_aprobacion")
    media = sum(guion["notas"].values()) / len(guion["notas"])
    sello = "pasó el control de calidad" if guion["aprobado"] else "NO pasó el control de calidad"
    coste = linea_coste(run_id)
    # Si el aviso no llega, la corrida espera igualmente: se puede aprobar con `fabrica aprobar`.
    _aviso(
        pedir_aprobacion,
        run_id,
        f"Ángulo: {elegido['titulo']}\nEnfoque: {guion['enfoque']}\n\n"
        f"Gancho: {guion['hook']}\n\n"
        f"Guion v{guion['version']} {sello} (nota media {media:.1f}/10).\n"
        f"Carrusel de {carrusel['diapositivas']} diapositivas listo."
        + (f"\n{_linea_reel(reel)}" if reel else "")
        + (f"\n{coste}" if coste else "")
        + (f"\nPendiente: {'; '.join(guion['problemas'])}" if guion["problemas"] else "")
        + (
            f"\nVerifica antes de grabar: {'; '.join(guion['por_verificar'])}"
            if guion.get("por_verificar")
            else ""
        ),
        bool(reel),
    )

    plazo = cargar().dias_caducidad_aprobacion * 86400
    mensaje = DBOS.recv(TEMA_APROBACION, timeout_seconds=plazo)
    if mensaje is None:
        guardar_aprobacion(run_id, "caducado", "sistema", None)
        devolver_idea(run_id)
        marcar_estado(run_id, "caducada", terminado=True)
        return "caducada"

    decision = mensaje["decision"]
    guardar_aprobacion(run_id, decision, mensaje.get("canal", "desconocido"), mensaje.get("por"))
    if not decision.startswith("aprobado"):
        if decision == "rechazado":
            devolver_idea(run_id)
            _aviso(
                enviar_mensaje,
                run_id,
                f"Rechazado {run_id}. ¿Qué ha fallado? Responde a este mensaje (con «Responder») con "
                "una frase (tono, un dato, la estructura...) y lo aplicaré en los próximos guiones.",
            )
        descartar_publicaciones(run_id)
        marcar_estado(run_id, "archivada", terminado=True)
        return decision
    if decision == "aprobado_sin_video":
        descartar_publicaciones(run_id, "reel")
    # Aprobar no envía nada: Paulo revisa el contenido y lo manda él a SocialBu con `fabrica enviar`.
    marcar_estado(run_id, "aprobada", terminado=True)
    alojar_guia_aprobada(run_id)
    _aviso(enviar_mensaje, run_id, aviso_aprobada(run_id))
    return decision


def aviso_aprobada(run_id: str) -> str:
    motivo = motivo_sin_servicio(perfil_de_run_id(run_id))
    if motivo:
        return (
            f"Aprobada {run_id}. Este perfil no tiene servicio de publicación ({motivo}), así que "
            f"no se enviará a ningún sitio: el contenido se queda en artefactos/{run_id}/.\n"
            "Te recomiendo configurar un servicio (destinos.toml y su clave en el env del perfil) "
            "para poder enviarlo desde aquí."
        )
    return (
        f"Aprobada {run_id}. No se ha enviado nada a SocialBu.\n\n"
        f"Revisa el contenido en artefactos/{run_id}/ y, cuando esté bien, envíalo con:\n"
        f"fabrica enviar {run_id}"
    )


# «fallida» también se admite: solo se reenvían las redes que no salieron.
ESTADOS_PARA_ENVIAR = ("aprobada", "fallida")
_NADA = {"modo": "borrador", "ok": [], "fallidas": {}, "inciertas": []}


def enviar_corrida(run_id: str) -> str:
    """Envía a SocialBu el contenido de una corrida aprobada y ya revisada. Devuelve el resumen.

    Solo lo lanza Paulo, a mano, cuando ha revisado el contenido. Si algo falla a mitad, la corrida
    vuelve a su estado y se puede relanzar: las redes ya enviadas o dudosas no se repiten.
    """
    with ficha.en_perfil(perfil_de_run_id(run_id)):
        return _enviar_corrida(run_id)


def _enviar_corrida(run_id: str) -> str:
    antes = repo.tomar_para_enviar(run_id, ESTADOS_PARA_ENVIAR)
    if antes is None:
        raise ValueError(
            f"La corrida {run_id} no está aprobada (o ya se está enviando): no se envía nada."
        )
    try:
        if run_id.startswith("short-"):
            from fabrica.orquestacion.shorts import publicar_short

            pub = publicar_short(run_id) or dict(_NADA)
        else:
            pub = publicar(run_id, repo.titulo_elegido(run_id) or run_id)
    except BaseException:
        repo.actualizar_estado(run_id, antes, terminado=True)
        raise
    final = "fallida" if _publicacion_fallida(pub) else "completada"
    repo.actualizar_estado(run_id, final, terminado=True)
    return _resumen_publicacion(pub)
