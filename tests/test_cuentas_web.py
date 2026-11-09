from datetime import UTC, datetime, timedelta

import httpx
import pytest

from fabrica.busqueda import Resultado
from fabrica.vigilancia.cuentas_web import CuentasWeb, usuario_de_url
from fabrica.vigilancia.modelos import ErrorFuente, Pieza
from fabrica.vigilancia.servicio import cuentas_flojas


@pytest.mark.parametrize(
    ("plataforma", "url", "esperado"),
    [
        ("tiktok", "https://www.tiktok.com/@midudev", "midudev"),
        ("tiktok", "https://www.tiktok.com/@midudev/video/77", "midudev"),
        ("tiktok", "https://www.tiktok.com/tag/ia", None),
        ("x", "https://x.com/midudev", "midudev"),
        ("x", "https://twitter.com/midudev/status/1", "midudev"),
        ("x", "https://x.com/i/status/1", None),
        ("x", "https://x.com/search?q=ia", None),
        ("instagram", "https://www.instagram.com/midu.dev/", "midu.dev"),
        ("instagram", "https://www.instagram.com/reel/Cabc/", None),
        ("instagram", "https://www.instagram.com/p/Cabc/", None),
        ("instagram", "https://evil.com/?u=https://www.instagram.com/midu.dev/", None),
    ],
)
def test_usuario_de_url(plataforma, url, esperado):
    assert usuario_de_url(plataforma, url) == esperado


class BuscadorFalso:
    def __init__(self, resultados):
        self.resultados = resultados
        self.consultas = []

    def buscar(self, consulta, cuantos=8):
        self.consultas.append(consulta)
        return self.resultados


RESULTADOS = [
    Resultado("Mi Dev: IA para programar", "https://x.com/midudev", "Agentes y código"),
    Resultado("Otro tuit", "https://x.com/midudev/status/9", "texto"),
    Resultado("Hilo", "https://x.com/i/status/3", "no es cuenta"),
]


def test_x_devuelve_cuentas_unicas_de_resultados_reales():
    b = BuscadorFalso(RESULTADOS)
    cuentas = CuentasWeb(b).buscar("x")("agentes ia")
    assert [(c.plataforma, c.identificador, c.nombre) for c in cuentas] == [
        ("x", "midudev", "@midudev")
    ]
    assert b.consultas == ["site:x.com agentes ia"]


def pieza(vistas, dias=1):
    return Pieza("tiktok", "1", "u", "t", datetime.now(UTC) - timedelta(days=dias), vistas, 1, 1)


ARTICULO = """
<a href="https://www.tiktok.com/@viva">Viva</a> <a href="https://www.tiktok.com/@muerta/video/1">M</a>
<a href="https://www.tiktok.com/@vacia">V</a> <a href="https://www.tiktok.com/@viva/video/2">otra vez</a>
<a href="https://www.tiktok.com/tag/ia">no es cuenta</a>
"""


def http_falso(paginas):
    def manejar(req):
        cuerpo = paginas.get(str(req.url))
        return httpx.Response(200 if cuerpo is not None else 404, text=cuerpo or "")

    return httpx.Client(transport=httpx.MockTransport(manejar))


def test_tiktok_saca_cuentas_de_articulos_y_descarta_las_que_no_responden():
    res = [
        Resultado("Cuentas de IA que seguir", "https://blog.example/cuentas", "lista"),
        Resultado("Inseguro", "http://blog.example/http", "no https"),
    ]
    http = http_falso(
        {"https://blog.example/cuentas": ARTICULO, "http://blog.example/http": ARTICULO}
    )

    def piezas(usuario, maximo):
        if usuario == "muerta":
            raise ErrorFuente("tiktok: yt-dlp falló")
        return [pieza(1000), pieza(3000)] if usuario == "viva" else []

    b = BuscadorFalso(res)
    [c] = CuentasWeb(b, piezas, http).buscar("tiktok")("ia programadores")
    assert c.identificador == "viva"
    assert "2 vídeos recientes" in c.descripcion and "2.000 vistas" in c.descripcion
    assert "Cuentas de IA que seguir" in c.descripcion
    assert b.consultas == ["cuentas de TikTok que seguir sobre ia programadores"]


def test_instagram_saca_cuentas_sin_comprobar_y_sin_rutas_de_contenido():
    pagina = (
        '<a href="https://www.instagram.com/midu.dev/">a</a> '
        '<a href="https://www.instagram.com/reel/Cabc/">r</a> '
        '<a href="https://www.instagram.com/p/Cabc/">p</a>'
    )
    res = [Resultado("Cuentas", "https://blog.example/ig", "lista")]
    [c] = CuentasWeb(
        BuscadorFalso(res), http=http_falso({"https://blog.example/ig": pagina})
    ).buscar("instagram")("ia")
    assert (c.plataforma, c.identificador) == ("instagram", "midu.dev")


HOY = datetime(2026, 11, 9, tzinfo=UTC)


def fila(i, plataforma, nombre, n, media, dias):
    return (
        i,
        plataforma,
        nombre,
        n,
        media,
        HOY - timedelta(days=dias) if dias is not None else None,
    )


def test_cuentas_flojas_por_inactividad_y_por_audiencia():
    filas = [
        fila(1, "tiktok", "@a", 10, 100000, 2),
        fila(2, "tiktok", "@b", 10, 90000, 3),
        fila(3, "tiktok", "@c", 10, 110000, 1),
        fila(4, "tiktok", "@pequena", 10, 2000, 4),
        fila(5, "tiktok", "@parada", 10, 100000, 90),
        fila(6, "youtube", "@nueva", 1, 5, 1),
    ]
    flojas = dict(cuentas_flojas(filas, HOY))
    assert set(flojas) == {"@pequena", "@parada"}
    assert "90 días" in flojas["@parada"]
    assert "muy por debajo" in flojas["@pequena"]
