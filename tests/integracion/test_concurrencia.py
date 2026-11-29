"""Dos procesos escriben a la vez en el mismo fichero SQLite (el servicio y el panel): con WAL y
busy_timeout ninguno recibe `database is locked` y no se pierde ninguna fila."""

import multiprocessing
import os
import sqlite3
from datetime import date
from decimal import Decimal

from fabrica.settings import cargar

CORRIDAS_DEL_SERVICIO = 60
CORRIDAS_DEL_PANEL = 40
CAMBIOS_DE_ESTADO = 5
ESTADOS = ("investigando", "produciendo", "esperando_aprobacion", "aprobada", "publicando")


def _servicio(ruta: str, listo, salida) -> None:
    """Como `fabrica servir`: crea corridas y anota el consumo de cada estación."""
    os.environ["SQLITE_RUTA"] = ruta
    from fabrica.estado import repositorio as repo

    try:
        listo.wait(30)
        for i in range(CORRIDAS_DEL_SERVICIO):
            rid = f"fabrica-prueba-2026-11-29-s{i:03d}"
            repo.crear_run(rid, date(2026, 11, 29))
            repo.guardar_consumo(rid, "guion", "m", 10, 20, Decimal("0.25"))
            repo.guardar_consumo(rid, "carrusel", "m", 10, 20, Decimal("0.25"))
        salida.put(("servicio", None))
    except Exception as e:  # noqa: BLE001 - el error viaja al test, que es quien decide
        salida.put(("servicio", f"{type(e).__name__}: {e}"))


def _panel(ruta: str, listo, salida) -> None:
    """Como el panel: crea sus corridas y las va actualizando mientras el servicio escribe."""
    os.environ["SQLITE_RUTA"] = ruta
    from fabrica.estado import repositorio as repo

    try:
        listo.wait(30)
        ids = [f"fabrica-prueba-2026-11-29-p{i:03d}" for i in range(CORRIDAS_DEL_PANEL)]
        for rid in ids:
            repo.crear_run(rid, date(2026, 11, 29))
        for estado in ESTADOS[:CAMBIOS_DE_ESTADO]:
            for rid in ids:
                repo.actualizar_estado(rid, estado)
        for rid in ids:
            repo.guardar_consumo(rid, "panel", "m", 1, 1, Decimal("0.1"))
        salida.put(("panel", None))
    except Exception as e:  # noqa: BLE001 - igual que arriba
        salida.put(("panel", f"{type(e).__name__}: {e}"))


def test_servicio_y_panel_escriben_a_la_vez_sin_database_is_locked():
    ruta = cargar().sqlite_ruta
    assert not ruta.exists()  # fichero nuevo: los dos procesos compiten también por crearlo
    ctx = multiprocessing.get_context("spawn")
    listo, salida = ctx.Event(), ctx.Queue()
    procesos = [
        ctx.Process(target=destino, args=(str(ruta), listo, salida))
        for destino in (_servicio, _panel)
    ]
    for p in procesos:
        p.start()
    listo.set()
    resultados = dict(salida.get(timeout=120) for _ in procesos)
    for p in procesos:
        p.join(30)

    assert resultados == {"servicio": None, "panel": None}
    assert all(p.exitcode == 0 for p in procesos)
    con = sqlite3.connect(ruta)
    try:
        assert con.execute("pragma journal_mode").fetchone()[0] == "wal"
        assert con.execute("select count(*) from runs").fetchone()[0] == (
            CORRIDAS_DEL_SERVICIO + CORRIDAS_DEL_PANEL
        )
        assert con.execute("select count(*) from consumo_llm").fetchone()[0] == (
            2 * CORRIDAS_DEL_SERVICIO + CORRIDAS_DEL_PANEL
        )
        estados = con.execute("select distinct estado from runs where run_id like '%-29-p%'")
        assert [e[0] for e in estados] == [ESTADOS[CAMBIOS_DE_ESTADO - 1]]
    finally:
        con.close()
