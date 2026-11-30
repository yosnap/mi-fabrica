"""Acceso a las tablas de la fábrica en SQLite. Una conexión corta por operación, sin ORM."""

import json
import logging
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from fabrica.estado import migraciones
from fabrica.estado.valores import (
    AHORA_SQL,
    a_decimal,
    a_iso,
    a_json,
    a_real,
    de_iso,
    de_json,
)
from fabrica.orquestacion.eventos import perfil_de_run_id
from fabrica.perfiles.ficha import activo as perfil_activo
from fabrica.settings import cargar

log = logging.getLogger("fabrica.estado")

BUSY_TIMEOUT_MS = 5000
# Activar WAL cambia el modo del fichero: si dos procesos lo hacen a la vez al crearlo, uno puede
# recibir "database is locked". Se reintenta unas pocas veces y se hace una vez por proceso y ruta.
INTENTOS_WAL = 5
ESPERA_WAL = 0.2  # segundos
_BASES_PREPARADAS: set[Path] = set()


def _preparar_base(ruta: Path) -> None:
    """Crea la carpeta, deja el fichero en modo WAL (persiste en el fichero) y aplica el esquema."""
    nueva = not ruta.is_file()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    _activar_wal(ruta)
    _aplicar_esquema(ruta)
    _BASES_PREPARADAS.add(ruta)
    if nueva:
        # Una ruta mal escrita crearía una base vacía sin avisar: que quede en el registro.
        log.info("Base SQLite nueva en %s", ruta)


def _activar_wal(ruta: Path) -> None:
    for intento in range(INTENTOS_WAL):
        con = sqlite3.connect(ruta, timeout=BUSY_TIMEOUT_MS / 1000)
        try:
            con.execute("pragma journal_mode = wal")
            break
        except sqlite3.OperationalError:
            if intento == INTENTOS_WAL - 1:
                raise
            time.sleep(ESPERA_WAL * (intento + 1))
        finally:
            con.close()


def _aplicar_esquema(ruta: Path) -> None:
    con = sqlite3.connect(ruta, timeout=BUSY_TIMEOUT_MS / 1000, isolation_level=None)
    try:
        con.execute(f"pragma busy_timeout = {BUSY_TIMEOUT_MS}")
        migraciones.aplicar(con)
    finally:
        con.close()


def _abrir(ruta: Path) -> sqlite3.Connection:
    if ruta not in _BASES_PREPARADAS:
        _preparar_base(ruta)
    # isolation_level=None: las transacciones se gestionan a mano en `conexion`.
    con = sqlite3.connect(ruta, timeout=BUSY_TIMEOUT_MS / 1000, isolation_level=None)
    con.row_factory = sqlite3.Row  # acceso por nombre y por posición; dict(fila) funciona
    con.execute(f"pragma busy_timeout = {BUSY_TIMEOUT_MS}")
    con.execute("pragma foreign_keys = on")
    return con


@contextmanager
def _transaccion(comienzo: str) -> Iterator[sqlite3.Connection]:
    """Conexión corta con una transacción: commit al salir, rollback si hay excepción."""
    con = _abrir(cargar().sqlite_ruta)
    try:
        con.execute(comienzo)
        try:
            yield con
        except BaseException:
            con.execute("rollback")
            raise
        else:
            con.execute("commit")
    finally:
        con.close()


@contextmanager
def conexion() -> Iterator[sqlite3.Connection]:
    """Transacción de escritura: pide el bloqueo al empezar, así dos escritores esperan su turno."""
    with _transaccion("begin immediate") as con:
        yield con


@contextmanager
def lectura() -> Iterator[sqlite3.Connection]:
    """Transacción de solo lectura: no pide el bloqueo de escritura ni espera al servicio."""
    with _transaccion("begin") as con:
        yield con


def crear_run(run_id: str, fecha: date, nicho: str | None = None) -> None:
    with conexion() as con:
        con.execute(
            "insert into runs (run_id, fecha, nicho, perfil) values (?, ?, ?, ?)"
            " on conflict (run_id) do nothing",
            (run_id, a_iso(fecha), nicho, perfil_de_run_id(run_id)),
        )


def actualizar_estado(run_id: str, estado: str, terminado: bool = False) -> None:
    with conexion() as con:
        con.execute(
            "update runs set estado = ?,"
            f" terminado = case when ? then {AHORA_SQL} else terminado end where run_id = ?",
            (estado, terminado, run_id),
        )


def registrar_aprobacion(
    run_id: str, decision: str, canal: str, por: str | None, motivo: str | None = None
) -> None:
    """Una decisión por corrida: repetir (un reintento del paso) no duplica la fila."""
    with conexion() as con:
        con.execute(
            "insert into aprobaciones (run_id, canal, decision, motivo, decidido_por)"
            " select ?, ?, ?, ?, ?"
            " where not exists (select 1 from aprobaciones where run_id = ?)",
            (run_id, canal, decision, motivo, por, run_id),
        )


def titulos_recientes(limite: int = 30) -> list[str]:
    """Títulos de los últimos ángulos propuestos, para no repetir temas."""
    with conexion() as con:
        filas = con.execute(
            "select a.titulo from angulos a join runs r using (run_id)"
            " where r.perfil = ? order by r.iniciado desc, a.id desc limit ?",
            (perfil_activo(), limite),
        ).fetchall()
    return [f[0] for f in filas]


def guardar_angulos(run_id: str, angulos: list[dict]) -> None:
    """Guarda los ángulos de la corrida; el de mayor puntuación queda elegido. Idempotente."""
    with conexion() as con:
        con.execute("delete from angulos where run_id = ?", (run_id,))
        for i, a in enumerate(angulos):
            con.execute(
                "insert into angulos (run_id, titulo, evidencia, fuentes, puntuacion, elegido)"
                " values (?, ?, ?, ?, ?, ?)"
                " on conflict (run_id, titulo) do nothing",
                (
                    run_id,
                    a["titulo"],
                    json.dumps(
                        {
                            "por_que_ahora": a["por_que_ahora"],
                            "publico": a["publico"],
                            "evidencia": a["evidencia"],
                            "consejo": a.get("consejo"),
                            "articulo": a.get("articulo"),
                        },
                        ensure_ascii=False,
                    ),
                    a_json(a["fuentes"]),
                    a["puntuacion"],
                    i == 0,
                ),
            )


def guardar_enfoques(run_id: str, titulo_angulo: str, enfoques: list[dict], elegido: int) -> int:
    """Guarda los enfoques del ángulo elegido (el de hoy y los del banco). Devuelve el id del de hoy."""
    with conexion() as con:
        fila = con.execute(
            "select id from angulos where run_id = ? and titulo = ?",
            (run_id, titulo_angulo),
        ).fetchone()
        if fila is None:
            raise RuntimeError(f"El ángulo {titulo_angulo!r} no está guardado en {run_id}")
        # Idempotente ante reintentos: los guiones dependen de los enfoques, se borran primero.
        con.execute("delete from guiones where run_id = ?", (run_id,))
        con.execute("delete from enfoques where run_id = ?", (run_id,))
        id_hoy = 0
        for i, e in enumerate(enfoques):
            nuevo = con.execute(
                "insert into enfoques (run_id, angulo_id, titulo, resumen, estado)"
                " values (?, ?, ?, ?, ?) returning id",
                (run_id, fila[0], e["titulo"], e["resumen"], "hoy" if i == elegido else "banco"),
            ).fetchone()[0]
            if i == elegido:
                id_hoy = nuevo
        return id_hoy


def guardar_guion(
    run_id: str,
    enfoque_id: int,
    version: int,
    hook: str,
    bloques: list[dict],
    teleprompter: str,
    qc: dict,
    aprobado_qc: bool,
) -> None:
    with conexion() as con:
        con.execute(
            "insert into guiones (run_id, enfoque_id, version, hook, bloques, teleprompter,"
            " qc, aprobado_qc) values (?, ?, ?, ?, ?, ?, ?, ?)"
            " on conflict (run_id, version) do update set hook = excluded.hook,"
            " bloques = excluded.bloques, teleprompter = excluded.teleprompter,"
            " qc = excluded.qc, aprobado_qc = excluded.aprobado_qc",
            (
                run_id,
                enfoque_id,
                version,
                hook,
                json.dumps(bloques, ensure_ascii=False),
                teleprompter,
                json.dumps(qc, ensure_ascii=False),
                aprobado_qc,
            ),
        )


# El guion que vale de una corrida es el que el paso del guion marcó como elegido; las corridas
# anteriores a esa marca siguen con su última versión.
ORDEN_GUION = "coalesce(json_extract(qc, '$.elegida'), 0) desc, version desc"


def teleprompter_final(run_id: str) -> str:
    """Texto del guion que vale de la corrida."""
    with conexion() as con:
        fila = con.execute(
            f"select teleprompter from guiones where run_id = ? order by {ORDEN_GUION} limit 1",
            (run_id,),
        ).fetchone()
    if fila is None:
        raise RuntimeError(f"La corrida {run_id} no tiene guion")
    return fila[0]


def borrar_artefactos(run_id: str, tipos: list[str]) -> None:
    """Olvida los ficheros registrados de esos tipos, para rehacerlos sin restos de un intento previo."""
    with conexion() as con:
        con.execute(
            "delete from artefactos where run_id = ? and tipo in (select value from json_each(?))",
            (run_id, json.dumps(tipos)),
        )


def registrar_artefacto(
    run_id: str, tipo: str, ruta: str, sha256: str, tamano: int, meta: dict | None = None
) -> None:
    """Registra un fichero producido. Idempotente: repetir actualiza el hash y el tamaño."""
    with conexion() as con:
        con.execute(
            "insert into artefactos (run_id, tipo, ruta, sha256, bytes, meta)"
            " values (?, ?, ?, ?, ?, ?)"
            " on conflict (run_id, tipo, ruta) do update set sha256 = excluded.sha256,"
            " bytes = excluded.bytes, meta = excluded.meta",
            (run_id, tipo, ruta, sha256, tamano, json.dumps(meta or {}, ensure_ascii=False)),
        )


def guardar_texto_publicacion(run_id: str, red: str, formato: str, texto: str) -> None:
    """Deja el texto de una red pendiente de aprobación. Repetir actualiza el texto si aún no salió."""
    with conexion() as con:
        con.execute(
            "insert into publicaciones (run_id, red, formato, texto, estado, requiere_aprobacion,"
            " proveedor, perfil) values (?, ?, ?, ?, 'esperando_aprobacion', 1, 'socialbu', ?)"
            " on conflict (run_id, red, formato) do update set texto = excluded.texto"
            " where publicaciones.estado = 'esperando_aprobacion'",
            (run_id, red, formato, texto, perfil_de_run_id(run_id)),
        )


def publicaciones_pendientes(run_id: str, formato: str) -> dict[str, str]:
    """red -> texto de las publicaciones que aún no se han enviado a SocialBu."""
    with conexion() as con:
        filas = con.execute(
            "select red, texto from publicaciones where run_id = ? and formato = ?"
            " and estado in ('esperando_aprobacion', 'fallida')",
            (run_id, formato),
        ).fetchall()
    return dict(filas)


def publicaciones_en_vuelo(run_id: str, formato: str) -> dict[str, str | None]:
    """red -> motivo de las publicaciones cuyo envío empezó y no consta cómo acabó.

    `enviando` se anota antes de crear el post en SocialBu y se sustituye al terminar; `incierta`
    se anota si el resultado es dudoso. En ambos casos el post puede existir, así que no se
    reenvía solo.
    """
    with conexion() as con:
        filas = con.execute(
            "select red, error from publicaciones"
            " where run_id = ? and formato = ? and estado in ('enviando', 'incierta')",
            (run_id, formato),
        ).fetchall()
    return dict(filas)


def cancelar_publicaciones(run_id: str, formato: str | None = None) -> None:
    """Descarta las publicaciones que esperaban aprobación (el paquete se rechazó).

    Con `formato` solo se descartan las de ese formato (p. ej. el reel si se aprueba sin vídeo).
    """
    with conexion() as con:
        con.execute(
            "update publicaciones set estado = 'cancelada'"
            " where run_id = ? and estado = 'esperando_aprobacion'"
            " and (? is null or formato = ?)",
            (run_id, formato, formato),
        )


def marcar_publicacion(
    run_id: str,
    red: str,
    formato: str,
    estado: str,
    id_externo: str | None = None,
    programado_para=None,
    error: str | None = None,
) -> None:
    with conexion() as con:
        con.execute(
            "update publicaciones set estado = ?, id_externo = coalesce(?, id_externo),"
            " programado_para = coalesce(?, programado_para), error = ?,"
            f" aprobado_en = coalesce(aprobado_en, {AHORA_SQL})"
            " where run_id = ? and red = ? and formato = ?",
            (estado, id_externo, a_iso(programado_para), error, run_id, red, formato),
        )


def artefactos_de(run_id: str, tipo: str) -> list[tuple[str, dict]]:
    """(ruta relativa a la carpeta de artefactos, meta) de un tipo de artefacto, en orden de página."""
    with conexion() as con:
        filas = con.execute(
            "select ruta, meta from artefactos where run_id = ? and tipo = ?"
            " order by coalesce(cast(json_extract(meta, '$.pagina') as integer), 0), ruta",
            (run_id, tipo),
        ).fetchall()
    return [(f[0], de_json(f[1], {})) for f in filas]


def estado_de(run_id: str) -> str | None:
    """Estado de la corrida; None si no existe."""
    with conexion() as con:
        fila = con.execute("select estado from runs where run_id = ?", (run_id,)).fetchone()
    return fila[0] if fila else None


def tomar_para_enviar(run_id: str, desde: tuple[str, ...]) -> str | None:
    """Pasa la corrida a «publicando» si está en uno de los estados `desde`, de forma atómica.

    Devuelve el estado que tenía; None si no estaba en ninguno (otro envío en marcha, o no existe).
    """
    with conexion() as con:
        # `conexion` abre la transacción con `begin immediate`: nadie más escribe entre la lectura y el cambio.
        fila = con.execute("select estado from runs where run_id = ?", (run_id,)).fetchone()
        if fila is None or fila[0] not in desde:
            return None
        con.execute(
            "update runs set estado = 'publicando', terminado = null where run_id = ?", (run_id,)
        )
    return fila[0] if fila else None


def titulo_elegido(run_id: str) -> str | None:
    with conexion() as con:
        fila = con.execute(
            "select titulo from angulos where run_id = ? and elegido = 1", (run_id,)
        ).fetchone()
    return fila[0] if fila else None


def consejo_elegido(run_id: str) -> str | None:
    """El consejo del ángulo elegido de la corrida; None si no lo trae (corridas anteriores)."""
    with conexion() as con:
        fila = con.execute(
            "select json_extract(evidencia, '$.consejo') from angulos where run_id = ? and elegido = 1",
            (run_id,),
        ).fetchone()
    return fila[0] if fila and fila[0] else None


def articulo_elegido(run_id: str) -> dict | None:
    """El artículo del blog del que parte la corrida (url, titulo, texto); None si no lo trae."""
    with conexion() as con:
        fila = con.execute(
            "select json_extract(evidencia, '$.articulo') from angulos where run_id = ? and elegido = 1",
            (run_id,),
        ).fetchone()
    articulo = de_json(fila[0]) if fila else None
    return articulo if isinstance(articulo, dict) else None


def ultimos_runs(limite: int = 5) -> list[tuple]:
    with lectura() as con:
        filas = con.execute(
            "select run_id, estado, iniciado from runs where perfil = ?"
            " order by iniciado desc limit ?",
            (perfil_activo(), limite),
        ).fetchall()
    return [(f[0], f[1], de_iso(f[2])) for f in filas]


def guardar_consumo(
    run_id: str | None,
    estacion: str,
    modelo: str,
    tokens_entrada: int | None,
    tokens_salida: int | None,
    coste_usd: Decimal | None,
) -> None:
    perfil = perfil_de_run_id(run_id) if run_id else perfil_activo()
    with conexion() as con:
        con.execute(
            "insert into consumo_llm"
            " (run_id, estacion, modelo, tokens_entrada, tokens_salida, coste_usd, perfil)"
            " values (?, ?, ?, ?, ?, ?, ?)",
            (run_id, estacion, modelo, tokens_entrada, tokens_salida, a_real(coste_usd), perfil),
        )


def coste_por_estacion(run_id: str) -> dict[str, Decimal]:
    """Coste en USD de la corrida por estación; las llamadas sin coste conocido suman cero."""
    with conexion() as con:
        filas = con.execute(
            "select estacion, coalesce(sum(coste_usd), 0) from consumo_llm"
            " where run_id = ? group by estacion order by 2 desc, 1",
            (run_id,),
        ).fetchall()
    return {f[0]: a_decimal(f[1]) for f in filas}


def coste_del_dia(dia: date, zona: str, perfil: str | None = None) -> Decimal:
    """Coste del perfil (el activo por defecto) en ese día natural, en la zona horaria indicada."""
    inicio = datetime.combine(dia, datetime.min.time(), tzinfo=ZoneInfo(zona))
    fin = datetime.combine(dia + timedelta(days=1), datetime.min.time(), tzinfo=ZoneInfo(zona))
    with conexion() as con:
        fila = con.execute(
            "select coalesce(sum(coste_usd), 0) from consumo_llm"
            " where creado >= ? and creado < ? and perfil = ?",
            (a_iso(inicio), a_iso(fin), perfil or perfil_activo()),
        ).fetchone()
    return a_decimal(fila[0])


def guardar_motivo(run_id: str, motivo: str) -> bool:
    with conexion() as con:
        cur = con.execute(
            "update aprobaciones set motivo = ?"
            " where run_id = ? and decision = 'rechazado' and motivo is null",
            (motivo, run_id),
        )
        return cur.rowcount == 1


def motivos_de_rechazo(limite: int = 8) -> list[str]:
    """Los últimos motivos que Paulo dio al rechazar: reglas que las próximas piezas deben cumplir."""
    with conexion() as con:
        filas = con.execute(
            "select motivo from aprobaciones where decision = 'rechazado' and motivo is not null"
            " order by decidido_en desc limit ?",
            (limite,),
        ).fetchall()
    return [f[0] for f in filas]


def guia_alojada(run_id: str) -> dict | None:
    """Estado de la guía alojada de la corrida: almacén, URL y error; None si no se ha intentado."""
    with conexion() as con:
        fila = con.execute(
            "select almacen, url, error from guias_alojadas where run_id = ?", (run_id,)
        ).fetchone()
    return {"almacen": fila[0], "url": fila[1], "error": fila[2]} if fila else None


def guardar_guia_alojada(
    run_id: str, almacen: str, url: str | None = None, error: str | None = None
) -> None:
    """Anota la URL de la guía o el motivo por el que no se subió. Una URL ya guardada nunca se pisa."""
    with conexion() as con:
        con.execute(
            "insert into guias_alojadas (run_id, almacen, url, error) values (?, ?, ?, ?)"
            " on conflict (run_id) do update set almacen = excluded.almacen, url = excluded.url,"
            " error = excluded.error, actualizado = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"
            " where guias_alojadas.url is null",
            (run_id, almacen, url, error),
        )
