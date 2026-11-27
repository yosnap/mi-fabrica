from pathlib import Path
from xml.etree import ElementTree

import pytest

from fabrica.calidad.exigencia import ErrorCalidad
from fabrica.orquestacion import shorts as flujo
from fabrica.produccion.reel_ass import generar_ass
from fabrica.publicacion.destinos import destinos_de
from fabrica.shorts.guion import Pantalla, Propuesta, Short, redactar_shorts, revisar_short
from fabrica.shorts.pictogramas import NOMBRES, svg
from fabrica.voz.elevenlabs import Palabra

FRAGMENTO = (
    "Un worktree es otra carpeta de tu proyecto con su propia rama, así que cada agente trabaja "
    "sin pisar lo que haces tú y por eso puedes lanzar varias tareas a la vez"
)


def _short(**cambios) -> Short:
    base = {
        "titulo": "¿Sabes lo que es un worktree?",
        "pantallas": [
            Pantalla(rotulo="Rama aislada", pictograma="rama", pie="Cada tarea, su carpeta")
        ]
        * 3,
        "fragmentos": [
            FRAGMENTO,
            FRAGMENTO,
            "Pásate por codeia.dev y por nuestra comunidad en Discord",
        ],
    }
    return Short(**{**base, **cambios})


def test_un_short_correcto_no_da_problemas():
    assert revisar_short(_short()) == []


@pytest.mark.parametrize(
    ("cambios", "fragmento"),
    [
        ({"titulo": "Hola"}, "título"),
        (
            {"pantallas": [Pantalla(rotulo="A", pictograma="rama", pie="b")] * 2},
            "entre 3 y 4 pantallas",
        ),
        ({"fragmentos": [FRAGMENTO, FRAGMENTO]}, "un fragmento por pantalla"),
        ({"pantallas": [Pantalla(rotulo="A", pictograma="dragon", pie="b")] * 3}, "no existe"),
        ({"pantallas": [Pantalla(rotulo="X" * 40, pictograma="rama", pie="b")] * 3}, "rótulo"),
        ({"pantallas": [Pantalla(rotulo="A", pictograma="rama", pie="p" * 60)] * 3}, "pie"),
        ({"fragmentos": [FRAGMENTO, "uno dos tres", "Pásate por codeia.dev"]}, "palabras"),
        ({"fragmentos": [FRAGMENTO, FRAGMENTO, FRAGMENTO]}, "codeia.dev"),
    ],
)
def test_detecta_los_problemas(cambios, fragmento):
    assert any(fragmento in p for p in revisar_short(_short(**cambios)))


class LLMFalso:
    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.prompts: list[str] = []

    def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
        self.prompts.append(prompt)
        return self.respuestas.pop(0)


def _propuesta(*shorts):
    return Propuesta(shorts=list(shorts))


def test_reintenta_con_los_motivos_y_se_queda_con_los_validos():
    malo = _short(titulo="Hola")
    llm = LLMFalso(_propuesta(malo, malo, malo), _propuesta(_short(), _short(), malo))
    resultado = redactar_shorts(llm, "m", "capítulos", "texto")
    assert len(resultado) == 2
    assert "título" in llm.prompts[1]


def test_si_ninguno_cumple_tras_reintentar_falla():
    malo = _short(titulo="Hola")
    llm = LLMFalso(_propuesta(malo, malo, malo), _propuesta(malo, malo, malo))
    with pytest.raises(ErrorCalidad):
        redactar_shorts(llm, "m", "c", "t")


def test_todos_los_pictogramas_son_svg_validos():
    for nombre in NOMBRES:
        raiz = ElementTree.fromstring(svg(nombre, 100, "#000"))
        assert raiz.tag.endswith("svg")


def test_los_subtitulos_claros_usan_tinta_oscura_y_los_oscuros_blanco():
    palabras = [Palabra("Hola", 0.0, 0.4), Palabra("mundo.", 0.4, 0.9)]
    claro, oscuro = generar_ass(palabras, 1.5, claro=True), generar_ass(palabras, 1.5)
    assert "&H0030100A" in claro
    assert "&H0030100A" not in oscuro
    assert "&H00FFFFFF" in oscuro


def test_los_shorts_solo_van_a_youtube_y_tiktok():
    assert set(destinos_de("prueba", "short")) == {"youtube", "tiktok"}


def test_el_identificador_cabe_en_el_boton_de_telegram():
    run_id = flujo.run_id_short("video-largo-0123456789abcdef", 4)
    assert run_id == "short-0123456789abcdef-4"
    assert len(f"aprobado_sin_video:{run_id}".encode()) <= 64


class Escenario:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, falla: tuple[int, ...] = ()):
        self.producidos: list[str] = []
        self.encolados: list[tuple] = []
        self.mensajes: list[str] = []
        poner = monkeypatch.setattr
        poner(flujo, "proponer_shorts", lambda d, i: [_short().model_dump() for _ in range(3)])

        def producir(run_id, short):
            n = int(run_id.rsplit("-", 1)[1])
            if n in falla:
                raise RuntimeError("ElevenLabs caído")
            self.producidos.append(run_id)
            return {"titulo": short["titulo"], "ruta": f"/{run_id}.mp4", "duracion": 33.0}

        poner(flujo, "producir_short_paso", producir)
        poner(flujo.DBOS, "enqueue_workflow", lambda *a: self.encolados.append(a))
        poner(flujo, "enviar_mensaje", lambda i, t: self.mensajes.append(t))


def test_cada_short_producido_queda_esperando_aprobacion(monkeypatch):
    e = Escenario(monkeypatch)
    assert flujo.generar_shorts("/destino", "video-largo-abc") == 3
    assert e.producidos == [f"short-abc-{n}" for n in (1, 2, 3)]
    cola, funcion, run_id, *_ = e.encolados[0]
    assert cola == flujo.COLA_SHORTS
    assert funcion is flujo.aprobar_short
    assert run_id == "short-abc-1"


def test_un_short_que_falla_no_impide_los_demas(monkeypatch):
    e = Escenario(monkeypatch, falla=(2,))
    assert flujo.generar_shorts("/destino", "video-largo-abc") == 2
    assert [a[2] for a in e.encolados] == ["short-abc-1", "short-abc-3"]
    assert "short 2" in e.mensajes[0].lower() or "short 2" in e.mensajes[0]


def test_lee_los_ficheros_archivados_con_el_prefijo_del_nombre(tmp_path: Path):
    (tmp_path / "analisis").mkdir()
    (tmp_path / "analisis" / "transcripcion-con-tiempos.txt").write_text(
        "con tiempos", encoding="utf-8"
    )
    patrones = (
        "* - transcripcion-corregida.txt",
        "transcripcion-corregida.txt",
        "analisis/transcripcion-con-tiempos.txt",
    )
    assert flujo._leer(tmp_path, *patrones) == "con tiempos"
    (tmp_path / "Mi vídeo 2026-11-06 - transcripcion-corregida.txt").write_text(
        "corregida", encoding="utf-8"
    )
    assert flujo._leer(tmp_path, *patrones) == "corregida"
    assert flujo._leer(tmp_path, "* - capitulos-youtube.txt") == ""


def test_produce_un_short_de_punta_a_punta_con_playwright_y_ffmpeg_reales(tmp_path, monkeypatch):
    import subprocess

    from fabrica.produccion import reel_mp4
    from fabrica.settings import Settings
    from fabrica.shorts import producir
    from fabrica.voz.elevenlabs import Voz

    short = _short()
    n = len(" ".join(short.fragmentos).split())
    palabras = [Palabra(f"p{i}", i * 0.4, i * 0.4 + 0.3) for i in range(n)]
    audio = tmp_path / "falsa.mp3"
    subprocess.run(
        [reel_mp4._FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=31",
         str(audio)],
        check=True,
    )  # fmt: skip
    monkeypatch.setattr(
        producir, "sintetizar", lambda texto, a: Voz(audio.read_bytes(), palabras, 99)
    )
    registrados: list[tuple] = []
    monkeypatch.setattr(producir.repo, "borrar_artefactos", lambda *a: None)
    monkeypatch.setattr(producir.repo, "registrar_artefacto", lambda *a: registrados.append(a))

    ajustes = Settings(artefactos_dir=tmp_path / "artefactos")
    r = producir.producir_short("short-x-1", short, ajustes)

    assert r.ruta.exists() and r.caracteres_voz == 99
    assert r.duracion == pytest.approx(31.5, abs=0.3)
    assert registrados[0][1] == "short"
    # La segunda vez reutiliza la voz guardada y no gasta créditos.
    monkeypatch.setattr(
        producir, "sintetizar", lambda *a: pytest.fail("no debe volver a sintetizar")
    )
    assert producir.producir_short("short-x-1", short, ajustes).caracteres_voz == 0


def test_la_corrida_existe_antes_de_registrar_el_video(monkeypatch):
    orden: list[str] = []
    monkeypatch.setattr(flujo.repo, "crear_run", lambda *a: orden.append("crear_run"))
    monkeypatch.setattr(
        flujo,
        "producir_short",
        lambda *a: (
            orden.append("producir")
            or type(
                "R",
                (),
                {
                    "ruta": Path("/v.mp4"),
                    "duracion": 1.0,
                    "caracteres_voz": 0,
                    "avisos": [],
                    "titulo": "t",
                },
            )()
        ),
    )
    flujo.producir_short_paso.__wrapped__("short-x-1", _short().model_dump())
    assert orden == ["crear_run", "producir"]


def test_los_shorts_siempre_se_envian_como_borrador_aunque_el_modo_sea_programar(monkeypatch):
    from types import SimpleNamespace

    vistos: dict = {}
    monkeypatch.setattr(
        flujo,
        "cargar",
        lambda: SimpleNamespace(hora_publicacion="09:00", zona_horaria="Europe/Madrid"),
    )
    monkeypatch.setattr(flujo, "enviar_reel", lambda *a, **k: vistos.update(a=a) or {"ok": []})
    flujo.publicar_short.__wrapped__("short-x-1")
    assert vistos["a"][0] == "short-x-1" and vistos["a"][3] == "short"


def test_aprobar_un_short_no_envia_nada_a_socialbu(monkeypatch):
    from types import SimpleNamespace

    estados, mensajes = [], []
    for nombre in (
        "registrar_short",
        "guardar_textos_short",
        "guardar_aprobacion",
        "descartar_publicaciones",
    ):
        monkeypatch.setattr(flujo, nombre, lambda *a, **k: None)
    monkeypatch.setattr(
        flujo, "marcar_estado", lambda r, e, terminado=False: estados.append((e, terminado))
    )
    monkeypatch.setattr(flujo, "_aviso", lambda paso, *a: mensajes.append(a) or True)
    monkeypatch.setattr(flujo, "cargar", lambda: SimpleNamespace(dias_caducidad_aprobacion=1))
    monkeypatch.setattr(
        flujo.DBOS,
        "recv",
        lambda *a, **k: {"decision": "aprobado", "canal": "telegram", "por": "Paulo"},
    )

    def prohibido(*a):
        raise AssertionError("aprobar no debe enviar nada a SocialBu")

    monkeypatch.setattr(flujo, "publicar_short", prohibido)
    flujo._aprobar("short-ab-1", "Título", "/tmp/v.mp4", 30.0)
    assert estados[-1] == ("aprobada", True)
    assert "fabrica enviar short-ab-1" in mensajes[-1][-1]
