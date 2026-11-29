"""Aplica el esquema SQLite: los ficheros de `esquema/` en orden, cada uno una sola vez."""

import re
import sqlite3
from pathlib import Path

CARPETA = Path(__file__).parent / "esquema"
_NOMBRE = re.compile(r"^\d{4}_[a-z0-9_]+\.sql$")


def pendientes_en_disco() -> list[Path]:
    """Ficheros de migración ordenados por su prefijo numérico."""
    ficheros = sorted(p for p in CARPETA.glob("*.sql"))
    for p in ficheros:
        if not _NOMBRE.match(p.name):
            raise ValueError(f"Nombre de migración no válido: {p.name}")
    return ficheros


def aplicar(con: sqlite3.Connection) -> list[str]:
    """Aplica las migraciones que falten y devuelve sus nombres.

    `con` debe tener `isolation_level=None`. Cada migración corre en su propia transacción junto con
    su anotación en `migraciones_aplicadas`: o queda entera o no queda. Si otro proceso aplica la
    misma migración a la vez, la clave primaria lo detecta y esta se da por aplicada.
    """
    con.execute(
        "create table if not exists migraciones_aplicadas ("
        " nombre text primary key,"
        " aplicada text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')))"
    )
    hechas = {f[0] for f in con.execute("select nombre from migraciones_aplicadas")}
    nuevas: list[str] = []
    for fichero in pendientes_en_disco():
        if fichero.name in hechas:
            continue
        sql = fichero.read_text(encoding="utf-8")
        marca = f"insert into migraciones_aplicadas (nombre) values ('{fichero.name}');"
        try:
            con.executescript(f"begin immediate;\n{marca}\n{sql}\ncommit;")
        except sqlite3.IntegrityError:
            _deshacer(con)
            if not _ya_aplicada(con, fichero.name):
                raise
            continue  # otro proceso ganó la carrera
        except BaseException:
            _deshacer(con)
            raise
        nuevas.append(fichero.name)
    return nuevas


def _ya_aplicada(con: sqlite3.Connection, nombre: str) -> bool:
    """Si otro proceso anotó esa migración mientras se intentaba aplicar."""
    fila = con.execute("select 1 from migraciones_aplicadas where nombre = ?", (nombre,)).fetchone()
    return fila is not None


def _deshacer(con: sqlite3.Connection) -> None:
    if con.in_transaction:
        con.execute("rollback")
