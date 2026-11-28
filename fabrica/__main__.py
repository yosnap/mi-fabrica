"""Punto de entrada: fabrica <comando>."""

import logging
import signal
import threading
from datetime import date, datetime
from importlib.metadata import version
from pathlib import Path
from zoneinfo import ZoneInfo

import typer

from fabrica.orquestacion.eventos import (
    COLA,
    DECISIONES,
    TEMA_APROBACION,
    mensaje_aprobacion,
    perfil_de_run_id,
    run_id_para,
)
from fabrica.perfiles.ficha import PERFIL_POR_DEFECTO
from fabrica.perfiles.ficha import activo as perfil_activo
from fabrica.perfiles.ficha import cargar as cargar_ficha
from fabrica.settings import cargar, proveedor_listo

app = typer.Typer(help="Fábrica de contenido automática.")
telegram_app = typer.Typer(help="Bot de Telegram para aprobar paquetes.")
servicio_app = typer.Typer(help="Servicio de macOS que mantiene viva la fábrica.")
video_app = typer.Typer(help="Edición automática del vídeo largo.")
competencia_app = typer.Typer(help="Descubrimiento y vigilancia de la competencia.")
ideas_app = typer.Typer(help="Ideas de contenido con fuente, a partir de la competencia.")
radar_app = typer.Typer(help="Radar semanal de la competencia.")
senales_app = typer.Typer(help="Señales del mercado: lo que pide y pregunta tu público.")
cerebro_app = typer.Typer(help="Conocimiento del perfil en el cerebro de AgoraOne (MCP).")
app.add_typer(telegram_app, name="telegram")
app.add_typer(servicio_app, name="servicio")
app.add_typer(video_app, name="video-largo")
app.add_typer(competencia_app, name="competencia")
app.add_typer(ideas_app, name="ideas")
app.add_typer(radar_app, name="radar")
app.add_typer(senales_app, name="senales")
app.add_typer(cerebro_app, name="cerebro")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# httpx escribe la URL de cada petición y la de Telegram lleva el token del bot: nunca debe llegar a un log.
for _nombre in ("httpx", "httpx2", "httpcore"):
    logging.getLogger(_nombre).setLevel(logging.WARNING)


def _cliente_dbos():
    from dbos import DBOSClient

    return DBOSClient(system_database_url=cargar().database_url)


@app.callback()
def principal() -> None:
    """Fábrica de contenido automática."""


@app.command()
def estado() -> None:
    """Muestra qué configuración falta y las últimas corridas."""
    a = cargar()
    typer.echo(f"mi-fabrica {version('mi-fabrica')}")
    for nombre, ok in (
        ("DATABASE_URL", bool(a.database_url)),
        (f"clave del proveedor activo ({a.llm_proveedor})", proveedor_listo(a)),
        ("TELEGRAM_BOT_TOKEN", bool(a.telegram_bot_token)),
        ("TELEGRAM_CHAT_ID", a.telegram_chat_id is not None),
    ):
        typer.echo(f"{nombre}: {'definida' if ok else 'falta'}")
    from fabrica.produccion.carrusel_png import navegador_instalado

    typer.echo(
        "Chromium para imágenes: "
        + ("instalado" if navegador_instalado() else "FALTA: uv run playwright install chromium")
    )
    from fabrica.produccion.fotos import expresiones_disponibles

    try:
        typer.echo(f"Catálogo de fotos: {len(expresiones_disponibles(a.fotos_dir))} expresiones")
    except RuntimeError as e:
        typer.echo(f"Catálogo de fotos: FALTA ({e})")
    typer.echo(
        f"YOUTUBE_API_KEY: {'definida' if a.youtube_api_key else 'falta (YouTube se omite)'}"
    )
    if a.database_url:
        from fabrica.estado.repositorio import coste_del_dia, coste_por_estacion, ultimos_runs
        from fabrica.llm.consumo import formatear_usd

        zona = ZoneInfo(a.zona_horaria)
        for run_id, est, inicio in ultimos_runs():
            nota = "  (para repetirla: fabrica correr --forzar)" if est == "fallida" else ""
            por_estacion = coste_por_estacion(run_id)
            coste = formatear_usd(sum(por_estacion.values()))
            typer.echo(
                f"  {run_id}  {est}  {inicio.astimezone(zona):%Y-%m-%d %H:%M}  {coste}{nota}"
            )
            for estacion, importe in por_estacion.items():
                typer.echo(f"      {estacion}: {formatear_usd(importe)}")
        gastado_hoy = coste_del_dia(datetime.now(zona).date(), a.zona_horaria)
        tope = cargar_ficha().tope_diario_usd
        limite = f" de {formatear_usd(tope)}" if tope is not None else ""
        typer.echo(f"Coste acumulado hoy: {formatear_usd(gastado_hoy)}{limite}")
        from fabrica.vigilancia import repositorio as competencia

        try:
            r = competencia.resumen()
            typer.echo(
                f"Competencia: {r['aprobado']} vigilados, {r['propuesto']} por decidir, "
                f"{r['descartado']} descartados, {r['piezas']} piezas guardadas"
            )
        except Exception:  # noqa: BLE001 - sin las tablas (migración pendiente) `estado` sigue funcionando
            typer.echo("Competencia: tablas sin crear (aplica migraciones/0004_competencia.sql)")
        from fabrica.senales import repositorio as senales

        try:
            r = senales.resumen()
            typer.echo(
                f"Señales del mercado: {r['aprendizaje']} de aprendizaje, {r['necesidad']} de "
                f"necesidad, {r['queja']} quejas, {r['tendencia']} tendencias"
            )
        except Exception:  # noqa: BLE001 - sin la tabla (migración pendiente) `estado` sigue funcionando
            typer.echo("Señales del mercado: tabla sin crear (aplica migraciones/0008_senales.sql)")


@app.command()
def servir() -> None:
    """Proceso siempre vivo: programación nocturna, flujos y bot de Telegram."""
    from dbos import DBOS

    from fabrica.canales.bots import bot_de
    from fabrica.canales.oyentes import manejadores_de
    from fabrica.orquestacion.arranque import iniciar_dbos
    from fabrica.orquestacion.programacion import aplicar_programacion
    from fabrica.perfiles.claves import perfiles_con_bot

    iniciar_dbos()
    aplicar_programacion()
    parar = threading.Event()
    a = cargar()
    hilos_bot: dict[str, threading.Thread] = {}
    for perfil in perfiles_con_bot():
        bot = bot_de(perfil)
        if bot is None:
            continue
        reenviar, decidir_competidor, decidir_idea, registrar_motivo = manejadores_de(perfil)
        hilo = threading.Thread(
            target=bot.escuchar,
            args=(reenviar, parar, decidir_competidor, decidir_idea, registrar_motivo),
            daemon=True,
        )
        hilo.start()
        hilos_bot[perfil] = hilo
        typer.echo(f"Bot de Telegram de {perfil} escuchando")
    if not hilos_bot:
        typer.echo("Telegram sin configurar: aprueba con `fabrica aprobar <run_id>`")
    from fabrica.panel.servidor import arrancar_en_hilo, url

    panel = arrancar_en_hilo(a)
    if panel is not None:
        typer.echo(f"Panel en {url(a)}")
    for senal in (signal.SIGINT, signal.SIGTERM):
        signal.signal(senal, lambda *_: parar.set())
    typer.echo("Fábrica en marcha")
    while not parar.wait(30):
        caidos = [p for p, h in hilos_bot.items() if not h.is_alive()]
        if caidos:
            # Sin el bot nadie recibe los clics de aprobación: salir hace que launchd reinicie el servicio.
            typer.echo(
                f"El hilo del bot de {', '.join(caidos)} se ha parado; salgo para que me reinicien"
            )
            DBOS.destroy()
            raise typer.Exit(1)
    if panel is not None:
        panel.should_exit = True
    DBOS.destroy()


@app.command()
def panel() -> None:
    """Abre el panel visual en el navegador (lo sirve el proceso `servir`)."""
    import webbrowser

    from fabrica.panel.servidor import url

    a = cargar()
    if not a.panel_activo:
        typer.echo("El panel está desactivado (PANEL_ACTIVO=false).")
        raise typer.Exit(1)
    from fabrica.panel import acceso

    if not acceso.Acceso().hay_clave():
        typer.echo("Aún no hay contraseña: créala con `fabrica panel-clave` para poder entrar.")
    typer.echo(f"Panel en {url(a)}")
    webbrowser.open(url(a))


@app.command("panel-clave")
def panel_clave() -> None:
    """Crea o cambia la contraseña del panel. La escribes tú aquí y solo se guarda su resumen cifrado."""
    from fabrica.panel import acceso

    clave = typer.prompt(
        f"Contraseña nueva (mínimo {acceso.MIN_CLAVE} caracteres)",
        hide_input=True,
        confirmation_prompt=True,
    )
    try:
        acceso.guardar_clave(clave)
    except acceso.ClaveInvalida as e:
        typer.echo(str(e))
        raise typer.Exit(1) from None
    typer.echo(
        f"Contraseña guardada en {acceso.FICHERO_ACCESO}. Las sesiones abiertas se han cerrado."
    )


def id_antiguo(dia: date) -> str:
    return f"fabrica-{dia.isoformat()}"


def corrida_antigua_de_hoy(cliente, perfil: str, dia: date) -> bool:
    """La corrida de hoy con el id anterior a los perfiles: solo existe para codeia."""
    if perfil != PERFIL_POR_DEFECTO:
        return False
    antiguo = id_antiguo(dia)
    return any(w.workflow_id == antiguo for w in cliente.list_workflows(workflow_id_prefix=antiguo))


@app.command()
def correr(
    forzar: bool = typer.Option(
        False,
        help="Crea otra corrida aunque ya exista la de hoy (hace falta también para repetir una fallida).",
    ),
) -> None:
    """Encarga una corrida ahora al proceso `servir`. Sin --forzar no repite el día de hoy."""
    from dbos import EnqueueOptions

    hoy: date = datetime.now(ZoneInfo(cargar().zona_horaria)).date()
    sufijo = datetime.now().strftime("%H%M%S") if forzar else ""
    perfil = perfil_activo()
    run_id = run_id_para(perfil, hoy, sufijo)
    cliente = _cliente_dbos()
    if not forzar and corrida_antigua_de_hoy(cliente, perfil, hoy):
        typer.echo(f"Ya hay una corrida de hoy ({id_antiguo(hoy)}). Usa --forzar para crear otra.")
        raise typer.Exit(1)
    cliente.enqueue(
        EnqueueOptions(queue_name=COLA, workflow_name="corre_la_fabrica", workflow_id=run_id),
        run_id,
        hoy.isoformat(),
    )
    typer.echo(f"Encargada la corrida {run_id}. Debe estar en marcha `fabrica servir`.")


@app.command()
def aprobar(
    run_id: str,
    decision: str = typer.Option("aprobado", help=f"Una de: {', '.join(DECISIONES)}"),
) -> None:
    """Aprueba o rechaza un paquete desde la terminal (respaldo de Telegram)."""
    if decision not in DECISIONES:
        raise typer.BadParameter(f"Debe ser una de: {', '.join(DECISIONES)}")
    _cliente_dbos().send(run_id, mensaje_aprobacion(decision, "terminal", "cli"), TEMA_APROBACION)
    typer.echo(f"Enviada la decisión '{decision}' a {run_id}")


@app.command()
def reel(
    run_id: str,
    nueva_voz: bool = typer.Option(
        False, "--nueva-voz", help="Vuelve a escribir el texto y a generar la voz (gasta créditos)"
    ),
) -> None:
    """Genera el reel con voz de una corrida existente; reutiliza la voz ya generada si la hay.

    Si escribe el texto de nuevo, lo construye sobre el consejo guardado de la corrida."""
    from fabrica.estado import repositorio as repo
    from fabrica.perfiles import ficha
    from fabrica.produccion.reel import producir_reel

    with ficha.en_perfil(perfil_de_run_id(run_id)):
        resultado = producir_reel(run_id, nueva_voz, consejo=repo.consejo_elegido(run_id))
    typer.echo(f"Reel: {resultado.ruta.resolve()} ({resultado.duracion:.1f} s)")
    typer.echo(f"Caracteres de voz gastados: {resultado.caracteres_voz}")
    for aviso in resultado.avisos:
        typer.echo(f"Aviso: {aviso}")


@app.command()
def enviar(
    run_id: str,
    si: bool = typer.Option(False, "--si", help="No pregunta (solo si ya lo has revisado)"),
) -> None:
    """Envía a SocialBu el carrusel y el reel de una corrida aprobada, tras revisarlos."""
    from fabrica.orquestacion.flujo import enviar_corrida
    from fabrica.publicacion.destinos import SinDestinos

    destino = "borradores"
    if not si and not typer.confirm(
        f"¿Has revisado el contenido de artefactos/{run_id}/ y quieres enviarlo a SocialBu "
        f"como {destino}?"
    ):
        typer.echo("No se ha enviado nada.")
        raise typer.Exit(1)
    try:
        typer.echo(enviar_corrida(run_id))
    except (ValueError, SinDestinos) as e:
        raise typer.BadParameter(str(e)) from None


@app.command("publicar-reel")
def publicar_reel_cmd(run_id: str) -> None:
    """Envía a SocialBu el reel ya generado de una corrida (siempre como borrador)."""
    from fabrica.perfiles import ficha

    with ficha.en_perfil(perfil_de_run_id(run_id)):
        _publicar_reel(run_id)


def _publicar_reel(run_id: str) -> None:
    from datetime import UTC, datetime

    from fabrica.estado import repositorio as repo
    from fabrica.orquestacion.flujo import enviar_reel
    from fabrica.publicacion.carrusel import proxima_publicacion
    from fabrica.publicacion.destinos import SinDestinos, destinos_de
    from fabrica.publicacion.reel import textos_reel

    artefactos = repo.artefactos_de(run_id, "reel")
    if not artefactos:
        raise typer.BadParameter(
            f"La corrida {run_id} no tiene reel: ejecuta `fabrica reel {run_id}`"
        )
    if repo.estado_de(run_id) not in ("aprobada", "completada", "fallida"):
        raise typer.BadParameter(f"La corrida {run_id} no está aprobada: no se envía nada.")
    if not typer.confirm(f"¿Has revisado el reel de {run_id} y quieres enviarlo a SocialBu?"):
        typer.echo("No se ha enviado nada.")
        raise typer.Exit(1)
    try:
        redes = destinos_de(perfil_de_run_id(run_id), "reel")
    except SinDestinos as e:
        raise typer.BadParameter(str(e)) from None
    enlace = (repo.articulo_elegido(run_id) or {}).get("url")
    for red, texto in textos_reel(artefactos[0][1]["titulo"], redes, enlace).items():
        repo.guardar_texto_publicacion(run_id, red, "reel", texto)
    a = cargar()
    publicar_en = proxima_publicacion(datetime.now(UTC), a.hora_publicacion, a.zona_horaria)
    resultado = enviar_reel(run_id, a, publicar_en)
    if resultado is None:
        typer.echo("El reel de esta corrida no tiene nada pendiente de enviar.")
        return
    typer.echo(
        f"Modo: {resultado['modo']}. Enviado a: {', '.join(resultado['ok']) or 'ninguna red'}"
    )
    for red, error in resultado["fallidas"].items():
        typer.echo(f"Falló {red}: {error}")
    for red in resultado["inciertas"]:
        typer.echo(f"Incierto {red}: revísalo en SocialBu antes de reenviar")


@telegram_app.command("vincular")
def telegram_vincular(
    perfil: str = typer.Option(
        None, "--perfil", help="Perfil cuyo bot se vincula (por defecto, el activo)."
    ),
) -> None:
    """Espera un mensaje al bot del perfil, guarda su chat_id en el env del perfil y confirma."""
    from fabrica.canales.bots import bot_de
    from fabrica.perfiles import claves, ficha

    perfil = perfil or perfil_activo()
    try:
        bot = bot_de(perfil, exigir_chat=False)
        if bot is None:
            raise typer.BadParameter(f"Falta TELEGRAM_BOT_TOKEN en {claves.ruta_env(perfil)}")
        typer.echo("Escribe cualquier mensaje a tu bot en Telegram (espero 2 minutos)...")
        chat_id, nombre = bot.vincular()
        # Quien escriba primero queda autorizado a aprobar: se confirma que es la persona esperada.
        if not typer.confirm(f"Ha escrito {nombre or 'alguien'} (chat {chat_id}). ¿Es tu cuenta?"):
            typer.echo("No se ha vinculado nada. Vuelve a ejecutarlo y escribe solo tú al bot.")
            raise typer.Exit(1)
        claves.guardar_chat(perfil, chat_id)
        confirmacion = bot_de(perfil, chat_id=chat_id)
        if confirmacion is not None:
            confirmacion.enviar_texto(f"Vinculado, {nombre}. La fábrica te avisará aquí.")
    except (claves.ClavesInvalidas, ficha.FichaInvalida) as e:
        raise typer.BadParameter(str(e)) from None
    typer.echo(f"Vinculado con {nombre}")


@video_app.command("encargar")
def video_largo_encargar(ruta: Path) -> None:
    """Encarga ahora la edición de un vídeo (sin esperar a la hora programada) al proceso `servir`."""
    from dbos import EnqueueOptions

    from fabrica.orquestacion.video_largo import COLA_VIDEO
    from fabrica.video_largo.carpeta import id_flujo, id_para_encargo, nombre_valido

    video = ruta.expanduser().resolve()
    if not video.is_file() or video.suffix.lower() != ".mp4":
        raise typer.BadParameter(f"No es un .mp4: {video}")
    if not nombre_valido(video.name):
        raise typer.BadParameter(
            "El nombre no puede ser «video» más números ni llevar $ ` \" ' \\ ; & | < > * ? ! # "
            "{ } [ ] ( ) ~: renombra el fichero."
        )
    cliente = _cliente_dbos()
    base = id_flujo(video)
    previos = {w.workflow_id: w.status for w in cliente.list_workflows(workflow_id_prefix=base)}
    flujo_id = id_para_encargo(base, previos)
    if flujo_id is None:
        typer.echo(f"Ya hay una edición de este vídeo en marcha o terminada: {previos}")
        raise typer.Exit(1)
    cliente.enqueue(
        EnqueueOptions(
            queue_name=COLA_VIDEO, workflow_name="procesar_video_largo", workflow_id=flujo_id
        ),
        str(video),
    )
    typer.echo(f"Encargada la edición {flujo_id}. Debe estar en marcha `fabrica servir`.")


@servicio_app.command("instalar")
def servicio_instalar() -> None:
    """Instala y arranca el servicio de launchd."""
    from fabrica import servicio

    typer.echo(servicio.instalar())


@servicio_app.command("desinstalar")
def servicio_desinstalar() -> None:
    from fabrica import servicio

    typer.echo(servicio.desinstalar())


@servicio_app.command("estado")
def servicio_estado() -> None:
    from fabrica import servicio

    typer.echo(servicio.estado())


@competencia_app.command("descubrir")
def competencia_descubrir() -> None:
    """Busca candidatos y los manda a Telegram para que decidas si se vigilan."""
    from fabrica.vigilancia.servicio import proponer_competidores

    typer.echo(proponer_competidores(cargar()))


@competencia_app.command("vigilar")
def competencia_vigilar() -> None:
    """Guarda las piezas recientes de los competidores aprobados."""
    from fabrica.vigilancia.servicio import resumen_vigilancia, vigilar_competidores

    typer.echo(resumen_vigilancia(vigilar_competidores(cargar())))


@competencia_app.command("revisar")
def competencia_revisar() -> None:
    """Actualiza la lista: busca cuentas nuevas en todas las redes y avisa de las que han perdido tirón."""
    from fabrica.vigilancia.servicio import revisar_competidores

    typer.echo(revisar_competidores(cargar()))


@competencia_app.command("anadir-tiktok")
def competencia_anadir_tiktok(usuario: str) -> None:
    """Añade una cuenta de TikTok (por ejemplo `@midudev`) a la vigilancia, ya aprobada."""
    from fabrica.vigilancia.modelos import ErrorFuente
    from fabrica.vigilancia.servicio import anadir_tiktok

    try:
        typer.echo(anadir_tiktok(usuario))
    except ErrorFuente as e:
        typer.echo(f"No se pudo añadir: {e}")
        raise typer.Exit(1) from None


@senales_app.command("recoger")
def senales_recoger() -> None:
    """Recoge comentarios de la competencia y búsquedas web, y guarda las señales útiles."""
    from fabrica.senales.servicio import recoger_senales

    typer.echo(recoger_senales(cargar()))


@senales_app.command("listar")
def senales_listar(
    tipo: str = typer.Option("", help="aprendizaje, necesidad, queja o tendencia"),
) -> None:
    """Muestra las señales guardadas más recientes."""
    from fabrica.senales import repositorio as senales
    from fabrica.senales.modelos import TIPOS

    if tipo and tipo not in TIPOS:
        typer.echo(f"Tipo no válido: usa {', '.join(TIPOS)}.")
        raise typer.Exit(1)
    filas = [s for s in senales.recientes(dias=365, limite=60) if not tipo or s.tipo == tipo]
    if not filas:
        typer.echo("Sin señales guardadas: ejecuta `fabrica senales recoger`.")
    for s in filas:
        typer.echo(f"[{s.id}] {s.tipo} · {s.tema}\n    {s.url}")


@competencia_app.command("listar")
def competencia_listar() -> None:
    """Muestra los competidores por estado."""
    from fabrica.vigilancia import repositorio as competencia

    for estado_ in competencia.ESTADOS:
        filas = competencia.por_estado(estado_)
        typer.echo(f"{estado_} ({len(filas)})")
        for c in filas:
            typer.echo(f"  {c.id}  {c.plataforma}  {c.nombre}  {c.url}")


def _decidir_competidor(competidor_id: int, estado_: str) -> None:
    from fabrica.vigilancia import repositorio as competencia

    if not competencia.decidir(competidor_id, estado_):
        typer.echo("No existe o ya estaba decidido")
        raise typer.Exit(1)
    typer.echo(f"Competidor {competidor_id}: {estado_}")


@competencia_app.command("aprobar")
def competencia_aprobar(competidor_id: int) -> None:
    """Aprueba un competidor propuesto (alternativa al botón de Telegram)."""
    _decidir_competidor(competidor_id, "aprobado")


@competencia_app.command("descartar")
def competencia_descartar(competidor_id: int) -> None:
    """Descarta un competidor propuesto."""
    _decidir_competidor(competidor_id, "descartado")


@competencia_app.command("dejar")
def competencia_dejar(competidor_id: int) -> None:
    """Deja de vigilar a un competidor ya aprobado."""
    from fabrica.vigilancia import repositorio as competencia

    if not competencia.dejar(competidor_id):
        typer.echo("No existe o no estaba aprobado")
        raise typer.Exit(1)
    typer.echo(f"Competidor {competidor_id}: ya no se vigila")


@ideas_app.command("generar")
def ideas_generar(
    articulo: str = typer.Option(
        None,
        "--articulo",
        help="URL del artículo del blog del que partir (por defecto, el más reciente sin usar)",
    ),
) -> None:
    """Propone ideas desde un artículo del blog del perfil y manda el ranking a Telegram."""
    from fabrica.ideas.servicio import generar_ideas

    try:
        typer.echo(generar_ideas(cargar(), articulo))
    except ValueError as e:
        typer.echo(str(e))
        raise typer.Exit(1) from None


@ideas_app.command("listar")
def ideas_listar() -> None:
    """Muestra las ideas propuestas y las guardadas, de mayor a menor puntuación."""
    from fabrica.ideas import repositorio as ideas

    for estado_ in ("propuesta", "guardada"):
        filas = ideas.por_estado(estado_)
        typer.echo(f"{estado_} ({len(filas)})")
        for i in filas:
            typer.echo(f"  {i.id}  {i.puntuacion}/10  {i.titulo}  ({len(i.piezas)} fuentes)")


def _decidir_idea(idea_id: int, estado_: str) -> None:
    from fabrica.ideas import repositorio as ideas

    if not ideas.decidir(idea_id, estado_):
        typer.echo("No existe o ya estaba decidida")
        raise typer.Exit(1)
    typer.echo(f"Idea {idea_id}: {estado_}")


@ideas_app.command("guardar")
def ideas_guardar(idea_id: int) -> None:
    """Guarda una idea propuesta (alternativa al botón de Telegram)."""
    _decidir_idea(idea_id, "guardada")


@ideas_app.command("descartar")
def ideas_descartar(idea_id: int) -> None:
    """Descarta una idea propuesta."""
    _decidir_idea(idea_id, "descartada")


@radar_app.command("correr")
def radar_correr(
    perfil: str = typer.Option(
        None, "--perfil", help="Perfil cuyo radar se corre (por defecto, el activo)."
    ),
) -> None:
    """Puntúa lo que ha publicado la competencia esta semana y manda el resumen al bot del perfil."""
    from fabrica.perfiles import ficha
    from fabrica.radar.servicio import correr_radar, enviar_resumen

    try:
        perfil = ficha.validar_nombre(perfil or perfil_activo())
        texto = correr_radar(perfil)
    except ficha.FichaInvalida as e:
        typer.echo(str(e))
        raise typer.Exit(1) from None
    typer.echo(texto)
    if not enviar_resumen(perfil, texto):
        typer.echo(
            f"\nEl perfil {perfil} no tiene bot con chat vinculado: el resumen no se ha enviado."
        )


@cerebro_app.command("estado")
def cerebro_estado(
    perfil: str = typer.Option(
        None,
        "--perfil",
        help="Perfil cuya ficha `[cerebro]` se comprueba (por defecto, el activo).",
    ),
) -> None:
    """Comprueba la conexión MCP con el cerebro de AgoraOne y la configuración del perfil."""
    from fabrica.fuentes.cerebro import estado_cerebro
    from fabrica.perfiles import ficha

    try:
        nombre = ficha.validar_nombre(perfil or perfil_activo())
        datos = ficha.cargar(nombre)
    except ficha.FichaInvalida as e:
        typer.echo(str(e))
        raise typer.Exit(1) from None
    if datos.cerebro is None:
        typer.echo(f"Perfil {nombre}: sin bloque [cerebro] en perfil.toml")
    else:
        estado_txt = "activo" if datos.cerebro.activo else "inactivo"
        carpetas = ", ".join(datos.cerebro.carpetas) or "(ninguna)"
        typer.echo(f"Perfil {nombre}: [cerebro] {estado_txt} · carpetas: {carpetas}")
    est = estado_cerebro(cargar())
    if est.disponible:
        sem = "sí" if est.busqueda_semantica else "no"
        typer.echo(
            f"MCP cerebro disponible: {est.notas_disponibles} notas, búsqueda semántica: {sem}"
        )
    else:
        typer.echo(f"MCP cerebro no disponible: {est.aviso}")


@cerebro_app.command("buscar")
def cerebro_buscar(
    consulta: str = typer.Argument(..., help="Tema o palabras que buscar en el cerebro."),
    perfil: str = typer.Option(
        None, "--perfil", help="Perfil cuyas carpetas se aplican (por defecto, el activo)."
    ),
) -> None:
    """Busca notas en el cerebro filtradas por las carpetas del perfil."""
    from fabrica.fuentes.cerebro import consultar
    from fabrica.perfiles import ficha

    try:
        nombre = ficha.validar_nombre(perfil or perfil_activo())
        datos = ficha.cargar(nombre)
    except ficha.FichaInvalida as e:
        typer.echo(str(e))
        raise typer.Exit(1) from None
    if datos.cerebro is None or not datos.cerebro.activo:
        typer.echo(f"El perfil {nombre} no tiene [cerebro] activo en perfil.toml.")
        raise typer.Exit(1)
    res = consultar(consulta, datos.cerebro, cargar())
    typer.echo(
        f"Resultados en {list(datos.cerebro.carpetas)}: {len(res.notas)} leídas "
        f"({res.filtradas} tras filtrar de {res.total_sin_filtrar} sin filtrar)"
    )
    if res.aviso:
        typer.echo(f"Aviso: {res.aviso}")
    for nota in res.notas:
        typer.echo(f"- [{nota.carpeta}] {nota.titulo} ({len(nota.texto)} caracteres)")


if __name__ == "__main__":
    app()
