"""Flujo nocturno. Solo encadena pasos y decide; todo el trabajo real vive en los pasos."""

import logging
from datetime import UTC, date, datetime
from pathlib import Path

from dbos import DBOS

from fabrica.busqueda.brave import BuscadorBrave
from fabrica.canales.telegram import Telegram
from fabrica.estaciones.carrusel import redactar_carrusel
from fabrica.estaciones.guia import redactar_guia
from fabrica.estaciones.guion import producir_guion
from fabrica.estaciones.investigacion import investigar
from fabrica.estaciones.miniatura import redactar_miniaturas
from fabrica.estaciones.textos_redes import redactar_textos
from fabrica.estado import repositorio as repo
from fabrica.llm.clientes import crear_cliente
from fabrica.orquestacion.eventos import TEMA_APROBACION
from fabrica.produccion.carrusel_png import renderizar, sha256
from fabrica.produccion.fotos import expresiones_disponibles, foto_para
from fabrica.produccion.guia_pdf import renderizar as renderizar_guia
from fabrica.produccion.miniatura_png import ESTILOS
from fabrica.produccion.miniatura_png import renderizar as renderizar_miniatura
from fabrica.publicacion.carrusel import proxima_publicacion, publicar_carrusel
from fabrica.publicacion.socialbu import SocialBu
from fabrica.settings import cargar, modelo_para

log = logging.getLogger("fabrica.flujo")


@DBOS.step(retries_allowed=True, max_attempts=5, interval_seconds=5, backoff_rate=2)
def registrar_run(run_id: str, fecha: str) -> None:
    repo.crear_run(run_id, date.fromisoformat(fecha))


@DBOS.step(retries_allowed=True, max_attempts=5, interval_seconds=5, backoff_rate=2)
def marcar_estado(run_id: str, estado: str, terminado: bool = False) -> None:
    repo.actualizar_estado(run_id, estado, terminado)


@DBOS.step(retries_allowed=True, max_attempts=3, interval_seconds=30)
def investigar_nicho(run_id: str) -> list[dict]:
    """Busca novedades del nicho, propone ángulos y los guarda. Devuelve los ángulos ordenados."""
    ajustes = cargar()
    _, llm = crear_cliente(ajustes)
    angulos = investigar(
        llm,
        BuscadorBrave(ajustes.brave_api_key),
        modelo_para("razonamiento", ajustes),
        modelo_para("simple", ajustes),
        repo.titulos_recientes(),
    )
    if not angulos:
        raise RuntimeError("La investigación no produjo ningún ángulo con fuentes reales")
    datos = [a.model_dump() for a in angulos]
    repo.guardar_angulos(run_id, datos)
    return datos


@DBOS.step(retries_allowed=True, max_attempts=2, interval_seconds=30)
def escribir_guion(run_id: str, angulo: dict) -> dict:
    """Elige el enfoque, escribe el guion con la voz de Paulo y lo pasa por calidad. Guarda todo."""
    ajustes = cargar()
    _, llm = crear_cliente(ajustes)
    r = producir_guion(
        llm, modelo_para("razonamiento", ajustes), modelo_para("texto", ajustes), angulo
    )
    id_enfoque = repo.guardar_enfoques(
        run_id,
        angulo["titulo"],
        [e.model_dump() for e in r.enfoques.enfoques],
        r.enfoques.elegido,
    )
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
            },
            v.aprobado,
        )
    final = r.final
    return {
        "hook": final.guion.hook,
        "aprobado": final.aprobado,
        "version": final.numero,
        "notas": final.veredicto.notas(),
        "problemas": final.problemas,
        "enfoque": r.enfoque_elegido.titulo,
    }


@DBOS.step(retries_allowed=True, max_attempts=2, interval_seconds=30)
def producir_carrusel(run_id: str) -> dict:
    """Condensa el guion en un carrusel, lo renderiza a PNG y registra los ficheros."""
    ajustes = cargar()
    _, llm = crear_cliente(ajustes)
    carrusel = redactar_carrusel(
        llm, modelo_para("texto", ajustes), repo.teleprompter_final(run_id)
    )
    carpeta = ajustes.artefactos_dir / run_id / "carrusel"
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
                "alt": f"{carrusel.diapositivas[i].titulo}. {carrusel.diapositivas[i].texto}".strip(),
            },
        )
    return {
        "diapositivas": len(rutas),
        "rutas": [str(r) for r in rutas],
        "pie_de_post": carrusel.pie_de_post,
        "textos": [f"{d.titulo}. {d.texto}".strip() for d in carrusel.diapositivas],
    }


@DBOS.step(retries_allowed=True, max_attempts=2, interval_seconds=30)
def producir_miniaturas(run_id: str, titulo: str) -> dict:
    """Propone dos miniaturas A/B, las renderiza con la foto adecuada y registra los ficheros."""
    ajustes = cargar()
    _, llm = crear_cliente(ajustes)
    miniaturas = redactar_miniaturas(
        llm,
        modelo_para("texto", ajustes),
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
        destino = ajustes.artefactos_dir / run_id / "miniaturas" / f"miniatura-{nombre}.png"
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


@DBOS.step(retries_allowed=True, max_attempts=2, interval_seconds=30)
def producir_guia(run_id: str, titulo: str, fuentes: list[str]) -> dict:
    """Escribe la guía descargable (con su checklist), la convierte en PDF y la registra."""
    ajustes = cargar()
    _, llm = crear_cliente(ajustes)
    guia = redactar_guia(
        llm, modelo_para("texto", ajustes), titulo, repo.teleprompter_final(run_id)
    )
    ruta = renderizar_guia(guia, fuentes, ajustes.artefactos_dir / run_id / "guia" / "guia.pdf")
    repo.registrar_artefacto(
        run_id,
        "guia_pdf_1",
        str(ruta.relative_to(ajustes.artefactos_dir)),
        sha256(ruta),
        ruta.stat().st_size,
        {"titulo": guia.titulo, "casillas": len(guia.checklist)},
    )
    return {"ruta": str(ruta), "titulo": guia.titulo}


@DBOS.step(retries_allowed=True, max_attempts=2, interval_seconds=30)
def producir_textos(run_id: str, titulo: str, pie: str, diapositivas: list[str]) -> dict:
    """Escribe el texto de cada red social y lo deja pendiente de aprobación."""
    ajustes = cargar()
    _, llm = crear_cliente(ajustes)
    textos = redactar_textos(llm, modelo_para("texto", ajustes), titulo, pie, diapositivas)
    por_red = textos.model_dump()
    for red, texto in por_red.items():
        repo.guardar_texto_publicacion(run_id, red, "carrusel", texto)
    return por_red


@DBOS.step(retries_allowed=True, max_attempts=2, interval_seconds=60)
def publicar(run_id: str, titulo: str) -> dict:
    """Envía a SocialBu el carrusel con el texto de cada red: borrador o programado según el modo."""
    ajustes = cargar()
    pendientes = repo.publicaciones_pendientes(run_id, "carrusel")
    if not pendientes:
        return {"modo": ajustes.publicacion_modo, "ok": [], "fallidas": {}}
    artefactos = repo.artefactos_de(run_id, "carrusel")
    rutas = [ajustes.artefactos_dir / ruta for ruta, _ in artefactos]
    alts = [meta.get("alt", "") for _, meta in artefactos]
    borrador = ajustes.publicacion_modo != "programar"
    publicar_en = proxima_publicacion(
        datetime.now(UTC), ajustes.hora_publicacion, ajustes.zona_horaria
    )

    def registrar(
        res: dict,
    ) -> None:  # se anota cada red al terminar, para no repetir si hay un reintento
        if res["ok"]:
            estado = "borrador" if borrador else "programada"
            ids = ",".join(str(i) for i in res["ids"]) or None
            repo.marcar_publicacion(run_id, res["red"], "carrusel", estado, ids, publicar_en)
        else:
            repo.marcar_publicacion(run_id, res["red"], "carrusel", "fallida", error=res["error"])

    resultados = publicar_carrusel(
        SocialBu(ajustes.socialbu_api_key),
        pendientes,
        rutas,
        alts,
        titulo,
        publicar_en,
        borrador,
        ajustes.artefactos_dir / run_id / "publicacion",
        registrar=registrar,
    )
    return {
        "modo": "borrador" if borrador else "programar",
        "ok": [r["red"] for r in resultados if r["ok"]],
        "fallidas": {r["red"]: r["error"] for r in resultados if not r["ok"]},
    }


@DBOS.step(retries_allowed=True, max_attempts=3, interval_seconds=5)
def enviar_mensaje(run_id: str, texto: str) -> bool:
    """Manda un texto a Telegram."""
    ajustes = cargar()
    if not ajustes.telegram_bot_token or ajustes.telegram_chat_id is None:
        return False
    Telegram(ajustes.telegram_bot_token, ajustes.telegram_chat_id).enviar_texto(texto[:4000])
    return True


@DBOS.step(retries_allowed=True, max_attempts=3, interval_seconds=5)
def enviar_documento(run_id: str, ruta: str, texto: str) -> bool:
    """Manda un fichero (la guía en PDF) a Telegram para revisarlo."""
    ajustes = cargar()
    if not ajustes.telegram_bot_token or ajustes.telegram_chat_id is None:
        return False
    Telegram(ajustes.telegram_bot_token, ajustes.telegram_chat_id).enviar_documento(
        Path(ruta), texto
    )
    return True


@DBOS.step(retries_allowed=True, max_attempts=3, interval_seconds=5)
def enviar_vista_previa(run_id: str, rutas: list[str], texto: str) -> bool:
    """Manda un álbum de imágenes a Telegram y, aparte, un texto para leer o copiar."""
    ajustes = cargar()
    if not ajustes.telegram_bot_token or ajustes.telegram_chat_id is None:
        return False
    bot = Telegram(ajustes.telegram_bot_token, ajustes.telegram_chat_id)
    bot.enviar_album([Path(r) for r in rutas])
    bot.enviar_texto(texto[:4000])
    return True


@DBOS.step(retries_allowed=True, max_attempts=3, interval_seconds=5)
def pedir_aprobacion(run_id: str, resumen: str) -> bool:
    """Envía el paquete a Telegram. Devuelve False si Telegram no está configurado."""
    ajustes = cargar()
    if not ajustes.telegram_bot_token or ajustes.telegram_chat_id is None:
        log.warning("Telegram sin configurar; aprueba con: fabrica aprobar %s", run_id)
        return False
    Telegram(ajustes.telegram_bot_token, ajustes.telegram_chat_id).enviar_aprobacion(
        run_id, resumen
    )
    return True


@DBOS.step(retries_allowed=True, max_attempts=5, interval_seconds=5, backoff_rate=2)
def guardar_aprobacion(run_id: str, decision: str, canal: str, por: str | None) -> None:
    repo.registrar_aprobacion(run_id, decision, canal, por)


def _resumen_publicacion(pub: dict) -> str:
    donde = (
        "Borradores creados en SocialBu"
        if pub["modo"] == "borrador"
        else "Publicaciones programadas"
    )
    texto = f"{donde}: {', '.join(pub['ok']) or 'ninguna red'}."
    if pub["fallidas"]:
        texto += "\nFallaron: " + "; ".join(f"{r} ({e})" for r, e in pub["fallidas"].items())
    return texto


@DBOS.workflow()
def corre_la_fabrica(run_id: str, fecha: str) -> str:
    registrar_run(run_id, fecha)
    marcar_estado(run_id, "investigando")
    angulos = investigar_nicho(run_id)
    marcar_estado(run_id, "produciendo")
    elegido = angulos[0]
    guion = escribir_guion(run_id, elegido)
    carrusel = producir_carrusel(run_id)
    enviar_vista_previa(
        run_id, carrusel["rutas"], f"Pie de post para {run_id}:\n\n{carrusel['pie_de_post']}"
    )
    marcar_estado(run_id, "produciendo")
    textos = producir_textos(run_id, elegido["titulo"], carrusel["pie_de_post"], carrusel["textos"])
    enviar_mensaje(
        run_id,
        "Textos por red (solo se publican si aprobáis):\n\n"
        + "\n\n".join(f"{red.upper()}\n{texto}" for red, texto in textos.items()),
    )
    miniaturas = producir_miniaturas(run_id, elegido["titulo"])
    enviar_vista_previa(run_id, miniaturas["rutas"], miniaturas["resumen"])
    guia = producir_guia(run_id, elegido["titulo"], elegido["fuentes"])
    enviar_documento(run_id, guia["ruta"], f"Guía en PDF: {guia['titulo']}")
    # Aquí irá el resto de la producción: el reel.
    marcar_estado(run_id, "esperando_aprobacion")
    media = sum(guion["notas"].values()) / len(guion["notas"])
    sello = "pasó el control de calidad" if guion["aprobado"] else "NO pasó el control de calidad"
    pedir_aprobacion(
        run_id,
        f"Ángulo: {elegido['titulo']}\nEnfoque: {guion['enfoque']}\n\n"
        f"Gancho: {guion['hook']}\n\n"
        f"Guion v{guion['version']} {sello} (nota media {media:.1f}/10).\n"
        f"Carrusel de {carrusel['diapositivas']} diapositivas listo."
        + (f"\nPendiente: {'; '.join(guion['problemas'])}" if guion["problemas"] else ""),
    )

    plazo = cargar().dias_caducidad_aprobacion * 86400
    mensaje = DBOS.recv(TEMA_APROBACION, timeout_seconds=plazo)
    if mensaje is None:
        guardar_aprobacion(run_id, "caducado", "sistema", None)
        marcar_estado(run_id, "caducada", terminado=True)
        return "caducada"

    decision = mensaje["decision"]
    guardar_aprobacion(run_id, decision, mensaje.get("canal", "desconocido"), mensaje.get("por"))
    aprobado = decision.startswith("aprobado")
    if aprobado:
        marcar_estado(run_id, "publicando")
        pub = publicar(run_id, elegido["titulo"])
        enviar_mensaje(run_id, _resumen_publicacion(pub))
    marcar_estado(run_id, "completada" if aprobado else "archivada", terminado=True)
    return decision
