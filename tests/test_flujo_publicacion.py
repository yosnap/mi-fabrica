"""Publicar no duplica posts en SocialBu aunque algo se corte entre crear el post y anotarlo."""

import sqlite3
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

import pytest

from fabrica.orquestacion import flujo
from fabrica.publicacion import publicador
from fabrica.publicacion.socialbu import ErrorIncierto
from tests.test_socialbu import _pngs


class RepoEnMemoria:
    """Imita las publicaciones: estado por red, con la regla de qué se considera pendiente."""

    def __init__(self, redes: list[str], rutas: list[Path]) -> None:
        self.estado = {r: "esperando_aprobacion" for r in redes}
        self.error: dict[str, str | None] = {}
        self.rutas = rutas
        self.falla_al_anotar: set[str] = set()

    def guia_alojada(self, run_id):
        return None

    def publicaciones_pendientes(self, run_id, formato):
        return {
            r: f"texto {r} codeia.dev"
            for r, e in self.estado.items()
            if e in ("esperando_aprobacion", "fallida")
        }

    def publicaciones_en_vuelo(self, run_id, formato):
        return {
            r: self.error.get(r) for r, e in self.estado.items() if e in ("enviando", "incierta")
        }

    def artefactos_de(self, run_id, tipo):
        return [(r.name, {"alt": "alt"}) for r in self.rutas]

    def marcar_publicacion(
        self, run_id, red, formato, estado, id_externo=None, programado_para=None, error=None
    ):
        if red in self.falla_al_anotar and estado in ("borrador", "programada"):
            raise sqlite3.OperationalError("database is locked")
        self.estado[red] = estado
        self.error[red] = error


class SocialBuFalso:
    posts: ClassVar[list[str]] = []
    incierto_en: ClassVar[set[str]] = set()

    def __init__(self, token):
        pass

    def resolver_cuentas(self, deseadas):
        return {d: i for i, d in enumerate(deseadas, 1)}

    def subir(self, ruta):
        return "tok"

    def crear_post(
        self, cuentas, contenido, publicar_en, adjuntos=None, opciones=None, borrador=True
    ):
        red = contenido.split()[1]
        self.posts.append(red)  # el post llega a existir aunque la respuesta se pierda
        if red in self.incierto_en:
            raise ErrorIncierto("POST /posts: ReadTimeout")
        return {"posts": [{"id": 100 + len(self.posts)}]}


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    rutas = _pngs(tmp_path)
    repo = RepoEnMemoria(["instagram", "facebook", "linkedin", "x"], rutas)
    SocialBuFalso.posts = []
    SocialBuFalso.incierto_en = set()
    ajustes = SimpleNamespace(
        publicacion_modo="borrador",
        hora_publicacion="09:00",
        zona_horaria="Europe/Madrid",
        artefactos_dir=tmp_path,
        socialbu_api_key="k",
    )
    monkeypatch.setattr(flujo, "repo", repo)
    monkeypatch.setattr(flujo, "cargar", lambda: ajustes)
    monkeypatch.setattr(publicador, "SocialBu", SocialBuFalso)
    return repo


def test_un_timeout_al_crear_el_post_no_se_reenvia_en_el_reintento(entorno):
    SocialBuFalso.incierto_en = {"facebook"}
    primero = flujo.publicar("fabrica-prueba-2026-11-04", "Titulo")
    assert primero["ok"] == ["instagram", "linkedin", "x"]
    assert primero["inciertas"] == ["facebook"] and primero["fallidas"] == {}
    assert entorno.estado["facebook"] == "incierta"

    SocialBuFalso.incierto_en = set()
    segundo = flujo.publicar("fabrica-prueba-2026-11-04", "Titulo")  # el reintento del paso
    assert SocialBuFalso.posts.count("facebook") == 1
    assert segundo["ok"] == [] and segundo["inciertas"] == ["facebook"]


def test_una_excepcion_entre_crear_el_post_y_anotarlo_no_duplica_ni_aborta_las_demas(entorno):
    entorno.falla_al_anotar = {"instagram"}
    primero = flujo.publicar("fabrica-prueba-2026-11-04", "Titulo")
    assert primero["ok"] == ["instagram", "facebook", "linkedin", "x"]
    assert entorno.estado["instagram"] == "enviando"  # quedó 'enviando': no consta cómo acabó

    flujo.publicar("fabrica-prueba-2026-11-04", "Titulo")
    assert SocialBuFalso.posts.count("instagram") == 1
    assert len(SocialBuFalso.posts) == 4


def test_un_fallo_definitivo_sigue_siendo_reenviable(entorno, monkeypatch):
    class Rechaza(SocialBuFalso):
        def crear_post(self, *a, **k):
            from fabrica.publicacion.socialbu import ErrorSocialBu

            raise ErrorSocialBu("POST /posts: 422 Texto demasiado largo")

    monkeypatch.setattr(publicador, "SocialBu", Rechaza)
    res = flujo.publicar("fabrica-prueba-2026-11-04", "Titulo")
    assert res["ok"] == [] and set(res["fallidas"]) == {"instagram", "facebook", "linkedin", "x"}
    assert res["inciertas"] == []
    assert set(entorno.publicaciones_pendientes("fabrica-prueba-2026-11-04", "carrusel")) == set(
        res["fallidas"]
    )


def test_la_fecha_de_publicacion_sale_en_utc():
    from datetime import datetime, timedelta, timezone

    from tests.test_socialbu import ApiFalsa, _sb

    api = ApiFalsa()
    madrid = timezone(timedelta(hours=1))
    _sb(api).crear_post([1], "Hola", datetime(2026, 11, 5, 9, 0, tzinfo=madrid))
    assert api.posts[0]["publish_at"] == "2026-11-05 08:00:00"
    with pytest.raises(ValueError, match="zona horaria"):
        _sb(api).crear_post([1], "Hola", datetime(2026, 11, 5, 9, 0))


def test_las_respuestas_dudosas_de_socialbu_se_distinguen_de_los_fallos():
    import httpx

    from fabrica.publicacion.socialbu import ErrorSocialBu, SocialBu

    def con(manejador):
        return SocialBu("T", httpx.MockTransport(manejador))

    def timeout(req):
        raise httpx.ReadTimeout("lento", request=req)

    def sin_conexion(req):
        raise httpx.ConnectError("no hay red", request=req)

    with pytest.raises(ErrorIncierto):
        con(timeout).cuentas()
    with pytest.raises(ErrorIncierto, match="no es JSON"):
        con(lambda r: httpx.Response(200, content=b"<html>ok</html>")).cuentas()
    with pytest.raises(ErrorSocialBu) as e:
        con(sin_conexion).cuentas()
    assert not isinstance(e.value, ErrorIncierto)  # la petición no llegó a salir
