"""Prueba de humo: DBOS contra el Postgres de Supabase por el pooler en modo sesión.

Comprueba que DBOS arranca, que un workflow con dos steps se ejecuta y que send/recv
funciona (la espera de aprobación). Uso:
    uv run python scripts/probar_dbos_supabase.py
Requiere DATABASE_URL en el entorno o en ~/.config/mi-fabrica/env (pooler, puerto 5432, modo sesión).
"""

import sys
import uuid

from dbos import DBOS, DBOSConfig, SetWorkflowID

from fabrica.settings import cargar


@DBOS.step()
def paso_uno() -> str:
    return "uno"


@DBOS.step()
def paso_dos(previo: str) -> str:
    return f"{previo}+dos"


@DBOS.workflow()
def flujo_prueba() -> str:
    resultado = paso_dos(paso_uno())
    decision = DBOS.recv("aprobacion", timeout_seconds=30)
    return f"{resultado}|{decision}"


def main() -> int:
    ajustes = cargar()
    if not ajustes.database_url:
        print("Falta DATABASE_URL (pooler de Supabase en modo sesión, puerto 5432).")
        return 2
    config: DBOSConfig = {"name": "mi-fabrica-prueba", "system_database_url": ajustes.database_url}
    DBOS(config=config)
    DBOS.launch()
    flujo_id = f"prueba-{uuid.uuid4().hex[:8]}"
    with SetWorkflowID(flujo_id):
        manejador = DBOS.start_workflow(flujo_prueba)
    DBOS.send(flujo_id, "aprobado", "aprobacion")
    salida = manejador.get_result()
    print(f"OK: {salida}")
    return 0 if salida == "uno+dos|aprobado" else 1


if __name__ == "__main__":
    sys.exit(main())
