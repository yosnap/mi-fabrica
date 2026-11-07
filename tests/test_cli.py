from typer.testing import CliRunner

from fabrica import __main__ as cli


class BotFalso:
    def __init__(self, token, chat_id, *a, **k):
        self.chat_id = chat_id

    def vincular(self):
        return 777, "Intruso"

    def enviar_texto(self, texto):
        pass


def _preparar(monkeypatch, tmp_path):
    env = tmp_path / "env"
    env.write_text("TELEGRAM_BOT_TOKEN=x\n")
    monkeypatch.setattr(cli, "FICHERO_USUARIO", env)
    monkeypatch.setattr(cli, "cargar", lambda: type("A", (), {"telegram_bot_token": "x"})())
    monkeypatch.setattr("fabrica.canales.telegram.Telegram", BotFalso)
    return env


def test_vincular_pide_confirmar_quien_ha_escrito_y_no_guarda_si_se_rechaza(monkeypatch, tmp_path):
    env = _preparar(monkeypatch, tmp_path)
    res = CliRunner().invoke(cli.app, ["telegram", "vincular"], input="n\n")
    assert res.exit_code == 1 and "Intruso" in res.output and "777" in res.output
    assert "TELEGRAM_CHAT_ID" not in env.read_text()


def test_vincular_guarda_el_chat_cuando_se_confirma(monkeypatch, tmp_path):
    env = _preparar(monkeypatch, tmp_path)
    res = CliRunner().invoke(cli.app, ["telegram", "vincular"], input="y\n")
    assert res.exit_code == 0 and "TELEGRAM_CHAT_ID=777" in env.read_text()


def test_los_comandos_de_competencia_estan_antes_del_guard_de_python_m():
    from pathlib import Path

    import fabrica.__main__ as principal

    fuente = Path(principal.__file__).read_text(encoding="utf-8")
    assert fuente.rindex("@competencia_app.command") < fuente.index('if __name__ == "__main__"')


def test_dejar_vigilar_avisa_si_no_estaba_aprobado(monkeypatch):
    monkeypatch.setattr("fabrica.vigilancia.repositorio.dejar", lambda i: i == 3)
    ok = CliRunner().invoke(cli.app, ["competencia", "dejar", "3"])
    assert ok.exit_code == 0 and "ya no se vigila" in ok.output
    mal = CliRunner().invoke(cli.app, ["competencia", "dejar", "9"])
    assert mal.exit_code == 1 and "no estaba aprobado" in mal.output


def test_ideas_listar_guardar_y_descartar(monkeypatch):
    from fabrica.ideas import repositorio as ideas

    monkeypatch.setattr(ideas, "por_estado", lambda e: [])
    assert "propuesta (0)" in CliRunner().invoke(cli.app, ["ideas", "listar"]).output
    monkeypatch.setattr(ideas, "decidir", lambda i, e: i == 1)
    ok = CliRunner().invoke(cli.app, ["ideas", "guardar", "1"])
    assert ok.exit_code == 0 and "guardada" in ok.output
    mal = CliRunner().invoke(cli.app, ["ideas", "descartar", "2"])
    assert mal.exit_code == 1 and "ya estaba decidida" in mal.output


def test_ideas_generar_avisa_si_falta_catalogo_o_piezas(monkeypatch):
    def falla(a):
        raise ValueError("El catálogo está vacío")

    monkeypatch.setattr("fabrica.ideas.servicio.generar_ideas", falla)
    monkeypatch.setattr(cli, "cargar", lambda: object())
    res = CliRunner().invoke(cli.app, ["ideas", "generar"])
    assert res.exit_code == 1 and "catálogo" in res.output
