"""Subida de la guía al aprobar: URL guardada, idempotencia y fallos que no pierden la aprobación."""

from datetime import date

import pytest

from fabrica.estado import repositorio as repo
from fabrica.guia import almacen, alojar
from fabrica.perfiles import ficha

RUN = "fabrica-prueba-2026-11-30-101010"
ENV_BUNNY = "BUNNY_STORAGE_CLAVE=k-secreta\nBUNNY_STORAGE_ZONA=z\nBUNNY_URL_PUBLICA=https://cdn.x\n"


class AlmacenFalso:
    nombre = "bunny"

    def __init__(self, fallo: Exception | None = None):
        self.subidas: list[str] = []
        self.fallo = fallo

    def subir(self, pdf_path, nombre):
        if self.fallo:
            raise self.fallo
        self.subidas.append(nombre)
        return f"https://cdn.x/{nombre}"


@pytest.fixture
def entrega(tmp_path, monkeypatch):
    monkeypatch.setenv("ARTEFACTOS_DIR", str(tmp_path / "artefactos"))
    pdf = tmp_path / "artefactos" / RUN / "guia" / "guia.pdf"
    pdf.parent.mkdir(parents=True)
    pdf.write_bytes(b"%PDF contenido")
    repo.crear_run(RUN, date(2026, 11, 30))
    repo.registrar_artefacto(RUN, "guia_pdf_1", f"{RUN}/guia/guia.pdf", "h", 14)
    return pdf


def _perfil(almacen_guias: str | None, env: str = ""):
    carpeta = ficha.carpeta("prueba")
    toml = carpeta / "perfil.toml"
    base = "".join(
        l for l in toml.read_text().splitlines(True) if not l.startswith("almacen_guias")
    )
    toml.write_text(base + (f'almacen_guias = "{almacen_guias}"\n' if almacen_guias else ""))
    (carpeta / "env").write_text(env)
    (carpeta / "env").chmod(0o600)


@pytest.fixture
def falso(monkeypatch):
    f = AlmacenFalso()
    monkeypatch.setattr(almacen, "construir", lambda nombre, a: f)
    return f


def test_al_aprobar_sube_la_guia_y_guarda_la_url(entrega, falso):
    _perfil("bunny")
    url = alojar.alojar_al_aprobar(RUN)
    assert url and url.startswith("https://cdn.x/") and url.endswith(".pdf")
    assert repo.guia_alojada(RUN) == {"almacen": "bunny", "url": url, "error": None}
    assert falso.subidas[0].startswith(f"{RUN}-guia-")


def test_es_idempotente_si_ya_hay_url_no_resube(entrega, falso):
    _perfil("bunny")
    primera = alojar.alojar_al_aprobar(RUN)
    segunda = alojar.alojar_al_aprobar(RUN)
    assert primera == segunda and len(falso.subidas) == 1


def test_sin_almacen_configurado_no_sube_ni_falla(entrega, falso):
    _perfil(None)
    assert alojar.alojar_al_aprobar(RUN) is None
    assert falso.subidas == [] and repo.guia_alojada(RUN) is None


def test_sin_guia_no_hace_nada(falso):
    repo.crear_run(RUN, date(2026, 11, 30))
    _perfil("bunny")
    assert alojar.alojar_al_aprobar(RUN) is None
    assert repo.guia_alojada(RUN) is None


def test_configuracion_incompleta_queda_anotada_con_lo_que_falta(entrega):
    _perfil("bunny", "BUNNY_STORAGE_CLAVE=k-secreta\n")
    assert alojar.alojar_al_aprobar(RUN) is None
    g = repo.guia_alojada(RUN)
    assert g["url"] is None and "BUNNY_STORAGE_ZONA" in g["error"]
    assert "k-secreta" not in g["error"]


def test_fallo_de_subida_se_registra_y_no_se_propaga(entrega, monkeypatch):
    _perfil("bunny")
    monkeypatch.setattr(
        almacen,
        "construir",
        lambda n, a: AlmacenFalso(almacen.ErrorDeSubida("Bunny respondió 500")),
    )
    assert alojar.alojar_al_aprobar(RUN) is None
    assert repo.guia_alojada(RUN) == {
        "almacen": "bunny",
        "url": None,
        "error": "Bunny respondió 500",
    }


def test_un_error_inesperado_tampoco_pierde_la_aprobacion(entrega, monkeypatch):
    _perfil("bunny")

    def revienta(*a, **k):
        raise RuntimeError("inesperado")

    monkeypatch.setattr(almacen, "construir", revienta)
    assert alojar.alojar_al_aprobar(RUN) is None


def test_un_reintento_tras_un_fallo_sube_y_sustituye_el_error(entrega, monkeypatch):
    _perfil("bunny")
    monkeypatch.setattr(
        almacen,
        "construir",
        lambda n, a: AlmacenFalso(almacen.ErrorDeSubida("Bunny respondió 500")),
    )
    alojar.alojar_al_aprobar(RUN)
    monkeypatch.setattr(almacen, "construir", lambda n, a: AlmacenFalso())
    url = alojar.alojar_al_aprobar(RUN)
    assert repo.guia_alojada(RUN) == {"almacen": "bunny", "url": url, "error": None}


def test_una_url_guardada_no_se_pisa_con_un_error_posterior(entrega):
    repo.guardar_guia_alojada(RUN, "bunny", url="https://cdn.x/a.pdf")
    repo.guardar_guia_alojada(RUN, "bunny", error="otro")
    assert repo.guia_alojada(RUN)["url"] == "https://cdn.x/a.pdf"


@pytest.mark.parametrize(
    ("fallo", "texto"),
    [
        (OSError("/Users/paulo/secreto/env"), "fichero necesario"),
        (alojar.FichaInvalida("/Users/paulo/perfil.toml roto"), "ficha del perfil"),
        (alojar.ClavesInvalidas("/Users/paulo/env permisos"), "configuración del perfil"),
    ],
)
def test_los_fallos_con_rutas_locales_se_guardan_con_mensaje_generico(
    entrega, monkeypatch, fallo, texto
):
    _perfil("bunny")

    def construye(n, a):
        raise fallo

    monkeypatch.setattr(almacen, "construir", construye)
    assert alojar.alojar_al_aprobar(RUN) is None
    error = repo.guia_alojada(RUN)["error"]
    assert texto in error and "/Users" not in error
