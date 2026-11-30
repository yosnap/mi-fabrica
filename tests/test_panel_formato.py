"""Cómo se escriben los datos en el panel: importes, tamaños, fechas y notas, sin rayas."""

from datetime import datetime
from decimal import Decimal

from fabrica.panel import formato


def test_los_importes_llevan_coma_y_dos_decimales():
    assert formato.usd(Decimal("1.2")) == "1,20 USD"
    assert formato.usd(Decimal("0.004")) == "menos de 0,01 USD"
    assert formato.usd(None) == ""


def test_la_fecha_corta_cabe_en_una_lista():
    assert formato.fecha_corta(datetime(2026, 11, 29)) == "29 nov"
    assert formato.fecha_corta(datetime(2026, 1, 1)) == "1 ene"
    assert formato.fecha_corta(None) == ""


def test_las_notas_quitan_el_decimal_cuando_es_entero():
    assert formato.nota(7) == "7"
    assert formato.nota(6.5) == "6,5"
    assert formato.nota(Decimal("7.25")) == "7,3"
    assert formato.nota(None) == ""


def test_los_tamanos_se_leen_en_kb_y_mb():
    assert formato.tamano(512) == "512 B"
    assert formato.tamano(2048) == "2 KB"
    assert formato.tamano(1_300_000) == "1,2 MB"
    assert formato.tamano(None) == ""
