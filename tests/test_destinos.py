from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from fabrica.orquestacion import flujo
from fabrica.perfiles import ficha
from fabrica.publicacion import destinos, publicador
from tests.conftest import DESTINOS_DE_PRUEBA

# Contenido de CodeIA, tal y como lo producía el código antes de leerlo de la ficha.
CARRUSEL_CODEIA = {
    "instagram": [("instagram.api", "codeia_academy")],
    "facebook": [("facebook.page", "Codeia")],
    "linkedin": [("linkedin.org", "Codeia"), ("linkedin.profile", "Paulo Guachizaca Salcedo")],
    "x": [("twitter.profile", "CodeIA")],
}
TOML_CODEIA = """
[carrusel]
instagram = [["instagram.api", "codeia_academy"]]
facebook = [["facebook.page", "Codeia"]]
linkedin = [["linkedin.org", "Codeia"], ["linkedin.profile", "Paulo Guachizaca Salcedo"]]
x = [["twitter.profile", "CodeIA"]]

[reel]
instagram = [["instagram.api", "codeia_academy"]]
facebook = [["facebook.page", "Codeia"]]
x = [["twitter.profile", "CodeIA"]]
youtube = [["google.youtube", "CodeIA"]]
tiktok = [["tiktok.profile", "Paulo Guachizaca"]]

[short]
youtube = [["google.youtube", "CodeIA"]]
tiktok = [["tiktok.profile", "Paulo Guachizaca"]]
"""


def _perfil(nombre: str, toml: str | None = None, env: str | None = "SOCIALBU_API_KEY=k\n"):
    carpeta = ficha.base() / nombre
    carpeta.mkdir()
    (carpeta / "perfil.toml").write_text('nombre="X"\nhermes="x"\nnicho="n"\nperfil="p"\n')
    if toml is not None:
        (carpeta / "destinos.toml").write_text(toml)
    if env is not None:
        (carpeta / "env").write_text(env)
        (carpeta / "env").chmod(0o600)


def test_los_destinos_se_leen_del_toml_del_perfil():
    _perfil("codeia-prueba", TOML_CODEIA)
    assert destinos.destinos_de("codeia-prueba", "carrusel") == CARRUSEL_CODEIA
    reel = destinos.destinos_de("codeia-prueba", "reel")
    assert list(reel) == ["instagram", "facebook", "x", "youtube", "tiktok"]
    assert reel["instagram"] == CARRUSEL_CODEIA["instagram"]
    assert reel["tiktok"] == [("tiktok.profile", "Paulo Guachizaca")]
    # Los shorts son el reel restringido a las redes de vídeo corto.
    assert destinos.destinos_de("codeia-prueba", "short") == {
        red: reel[red] for red in ("youtube", "tiktok")
    }


def test_sin_destinos_toml_el_perfil_no_publica():
    _perfil("sin", None)
    with pytest.raises(destinos.SinDestinos, match="no tiene destinos.toml"):
        destinos.destinos_de("sin", "reel")


@pytest.mark.parametrize(
    "toml",
    [
        '[carrusel]\nx = [["twitter.profile", "a"]]\n',  # faltan reel y short
        DESTINOS_DE_PRUEBA.replace("[short]", "[otra]"),
        DESTINOS_DE_PRUEBA.replace('[["google.youtube", "Canal"]]', "[]", 1),
        DESTINOS_DE_PRUEBA.replace('["tiktok.profile", "cuenta_tt"]', '["tiktok.profile"]'),
        "esto no es toml =",
    ],
)
def test_un_destinos_incompleto_o_roto_no_sirve(toml):
    _perfil("roto", toml)
    with pytest.raises(destinos.SinDestinos):
        destinos.destinos_de("roto", "reel")


def test_sin_clave_de_socialbu_propia_no_se_recae_en_la_global(monkeypatch):
    _perfil("sin-clave", DESTINOS_DE_PRUEBA, env=None)
    monkeypatch.setenv("SOCIALBU_API_KEY", "clave-de-codeia")
    with pytest.raises(destinos.SinDestinos, match="SOCIALBU_API_KEY"):
        destinos.clave_socialbu_de("sin-clave")


class SocialBuQueNoDebeUsarse:
    def __init__(self, *a, **k):
        raise AssertionError("No debe contactar con SocialBu")


class RepoFalso:
    def guia_alojada(self, run_id):
        return None

    def publicaciones_pendientes(self, run_id, formato):
        return {"x": "texto"}

    def publicaciones_en_vuelo(self, run_id, formato):
        return {}

    def artefactos_de(self, run_id, formato):
        return [("reel.mp4", {})]


@pytest.mark.parametrize("perfil", ["sin-destinos", "sin-clave"])
def test_un_perfil_sin_destinos_o_sin_clave_no_envia_nada_a_socialbu(monkeypatch, perfil):
    _perfil("sin-destinos", None)
    _perfil("sin-clave", DESTINOS_DE_PRUEBA, env=None)
    monkeypatch.setattr(flujo, "repo", RepoFalso())
    monkeypatch.setattr(publicador, "SocialBu", SocialBuQueNoDebeUsarse)
    ajustes = SimpleNamespace(artefactos_dir=ficha.base(), publicacion_modo="programar")
    with pytest.raises(destinos.SinDestinos):
        flujo.enviar_reel(f"fabrica-{perfil}-2026-11-27", ajustes, datetime.now(UTC))


def test_el_envio_es_siempre_borrador_aunque_el_modo_sea_programar(monkeypatch):
    vistos = {}

    def publicar(sb, textos, video, publicar_en, borrador, destinos_, **k):
        vistos.update(borrador=borrador, destinos=destinos_, clave=sb.clave)
        return []

    class SocialBuFalso:
        def __init__(self, clave):
            self.clave = clave

    monkeypatch.setattr(flujo, "repo", RepoFalso())
    monkeypatch.setattr(publicador, "SocialBu", SocialBuFalso)
    monkeypatch.setattr(flujo, "publicar_reel", publicar)
    ajustes = SimpleNamespace(artefactos_dir=ficha.base(), publicacion_modo="programar")
    resultado = flujo.enviar_reel("fabrica-prueba-2026-11-27", ajustes, datetime.now(UTC))
    assert vistos["borrador"] is True and vistos["clave"] == "k"
    assert set(vistos["destinos"]) == {"instagram", "facebook", "x", "youtube", "tiktok"}
    assert resultado["modo"] == "borrador"


def test_sin_servicio_en_el_fichero_se_asume_socialbu():
    _perfil("sin-campo", TOML_CODEIA)
    assert destinos.servicio_de("sin-campo") == "socialbu"
    assert destinos.motivo_sin_servicio("sin-campo") is None


def test_el_servicio_declarado_se_lee_y_se_construye_su_publicador(monkeypatch):
    _perfil("con-campo", 'servicio = "socialbu"\n' + TOML_CODEIA)

    class SocialBuFalso:
        def __init__(self, clave):
            self.clave = clave

    monkeypatch.setattr(publicador, "SocialBu", SocialBuFalso)
    assert destinos.servicio_de("con-campo") == "socialbu"
    assert publicador.publicador_de("con-campo").clave == "k"


def test_un_servicio_desconocido_da_un_error_claro_y_deja_al_perfil_sin_servicio():
    _perfil("raro", 'servicio = "zernio"\n' + TOML_CODEIA)
    with pytest.raises(destinos.ServicioDesconocido, match="zernio.*socialbu"):
        destinos.destinos_de("raro", "reel")
    with pytest.raises(destinos.SinDestinos):
        publicador.publicador_de("raro")
    assert "zernio" in destinos.motivo_sin_servicio("raro")


def test_un_perfil_sin_destinos_o_sin_clave_tiene_motivo_para_no_publicar():
    _perfil("sin-destinos", None)
    _perfil("sin-clave", TOML_CODEIA, env=None)
    assert "destinos.toml" in destinos.motivo_sin_servicio("sin-destinos")
    assert "SOCIALBU_API_KEY" in destinos.motivo_sin_servicio("sin-clave")


def test_publicar_no_reintenta_un_error_de_configuracion():
    assert flujo._reintentable_al_publicar(destinos.SinDestinos("x")) is False
    assert flujo._reintentable_al_publicar(destinos.ServicioDesconocido("x")) is False
    assert flujo._reintentable_al_publicar(ConnectionError("x")) is True
