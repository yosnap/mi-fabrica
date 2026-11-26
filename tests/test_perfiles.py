from pathlib import Path

import pytest

from fabrica.perfiles import ficha, hermes, instantanea, sugerencias

TOML = 'nombre = "Prueba"\nhermes = "prueba"\nnicho = "nicho"\nperfil = "texto"\n'
SECRETO = "." + "env"  # se arma así para no nombrar el fichero de claves en claro


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    perfiles, h = tmp_path / "perfiles", tmp_path / "hermes"
    monkeypatch.setenv("FABRICA_PERFILES_DIR", str(perfiles))
    monkeypatch.setenv("FABRICA_HERMES_DIR", str(h))
    monkeypatch.setenv("FABRICA_PERFIL", "prueba")
    d = perfiles / "prueba"
    d.mkdir(parents=True)
    (d / "perfil.toml").write_text(TOML)
    for n in ("hechos.md", "catalogo.md", "temas.md"):
        (d / n).write_text("- uno\n")
    p = h / "profiles" / "prueba"
    (p / "memories").mkdir(parents=True)
    (p / "SOUL.md").write_text("voz")
    (p / SECRETO).write_text("X=1")
    (h / "auth.json").write_text("{}")
    return tmp_path


def test_carga_la_ficha_activa(entorno):
    assert ficha.cargar() == ficha.Ficha("Prueba", "nicho", "texto", "prueba")


@pytest.mark.parametrize("nombre", ["../x", "Codeia", "", "a/b", "x" * 33])
def test_rechaza_nombres_no_validos(nombre):
    with pytest.raises(ficha.FichaInvalida):
        ficha.carpeta(nombre)


def test_ficha_solo_admite_ficheros_conocidos(entorno):
    with pytest.raises(ficha.FichaInvalida):
        ficha.fichero("env")


@pytest.mark.parametrize(
    "relativo", [SECRETO, "auth.json", "../auth.json", "secrets/x", f"memories/../{SECRETO}"]
)
def test_hermes_no_abre_ficheros_fuera_de_la_lista(entorno, relativo):
    with pytest.raises(PermissionError):
        hermes.leer("prueba", relativo)


def test_hermes_nunca_abre_claves(entorno, monkeypatch):
    abiertos = []
    original = Path.read_text

    def espia(self, *a, **k):
        abiertos.append(self.name)
        return original(self, *a, **k)

    monkeypatch.setattr(Path, "read_text", espia)
    hermes.voz("prueba")
    hermes.memorias("prueba")
    assert SECRETO not in abiertos and "auth.json" not in abiertos


def test_perfil_principal_es_la_raiz(entorno):
    assert hermes.carpeta("principal") == (entorno / "hermes").resolve()


def test_instantanea_copia_ficha_y_voz(entorno):
    carpeta = instantanea.tomar(entorno / "run")
    assert (carpeta / "SOUL.md").read_text() == "voz"
    assert (carpeta / "hechos.md").read_text() == "- uno\n"


def test_instantanea_aborta_sin_voz(entorno):
    (entorno / "hermes" / "profiles" / "prueba" / "SOUL.md").unlink()
    with pytest.raises(instantanea.PerfilIncompleto, match="SOUL.md"):
        instantanea.tomar(entorno / "run")


def test_instantanea_aborta_sin_ficha(entorno, monkeypatch):
    monkeypatch.setenv("FABRICA_PERFIL", "otro")
    with pytest.raises(instantanea.PerfilIncompleto):
        instantanea.tomar(entorno / "run")


class _LLM:
    def __init__(self, hechos):
        self.hechos = hechos

    def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
        return esquema(hechos=self.hechos)


def test_sugerencias_filtran_datos_sensibles_y_no_entran_sin_aprobar(entorno):
    (entorno / "hermes" / "profiles" / "prueba" / "memories" / "USER.md").write_text("nota § otra")
    nuevas = sugerencias.sugerir(
        _LLM(
            ["Dirige una comunidad", "Su correo es a@b.com", "Guarda claves en ~/.secretos", "uno"]
        ),
        "m",
    )
    assert nuevas == ["Dirige una comunidad"]
    assert ficha.fichero("hechos.md").read_text() == "- uno\n"
    assert sugerencias.aprobar([1]) == ["Dirige una comunidad"]
    assert ficha.fichero("hechos.md").read_text() == "- uno\n- Dirige una comunidad\n"
    assert sugerencias.pendientes_de() == []


def test_sin_memorias_no_sugiere(entorno):
    assert sugerencias.sugerir(_LLM(["x"]), "m") == []
