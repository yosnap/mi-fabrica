"""Acceso a los scripts de la skill `directos-codeia`, que hace la edición real del vídeo largo.

Se lanzan por subprocess con `FC_SIN_APP=1`: FilmCraft trabaja con su motor de línea de comandos y no
hace falta tener la app abierta ni a nadie delante.
"""

import os
import shutil
import subprocess
from pathlib import Path

HORAS = 3600
# Whisper, el render y el escaneo de datos sensibles tardan; los pasos cortos no deberían pasar de aquí.
TIMEOUT_PASO = 6 * HORAS


class ErrorSkill(RuntimeError):
    pass


def lanzar(skill_dir: Path, paso: str, *args: str, timeout: int = TIMEOUT_PASO) -> str:
    """Ejecuta `directo.py <paso> <args>` y devuelve su salida; falla con el final de los mensajes."""
    script = skill_dir / "scripts" / "directo.py"
    if not script.exists():
        raise ErrorSkill(f"No encuentro la skill en {script}")
    python = shutil.which("python3") or "python3"
    try:
        r = subprocess.run(
            [python, str(script), paso, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            env={**os.environ, "FC_SIN_APP": "1"},
            check=False,
        )
    except subprocess.TimeoutExpired as e:
        raise ErrorSkill(f"El paso «{paso}» superó {timeout // HORAS} h") from e
    if r.returncode != 0:
        detalle = (r.stderr.strip() or r.stdout.strip())[-800:]
        raise ErrorSkill(f"El paso «{paso}» falló: {detalle}")
    return r.stdout
