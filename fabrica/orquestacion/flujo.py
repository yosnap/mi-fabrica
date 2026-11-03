"""Flujo nocturno. Solo encadena pasos y decide; todo el trabajo real vive en los pasos."""

import logging
from datetime import date

from dbos import DBOS

from fabrica.busqueda.brave import BuscadorBrave
from fabrica.canales.telegram import Telegram
from fabrica.estaciones.investigacion import investigar
from fabrica.estado import repositorio as repo
from fabrica.llm.clientes import crear_cliente
from fabrica.orquestacion.eventos import TEMA_APROBACION
from fabrica.settings import cargar, modelo_para

log = logging.getLogger("fabrica.flujo")


@DBOS.step()
def registrar_run(run_id: str, fecha: str) -> None:
    repo.crear_run(run_id, date.fromisoformat(fecha))


@DBOS.step()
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


@DBOS.step()
def guardar_aprobacion(run_id: str, decision: str, canal: str, por: str | None) -> None:
    repo.registrar_aprobacion(run_id, decision, canal, por)


@DBOS.workflow()
def corre_la_fabrica(run_id: str, fecha: str) -> str:
    registrar_run(run_id, fecha)
    marcar_estado(run_id, "investigando")
    angulos = investigar_nicho(run_id)
    # Aquí irán las demás estaciones: enfoques, guion, calidad y producción.
    marcar_estado(run_id, "esperando_aprobacion")
    elegido = angulos[0]
    pedir_aprobacion(
        run_id,
        f"Ángulo elegido para {run_id}:\n{elegido['titulo']}\n\n"
        f"Por qué ahora: {elegido['por_que_ahora']}\n\n"
        f"Otros {len(angulos) - 1} ángulos guardados.",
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
    marcar_estado(run_id, "completada" if aprobado else "archivada", terminado=True)
    return decision
