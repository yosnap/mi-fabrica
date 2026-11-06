"""Acceso a los scripts de la skill `directos-codeia`, que hace la edición real del vídeo largo.

Se lanzan por subprocess con `FC_SIN_APP=1`: FilmCraft trabaja con su motor de línea de comandos y no
hace falta tener la app abierta ni a nadie delante.
"""

import os
import shutil
import signal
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
    # Grupo de procesos propio: al vencer el tiempo hay que matar también a filmcraft-cli, ffmpeg y whisper,
    # que si no siguen trabajando (y guardando el proyecto) mientras el reintento hace lo mismo.
    proc = subprocess.Popen(
        [python, str(script), paso, *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env={**os.environ, "FC_SIN_APP": "1"},
        start_new_session=True,
    )
    try:
        salida, error = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as e:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.communicate()
        raise ErrorSkill(f"El paso «{paso}» superó {timeout // HORAS} h") from e
    if proc.returncode != 0:
        raise ErrorSkill(f"El paso «{paso}» falló: {(error.strip() or salida.strip())[-800:]}")
    return salida
