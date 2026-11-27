import pytest

from fabrica.perfiles import claves, ficha
from fabrica.settings import Settings

GLOBAL = {
    "telegram_bot_token": "token-global",
    "telegram_chat_id": 1,
    "socialbu_api_key": "sb-global",
    "elevenlabs_api_key": "el-global",
    "elevenlabs_voice_id": "voz-global",
}


@pytest.fixture(autouse=True)
def _ajustes_globales(monkeypatch):
    monkeypatch.setattr(claves, "cargar", lambda: Settings(_env_file=None, **GLOBAL))


def _perfil(nombre: str, env: str | None = None, modo: int = 0o600):
    carpeta = ficha.base() / nombre
    carpeta.mkdir(exist_ok=True)
    (carpeta / "perfil.toml").write_text(
        'nombre = "X"\nhermes = "x"\nnicho = "n"\nperfil = "p"\n', encoding="utf-8"
    )
    if env is not None:
        (carpeta / "env").write_text(env, encoding="utf-8")
        (carpeta / "env").chmod(modo)
    return carpeta


def test_un_perfil_sin_env_no_recae_en_las_claves_globales_de_codeia():
    _perfil("otro")
    a = claves.ajustes_de("otro")
    assert a.telegram_bot_token == "" and a.telegram_chat_id is None
    assert a.socialbu_api_key == "" and a.elevenlabs_api_key == "" and a.elevenlabs_voice_id == ""


def test_un_perfil_con_env_usa_solo_sus_claves():
    _perfil("otro", 'TELEGRAM_BOT_TOKEN=propio\nTELEGRAM_CHAT_ID=42\nSOCIALBU_API_KEY="sb"\n')
    a = claves.ajustes_de("otro")
    assert (a.telegram_bot_token, a.telegram_chat_id, a.socialbu_api_key) == ("propio", 42, "sb")
    assert a.elevenlabs_api_key == ""


def test_codeia_superpone_su_env_a_los_ajustes_globales():
    _perfil("codeia", "TELEGRAM_BOT_TOKEN=de-codeia\n")
    a = claves.ajustes_de("codeia")
    assert a.telegram_bot_token == "de-codeia"
    assert a.socialbu_api_key == "sb-global" and a.telegram_chat_id == 1


def test_codeia_sin_env_usa_los_ajustes_globales():
    _perfil("codeia")
    assert claves.ajustes_de("codeia").telegram_bot_token == "token-global"


@pytest.mark.parametrize("modo", [0o644, 0o640, 0o400, 0o700])
def test_permisos_distintos_de_600_se_rechazan_sin_mostrar_el_valor(modo):
    _perfil("otro", "TELEGRAM_BOT_TOKEN=secreto-123\n", modo)
    with pytest.raises(claves.ClavesInvalidas, match="600") as e:
        claves.ajustes_de("otro")
    assert "secreto-123" not in str(e.value)


def test_una_clave_fuera_de_la_lista_cerrada_se_rechaza_sin_citar_su_valor():
    _perfil("otro", "OPENROUTER_API_KEY=secreto-456\n")
    with pytest.raises(claves.ClavesInvalidas, match="OPENROUTER_API_KEY") as e:
        claves.leer("otro")
    assert "secreto-456" not in str(e.value)


def test_un_chat_que_no_es_numero_se_rechaza():
    _perfil("otro", "TELEGRAM_CHAT_ID=abc\n")
    with pytest.raises(claves.ClavesInvalidas, match="TELEGRAM_CHAT_ID"):
        claves.ajustes_de("otro")


def test_guardar_chat_crea_el_env_con_600_y_conserva_las_demas_claves():
    carpeta = _perfil("otro")
    ruta = claves.guardar_chat("otro", 7)
    assert ruta == carpeta / "env" and ruta.stat().st_mode & 0o777 == 0o600
    assert ruta.read_text() == "TELEGRAM_CHAT_ID=7\n"
    ruta.write_text("TELEGRAM_BOT_TOKEN=t\nTELEGRAM_CHAT_ID=1\nSOCIALBU_API_KEY=s\n")
    ruta.chmod(0o600)
    claves.guardar_chat("otro", 9)
    assert ruta.read_text().splitlines() == [
        "TELEGRAM_BOT_TOKEN=t",
        "SOCIALBU_API_KEY=s",
        "TELEGRAM_CHAT_ID=9",
    ]
    assert ruta.stat().st_mode & 0o777 == 0o600


def test_guardar_chat_no_toca_un_env_con_permisos_abiertos():
    carpeta = _perfil("otro", "TELEGRAM_BOT_TOKEN=t\n", 0o644)
    with pytest.raises(claves.ClavesInvalidas):
        claves.guardar_chat("otro", 9)
    assert (carpeta / "env").read_text() == "TELEGRAM_BOT_TOKEN=t\n"


def test_solo_hay_bot_en_perfiles_con_token_y_chat_y_un_env_malo_no_frena_a_los_demas():
    _perfil("con-bot", "TELEGRAM_BOT_TOKEN=t\nTELEGRAM_CHAT_ID=5\n")
    _perfil("sin-chat", "TELEGRAM_BOT_TOKEN=t\n")
    _perfil("sin-env")
    _perfil("abierto", "TELEGRAM_BOT_TOKEN=t\nTELEGRAM_CHAT_ID=5\n", 0o644)
    assert claves.perfiles_con_bot() == ["con-bot"]
