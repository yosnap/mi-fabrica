import re
import sqlite3
from pathlib import Path

import pytest

from fabrica.estado import migraciones, repositorio

HISTORICO = Path(__file__).parent.parent / "migraciones" / "postgres_historico"

# Las 23 tablas de dominio que dejaban las migraciones de Postgres.
TABLAS = {
    "runs", "estaciones", "cuentas", "posts_origen", "metricas_post_origen", "seguidores", "hooks",
    "angulos", "enfoques", "guiones", "artefactos", "aprobaciones", "publicaciones", "metricas",
    "predicciones", "comentarios", "consumo_llm", "competidores", "piezas_vigiladas", "senales",
    "ideas", "articulos_usados", "radar_juicios",
}  # fmt: skip
# Tablas nacidas después de la migración a SQLite: no existían en Postgres.
POSTERIORES = {"guias_alojadas"}


def _tablas() -> set[str]:
    with repositorio.conexion() as con:
        filas = con.execute(
            "select name from sqlite_master where type = 'table' and name not like 'sqlite_%'"
        ).fetchall()
    return {f["name"] for f in filas}


def test_el_esquema_se_aplica_al_abrir_la_base():
    assert _tablas() == TABLAS | POSTERIORES | {"migraciones_aplicadas"}
    with repositorio.conexion() as con:
        nombres = [f[0] for f in con.execute("select nombre from migraciones_aplicadas")]
    assert nombres == [p.name for p in migraciones.pendientes_en_disco()]


def test_las_tablas_coinciden_con_las_de_postgres():
    sql = "".join(p.read_text(encoding="utf-8") for p in sorted(HISTORICO.glob("*.sql")))
    de_postgres = set(re.findall(r"create table (?:if not exists )?fabrica\.(\w+)", sql))
    assert de_postgres == TABLAS


def test_aplicar_de_nuevo_no_hace_nada(tmp_path):
    con = sqlite3.connect(tmp_path / "otra.sqlite", isolation_level=None)
    try:
        assert migraciones.aplicar(con) == [p.name for p in migraciones.pendientes_en_disco()]
        assert migraciones.aplicar(con) == []
    finally:
        con.close()


def test_una_migracion_rota_no_deja_nada_a_medias(tmp_path, monkeypatch):
    carpeta = tmp_path / "esquema"
    carpeta.mkdir()
    (carpeta / "0001_rota.sql").write_text("create table a (x); insert into no_existe values (1);")
    monkeypatch.setattr(migraciones, "CARPETA", carpeta)
    con = sqlite3.connect(tmp_path / "otra.sqlite", isolation_level=None)
    try:
        with pytest.raises(sqlite3.OperationalError):
            migraciones.aplicar(con)
        assert not con.in_transaction
        assert con.execute("select count(*) from migraciones_aplicadas").fetchone()[0] == 0
        assert con.execute("select name from sqlite_master where name = 'a'").fetchone() is None
    finally:
        con.close()


def test_los_nombres_de_migracion_se_validan(tmp_path, monkeypatch):
    (tmp_path / "esquema.sql").write_text("select 1;")
    monkeypatch.setattr(migraciones, "CARPETA", tmp_path)
    with pytest.raises(ValueError):
        migraciones.pendientes_en_disco()


def test_las_claves_unicas_llevan_el_perfil():
    with repositorio.conexion() as con:
        for perfil in ("codeia", "otro"):
            con.execute(
                "insert into cuentas (red, handle, perfil) values ('instagram', 'x', ?)", (perfil,)
            )
    with pytest.raises(sqlite3.IntegrityError), repositorio.conexion() as con:
        con.execute("insert into cuentas (red, handle, perfil) values ('instagram', 'x', 'otro')")


def test_valores_por_defecto_y_estados():
    with repositorio.conexion() as con:
        con.execute("insert into runs (run_id, fecha) values ('r1', '2026-11-29')")
        fila = con.execute("select * from runs").fetchone()
    assert fila["estado"] == "programada" and fila["perfil"] == "codeia"
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", fila["iniciado"])
    with pytest.raises(sqlite3.IntegrityError), repositorio.conexion() as con:
        con.execute("insert into runs (run_id, fecha, estado) values ('r2', '2026-11-29', 'zzz')")


def test_clave_foranea_y_borrado_en_cascada():
    with pytest.raises(sqlite3.IntegrityError), repositorio.conexion() as con:
        con.execute("insert into angulos (run_id, titulo, evidencia) values ('nada', 't', '{}')")
    with repositorio.conexion() as con:
        con.execute("insert into runs (run_id, fecha) values ('r1', '2026-11-29')")
        con.execute("insert into angulos (run_id, titulo, evidencia) values ('r1', 't', '{}')")
        con.execute("delete from runs where run_id = 'r1'")
        assert con.execute("select count(*) from angulos").fetchone()[0] == 0


def test_una_idea_con_articulo_no_necesita_piezas():
    cols = "titulo, gancho, por_que_funciona, encaje, oferta, puntuacion, piezas"
    base = "'t', 'g', 'p', 'e', 'o', 5"
    with repositorio.conexion() as con:
        con.execute(f"insert into ideas ({cols}, articulo_url) values ({base}, '[]', 'https://a')")
        con.execute(f"insert into ideas ({cols}) values ({base}, '[1, 2]')")
    with pytest.raises(sqlite3.IntegrityError), repositorio.conexion() as con:
        con.execute(f"insert into ideas ({cols}) values ({base}, '[1]')")


def test_un_error_de_la_migracion_no_se_confunde_con_la_carrera(tmp_path, monkeypatch):
    carpeta = tmp_path / "esquema"
    carpeta.mkdir()
    (carpeta / "0001_mala.sql").write_text(
        "create table a (x integer primary key);"
        " insert into a values (1);"
        " insert into a values (1);"
    )
    monkeypatch.setattr(migraciones, "CARPETA", carpeta)
    con = sqlite3.connect(tmp_path / "otra.sqlite", isolation_level=None)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            migraciones.aplicar(con)
        assert con.execute("select count(*) from migraciones_aplicadas").fetchone()[0] == 0
    finally:
        con.close()


def _columnas_del_historico() -> dict[str, set[str]]:
    """Columnas por tabla del estado final de las migraciones de Postgres, leídas de su SQL."""
    sql = "".join(p.read_text(encoding="utf-8") for p in sorted(HISTORICO.glob("*.sql")))
    # Los comentarios de columna traen comas que romperían el troceado.
    sql = re.sub(r"--[^\n]*", "", sql)
    columnas: dict[str, set[str]] = {}
    for tabla, cuerpo in re.findall(
        r"create table (?:if not exists )?fabrica\.(\w+) \((.*?)\n\);", sql, re.DOTALL
    ):
        nombres = set()
        for parte in _trozos_de_nivel_uno(cuerpo):
            primera = parte.split()[0].lower() if parte.split() else ""
            if primera in {"constraint", "primary", "unique", "foreign", "check", "exclude"}:
                continue
            nombres.add(parte.split()[0])
        columnas[tabla] = nombres
    for tabla, nombre in re.findall(
        r"alter table fabrica\.(\w+) add column (?:if not exists )?(\w+)", sql
    ):
        columnas.setdefault(tabla, set()).add(nombre)
    return columnas


def _trozos_de_nivel_uno(cuerpo: str) -> list[str]:
    trozos, actual, profundidad = [], "", 0
    for caracter in cuerpo:
        if caracter == "(":
            profundidad += 1
        elif caracter == ")":
            profundidad -= 1
        if caracter == "," and profundidad == 0:
            trozos.append(actual.strip())
            actual = ""
        else:
            actual += caracter
    if actual.strip():
        trozos.append(actual.strip())
    return [t for t in trozos if t]


def test_las_columnas_coinciden_con_las_de_postgres():
    with repositorio.conexion() as con:
        en_sqlite = {
            tabla: {f[1] for f in con.execute(f"pragma table_info({tabla})")} for tabla in TABLAS
        }
    assert _columnas_del_historico() == en_sqlite
