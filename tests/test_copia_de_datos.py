"""Copia de datos de Postgres a SQLite: conversión, transacción y recuentos.

El origen se sustituye por otra base SQLite con el mismo esquema: el script recibe las filas como
diccionarios, así que aquí se prueba todo menos la conexión a Postgres.
"""

import importlib.util
import sqlite3
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from fabrica.estado import migraciones

RUTA_SCRIPT = Path(__file__).parent.parent / "scripts" / "copiar_de_supabase.py"


def _modulo():
    spec = importlib.util.spec_from_file_location("copia_de_datos", RUTA_SCRIPT)
    assert spec and spec.loader
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


copia = _modulo()


def _base(ruta: Path) -> sqlite3.Connection:
    con = sqlite3.connect(ruta, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("pragma foreign_keys = on")
    migraciones.aplicar(con)
    return con


def _lector(con: sqlite3.Connection):
    def leer(tabla: str, columnas: list[str]) -> list[dict]:
        filas = con.execute(f"select {', '.join(columnas)} from {tabla}").fetchall()
        return [dict(fila) for fila in filas]

    return leer


def _muestra(con: sqlite3.Connection) -> None:
    con.execute("insert into runs (run_id, fecha, perfil) values ('r1', '2026-11-27', 'codeia')")
    con.execute("insert into runs (run_id, fecha, perfil) values ('r2', '2026-11-28', 'otro')")
    con.execute("insert into angulos (id, run_id, titulo, evidencia) values (7, 'r1', 'a', '{}')")
    con.execute("insert into estaciones (run_id, nombre) values ('r1', 'guion')")
    con.execute(
        "insert into publicaciones (run_id, red, formato, texto, perfil) "
        "values ('r1', 'x', 'texto', 'hola', 'codeia')"
    )
    con.execute("insert into metricas (publicacion_id, horizonte_horas) values (1, 48)")
    con.execute(
        "insert into consumo_llm (run_id, estacion, modelo, coste_usd, perfil) "
        "values ('r1', 'guion', 'sonnet', 0.123456, 'codeia')"
    )
    con.execute(
        "insert into consumo_llm (run_id, estacion, modelo, perfil) values (null, 'panel', 'sonnet', 'codeia')"
    )
    con.execute("insert into hooks (texto) values ('¿por qué?')")
    con.execute(
        "insert into ideas (titulo, gancho, por_que_funciona, encaje, oferta, puntuacion, piezas, perfil) "
        "values ('t', 'g', 'p', 'e', 'o', 5, '[1, 2]', 'codeia')"
    )
    con.execute(
        "insert into senales (fuente, id_externo, url, texto, tipo, tema, perfil) "
        "values ('web', 's1', 'https://a', 'x', 'queja', 'tema', 'codeia')"
    )


def test_conversion_de_los_tipos_de_postgres():
    assert copia.convertir(Decimal("12.3456")) == pytest.approx(12.3456)
    assert copia.convertir(datetime(2026, 11, 29, 12, 30, 1, 123456, tzinfo=UTC)) == (
        "2026-11-29T12:30:01.123Z"
    )
    assert copia.convertir(date(2026, 11, 29)) == "2026-11-29"
    assert copia.convertir({"a": 1}) == '{"a": 1}'
    assert copia.convertir([1, 2]) == "[1, 2]"
    assert copia.convertir(True) == 1
    assert copia.convertir(None) is None
    assert copia.convertir("texto") == "texto"


def test_copia_las_tablas_y_ajusta_las_secuencias(tmp_path):
    origen = _base(tmp_path / "origen.sqlite")
    _muestra(origen)
    destino = tmp_path / "destino.sqlite"
    copiadas = copia.copiar(_lector(origen), destino)

    assert copiadas["runs"] == 2 and copiadas["consumo_llm"] == 2 and copiadas["ideas"] == 1
    assert copia.comparar(origen, _base(destino)) == []
    con = _base(destino)
    try:
        assert copia.contar_tablas(con)["runs"] == 2
        assert con.execute("select perfil from runs where run_id = 'r2'").fetchone()[0] == "otro"
        assert (
            con.execute("select seq from sqlite_sequence where name = 'angulos'").fetchone()[0] == 7
        )
        con.execute("insert into angulos (run_id, titulo, evidencia) values ('r1', 'b', '{}')")
        assert con.execute("select max(id) from angulos").fetchone()[0] == 8
    finally:
        con.close()
    origen.close()


def test_los_recuentos_por_perfil_llegan_por_su_camino(tmp_path):
    origen = _base(tmp_path / "origen.sqlite")
    _muestra(origen)
    destino = tmp_path / "destino.sqlite"
    copia.copiar(_lector(origen), destino)
    con = _base(destino)
    try:
        por_perfil = copia.contar_por_perfil(con)
    finally:
        con.close()
    assert por_perfil[("runs", "codeia")] == 1 and por_perfil[("runs", "otro")] == 1
    assert por_perfil[("angulos", "codeia")] == 1
    assert por_perfil[("publicaciones", "codeia")] == 1
    assert por_perfil[("metricas", "codeia")] == 1
    assert por_perfil[("hooks", "sin perfil")] == 1
    origen.close()


def test_detecta_diferencias_de_recuento(tmp_path):
    origen = _base(tmp_path / "origen.sqlite")
    _muestra(origen)
    destino = tmp_path / "destino.sqlite"
    copia.copiar(_lector(origen), destino)
    con = _base(destino)
    try:
        con.execute("delete from senales")
        diferencias = copia.comparar(origen, con)
    finally:
        con.close()
    origen.close()
    assert any("senales" in linea for linea in diferencias)


def test_no_escribe_sobre_una_base_con_filas(tmp_path):
    origen = _base(tmp_path / "origen.sqlite")
    _muestra(origen)
    destino = tmp_path / "destino.sqlite"
    copia.copiar(_lector(origen), destino)
    with pytest.raises(copia.ErrorDeCopia, match="ya tiene filas"):
        copia.copiar(_lector(origen), destino)
    origen.close()


def test_una_fila_mala_no_deja_nada_a_medias(tmp_path):
    origen = _base(tmp_path / "origen.sqlite")
    _muestra(origen)
    lector = _lector(origen)

    def lector_roto(tabla, columnas):
        filas = lector(tabla, columnas)
        if tabla == "runs":
            filas[0]["estado"] = "inventado"
        return filas

    destino = tmp_path / "destino.sqlite"
    with pytest.raises(sqlite3.IntegrityError):
        copia.copiar(lector_roto, destino)
    con = _base(destino)
    try:
        assert all(n == 0 for n in copia.contar_tablas(con).values())
    finally:
        con.close()
    origen.close()


def test_falla_si_el_origen_trae_otras_columnas(tmp_path):
    origen = _base(tmp_path / "origen.sqlite")
    _muestra(origen)
    lector = _lector(origen)

    def lector_sin_columna(tabla, columnas):
        return [
            {c: v for c, v in fila.items() if c != "perfil"} for fila in lector(tabla, columnas)
        ]

    with pytest.raises(copia.ErrorDeCopia, match="columnas distintas"):
        copia.copiar(lector_sin_columna, tmp_path / "destino.sqlite")
    origen.close()


def test_el_informe_dice_que_coincide(tmp_path):
    origen = _base(tmp_path / "origen.sqlite")
    _muestra(origen)
    destino = tmp_path / "destino.sqlite"
    copiadas = copia.copiar(_lector(origen), destino)
    con = _base(destino)
    try:
        texto = copia.informe_markdown(origen, con, copiadas)
    finally:
        con.close()
    origen.close()
    assert "Coinciden todas las tablas y los perfiles." in texto
    assert "| runs | 2 | 2 | 2 |" in texto
    assert "| angulos | codeia | 1 | 1 |" in texto


def test_la_secuencia_no_reutiliza_ids_que_el_origen_ya_gasto(tmp_path):
    origen = _base(tmp_path / "origen.sqlite")
    _muestra(origen)
    destino = tmp_path / "destino.sqlite"
    copia.copiar(_lector(origen), destino, secuencias_origen={"angulos": 40})
    con = _base(destino)
    try:
        assert (
            con.execute("select seq from sqlite_sequence where name = 'angulos'").fetchone()[0]
            == 40
        )
        con.execute("insert into angulos (run_id, titulo, evidencia) values ('r1', 'c', '{}')")
        assert con.execute("select max(id) from angulos").fetchone()[0] == 41
    finally:
        con.close()
    origen.close()
