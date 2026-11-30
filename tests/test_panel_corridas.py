from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fabrica.panel.app import crear_app
from fabrica.panel.corridas import OperacionesCorridas, _pagina, _ruta_segura
from fabrica.panel.lectura import VIDA_FALLO, VIDA_LECTURA, Lecturas
from fabrica.settings import Settings

AHORA = datetime(2026, 11, 10, 1, 0, tzinfo=UTC)
RUN = "fabrica-prueba-2026-11-09-124344"
SHORT = "short-2026-11-09-1"


COMPLETO = {"entrada": "completo", "salida": "completo", "coste": "completo"}


def fila_coste(estacion, peticiones, entrada, salida, coste, **extra):
    base = {
        "estacion": estacion, "peticiones": peticiones, "modelos": ["m"], "tokens_entrada": entrada,
        "tokens_salida": salida, "coste": Decimal(coste), "datos": COMPLETO, "parciales": [],
        "incompleto": False,
    }  # fmt: skip
    return {**base, **extra}


def detalle(estado="esperando_aprobacion", **extra):
    base = {
        "id": RUN,
        "estado": estado,
        "inicio": AHORA,
        "fin": None,
        "nicho": "IA",
        "angulo": {"titulo": "Claude <i>Code</i> desde cero", "puntuacion": 8},
        "guion": {
            "hook": "Gancho <script>alert(1)</script>",
            "texto": "Texto del guion",
            "version": 2,
            "aprobado_qc": False,
            "qc": {
                "notas": {"voz": 7},
                "problemas": ["No consta en tus hechos"],
                "mejoras": ["Acorta el cierre"],
            },
        },
        "publicaciones": [
            {
                "red": "x",
                "formato": "reel",
                "estado": "borrador",
                "texto": "Texto <b>x</b>",
                "error": None,
            }
        ],
        "archivos": [
            {"id": 1, "tipo": "carrusel", "ruta": f"{RUN}/carrusel/slide-01.png", "bytes": 10},
            {"id": 2, "tipo": "reel", "ruta": f"{RUN}/reel/reel.mp4", "bytes": 10},
            {"id": 3, "tipo": "guia_pdf_1", "ruta": f"{RUN}/guia/guia.pdf", "bytes": 10},
        ],
        "aprobaciones": [],
        "costes": [
            {
                "estacion": "guion",
                "peticiones": 3,
                "modelos": ["modelo-a", "modelo-b"],
                "tokens_entrada": 12345,
                "tokens_salida": 678,
                "coste": Decimal("0.05"),
                "datos": COMPLETO,
                "parciales": [],
                "incompleto": False,
            }
        ],
    }
    return {**base, **extra}


class Falsa:
    def __init__(self, tmp_path: Path):
        self.enviadas: list[tuple[str, str]] = []
        self.tmp = tmp_path
        self.activo = True
        self.estado = "esperando_aprobacion"
        self.detalles = {
            RUN: lambda: detalle(self.estado),
            SHORT: lambda: detalle(self.estado, id=SHORT, archivos=[], angulo=None),
            "fabrica-prueba-2026-11-09-9": lambda: detalle(
                self.estado, id="fabrica-prueba-2026-11-09-9", archivos=[]
            ),
        }

    def op(self, **cambios) -> OperacionesCorridas:
        base = {
            "lista": lambda p, n: (
                [
                    {
                        "id": RUN,
                        "estado": "archivada",
                        "inicio": AHORA,
                        "fin": None,
                        "titulo": "Tema <b>",
                        "coste": 0.074,
                    }
                ],
                60,
            ),
            "detalle": lambda p, r: self.detalles.get(r, lambda: None)(),
            "estado": lambda p, r: self.estado if r in self.detalles else None,
            "archivo": lambda p, r, i: (
                {
                    1: ("carrusel", f"{RUN}/carrusel/slide-01.png"),
                    2: ("reel", f"{RUN}/reel/reel.mp4"),
                    3: ("guia_pdf_1", f"{RUN}/guia/guia.pdf"),
                    4: ("x", "../fuera.png"),
                    5: ("x", f"{RUN}/notas.txt"),
                }.get(i)
                if r == RUN
                else None
            ),
            "publicaciones": lambda p, e, n: (
                [
                    {
                        "id": 1,
                        "run_id": RUN,
                        "red": "x",
                        "formato": "reel",
                        "estado": "borrador",
                        "texto": "Hola <b>",
                        "publicado": None,
                        "error": None,
                    }
                ],
                1,
                {"borrador": 1, "cancelada": 3},
            ),
            "piezas": lambda p, n: (
                [
                    {
                        "competidor": "Canal",
                        "plataforma": "youtube",
                        "titulo": "Pieza <i>",
                        "url": "https://yt/1",
                        "publicado": AHORA,
                        "vistas": 12345,
                        "likes": None,
                        "comentarios": 2,
                    }
                ],
                1,
            ),
            "flujo_activo": lambda r: self.activo,
            "enviar": lambda r, d, p: self.enviadas.append((r, d)),
        }
        base.update(cambios)
        return OperacionesCorridas(**base)

    def cliente(self, **cambios) -> TestClient:
        for sub in (f"{RUN}/carrusel", f"{RUN}/reel", f"{RUN}/guia"):
            (self.tmp / sub).mkdir(parents=True, exist_ok=True)
        (self.tmp / f"{RUN}/carrusel/slide-01.png").write_bytes(b"\x89PNG")
        (self.tmp / f"{RUN}/reel/reel.mp4").write_bytes(b"mp4")
        (self.tmp / f"{RUN}/guia/guia.pdf").write_bytes(b"%PDF")
        (self.tmp / f"{RUN}/notas.txt").write_text("secreto")
        (self.tmp.parent / "fuera.png").write_bytes(b"\x89PNG")
        app = crear_app(
            ajustes=lambda: Settings(artefactos_dir=self.tmp, publicacion_modo="borrador"),
            estado=lambda a, p: {"version": "x"},
            operaciones_corridas=self.op(**cambios),
        )
        return TestClient(app, base_url="http://127.0.0.1:8742", follow_redirects=False)


@pytest.fixture
def f(tmp_path):
    return Falsa(tmp_path / "artefactos")


def test_la_lista_de_corridas_muestra_estado_y_escapa(f):
    r = f.cliente().get("/p/prueba/entregas")
    assert r.status_code == 200 and RUN in r.text
    assert "Tema &lt;b&gt;" in r.text and "Tema <b>" not in r.text
    assert "0,07 USD" in r.text and "Página 1 de 3" in r.text
    assert "10 nov" in r.text  # fecha corta en la lista


def test_el_detalle_abre_con_el_veredicto_y_sin_huecos(f):
    r = f.cliente().get(f"/p/prueba/entregas/{RUN}")
    assert "<dt>Estado</dt>" in r.text and "<dt>Control de calidad</dt>" in r.text
    assert "7/10 · no superado" in r.text and "0,05 USD" in r.text
    assert "<dt>Falta</dt>" not in r.text  # esta corrida lo tiene todo


def _tfoot(html):
    return html[html.index("<tfoot") : html.index("</tfoot>")]


def test_la_ficha_detalla_el_coste_por_estacion(f):
    html = f.cliente().get(f"/p/prueba/entregas/{RUN}").text
    assert 'class="num c-entrada c-extra">Tokens de entrada</th>' in html
    assert "modelo-a, modelo-b" in html and "12.345" in html and "678" in html
    assert "Sin dato" not in html and "Informan solo" not in html


def test_el_total_suma_cada_columna_y_su_cabecera_de_fila(f):
    costes = [fila_coste("guion", 3, 1000, 20, "0.05"), fila_coste("juez", 4, 200, 3000, "0.02")]
    f.detalles[RUN] = lambda: detalle(costes=costes)
    html = f.cliente().get(f"/p/prueba/entregas/{RUN}").text
    pie = _tfoot(html)
    assert '<th scope="row" role="rowheader" class="c-estacion">Total</th>' in pie
    assert 'c-peticiones">7</td>' in pie
    assert 'c-entrada">1.200</td>' in pie
    assert 'c-salida">3.020</td>' in pie
    assert 'c-coste">0,07 USD</td>' in pie


def test_la_tabla_no_deja_una_region_deslizable_ni_un_tabindex_inutil(f):
    html = f.cliente().get(f"/p/prueba/entregas/{RUN}").text
    seccion = html[html.index("Coste por estación") : html.index("</table>")]
    assert 'role="region"' not in seccion and "tabindex" not in seccion
    assert "tabla-desliza" not in seccion


def test_la_tabla_lleva_roles_explicitos_para_el_modo_apilado(f):
    html = f.cliente().get(f"/p/prueba/entregas/{RUN}").text
    tabla = html[html.index('<table class="tabla-num tabla-coste"') : html.index("</table>")]
    assert 'role="table"' in tabla and tabla.count('role="rowgroup"') == 3
    assert tabla.count('role="row"') == 3 and tabla.count('role="columnheader"') == 6
    assert tabla.count('role="rowheader"') == 2 and tabla.count('role="cell"') == 10


def test_la_celda_dice_sin_dato_por_campo_y_la_nota_nombra_las_parciales(f):
    costes = [
        fila_coste("guion", 1, 0, 0, 0, modelos=[], datos={"entrada": "ninguno", "salida": "ninguno", "coste": "ninguno"}, incompleto=True),
        fila_coste("juez", 1, 5, 0, "0.03", datos={"entrada": "completo", "salida": "ninguno", "coste": "parcial"}, parciales=["coste"], incompleto=True),
        fila_coste("reel", 1, 0, 0, 0),
    ]  # fmt: skip
    f.detalles[RUN] = lambda: detalle(costes=costes)
    html = f.cliente().get(f"/p/prueba/entregas/{RUN}").text
    cuerpo = html[
        html.index("<tbody", html.index("tabla-coste")) : html.index(
            "</tbody>", html.index("tabla-coste")
        )
    ]
    filas = cuerpo.split("</tr>")
    assert filas[0].count("sin-dato") == 2
    assert filas[0].count(">Sin dato</span>") == 3 and "Sin dato de modelo" in filas[0]
    assert (
        filas[1].count("Sin dato</span>") == 1
        and filas[1].count("sin-dato") == 1
        and "0,03 USD" in filas[1]
    )
    assert "Sin dato" not in filas[2] and "0,00 USD" in filas[2]  # un cero informado no es sin dato
    assert "Informan solo una parte: juez (coste)." in html
    assert "cuenta como cero en los totales" in html


def test_sin_consumo_no_hay_tabla_de_coste_ni_total(f):
    f.detalles[RUN] = lambda: detalle(costes=[])
    html = f.cliente().get(f"/p/prueba/entregas/{RUN}").text
    assert "Coste por estación" not in html and "<tfoot>" not in html


def test_el_veredicto_dice_lo_que_falta_si_no_hay_artefactos(f):
    r = f.cliente().get(f"/p/prueba/entregas/{SHORT}")
    assert "<dt>Falta</dt>" in r.text and "vídeo" in r.text and "PDF" in r.text


def test_el_detalle_muestra_guion_textos_y_ficheros_con_todo_escapado(f):
    r = f.cliente().get(f"/p/prueba/entregas/{RUN}")
    assert r.status_code == 200
    assert "<script>alert(1)" not in r.text and "&lt;script&gt;" in r.text
    assert "Claude &lt;i&gt;Code&lt;/i&gt;" in r.text and "Texto &lt;b&gt;x&lt;/b&gt;" in r.text
    assert "Pendiente de corregir (1)" in r.text and "no superado" in r.text
    assert f"/p/prueba/entregas/{RUN}/archivos/2" in r.text  # el vídeo
    assert f'/p/prueba/entregas/{RUN}/decision/aprobado"' in r.text
    assert f"/p/prueba/entregas/{RUN}/decision/aprobado_sin_video" in r.text  # hay reel
    assert f"/p/prueba/entregas/{RUN}/decision/rechazado" in r.text


def test_sin_estado_de_espera_no_hay_botones_de_decision(f):
    f.estado = "archivada"
    r = f.cliente().get(f"/p/prueba/entregas/{RUN}")
    assert "/decision/aprobado" not in r.text


def test_corrida_inexistente_o_con_id_raro_da_404(f):
    c = f.cliente()
    assert c.get("/p/prueba/entregas/no-existe").status_code == 404
    assert c.get("/p/prueba/entregas/..%2F..%2Fetc").status_code == 404
    assert c.get("/p/prueba/entregas/" + "a" * 200).status_code == 404


def test_sirve_imagenes_y_video_y_hojea_el_pdf_en_la_ficha(f):
    c = f.cliente()
    assert c.get(f"/p/prueba/entregas/{RUN}/archivos/1").headers["content-type"] == "image/png"
    assert c.get(f"/p/prueba/entregas/{RUN}/archivos/2").headers["content-type"] == "video/mp4"
    pdf = c.get(f"/p/prueba/entregas/{RUN}/archivos/3")
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.headers["content-disposition"] == "inline"
    # El visor del navegador enmarca el PDF: si la política lo prohíbe, la ficha muestra el fallback.
    assert pdf.headers["content-security-policy"] == (
        "default-src 'none'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'"
    )
    descarga = c.get(f"/p/prueba/entregas/{RUN}/archivos/3?descargar=1")
    assert descarga.headers["content-disposition"] == 'attachment; filename="guia.pdf"'
    assert (
        c.get(f"/p/prueba/entregas/{RUN}/archivos/1").headers["x-content-type-options"] == "nosniff"
    )


def test_la_ficha_pinta_la_guia_solo_cuando_hay_pdf(f):
    c = f.cliente()
    ficha = c.get(f"/p/prueba/entregas/{RUN}").text
    assert '<h2 id="t-guia">Guía</h2>' in ficha and 'type="application/pdf"' in ficha
    assert f"/p/prueba/entregas/{RUN}/archivos/3?descargar=1" in ficha
    assert "guia.pdf · 10 B" in ficha
    sin_pdf = c.get(f"/p/prueba/entregas/{SHORT}").text
    assert 'id="t-guia"' not in sin_pdf and "application/pdf" not in sin_pdf


def test_no_sirve_ficheros_de_fuera_ni_de_tipos_no_permitidos_ni_de_otra_corrida(f):
    c = f.cliente()
    assert c.get(f"/p/prueba/entregas/{RUN}/archivos/4").status_code == 404  # ruta con ..
    assert (
        c.get(f"/p/prueba/entregas/{RUN}/archivos/5").status_code == 404
    )  # .txt no está permitido
    assert c.get(f"/p/prueba/entregas/{RUN}/archivos/99").status_code == 404
    assert (
        c.get("/p/prueba/entregas/otra-corrida/archivos/1").status_code == 404
    )  # el artefacto no es de esa corrida


def test_ruta_segura_rechaza_enlaces_simbolicos_que_salen(tmp_path):
    base = tmp_path / "a"
    base.mkdir()
    (tmp_path / "secreto.png").write_bytes(b"x")
    (base / "enlace.png").symlink_to(tmp_path / "secreto.png")
    (base / "bien.png").write_bytes(b"x")
    assert _ruta_segura(base, "bien.png") is not None
    assert _ruta_segura(base, "enlace.png") is None
    assert _ruta_segura(base, "../secreto.png") is None
    assert _ruta_segura(base, "/etc/passwd") is None


def test_la_confirmacion_no_cambia_nada_y_explica_el_modo(f):
    c = f.cliente()
    r = c.get(f"/p/prueba/entregas/{RUN}/decision/aprobado")
    assert r.status_code == 200 and "borradores" in r.text and f.enviadas == []
    assert (
        "volverá a quedar disponible" in c.get(f"/p/prueba/entregas/{RUN}/decision/rechazado").text
    )
    assert c.get(f"/p/prueba/entregas/{RUN}/decision/borrar").status_code == 404


@pytest.mark.parametrize("decision", ["aprobado", "aprobado_sin_video", "rechazado"])
def test_decidir_envia_el_mensaje_al_flujo(f, decision):
    r = f.cliente().post(f"/p/prueba/entregas/{RUN}/decision/{decision}")
    assert r.status_code == 303 and r.headers["location"].endswith("aviso=enviada")
    assert f.enviadas == [(RUN, decision)]


def test_no_se_decide_si_no_espera_o_si_el_flujo_esta_muerto(f):
    f.estado = "archivada"
    r = f.cliente().post(f"/p/prueba/entregas/{RUN}/decision/aprobado")
    assert r.headers["location"].endswith("noespera") and f.enviadas == []
    f.estado, f.activo = "esperando_aprobacion", False
    r = f.cliente().post(f"/p/prueba/entregas/{RUN}/decision/aprobado")
    assert r.headers["location"].endswith("sinflujo") and f.enviadas == []
    assert (
        "no puede recibir la decisión"
        in f.cliente().get(f"/p/prueba/entregas/{RUN}?aviso=sinflujo").text
    )


def test_un_fallo_al_enviar_no_da_500(f):
    def roto(r, d):
        raise RuntimeError("DBOS caído")

    r = f.cliente(enviar=roto).post(f"/p/prueba/entregas/{RUN}/decision/aprobado")
    assert r.status_code == 303 and r.headers["location"].endswith("error")


def test_decisiones_desconocidas_o_de_corridas_inexistentes(f):
    c = f.cliente()
    assert c.post(f"/p/prueba/entregas/{RUN}/decision/borrar").status_code == 404
    assert (
        c.post("/p/prueba/entregas/fabrica-prueba-2026-11-09-0/decision/aprobado")
        .headers["location"]
        .endswith("noespera")
    )
    assert f.enviadas == []


def test_las_decisiones_rechazan_envios_de_otras_webs(f):
    c = f.cliente()
    r = c.post(
        f"/p/prueba/entregas/{RUN}/decision/aprobado", headers={"sec-fetch-site": "cross-site"}
    )
    assert r.status_code == 403
    r = c.post(
        f"/p/prueba/entregas/{RUN}/decision/rechazado",
        headers={"origin": "https://malvado.example"},
    )
    assert r.status_code == 403 and f.enviadas == []


def test_publicaciones_y_piezas_escapan_y_formatean(f):
    c = f.cliente()
    p = c.get("/p/prueba/publicaciones?estado=borrador")
    assert "Hola &lt;b&gt;" in p.text and "Borrador (1)" in p.text
    z = c.get("/p/prueba/piezas")
    assert (
        "Pieza &lt;i&gt;" in z.text and "12.345" in z.text and 'rel="noreferrer noopener"' in z.text
    )


def test_un_filtro_de_estado_inventado_se_ignora(f):
    llamadas = []

    def pub(p, e, n):
        llamadas.append(e)
        return [], 0, {}

    f.cliente(publicaciones=pub).get("/p/prueba/publicaciones?estado=' or 1=1--")
    assert llamadas == [None]


def test_si_la_base_falla_las_paginas_avisan_en_vez_de_dar_500(f):
    def roto(*_):
        raise RuntimeError("sin base")

    c = f.cliente(lista=roto, detalle=roto, publicaciones=roto, piezas=roto)
    assert "No se han podido leer las entregas" in c.get("/p/prueba/entregas").text
    assert "No se ha podido leer la entrega" in c.get(f"/p/prueba/entregas/{RUN}").text
    assert "No se han podido leer las publicaciones" in c.get("/p/prueba/publicaciones").text
    assert "No se han podido leer las piezas" in c.get("/p/prueba/piezas").text


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [(None, 1), ("3", 3), ("0", 1), ("-4", 1), ("abc", 1), ("99999999", 10000)],
)
def test_la_pagina_se_sanea(valor, esperado):
    assert _pagina(valor) == esperado


def test_lecturas_guarda_un_rato_y_frena_tras_un_fallo():
    reloj = [0.0]
    lecturas = Lecturas(reloj=lambda: reloj[0])
    llamadas = []

    def leer():
        llamadas.append(1)
        return "dato"

    assert lecturas.obtener("a", leer) == "dato" and lecturas.obtener("a", leer) == "dato"
    assert len(llamadas) == 1
    reloj[0] = VIDA_LECTURA + 1
    lecturas.obtener("a", leer)
    assert len(llamadas) == 2

    def rota():
        llamadas.append(1)
        raise RuntimeError("lenta")

    with pytest.raises(RuntimeError):
        lecturas.obtener(("p", "b"), rota)
    n = len(llamadas)
    with pytest.raises(RuntimeError):  # otra clave del mismo perfil: falla al momento
        lecturas.obtener(("p", "c"), leer)
    assert len(llamadas) == n
    assert lecturas.obtener(("q", "c"), leer) == "dato"  # otro perfil no se frena
    reloj[0] += VIDA_FALLO + 1
    assert lecturas.obtener(("p", "c"), leer) == "dato"


def test_un_short_solo_admite_aprobar_o_rechazar(f):
    c = f.cliente()
    pagina = c.get(f"/p/prueba/entregas/{SHORT}").text
    assert (
        f'/p/prueba/entregas/{SHORT}/decision/aprobado"' in pagina
        and "aprobado_sin_video" not in pagina
    )
    assert c.get(f"/p/prueba/entregas/{SHORT}/decision/aprobado_sin_video").status_code == 404
    r = c.post(f"/p/prueba/entregas/{SHORT}/decision/aprobado_sin_video")
    assert r.headers["location"].endswith("noadmite") and f.enviadas == []
    # en un short no hay idea que devolver
    assert (
        "volverá a quedar disponible"
        not in c.get(f"/p/prueba/entregas/{SHORT}/decision/rechazado").text
    )
    assert (
        c.post(f"/p/prueba/entregas/{SHORT}/decision/aprobado")
        .headers["location"]
        .endswith("enviada")
    )


def test_sin_reel_no_se_ofrece_aprobar_sin_el_video(f):
    c = f.cliente()
    assert "aprobado_sin_video" not in c.get("/p/prueba/entregas/fabrica-prueba-2026-11-09-9").text
    r = c.post("/p/prueba/entregas/fabrica-prueba-2026-11-09-9/decision/aprobado_sin_video")
    assert r.headers["location"].endswith("noadmite")
    assert f.enviadas == []


def test_tras_enviar_la_decision_se_quitan_los_botones(f):
    r = f.cliente().get(f"/p/prueba/entregas/{RUN}?aviso=enviada")
    assert "Decisión enviada" in r.text and "/decision/" not in r.text


def test_decidir_vacia_la_cache_de_lecturas(f):
    llamadas = []

    def det(p, r):
        llamadas.append(r)
        return detalle()

    c = f.cliente(detalle=det)
    c.get(f"/p/prueba/entregas/{RUN}")
    c.get(f"/p/prueba/entregas/{RUN}")
    assert len(llamadas) == 1  # la segunda salió de la caché
    c.post(f"/p/prueba/entregas/{RUN}/decision/rechazado")
    antes = len(llamadas)
    c.get(f"/p/prueba/entregas/{RUN}")
    assert len(llamadas) > antes  # tras decidir se vuelve a leer


def test_el_filtro_de_publicaciones_incluye_los_estados_inciertos():
    from fabrica.panel.corridas import ESTADOS_PUBLICACION

    assert {"incierta", "enviando", "aprobada"} <= set(ESTADOS_PUBLICACION)


def test_un_id_de_archivo_no_numerico_da_404_no_422(f):
    assert f.cliente().get(f"/p/prueba/entregas/{RUN}/archivos/abc").status_code == 404


def test_flujo_activo_distingue_muerto_de_error_pasajero(monkeypatch):
    from types import SimpleNamespace

    from dbos import DBOS
    from dbos._error import DBOSNonExistentWorkflowError

    from fabrica.orquestacion.arranque import VERSION_FLUJO
    from fabrica.panel.corridas import _flujo_activo

    def con(estado):
        monkeypatch.setattr(
            DBOS, "retrieve_workflow", lambda run_id: SimpleNamespace(get_status=lambda: estado)
        )

    con(SimpleNamespace(status="PENDING", app_version=VERSION_FLUJO))
    assert _flujo_activo(RUN) is True
    con(SimpleNamespace(status="PENDING", app_version="otra"))  # nadie lo va a recuperar
    assert _flujo_activo(RUN) is False
    con(SimpleNamespace(status="ERROR", app_version=VERSION_FLUJO))
    assert _flujo_activo(RUN) is False

    def no_existe(run_id):
        raise DBOSNonExistentWorkflowError("send", run_id)

    monkeypatch.setattr(DBOS, "retrieve_workflow", no_existe)
    assert _flujo_activo(RUN) is False

    def base_caida(run_id):
        raise ConnectionError("base caída")

    monkeypatch.setattr(DBOS, "retrieve_workflow", base_caida)
    with pytest.raises(ConnectionError):  # un fallo pasajero no se disfraza de «flujo muerto»
        _flujo_activo(RUN)


def test_enviar_usa_una_clave_de_idempotencia_por_corrida(monkeypatch):
    from dbos import DBOS

    from fabrica.panel.corridas import _enviar

    capturado = {}

    def send(destino, mensaje, tema=None, **kw):
        capturado.update(destino=destino, mensaje=mensaje, tema=tema, **kw)

    monkeypatch.setattr(DBOS, "send", send)
    _enviar(RUN, "aprobado", "prueba")
    assert capturado["idempotency_key"] == f"panel-{RUN}" and capturado["tema"] == "aprobacion"
    assert (
        capturado["mensaje"]["decision"] == "aprobado" and capturado["mensaje"]["canal"] == "panel"
    )


def test_el_detalle_de_una_corrida_usa_una_sola_conexion(monkeypatch):
    from contextlib import contextmanager

    from fabrica.estado.valores import a_iso
    from fabrica.panel import consultas

    aperturas = []

    class Cursor:
        def __init__(self, filas):
            self.filas = filas

        def fetchall(self):
            return self.filas

    class Con:
        def execute(self, sql, par=()):
            if "from runs" in sql:
                return Cursor([(RUN, "esperando_aprobacion", a_iso(AHORA), None, "IA")])
            return Cursor([])

    @contextmanager
    def falsa():
        aperturas.append(1)
        yield Con()

    monkeypatch.setattr(consultas, "lectura", falsa)
    d = consultas.corrida("prueba", RUN)
    assert d["id"] == RUN and d["archivos"] == [] and d["guion"] is None
    assert len(aperturas) == 1


def test_una_corrida_de_otro_perfil_no_se_decide_ni_se_consulta(f):
    consultadas = []
    c = f.cliente(estado=lambda p, r: consultadas.append((p, r)) or "esperando_aprobacion")
    ajena = "fabrica-otro-2026-11-09-124344"
    r = c.post(f"/p/prueba/entregas/{ajena}/decision/aprobado")
    assert r.status_code == 303 and r.headers["location"] == "/p/prueba/entregas?aviso=ajena"
    assert f.enviadas == [] and consultadas == []
    assert "otro perfil" in c.get(r.headers["location"]).text


def test_la_decision_va_firmada_con_el_autor_de_la_ficha(monkeypatch):
    from dbos import DBOS

    from fabrica.panel.corridas import _enviar

    capturado = {}
    monkeypatch.setattr(
        DBOS, "send", lambda destino, mensaje, tema=None, **kw: capturado.update(m=mensaje)
    )
    monkeypatch.setattr("fabrica.panel.corridas.autor_de", lambda perfil: "Ana")
    _enviar(RUN, "aprobado", "prueba")
    assert capturado["m"]["por"] == "Ana"


def test_un_short_de_otro_perfil_no_se_decide_ni_se_envia(f):
    ajeno = "short-2026-11-09-7"
    consultadas = []

    def estado(p, r):  # el filtro por perfil de la consulta no devuelve nada para un short ajeno
        consultadas.append((p, r))

    c = f.cliente(estado=estado)
    r = c.post(f"/p/prueba/entregas/{ajeno}/decision/aprobado")
    assert r.status_code == 303 and r.headers["location"].endswith("?aviso=noespera")
    assert consultadas == [("prueba", ajeno)] and f.enviadas == []


@pytest.mark.parametrize(
    ("antigua", "nueva"),
    [
        ("/p/prueba/corridas", "/p/prueba/entregas"),
        ("/p/prueba/corridas?pagina=2", "/p/prueba/entregas?pagina=2"),
        (f"/p/prueba/corridas/{RUN}", f"/p/prueba/entregas/{RUN}"),
        (f"/p/prueba/corridas/{RUN}/archivos/1", f"/p/prueba/entregas/{RUN}/archivos/1"),
        (
            f"/p/prueba/corridas/{RUN}/archivos/1?descargar=1",
            f"/p/prueba/entregas/{RUN}/archivos/1?descargar=1",
        ),
        (
            f"/p/prueba/corridas/{RUN}/decision/aprobado",
            f"/p/prueba/entregas/{RUN}/decision/aprobado",
        ),
    ],
)
def test_las_rutas_antiguas_de_corridas_redirigen_a_entregas(f, antigua, nueva):
    r = f.cliente().get(antigua)
    assert r.status_code == 301
    assert r.headers["location"] == nueva


def test_un_post_a_la_ruta_antigua_se_redirige_conservando_el_metodo(f):
    c = f.cliente()
    r = c.post(
        f"/p/prueba/corridas/{RUN}/decision/aprobado", headers={"origin": "http://127.0.0.1:8742"}
    )
    assert r.status_code == 308
    assert r.headers["location"] == f"/p/prueba/entregas/{RUN}/decision/aprobado"


def _ficha_con_guia(f, guia, estado="aprobada"):
    f.detalles[RUN] = lambda: detalle(estado, guia_alojada=guia)
    return f.cliente().get(f"/p/prueba/entregas/{RUN}").text


def test_la_ficha_muestra_el_enlace_publico_de_la_guia(f):
    html = _ficha_con_guia(f, {"almacen": "bunny", "url": "https://cdn.x/g.pdf", "error": None})
    assert 'href="https://cdn.x/g.pdf"' in html and "Guía publicada en bunny" in html


def test_la_ficha_no_enlaza_urls_que_no_son_https(f):
    html = _ficha_con_guia(f, {"almacen": "bunny", "url": "javascript:alert(1)", "error": None})
    assert "javascript:alert(1)" not in html


def test_la_ficha_avisa_del_fallo_o_de_la_configuracion_que_falta(f):
    html = _ficha_con_guia(
        f, {"almacen": "bunny", "url": None, "error": "le falta BUNNY_STORAGE_ZONA <b>"}
    )
    assert "La guía no se ha subido a bunny" in html and "BUNNY_STORAGE_ZONA &lt;b&gt;" in html


def test_la_ficha_aprobada_sin_almacen_lo_dice(f):
    assert "no tiene almacén de guías" in _ficha_con_guia(f, None)
    assert "no tiene almacén de guías" not in _ficha_con_guia(f, None, "esperando_aprobacion")
