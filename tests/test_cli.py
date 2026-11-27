from typer.testing import CliRunner

from fabrica import __main__ as cli


class BotFalso:
    def __init__(self, token, chat_id, *a, **k):
        self.chat_id = chat_id

    def vincular(self):
        return 777, "Intruso"

    def enviar_texto(self, texto):
        pass


def _preparar(monkeypatch):
    from fabrica.perfiles import claves, ficha

    env = claves.ruta_env("prueba")
    env.write_text("TELEGRAM_BOT_TOKEN=x\nSOCIALBU_API_KEY=k\n")
    env.chmod(0o600)
    monkeypatch.setattr("fabrica.canales.bots.Telegram", BotFalso)
    assert ficha.activo() == "prueba"
    return env


def test_vincular_pide_confirmar_quien_ha_escrito_y_no_guarda_si_se_rechaza(monkeypatch):
    env = _preparar(monkeypatch)
    res = CliRunner().invoke(cli.app, ["telegram", "vincular"], input="n\n")
    assert res.exit_code == 1 and "Intruso" in res.output and "777" in res.output
    assert "TELEGRAM_CHAT_ID" not in env.read_text()


def test_vincular_guarda_el_chat_en_el_env_del_perfil_con_permisos_600(monkeypatch):
    env = _preparar(monkeypatch)
    res = CliRunner().invoke(cli.app, ["telegram", "vincular", "--perfil", "prueba"], input="y\n")
    texto = env.read_text()
    assert res.exit_code == 0 and "TELEGRAM_CHAT_ID=777" in texto
    assert "SOCIALBU_API_KEY=k" in texto and "TELEGRAM_BOT_TOKEN=x" in texto
    assert oct(env.stat().st_mode & 0o777) == "0o600"


def test_vincular_sin_token_en_el_perfil_falla_sin_recaer_en_otro(monkeypatch):
    from fabrica.perfiles import claves

    env = claves.ruta_env("prueba")
    env.unlink()
    res = CliRunner().invoke(cli.app, ["telegram", "vincular"])
    assert res.exit_code != 0 and "TELEGRAM_BOT_TOKEN" in res.output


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


def test_ideas_generar_avisa_si_falta_catalogo_o_articulo(monkeypatch):
    def falla(a, articulo=None):
        raise ValueError("El catálogo está vacío")

    monkeypatch.setattr("fabrica.ideas.servicio.generar_ideas", falla)
    monkeypatch.setattr(cli, "cargar", lambda: object())
    res = CliRunner().invoke(cli.app, ["ideas", "generar"])
    assert res.exit_code == 1 and "catálogo" in res.output


def test_rehacer_el_reel_usa_el_consejo_guardado_de_la_corrida(monkeypatch, tmp_path):
    from fabrica.estado import repositorio as repo
    from fabrica.produccion import reel as produccion_reel

    recibido = {}

    def producir(run_id, nueva_voz=False, consejo=None):
        recibido.update(run_id=run_id, nueva_voz=nueva_voz, consejo=consejo)
        return produccion_reel.ResultadoReel(tmp_path / "reel.mp4", 40.0, 0, [])

    monkeypatch.setattr(repo, "consejo_elegido", lambda r: "El consejo guardado")
    monkeypatch.setattr(produccion_reel, "producir_reel", producir)
    res = CliRunner().invoke(cli.app, ["reel", "r1", "--nueva-voz"])
    assert res.exit_code == 0, res.output
    assert recibido == {"run_id": "r1", "nueva_voz": True, "consejo": "El consejo guardado"}


def test_el_angulo_guardado_conserva_el_consejo_para_rehacer_el_reel(monkeypatch):
    import json
    from contextlib import contextmanager

    from fabrica.estado import repositorio as repo

    llamadas = []

    class Con:
        def execute(self, sql, par=()):
            llamadas.append((sql, par))
            return type("C", (), {"fetchone": lambda self: ("El consejo",)})()

    @contextmanager
    def falsa():
        yield Con()

    monkeypatch.setattr(repo, "conexion", falsa)
    angulo = {
        "titulo": "T",
        "por_que_ahora": "p",
        "publico": "x",
        "evidencia": [],
        "fuentes": [],
        "puntuacion": 8,
        "consejo": "El consejo",
    }
    repo.guardar_angulos("r1", [angulo])
    assert json.loads(llamadas[1][1][2])["consejo"] == "El consejo"
    assert repo.consejo_elegido("r1") == "El consejo"
    assert "evidencia->>'consejo'" in llamadas[-1][0]


def test_reel_y_publicar_reel_trabajan_con_el_perfil_de_la_corrida(monkeypatch, tmp_path):
    from fabrica.estado import repositorio as repo
    from fabrica.perfiles import ficha
    from fabrica.produccion import reel as produccion_reel

    vistos = {}

    def producir(run_id, nueva_voz=False, consejo=None):
        vistos["reel"] = ficha.activo()
        return produccion_reel.ResultadoReel(tmp_path / "reel.mp4", 40.0, 0, [])

    def artefactos(run_id, formato):
        vistos["publicar"] = ficha.activo()
        return []

    monkeypatch.setattr(repo, "consejo_elegido", lambda r: None)
    monkeypatch.setattr(produccion_reel, "producir_reel", producir)
    monkeypatch.setattr(repo, "artefactos_de", artefactos)
    assert ficha.activo() == "prueba"
    CliRunner().invoke(cli.app, ["reel", "fabrica-otro-2026-11-27"])
    CliRunner().invoke(cli.app, ["publicar-reel", "fabrica-otro-2026-11-27"])
    assert vistos == {"reel": "otro", "publicar": "otro"}


def test_enviar_con_un_perfil_sin_destinos_da_un_error_claro_y_no_un_traceback(monkeypatch):
    from fabrica.orquestacion import flujo
    from fabrica.publicacion.destinos import SinDestinos

    def sin_destinos(run_id):
        raise SinDestinos("El perfil otro no tiene destinos.toml: no publica en ningún servicio")

    monkeypatch.setattr(flujo, "enviar_corrida", sin_destinos)
    res = CliRunner().invoke(cli.app, ["enviar", "fabrica-otro-2026-11-27", "--si"])
    assert res.exit_code == 2 and "destinos.toml" in res.output
    assert "Traceback" not in res.output
