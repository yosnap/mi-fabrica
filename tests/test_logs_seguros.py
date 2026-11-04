import logging

import httpx

from fabrica.canales.telegram import Telegram


def test_el_token_de_telegram_nunca_llega_a_los_logs(caplog):
    import fabrica.__main__  # noqa: F401  (configura el nivel de los loggers)

    cliente = httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(200, json={"ok": True, "result": []})
        )
    )
    with caplog.at_level(logging.DEBUG):
        Telegram("TOKEN-SECRETO-123", 42, cliente).enviar_texto("hola")
    assert "TOKEN-SECRETO-123" not in caplog.text
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING
