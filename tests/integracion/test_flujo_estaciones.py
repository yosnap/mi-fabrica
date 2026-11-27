"""Flujo completo con las estaciones reales y la base de datos real.

Solo se sustituyen las fronteras externas (modelo, Brave y Telegram), que cuestan dinero o escriben
a un chat. Así se comprueba que los pasos encajan entre sí: lo que un paso devuelve es lo que el
siguiente espera. Se salta si no hay base de datos ni fotos de Paulo.
"""

import uuid
from datetime import date
from types import SimpleNamespace

import pytest
from dbos import DBOS, SetWorkflowID

from fabrica.busqueda import Resultado
from fabrica.estaciones.carrusel import Carrusel, Diapositiva
from fabrica.estaciones.guia import Guia, Paso, Seccion
from fabrica.estaciones.guion import Bloque, Enfoque, Guion, PropuestaEnfoques, Veredicto
from fabrica.estaciones.investigacion import AnguloPropuesto, Consultas, Propuesta
from fabrica.estaciones.miniatura import Miniaturas, Variante
from fabrica.estaciones.reel import TextoReel
from fabrica.estaciones.textos_redes import TextosRedes
from fabrica.estado.repositorio import conexion
from fabrica.orquestacion.eventos import TEMA_APROBACION, mensaje_aprobacion
from fabrica.produccion import reel as reel_modulo
from fabrica.produccion.fotos import expresiones_disponibles
from fabrica.publicacion import publicador
from fabrica.publicacion.destinos import destinos_de
from fabrica.settings import cargar
from fabrica.voz.elevenlabs import Palabra, Voz

AJUSTES = cargar()
pytestmark = pytest.mark.skipif(
    not AJUSTES.database_url or not (AJUSTES.fotos_dir / "catalogo.json").exists(),
    reason="sin DATABASE_URL o sin fotos de Paulo",
)

TITULO = "Ángulo de prueba del flujo"
URL = "https://a.test/1"


class LLMFalso:
    """Responde según el esquema pedido, con contenido válido para las reglas de cada estación."""

    def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
        nombre = esquema.__name__
        if nombre == "Clasificaciones":
            return esquema(frases=[])
        if nombre == "Consultas":
            return Consultas(consultas=["novedades ia", "ai agents"])
        if nombre == "Propuesta":
            return Propuesta(
                angulos=[
                    AnguloPropuesto(
                        titulo=TITULO,
                        por_que_ahora="motivo",
                        publico="principiantes",
                        evidencia=["dato"],
                        fuentes=[URL, "https://inventada.test/x"],
                        puntuacion=9,
                    )
                ]
            )
        if nombre == "PropuestaEnfoques":
            return PropuestaEnfoques(
                enfoques=[
                    Enfoque(titulo=f"E{i}", resumen="r", por_que_funciona="w") for i in range(3)
                ],
                elegido=0,
            )
        if nombre == "Guion":
            palabra = " ".join(["palabra"] * 250)
            return Guion(
                hook="Esta semana ha pasado algo importante.",
                bloques=[Bloque(titulo=f"b{i}", texto=palabra) for i in range(4)],
                cierre="Pasaros por codeia.dev y nada más, gracias.",
            )
        if nombre == "Veredicto":
            return Veredicto(
                gancho=9, claridad=9, voz=9, sin_humo=9, accionable=9, aporta=9, mejoras=[]
            )
        if nombre == "Carrusel":
            ds = [Diapositiva(titulo=f"Idea {i}", texto="Apoyo breve.") for i in range(5)]
            ds.append(Diapositiva(titulo="Súmate en codeia.dev", texto=""))
            return Carrusel(diapositivas=ds, pie_de_post="Pie de post de prueba")
        if nombre == "Miniaturas":
            exp = expresiones_disponibles(AJUSTES.fotos_dir)
            return Miniaturas(
                a=Variante(texto="El test mintió", resaltar="mintió", expresion=exp[0]),
                b=Variante(texto="Revisa tu agente", resaltar="Revisa", expresion=exp[-1]),
            )
        if nombre == "Guia":
            secciones = [
                Seccion(
                    titulo=f"Sección {i}",
                    intro="Intro.",
                    pasos=[
                        Paso(titulo=f"Paso {j}", detalle="Detalle práctico. " * 5) for j in range(3)
                    ],
                )
                for i in range(3)
            ]
            return Guia(
                titulo="Guía de prueba",
                subtitulo="Para comprobar el flujo",
                introduccion="Introducción " * 40,
                secciones=secciones,
                checklist=[f"Casilla {i}" for i in range(8)],
                cierre="Os esperamos en codeia.dev",
            )
        if nombre == "TextosRedes":
            return TextosRedes(
                instagram="Texto de Instagram #ia #codigo",
                facebook="Texto de Facebook, en codeia.dev",
                linkedin="Texto de LinkedIn, en codeia.dev",
                x="Texto corto para X",
            )
        raise AssertionError(f"Esquema no previsto: {nombre}")


class BuscadorFalso:
    def __init__(self, clave: str) -> None:
        pass

    def buscar(self, consulta: str, cuantos: int = 8):
        return [Resultado("Novedad", URL, "resumen", "1 day ago")]


ENVIADO: list[tuple] = []
POSTS: list[dict] = []


class SocialBuFalso:
    """Imita la API de SocialBu: acepta todo y apunta lo que recibe."""

    def __init__(self, token: str) -> None:
        pass

    def resolver_cuentas(self, deseadas):
        return {d: i for i, d in enumerate(deseadas, 1)}

    def subir(self, ruta):
        return "token-" + ruta.name

    def crear_post(
        self, cuentas, contenido, publicar_en, adjuntos=None, opciones=None, borrador=True
    ):
        POSTS.append(
            {"cuentas": cuentas, "contenido": contenido, "adjuntos": adjuntos, "borrador": borrador}
        )
        return {"posts": [{"id": 500 + len(POSTS)}]}


class TelegramFalso:
    def __init__(self, token, chat_id, *args, **kwargs) -> None:
        pass

    def enviar_album(self, fotos):
        ENVIADO.append(("album", len(fotos)))

    def enviar_texto(self, texto):
        ENVIADO.append(("texto", texto))

    def enviar_video(self, ruta, texto=""):
        ENVIADO.append(("video", ruta.name, texto))

    def enviar_documento(self, ruta, texto=""):
        ENVIADO.append(("documento", ruta.name))

    def enviar_aprobacion(self, run_id, texto, con_video=False):
        ENVIADO.append(("aprobacion", texto))
        return 1


VOZ_GENERADA: list[int] = []
REEL_ROTO: list[bool] = []


def _sintetizar_falso(texto, ajustes):
    """Sustituye a ElevenLabs: apunta la llamada y devuelve audio y tiempos de mentira."""
    if REEL_ROTO:
        raise RuntimeError("ElevenLabs caído")
    n = len(texto.split())
    VOZ_GENERADA.append(n // 2)  # cada fragmento de mentira ("Idea 3.") son dos palabras
    palabras = [Palabra(f"p{i}", i * 0.5, i * 0.5 + 0.4) for i in range(n)]
    return Voz(b"mp3", palabras, 100)


def _montar_falso(texto, palabras, audio, mp4, total, musica):
    mp4.write_bytes(b"mp4")
    return SimpleNamespace(duracion=12.0, avisos=[])


def _elegir_idea_falsa(rid: str) -> dict:
    from fabrica.estado import repositorio as repo

    angulo = {
        "titulo": TITULO,
        "por_que_ahora": "motivo",
        "publico": "principiantes",
        "evidencia": ["dato"],
        "fuentes": [URL],
        "puntuacion": 9,
    }
    repo.guardar_angulos(rid, [angulo])
    return angulo


@pytest.fixture(scope="module")
def dbos_activo(tmp_path_factory):
    from fabrica.orquestacion import flujo
    from fabrica.orquestacion.arranque import iniciar_dbos

    ajustes = AJUSTES.model_copy(
        update={
            "telegram_bot_token": "falso",
            "telegram_chat_id": 1,
            "brave_api_key": "falsa",
            "socialbu_api_key": "falsa",
            "publicacion_modo": "borrador",
            "miniaturas_activas": True,  # apagadas por defecto
            "artefactos_dir": tmp_path_factory.mktemp("artefactos"),
        }
    )
    parches = pytest.MonkeyPatch()
    parches.setattr(flujo, "cargar", lambda: ajustes)
    parches.setattr(flujo, "crear_cliente", lambda a=None: ("falso", LLMFalso()))
    parches.setattr(flujo, "elegir_idea", _elegir_idea_falsa)
    parches.setattr(flujo, "devolver_idea", lambda rid: 0)
    parches.setattr(flujo, "bot_para_avisos", lambda perfil: TelegramFalso(None, None))
    parches.setattr(publicador, "SocialBu", SocialBuFalso)
    parches.setattr(reel_modulo, "cargar", lambda: ajustes)
    parches.setattr(reel_modulo, "crear_cliente", lambda a=None: ("falso", LLMFalso()))
    parches.setattr(
        reel_modulo,
        "redactar_reel",
        lambda llm, modelo, guion, descripciones, **kw: TextoReel(
            titulo="¿Sabes qué es un worktree?",
            escenas=[{"tipo": "titular", "texto": f"Idea {i}."} for i in range(3)],
        ),
    )
    parches.setattr(reel_modulo, "sintetizar", _sintetizar_falso)
    parches.setattr(reel_modulo, "duracion_de", lambda ruta: 11.0)
    parches.setattr(reel_modulo, "montar_animado", _montar_falso)
    iniciar_dbos()
    yield ajustes
    DBOS.destroy()
    parches.undo()


@pytest.fixture
def run_id():
    rid = f"fabrica-prueba-{date.today().isoformat()}-{uuid.uuid4().hex[:8]}"
    ENVIADO.clear()
    POSTS.clear()
    VOZ_GENERADA.clear()
    REEL_ROTO.clear()
    yield rid
    with conexion() as con:
        con.execute("delete from fabrica.runs where run_id = %s", (rid,))


def test_corrida_completa_con_todas_las_estaciones(dbos_activo, run_id):
    from fabrica.orquestacion.flujo import corre_la_fabrica, enviar_corrida

    with SetWorkflowID(run_id):
        h = DBOS.start_workflow(corre_la_fabrica, run_id, date.today().isoformat())
    DBOS.send(run_id, mensaje_aprobacion("aprobado", "Paulo", "telegram"), TEMA_APROBACION)
    assert h.get_result() == "aprobado"

    # Aprobar no envía nada: la corrida queda aprobada y el envío lo lanza Paulo tras revisar.
    with conexion() as con:
        aprobada = con.execute(
            "select estado from fabrica.runs where run_id = %s", (run_id,)
        ).fetchone()
    assert aprobada[0] == "aprobada" and POSTS == []
    assert any(e[0] == "texto" and f"fabrica enviar {run_id}" in e[1] for e in ENVIADO)
    resumen = enviar_corrida(run_id)
    ENVIADO.append(("texto", resumen))
    with pytest.raises(ValueError, match="no está aprobada"):
        enviar_corrida(run_id)  # una corrida ya enviada no se reenvía

    with conexion() as con:
        estado = con.execute(
            "select estado from fabrica.runs where run_id = %s", (run_id,)
        ).fetchone()
        angulos = con.execute(
            "select titulo, fuentes from fabrica.angulos where run_id = %s", (run_id,)
        ).fetchall()
        guiones = con.execute(
            "select version, aprobado_qc from fabrica.guiones where run_id = %s", (run_id,)
        ).fetchall()
        enfoques = con.execute(
            "select estado, count(*) from fabrica.enfoques where run_id = %s group by 1 order by 1",
            (run_id,),
        ).fetchall()
        artefactos = dict(
            con.execute(
                "select tipo, count(*) from fabrica.artefactos where run_id = %s group by 1",
                (run_id,),
            ).fetchall()
        )
    assert estado[0] == "completada"
    assert angulos == [(TITULO, [URL])]  # la fuente inventada se descartó
    assert guiones == [(1, True)]
    assert enfoques == [("banco", 2), ("hoy", 1)]
    assert artefactos == {
        "carrusel": 6,
        "miniatura_A": 1,
        "miniatura_B": 1,
        "guia_pdf_1": 1,
        "reel": 1,
    }
    assert VOZ_GENERADA == [3]
    # El reel se previsualiza una sola vez y su texto aparece, sin publicarse.
    assert [e[0] for e in ENVIADO].count("video") == 1
    assert any(
        e[0] == "texto" and "REEL (Instagram, Facebook, X, YouTube y TikTok)" in e[1]
        for e in ENVIADO
    )
    # Telegram recibió: álbum del carrusel, pie de post, álbum de miniaturas, resumen, PDF y aprobación.
    tipos = [e[0] for e in ENVIADO]
    assert tipos.count("album") == 2 and ("album", 6) in ENVIADO and ("album", 2) in ENVIADO
    assert ("documento", "guia.pdf") in ENVIADO
    assert "aprobacion" in tipos
    # Los textos por red se enviaron antes de pedir la aprobación, y no se publicó nada antes de aprobar.
    assert tipos.index("aprobacion") > next(
        i for i, e in enumerate(ENVIADO) if e[0] == "texto" and "Textos por red" in e[1]
    )
    # Tras aprobar: un borrador por red (LinkedIn lleva página y perfil en el mismo post) y, después,
    # el reel en las tres redes de vídeo con el mismo vídeo adjunto.
    assert [p["contenido"].split()[2].strip(",") for p in POSTS[:4]] == [
        "Instagram",
        "Facebook",
        "LinkedIn",
        "para",
    ]
    assert len(POSTS) == 4 + len(_reel()) and all(p["borrador"] is True for p in POSTS)
    assert all(p["adjuntos"] == ["token-reel.mp4"] for p in POSTS[4:])
    assert any(
        e[0] == "texto"
        and e[1].startswith("Borradores creados en SocialBu: instagram, facebook, linkedin, x.")
        and f"Reel en SocialBu: {', '.join(_reel())}." in e[1]
        for e in ENVIADO
    )
    with conexion() as con:
        filas = con.execute(
            "select red, estado, proveedor, id_externo, formato from fabrica.publicaciones where run_id = %s order by id",
            (run_id,),
        ).fetchall()
    assert [(f[0], f[1], f[2], f[4]) for f in filas] == [
        (r, "borrador", "socialbu", "carrusel") for r in ("instagram", "facebook", "linkedin", "x")
    ] + [(r, "borrador", "socialbu", "reel") for r in _reel()]
    assert all(f[3] for f in filas)  # se guardó el id del post en SocialBu


def test_si_el_reel_falla_la_corrida_queda_aprobada_sin_reel(dbos_activo, run_id):
    from fabrica.orquestacion.flujo import corre_la_fabrica

    REEL_ROTO.append(True)
    with SetWorkflowID(run_id):
        h = DBOS.start_workflow(corre_la_fabrica, run_id, date.today().isoformat())
    DBOS.send(run_id, mensaje_aprobacion("aprobado", "Paulo", "telegram"), TEMA_APROBACION)
    assert h.get_result() == "aprobado"

    with conexion() as con:
        estado = con.execute(
            "select estado from fabrica.runs where run_id = %s", (run_id,)
        ).fetchone()
        artefactos = dict(
            con.execute(
                "select tipo, count(*) from fabrica.artefactos where run_id = %s group by 1",
                (run_id,),
            ).fetchall()
        )
        publicaciones = con.execute(
            "select count(*) from fabrica.publicaciones where run_id = %s", (run_id,)
        ).fetchone()
    assert estado[0] == "aprobada"
    assert "reel" not in artefactos and artefactos["carrusel"] == 6
    assert publicaciones[0] == 4  # el reel no crea publicaciones
    assert "video" not in [e[0] for e in ENVIADO]
    assert any(e[0] == "texto" and "El reel no se ha podido producir" in e[1] for e in ENVIADO)
    assert "aprobacion" in [e[0] for e in ENVIADO]


def _reel() -> list[str]:
    """Redes del reel del perfil de prueba; solo existe mientras el fixture está activo."""
    return list(destinos_de("prueba", "reel"))
