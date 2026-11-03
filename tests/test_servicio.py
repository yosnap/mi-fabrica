import plistlib
from pathlib import Path

from fabrica.servicio import ETIQUETA, contenido_plist


def test_plist_con_rutas_con_espacios_y_acentos():
    raiz = Path("/Volumes/EVO990/Proyectos/Personales/La fábrica/mi-fabrica")
    datos = contenido_plist("/Users/paulo/.local/bin/uv", raiz)
    assert plistlib.loads(plistlib.dumps(datos)) == datos
    assert datos["Label"] == ETIQUETA
    assert datos["ProgramArguments"][-2:] == ["fabrica", "servir"]
    assert str(raiz) in datos["ProgramArguments"]
    assert datos["KeepAlive"] is True
