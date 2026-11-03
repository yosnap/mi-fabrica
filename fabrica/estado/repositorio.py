"""Acceso a las tablas del esquema fabrica. Una conexión corta por operación, sin ORM."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date

import psycopg

from fabrica.settings import cargar


@contextmanager
def conexion() -> Iterator[psycopg.Connection]:
    url = cargar().database_url
    if not url:
        raise RuntimeError("Falta DATABASE_URL en el entorno o en ~/.config/mi-fabrica/env")
    with psycopg.connect(url, autocommit=True, connect_timeout=15) as con:
        yield con


def crear_run(run_id: str, fecha: date, nicho: str | None = None) -> None:
    with conexion() as con:
        con.execute(
            "insert into fabrica.runs (run_id, fecha, nicho) values (%s, %s, %s)"
            " on conflict (run_id) do nothing",
            (run_id, fecha, nicho),
        )


def actualizar_estado(run_id: str, estado: str, terminado: bool = False) -> None:
    with conexion() as con:
        con.execute(
            "update fabrica.runs set estado = %s,"
            " terminado = case when %s then now() else terminado end where run_id = %s",
            (estado, terminado, run_id),
        )


def registrar_aprobacion(
    run_id: str, decision: str, canal: str, por: str | None, motivo: str | None = None
) -> None:
    with conexion() as con:
        con.execute(
            "insert into fabrica.aprobaciones (run_id, canal, decision, motivo, decidido_por)"
            " values (%s, %s, %s, %s, %s)",
            (run_id, canal, decision, motivo, por),
        )


def ultimos_runs(limite: int = 5) -> list[tuple]:
    with conexion() as con:
        return con.execute(
            "select run_id, estado, iniciado from fabrica.runs order by iniciado desc limit %s",
            (limite,),
        ).fetchall()
