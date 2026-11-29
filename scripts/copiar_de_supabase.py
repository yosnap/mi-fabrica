"""Copia de una sola vez los datos del esquema `fabrica` de Postgres a la base SQLite local.

La fábrica ya funciona con SQLite; este script existe para traspasar lo que quedó en Supabase antes
de cerrar la migración. No forma parte de la aplicación y no se ejecuta sola. El servicio tiene que
estar parado: nadie puede escribir en el Postgres de origen mientras se copia.

Uso, copiando desde un `pg_dump` restaurado en un Postgres local:

    uv run --with "psycopg[binary]" python scripts/copiar_de_supabase.py \
        --origen "postgresql://usuario@localhost:55432/fabrica_copia" \
        --destino ~/.config/mi-fabrica/fabrica.sqlite.nuevo \
        --informe /tmp/recuentos-copia.md

`--comprobar` solo compara recuentos entre el origen y una base SQLite ya copiada, sin escribir nada.
El destino no puede tener filas: el script aplica el esquema, copia en una sola transacción y no
mueve la base a su sitio; eso lo hace quien lo lanza, después de leer el informe.
"""

import argparse
import os
import sqlite3
import sys
from collections.abc import Callable, Iterable, Iterator
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fabrica.estado import migraciones
from fabrica.estado.valores import a_iso, a_json, a_real
from fabrica.settings import cargar

# Orden de dependencias: cada tabla después de las que referencia con clave foránea.
TABLAS = (
    "runs",
    "cuentas",
    "posts_origen",
    "metricas_post_origen",
    "seguidores",
    "hooks",
    "angulos",
    "enfoques",
    "guiones",
    "estaciones",
    "artefactos",
    "aprobaciones",
    "publicaciones",
    "metricas",
    "predicciones",
    "comentarios",
    "consumo_llm",
    "competidores",
    "piezas_vigiladas",
    "senales",
    "ideas",
    "articulos_usados",
    "radar_juicios",
)

# Recuento por perfil de cada tabla. Las que no tienen columna `perfil` llegan a ella por su camino:
# la corrida, la publicación o la cuenta. `hooks` sin post se queda en «sin perfil».
CONSULTAS_POR_PERFIL = {
    "runs": "select 'runs', perfil, count(*) from runs group by 2",
    "cuentas": "select 'cuentas', perfil, count(*) from cuentas group by 2",
    "publicaciones": "select 'publicaciones', perfil, count(*) from publicaciones group by 2",
    "consumo_llm": "select 'consumo_llm', perfil, count(*) from consumo_llm group by 2",
    "competidores": "select 'competidores', perfil, count(*) from competidores group by 2",
    "piezas_vigiladas": "select 'piezas_vigiladas', perfil, count(*) from piezas_vigiladas group by 2",
    "senales": "select 'senales', perfil, count(*) from senales group by 2",
    "ideas": "select 'ideas', perfil, count(*) from ideas group by 2",
    "articulos_usados": "select 'articulos_usados', perfil, count(*) from articulos_usados group by 2",
    "radar_juicios": "select 'radar_juicios', perfil, count(*) from radar_juicios group by 2",
    "estaciones": (
        "select 'estaciones', r.perfil, count(*) from estaciones e "
        "join runs r using (run_id) group by 2"
    ),
    "angulos": (
        "select 'angulos', r.perfil, count(*) from angulos e join runs r using (run_id) group by 2"
    ),
    "enfoques": (
        "select 'enfoques', r.perfil, count(*) from enfoques e join runs r using (run_id) group by 2"
    ),
    "guiones": (
        "select 'guiones', r.perfil, count(*) from guiones e join runs r using (run_id) group by 2"
    ),
    "artefactos": (
        "select 'artefactos', r.perfil, count(*) from artefactos e "
        "join runs r using (run_id) group by 2"
    ),
    "aprobaciones": (
        "select 'aprobaciones', r.perfil, count(*) from aprobaciones e "
        "join runs r using (run_id) group by 2"
    ),
    "metricas": (
        "select 'metricas', p.perfil, count(*) from metricas e "
        "join publicaciones p on p.id = e.publicacion_id group by 2"
    ),
    "predicciones": (
        "select 'predicciones', p.perfil, count(*) from predicciones e "
        "join publicaciones p on p.id = e.publicacion_id group by 2"
    ),
    "comentarios": (
        "select 'comentarios', p.perfil, count(*) from comentarios e "
        "join publicaciones p on p.id = e.publicacion_id group by 2"
    ),
    "posts_origen": (
        "select 'posts_origen', c.perfil, count(*) from posts_origen e "
        "join cuentas c on c.id = e.cuenta_id group by 2"
    ),
    "metricas_post_origen": (
        "select 'metricas_post_origen', c.perfil, count(*) from metricas_post_origen e "
        "join posts_origen o on o.id = e.post_origen_id "
        "join cuentas c on c.id = o.cuenta_id group by 2"
    ),
    "seguidores": (
        "select 'seguidores', c.perfil, count(*) from seguidores e "
        "join cuentas c on c.id = e.cuenta_id group by 2"
    ),
    "hooks": (
        "select 'hooks', coalesce(c.perfil, 'sin perfil'), count(*) from hooks e "
        "left join posts_origen o on o.id = e.post_origen_id "
        "left join cuentas c on c.id = o.cuenta_id group by 2"
    ),
}

Lector = Callable[[str, list[str]], list[dict[str, Any]]]


class ErrorDeCopia(RuntimeError):
    """La copia no se puede hacer o ha quedado mal: no se mueve nada."""


def convertir(valor: Any) -> Any:
    """Valor de Postgres al tipo que guarda SQLite, con las funciones de la aplicación."""
    if isinstance(valor, bool):
        return int(valor)
    if isinstance(valor, Decimal):
        return a_real(valor)
    if isinstance(valor, (datetime, date)):
        return a_iso(valor)
    if isinstance(valor, (dict, list)):
        return a_json(valor)
    return valor


def columnas_de(con: sqlite3.Connection | Any, tabla: str) -> list[str]:
    """Columnas de la tabla en la base SQLite de destino, en su orden."""
    if isinstance(con, sqlite3.Connection):
        return [f[1] for f in con.execute(f"pragma table_info({tabla})")]
    cur = con.execute(f"select * from {tabla} limit 0")
    return [d[0] for d in cur.description]


def contar_tablas(con: Any) -> dict[str, int]:
    return {t: con.execute(f"select count(*) from {t}").fetchone()[0] for t in TABLAS}


def contar_por_perfil(con: Any) -> dict[tuple[str, str], int]:
    """Recuentos por tabla y perfil; sirve igual en psycopg y en sqlite3."""
    salida: dict[tuple[str, str], int] = {}
    for sql in CONSULTAS_POR_PERFIL.values():
        for tabla, perfil, total in con.execute(sql):
            salida[(tabla, perfil)] = total
    return salida


def comparar(origen: Any, destino: Any) -> list[str]:
    """Diferencias de recuento entre origen y destino, por tabla y por perfil. Vacío: iguales."""
    diferencias: list[str] = []
    totales_origen, totales_destino = contar_tablas(origen), contar_tablas(destino)
    for tabla in TABLAS:
        if totales_origen[tabla] != totales_destino[tabla]:
            diferencias.append(
                f"{tabla}: {totales_origen[tabla]} en el origen, {totales_destino[tabla]} en SQLite"
            )
    por_perfil_origen = contar_por_perfil(origen)
    por_perfil_destino = contar_por_perfil(destino)
    for clave in sorted(set(por_perfil_origen) | set(por_perfil_destino)):
        if por_perfil_origen.get(clave) != por_perfil_destino.get(clave):
            diferencias.append(
                f"{clave[0]} ({clave[1]}): {por_perfil_origen.get(clave, 0)} en el origen, "
                f"{por_perfil_destino.get(clave, 0)} en SQLite"
            )
    return diferencias


def copiar(
    leer: Lector, ruta_destino: Path, secuencias_origen: dict[str, int] | None = None
) -> dict[str, int]:
    """Aplica el esquema y copia todas las tablas en una transacción. Devuelve filas por tabla.

    `secuencias_origen` lleva el último valor de cada secuencia de Postgres por tabla: se copia el mayor
    entre ese y el id máximo, para no reutilizar ids que el origen ya gastó y liberó con borrados."""
    ruta_destino = Path(ruta_destino)
    ruta_destino.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(ruta_destino, isolation_level=None)
    try:
        con.execute("pragma busy_timeout = 5000")
        con.execute("pragma foreign_keys = on")
        migraciones.aplicar(con)
        llenas = {t: n for t, n in contar_tablas(con).items() if n}
        if llenas:
            raise ErrorDeCopia(f"El destino ya tiene filas: {llenas}. Copia sobre una base nueva.")
        copiadas: dict[str, int] = {}
        con.execute("begin immediate")
        try:
            for tabla in TABLAS:
                columnas = columnas_de(con, tabla)
                filas = leer(tabla, columnas)
                _validar_filas(tabla, columnas, filas)
                if filas:
                    marcas = ", ".join("?" for _ in columnas)
                    con.executemany(
                        f"insert into {tabla} ({', '.join(columnas)}) values ({marcas})",
                        ([convertir(fila[c]) for c in columnas] for fila in filas),
                    )
                copiadas[tabla] = len(filas)
            _ajustar_secuencias(con, secuencias_origen)
            _verificar_integridad(con)
        except BaseException:
            if con.in_transaction:
                con.execute("rollback")
            raise
        con.execute("commit")
        return copiadas
    finally:
        con.close()


def _validar_filas(tabla: str, columnas: list[str], filas: Iterable[dict[str, Any]]) -> None:
    esperadas = set(columnas)
    for fila in filas:
        if set(fila) != esperadas:
            faltan = sorted(esperadas - set(fila))
            sobran = sorted(set(fila) - esperadas)
            raise ErrorDeCopia(f"{tabla}: columnas distintas (faltan {faltan}, sobran {sobran})")


def _tablas_autoincrement(con: sqlite3.Connection) -> Iterator[str]:
    filas = con.execute("select name, sql from sqlite_master where type = 'table'").fetchall()
    for nombre, sql in filas:
        if sql and "autoincrement" in sql.lower():
            yield nombre


def _ajustar_secuencias(
    con: sqlite3.Connection, secuencias_origen: dict[str, int] | None = None
) -> None:
    """Deja `sqlite_sequence` por encima del id mayor copiado y del último que gastó Postgres."""
    for tabla in _tablas_autoincrement(con):
        maximo = con.execute(f"select max(id) from {tabla}").fetchone()[0] or 0
        gastado = (secuencias_origen or {}).get(tabla, 0)
        secuencia = max(maximo, gastado)
        if not secuencia:
            continue
        con.execute("delete from sqlite_sequence where name = ?", (tabla,))
        con.execute("insert into sqlite_sequence (name, seq) values (?, ?)", (tabla, secuencia))


def secuencias_postgres(con: Any) -> dict[str, int]:
    """Último valor de cada secuencia de identidad del origen, por tabla."""
    filas = con.execute(
        "select sequencename, last_value from pg_sequences where schemaname = 'fabrica'"
    ).fetchall()
    return {
        nombre.removesuffix("_id_seq"): int(valor)
        for nombre, valor in filas
        if nombre.endswith("_id_seq") and valor is not None
    }


def _verificar_integridad(con: sqlite3.Connection) -> None:
    rotas = con.execute("pragma foreign_key_check").fetchall()
    if rotas:
        raise ErrorDeCopia(f"Claves foráneas rotas: {rotas[:5]}")
    estado = con.execute("pragma integrity_check").fetchone()[0]
    if estado != "ok":
        raise ErrorDeCopia(f"integrity_check: {estado}")


def lector_postgres(dsn: str) -> tuple[Lector, Any]:
    """Lector de las tablas del origen y su conexión, para comparar después con el destino."""
    import psycopg

    con = psycopg.connect(dsn)
    con.execute("set search_path to fabrica")

    def leer(tabla: str, columnas: list[str]) -> list[dict[str, Any]]:
        with con.cursor() as cur:
            cur.execute(f"select {', '.join(columnas)} from {tabla}")
            nombres = [d[0] for d in cur.description]
            return [dict(zip(nombres, fila)) for fila in cur]

    return leer, con


def validar_columnas(origen: Any, destino: sqlite3.Connection) -> None:
    """Las columnas del origen y del destino tienen que ser las mismas (el orden no importa: se
    escribe por nombre)."""
    for tabla in TABLAS:
        en_origen = sorted(columnas_de(origen, tabla))
        en_destino = sorted(columnas_de(destino, tabla))
        if en_origen != en_destino:
            raise ErrorDeCopia(
                f"{tabla}: columnas {en_origen} en el origen y {en_destino} en SQLite"
            )


def informe_markdown(origen: Any, destino: Any, filas: dict[str, int]) -> str:
    totales_origen, totales_destino = contar_tablas(origen), contar_tablas(destino)
    por_perfil_origen = contar_por_perfil(origen)
    por_perfil_destino = contar_por_perfil(destino)
    lineas = [
        "# Recuentos de la copia",
        "",
        "## Por tabla",
        "",
        "| Tabla | Origen | SQLite | Copiadas |",
        "|---|---|---|---|",
    ]
    for tabla in TABLAS:
        lineas.append(
            f"| {tabla} | {totales_origen[tabla]} | {totales_destino[tabla]} | {filas.get(tabla, 0)} |"
        )
    lineas += ["", "## Por perfil", "", "| Tabla | Perfil | Origen | SQLite |", "|---|---|---|---|"]
    for clave in sorted(set(por_perfil_origen) | set(por_perfil_destino)):
        lineas.append(
            f"| {clave[0]} | {clave[1]} | {por_perfil_origen.get(clave, 0)} | "
            f"{por_perfil_destino.get(clave, 0)} |"
        )
    diferencias = comparar(origen, destino)
    lineas += ["", "## Resultado", ""]
    lineas.append("Coinciden todas las tablas y los perfiles." if not diferencias else "")
    lineas += [f"- {d}" for d in diferencias]
    return "\n".join(lineas) + "\n"


def _destino_por_defecto() -> Path:
    return Path(f"{cargar().sqlite_ruta}.nuevo")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--origen", default=os.environ.get("DATABASE_URL", ""))
    parser.add_argument("--destino", type=Path, default=_destino_por_defecto())
    parser.add_argument("--informe", type=Path)
    parser.add_argument("--comprobar", action="store_true")
    args = parser.parse_args(argv)
    if not args.origen:
        parser.error("Falta --origen o la variable DATABASE_URL")

    leer, origen = lector_postgres(args.origen)
    try:
        if args.comprobar:
            if not args.destino.is_file():
                raise ErrorDeCopia(f"No existe el destino {args.destino}")
            destino = sqlite3.connect(f"file:{args.destino}?mode=ro", uri=True)
            try:
                diferencias = comparar(origen, destino)
            finally:
                destino.close()
            print("\n".join(diferencias) if diferencias else "Recuentos idénticos")
            return 1 if diferencias else 0
        copiadas = copiar(leer, args.destino, secuencias_postgres(origen))
        destino = sqlite3.connect(f"file:{args.destino}?mode=ro", uri=True)
        try:
            validar_columnas(origen, destino)
            texto = informe_markdown(origen, destino, copiadas)
        finally:
            destino.close()
        if args.informe:
            args.informe.write_text(texto, encoding="utf-8")
            print(f"Informe en {args.informe}")
        print(texto)
        return 0
    except ErrorDeCopia as error:
        print(f"No se ha copiado: {error}", file=sys.stderr)
        return 1
    except (sqlite3.Error, OSError) as error:
        print(f"No se ha copiado: {error}", file=sys.stderr)
        return 1
    finally:
        origen.close()


if __name__ == "__main__":
    raise SystemExit(main())
