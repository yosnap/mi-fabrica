"""La banda de veredicto: qué falta, el control de calidad y el coste, todo derivado de la corrida."""

from decimal import Decimal

from fabrica.panel import veredicto


def corrida(**cambios):
    base = {
        "estado": "esperando_aprobacion",
        "guion": {"qc": {"notas": {"voz": 7, "claridad": 6}}, "aprobado_qc": False},
        "archivos": [
            {"id": 1, "tipo": "reel"},
            {"id": 2, "tipo": "guia_pdf_1"},
            {"id": 3, "tipo": "carrusel"},
        ],
        "publicaciones": [
            {"red": "x", "texto": "Listo"},
            {"red": "linkedin", "texto": "Listo"},
        ],
        "aprobaciones": [],
        "costes": [{"estacion": "guion", "coste": Decimal("0.05")}],
    }
    return {**base, **cambios}


def test_una_corrida_completa_no_deja_nada_pendiente():
    assert veredicto.falta(corrida()) == []


def test_sin_video_ni_pdf_ni_textos_lo_dice_en_orden():
    datos = corrida(archivos=[], publicaciones=[])
    assert veredicto.falta(datos) == ["vídeo", "PDF", "textos"]


def test_aprobar_sin_video_no_lo_cuenta_como_pendiente():
    datos = corrida(
        archivos=[{"id": 2, "tipo": "guia_pdf_1"}],
        aprobaciones=[{"decision": "aprobado_sin_video"}],
    )
    assert veredicto.falta(datos) == []


def test_el_pdf_solo_se_espera_si_la_corrida_tiene_guion():
    datos = corrida(guion=None, archivos=[{"id": 1, "tipo": "short"}])
    assert veredicto.falta(datos) == []


def test_los_textos_que_faltan_se_cuentan():
    datos = corrida(publicaciones=[{"red": "x", "texto": "Listo"}, {"red": "y", "texto": " "}])
    assert veredicto.falta(datos) == ["1 texto"]
    datos = corrida(publicaciones=[{"red": "x", "texto": ""}, {"red": "y", "texto": None}])
    assert veredicto.falta(datos) == ["2 textos"]


def test_el_control_de_calidad_da_la_media_y_lo_que_aprueba():
    c = veredicto.control({"qc": {"notas": {"voz": 7, "claridad": 6}}, "aprobado_qc": False})
    assert c == {
        "notas": [
            {"indicador": "voz", "valor": 7},
            {"indicador": "claridad", "valor": 6},
        ],
        "media": 6.5,
        "superado": False,
    }
    assert veredicto.control({"qc": {"notas": {}}, "aprobado_qc": True})["media"] is None
    assert veredicto.control(None) is None


def test_el_coste_total_suma_las_estaciones():
    datos = corrida(
        costes=[
            {"estacion": "guion", "coste": Decimal("0.05")},
            {"estacion": "radar", "coste": 0.25},
        ]
    )
    assert veredicto.coste(datos) == Decimal("0.30")
    assert veredicto.coste(corrida(costes=[])) == 0
