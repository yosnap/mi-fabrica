"""Servicio de macOS (launchd): mantiene vivo el proceso de la fábrica."""

import os
import plistlib
import shutil
import subprocess
from pathlib import Path

ETIQUETA = "com.sn4p.fabrica"
RAIZ = Path(__file__).resolve().parent.parent
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{ETIQUETA}.plist"
LOGS = Path.home() / "Library" / "Logs" / "mi-fabrica"


def contenido_plist(uv: str, raiz: Path = RAIZ) -> dict:
    return {
        "Label": ETIQUETA,
        "ProgramArguments": [uv, "run", "--project", str(raiz), "fabrica", "servir"],
        "WorkingDirectory": str(raiz),
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 30,
        "StandardOutPath": str(LOGS / "salida.log"),
        "StandardErrorPath": str(LOGS / "error.log"),
        "EnvironmentVariables": {
            "PATH": f"{Path.home()}/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
        },
    }


def _dominio() -> str:
    return f"gui/{os.getuid()}"


def instalar() -> str:
    uv = shutil.which("uv")
    if not uv:
        raise RuntimeError("No encuentro uv en el PATH")
    LOGS.mkdir(parents=True, exist_ok=True)
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    PLIST.write_bytes(plistlib.dumps(contenido_plist(uv)))
    subprocess.run(
        ["launchctl", "bootout", f"{_dominio()}/{ETIQUETA}"], check=False, capture_output=True
    )
    subprocess.run(["launchctl", "bootstrap", _dominio(), str(PLIST)], check=True)
    return f"Servicio instalado: {PLIST}\nRegistros en {LOGS}"


def desinstalar() -> str:
    subprocess.run(
        ["launchctl", "bootout", f"{_dominio()}/{ETIQUETA}"], check=False, capture_output=True
    )
    PLIST.unlink(missing_ok=True)
    return "Servicio desinstalado"


def estado() -> str:
    r = subprocess.run(
        ["launchctl", "print", f"{_dominio()}/{ETIQUETA}"],
        check=False,
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        return "El servicio no está cargado"
    lineas = [
        l.strip()
        for l in r.stdout.splitlines()
        if l.strip().startswith(("state", "pid", "last exit"))
    ]
    return "\n".join(lineas) or "Cargado"
