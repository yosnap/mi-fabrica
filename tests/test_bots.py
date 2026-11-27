import re
from pathlib import Path

import pytest

import fabrica
from fabrica.canales import bots
from fabrica.perfiles import claves, ficha


class BotFalso:
    def __init__(self, token, chat_id):
        self.token, self.chat_id = token, chat_id


@pytest.fixture(autouse=True)
def _bot_falso(monkeypatch):
    monkeypatch.setattr(bots, "Telegram", BotFalso)


def _env(perfil: str, texto: str, modo: int = 0o600) -> None:
    carpeta = ficha.base() / perfil
    carpeta.mkdir(exist_ok=True)
    (carpeta / "env").write_text(texto)
    (carpeta / "env").chmod(modo)


def test_el_bot_de_un_perfil_usa_su_token_y_su_chat():
    _env("ana", "TELEGRAM_BOT_TOKEN=t-ana\nTELEGRAM_CHAT_ID=11\n")
    bot = bots.bot_de("ana")
    assert (bot.token, bot.chat_id) == ("t-ana", 11)


def test_un_perfil_sin_env_no_arranca_su_bot_ni_usa_el_de_codeia():
    (ficha.base() / "huerfano").mkdir()
    assert bots.bot_de("huerfano") is None


def test_un_perfil_con_env_de_permisos_abiertos_no_arranca_su_bot():
    _env("ana", "TELEGRAM_BOT_TOKEN=t\nTELEGRAM_CHAT_ID=11\n", 0o644)
    with pytest.raises(claves.ClavesInvalidas, match="600"):
        bots.bot_de("ana")
    assert bots.bot_para_avisos("ana") is None


def test_sin_chat_vinculado_no_hay_bot_salvo_para_vincular():
    _env("ana", "TELEGRAM_BOT_TOKEN=t\n")
    assert bots.bot_de("ana") is None
    assert bots.bot_de("ana", exigir_chat=False).chat_id is None
    assert bots.bot_de("ana", chat_id=5).chat_id == 5


def test_telegram_solo_se_construye_en_bot_de():
    raiz = Path(fabrica.__file__).parent
    permitidos = {raiz / "canales" / "bots.py", raiz / "canales" / "telegram.py"}
    patron = re.compile(r"(?<![A-Za-z_])Telegram\(")
    intrusos = [
        str(f.relative_to(raiz))
        for f in raiz.rglob("*.py")
        if f not in permitidos and patron.search(f.read_text(encoding="utf-8"))
    ]
    assert intrusos == [], f"Construye Telegram( fuera de bot_de: {intrusos}"
