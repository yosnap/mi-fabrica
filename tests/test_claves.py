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


@pytest.mark.parametrize(
    "linea",
    ["123456:AAF-token-pegado", "TELEGRAM_BOT_TOKEN: 123456:AAF-token", "token con espacios"],
)
def test_una_linea_sin_igual_no_vuelca_su_contenido_solo_su_numero(linea):
    _perfil("otro", f"# comentario\n{linea}\n")
    with pytest.raises(claves.ClavesInvalidas, match="Línea 2") as e:
        claves.leer("otro")
    assert "AAF" not in str(e.value) and "token" not in str(e.value).split("CLAVE=valor")[0]


def test_un_nombre_que_no_es_un_identificador_no_se_cita():
    _perfil("otro", "ab cd=secreto-789\n")
    with pytest.raises(claves.ClavesInvalidas) as e:
        claves.leer("otro")
    assert "secreto-789" not in str(e.value) and "ab cd" not in str(e.value)


def test_dos_perfiles_con_el_mismo_token_solo_arrancan_uno_y_el_aviso_no_lo_imprime(caplog):
    _perfil("a-primero", "TELEGRAM_BOT_TOKEN=token-repetido\nTELEGRAM_CHAT_ID=1\n")
    _perfil("b-copia", "TELEGRAM_BOT_TOKEN=token-repetido\nTELEGRAM_CHAT_ID=2\n")
    _perfil("c-propio", "TELEGRAM_BOT_TOKEN=otro-token\nTELEGRAM_CHAT_ID=3\n")
    with caplog.at_level("ERROR", logger="fabrica.claves"):
        listos = claves.perfiles_con_bot()
    assert listos == ["a-primero", "c-propio"]
    assert "b-copia" in caplog.text and "a-primero" in caplog.text
    assert "token-repetido" not in caplog.text


def test_el_parser_admite_export_comentarios_al_final_y_comillas():
    _perfil(
        "otro",
        "export TELEGRAM_BOT_TOKEN=abc # el del bot\n"
        'SOCIALBU_API_KEY="con # dentro" # y comentario\n'
        "ELEVENLABS_VOICE_ID='voz'\n",
    )
    assert claves.leer("otro") == {
        "TELEGRAM_BOT_TOKEN": "abc",
        "SOCIALBU_API_KEY": "con # dentro",
        "ELEVENLABS_VOICE_ID": "voz",
    }


def test_un_valor_vacio_no_pisa_el_ajuste_global():
    _perfil("codeia", "ELEVENLABS_API_KEY=\nTELEGRAM_BOT_TOKEN=  # vacío\n")
    a = claves.ajustes_de("codeia")
    assert a.elevenlabs_api_key == "el-global" and a.telegram_bot_token == "token-global"


def test_guardar_chat_con_un_temporal_viejo_abierto_no_filtra_el_token_y_no_deja_restos():
    carpeta = _perfil("otro", "TELEGRAM_BOT_TOKEN=t\n")
    viejo = carpeta / ".env.tmp"
    viejo.write_text("restos")
    viejo.chmod(0o644)
    ruta = claves.guardar_chat("otro", 3)
    assert ruta.stat().st_mode & 0o777 == 0o600
    assert viejo.read_text() == "restos"  # un temporal ajeno no se reutiliza
    assert [p.name for p in carpeta.iterdir() if p.name.startswith(".env.") and p != viejo] == [
        ".env.lock"
    ]


def test_guardar_chat_sustituye_la_linea_aunque_lleve_export():
    carpeta = _perfil("otro", "export TELEGRAM_CHAT_ID=1\nSOCIALBU_API_KEY=s\n")
    claves.guardar_chat("otro", 8)
    assert (carpeta / "env").read_text().splitlines() == [
        "SOCIALBU_API_KEY=s",
        "TELEGRAM_CHAT_ID=8",
    ]
