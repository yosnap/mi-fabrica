"""El desplegable propio sustituye a todos los <select> nativos del panel."""

import re
from pathlib import Path

PANEL = Path(__file__).parent.parent / "fabrica" / "panel"
PLANTILLAS = sorted((PANEL / "plantillas").rglob("*.html"))


def test_todo_select_se_marca_para_mejorarlo():
    sueltos = []
    for ruta in PLANTILLAS:
        for etiqueta in re.findall(r"<select\b[^>]*>", ruta.read_text(encoding="utf-8")):
            if "data-desplegable" not in etiqueta:
                sueltos.append(f"{ruta.name}: {etiqueta}")
    assert not sueltos


def test_la_base_carga_el_script_y_existe():
    base = (PANEL / "plantillas" / "base.html").read_text(encoding="utf-8")
    assert '<script src="/estaticos/desplegable.js" defer></script>' in base
    js = (PANEL / "estaticos" / "desplegable.js").read_text(encoding="utf-8")
    for requisito in (
        'role", "listbox"',
        'role", "option"',
        "aria-expanded",
        "ArrowDown",
        "Home",
        "Escape",
        "change",
    ):
        assert requisito in js


def test_el_estilo_respeta_movimiento_reducido_y_no_usa_borde_lateral():
    css = (PANEL / "estaticos" / "panel.css").read_text(encoding="utf-8")
    bloque = css[css.index("Desplegable propio") : css.index("Avisos, etiquetas")]
    assert "prefers-reduced-motion" in bloque
    assert "border-left" not in bloque and "border-l-" not in bloque
    assert "min-height: 44px" in bloque
