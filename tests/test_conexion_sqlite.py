import sqlite3
import threading

import pytest

from fabrica.estado import repositorio
from fabrica.settings import Settings


@pytest.fixture
def ruta(tmp_path, monkeypatch):
    destino = tmp_path / "datos" / "nueva" / "fabrica.sqlite"
    monkeypatch.setattr(repositorio, "cargar", lambda: Settings(sqlite_ruta=destino))
    repositorio._BASES_PREPARADAS.clear()
    return destino


def test_crea_la_carpeta_y_aplica_los_pragmas(ruta):
    with repositorio.conexion() as con:
        assert con.execute("pragma journal_mode").fetchone()[0] == "wal"
        assert con.execute("pragma busy_timeout").fetchone()[0] == 5000
        assert con.execute("pragma foreign_keys").fetchone()[0] == 1
    assert ruta.exists()


def test_las_filas_se_leen_por_nombre_y_como_diccionario(ruta):
    with repositorio.conexion() as con:
        con.execute("create table t (a integer, b text)")
        con.execute("insert into t values (1, 'x')")
        fila = con.execute("select a, b from t").fetchone()
    assert fila["b"] == "x" and fila[0] == 1
    assert dict(fila) == {"a": 1, "b": "x"}


def test_commit_al_salir_y_rollback_ante_excepcion(ruta):
    with repositorio.conexion() as con:
        con.execute("create table t (a integer)")
    with repositorio.conexion() as con:
        con.execute("insert into t values (1)")
    with pytest.raises(ValueError), repositorio.conexion() as con:
        con.execute("insert into t values (2)")
        raise ValueError("fallo")
    with repositorio.conexion() as con:
        assert [f["a"] for f in con.execute("select a from t")] == [1]


def test_claves_foraneas_activas(ruta):
    with repositorio.conexion() as con:
        con.execute("create table p (id integer primary key)")
        con.execute("create table h (p integer references p(id))")
    with pytest.raises(sqlite3.IntegrityError), repositorio.conexion() as con:
        con.execute("insert into h values (99)")


def test_dos_conexiones_escribiendo_a_la_vez_no_se_bloquean(ruta):
    with repositorio.conexion() as con:
        con.execute("create table t (hilo integer, n integer)")
    errores: list[Exception] = []

    def escribir(hilo: int) -> None:
        try:
            for n in range(100):
                with repositorio.conexion() as con:
                    con.execute("insert into t values (?, ?)", (hilo, n))
        except Exception as e:  # noqa: BLE001 - se comprueba abajo
            errores.append(e)

    hilos = [threading.Thread(target=escribir, args=(i,)) for i in (1, 2)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    assert errores == []
    with repositorio.conexion() as con:
        assert con.execute("select count(*) from t").fetchone()[0] == 200


def test_una_lectura_no_espera_a_una_escritura_abierta(ruta):
    errores = []
    with repositorio.conexion() as con:
        con.execute("insert into runs (run_id, fecha) values ('r1', '2026-11-29')")

        def leer():
            try:
                with repositorio.lectura() as otra:
                    # Sin commit, la lectura no ve la corrida y no espera al bloqueo de escritura.
                    assert otra.execute("select count(*) from runs").fetchone()[0] == 0
            except BaseException as error:  # noqa: BLE001 - se comprueba en el hilo principal
                errores.append(error)

        hilo = threading.Thread(target=leer)
        hilo.start()
        hilo.join(timeout=2)
        assert not hilo.is_alive(), "la lectura se quedó esperando a la escritura"
    assert errores == []
