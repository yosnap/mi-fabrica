"""Al empezar la corrida se copia la ficha y la voz de Hermes a la carpeta de la corrida.

Si falta algo, la corrida se detiene antes de gastar en modelos."""

from pathlib import Path

from fabrica.perfiles import ficha, hermes


class PerfilIncompleto(Exception):
    """La ficha o la voz de Hermes del perfil no están completas."""


def _con_contenido(fichero: Path) -> bool:
    return fichero.is_file() and bool(fichero.read_text(encoding="utf-8").strip())


def tomar(destino: Path, perfil: str | None = None) -> Path:
    try:
        datos = ficha.cargar(perfil)
    except ficha.FichaInvalida as error:
        raise PerfilIncompleto(str(error)) from error
    faltan = [n for n in ficha.FICHEROS if not _con_contenido(ficha.fichero(n, perfil))]
    voz = hermes.voz(datos.hermes)
    if not voz or not voz.strip():
        faltan.append(f"SOUL.md de Hermes ({datos.hermes})")
    if faltan:
        raise PerfilIncompleto(
            f"Perfil {perfil or ficha.activo()} incompleto; falta: {', '.join(faltan)}"
        )
    carpeta = destino / "perfil"
    carpeta.mkdir(parents=True, exist_ok=True)
    for nombre in ficha.FICHEROS:
        (carpeta / nombre).write_bytes(ficha.fichero(nombre, perfil).read_bytes())
    (carpeta / "SOUL.md").write_text(voz, encoding="utf-8")
    return carpeta
