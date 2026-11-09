"""Rehacer un paso de producción no deja restos del intento anterior."""

from pathlib import Path
from types import SimpleNamespace

from fabrica.estaciones.carrusel import Carrusel, Diapositiva
from fabrica.orquestacion import flujo


class RepoEnMemoria:
    def __init__(self) -> None:
        self.artefactos: dict[tuple[str, str], dict] = {}

    def teleprompter_final(self, run_id):
        return "guion"

    def borrar_artefactos(self, run_id, tipos):
        for clave in [k for k in self.artefactos if k[0] in tipos]:
            del self.artefactos[clave]

    def registrar_artefacto(self, run_id, tipo, ruta, sha, tamano, meta=None):
        self.artefactos[(tipo, ruta)] = meta or {}

    def artefactos_de(self, run_id, tipo):
        return sorted((r, m) for (t, r), m in self.artefactos.items() if t == tipo)


def _carrusel(n: int) -> Carrusel:
    return Carrusel(
        diapositivas=[Diapositiva(titulo=f"Idea {i}", texto="x") for i in range(n)],
        pie_de_post="pie",
    )


def test_reintentar_el_carrusel_borra_las_diapositivas_del_intento_anterior(tmp_path, monkeypatch):
    repo = RepoEnMemoria()
    intentos = [_carrusel(9), _carrusel(7)]
    semillas: list[str] = []

    def renderizar(
        carrusel, carpeta: Path, para_reel: bool = False, semilla: str = ""
    ) -> list[Path]:
        semillas.append(semilla)
        carpeta.mkdir(parents=True, exist_ok=True)
        rutas = []
        for i in range(len(carrusel.diapositivas)):
            ruta = carpeta / f"slide-{i + 1:02d}.png"
            ruta.write_bytes(b"png")
            rutas.append(ruta)
        return rutas

    monkeypatch.setattr(flujo, "repo", repo)
    monkeypatch.setattr(flujo, "cargar", lambda: SimpleNamespace(artefactos_dir=tmp_path))
    monkeypatch.setattr(flujo, "crear_cliente", lambda a=None: ("falso", object()))
    monkeypatch.setattr(flujo, "modelo_para", lambda *a: "m")
    monkeypatch.setattr(flujo, "redactar_carrusel", lambda *a, **kw: intentos.pop(0))
    monkeypatch.setattr(flujo, "renderizar", renderizar)

    primero = flujo.producir_carrusel("r1")
    segundo = flujo.producir_carrusel("r1")

    assert primero["diapositivas"] == 9 and segundo["diapositivas"] == 7
    assert semillas and set(semillas) == {"r1"}  # la foto se elige por corrida
    registradas = [ruta for ruta, _ in repo.artefactos_de("r1", "carrusel")]
    assert len(registradas) == 7
    assert not (tmp_path / "r1" / "carrusel" / "slide-08.png").exists()
    assert not (tmp_path / "r1" / "carrusel" / "slide-09.png").exists()
