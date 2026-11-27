"""Único sitio donde se construye el bot de Telegram: cada perfil usa el suyo."""

import logging

from fabrica.canales.telegram import Telegram
from fabrica.perfiles.claves import ClavesInvalidas, ajustes_de

log = logging.getLogger("fabrica.bots")


def bot_de(perfil: str, *, exigir_chat: bool = True, chat_id: int | None = None) -> Telegram | None:
    """Bot del perfil, o None si no tiene token (o, con `exigir_chat`, chat vinculado).

    Lanza `ClavesInvalidas` si su `env` tiene permisos distintos de 600 o claves no admitidas.
    `chat_id` fuerza el chat (para confirmar un vínculo recién hecho)."""
    a = ajustes_de(perfil)
    if not a.telegram_bot_token:
        return None
    chat = chat_id if chat_id is not None else a.telegram_chat_id
    if exigir_chat and chat is None:
        return None
    return Telegram(a.telegram_bot_token, chat)


def bot_para_avisos(perfil: str) -> Telegram | None:
    """Como `bot_de`, pero para los avisos de una corrida: un `env` mal se anota y se trata como sin bot."""
    try:
        return bot_de(perfil)
    except ClavesInvalidas as e:
        log.error("Sin bot para %s: %s", perfil, e)
        return None
