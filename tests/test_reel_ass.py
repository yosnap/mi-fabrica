from fabrica.produccion.reel_ass import _tiempo, generar_ass
from fabrica.voz.elevenlabs import Palabra


def _palabras(n: int, largo: int = 5, paso: float = 0.4):
    return [Palabra("a" * largo, i * paso, i * paso + 0.3) for i in range(n)]


def test_formato_de_tiempo_ass():
    assert _tiempo(3725.5) == "1:02:05.50"


def test_cada_palabra_lleva_su_etiqueta_k_con_centisegundos():
    ass = generar_ass(_palabras(3), 2.0)
    assert "{\\k40}aaaaa {\\k40}aaaaa {\\k30}aaaaa" in ass
    assert "Dialogue: 0,0:00:00.00,0:00:02.00,Karaoke" in ass


def test_como_maximo_dos_lineas_por_pantalla():
    ass = generar_ass(_palabras(12), 6.0)
    eventos = [l for l in ass.splitlines() if l.startswith("Dialogue")]
    assert len(eventos) > 1
    assert all(e.count("\\N") <= 1 for e in eventos)
    # cada pantalla acaba cuando empieza la siguiente
    assert eventos[0].split(",")[2] == eventos[1].split(",")[1]


def test_zona_segura_y_resaltado_magenta():
    ass = generar_ass(_palabras(2), 1.0)
    assert "PlayResY: 1920" in ass
    assert ",250,1\n" in ass  # margen inferior
    assert "&H008C00FF" in ass  # magenta de marca
