from fabrica.produccion.reel_ass import MARGEN_SUBTITULOS, _tiempo, fin_del_gancho, generar_ass
from fabrica.produccion.zona_segura import ALTO, MARGEN_DERECHO, MARGEN_INFERIOR, MARGEN_IZQUIERDO
from fabrica.voz.elevenlabs import Palabra


def _palabras(n: int, largo: int = 5, paso: float = 0.4):
    return [Palabra("a" * largo, i * paso, i * paso + 0.3) for i in range(n)]


def test_formato_de_tiempo_ass():
    assert _tiempo(3725.5) == "1:02:05.50"


def test_cada_palabra_lleva_su_etiqueta_k_con_centisegundos():
    ass = generar_ass(_palabras(3), 2.0)
    assert "{\\k40}aaaaa {\\k40}aaaaa {\\k30}aaaaa" in ass
    assert "Dialogue: 2,0:00:00.00,0:00:02.00,Karaoke" in ass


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
    assert f",{MARGEN_SUBTITULOS},1\n" in ass  # margen inferior
    assert "&H008C00FF" in ass  # magenta de marca


def test_sin_titulo_no_hay_tarjeta():
    assert "Titulo," not in generar_ass(_palabras(3), 2.0).split("[Events]")[1]


def test_la_tarjeta_de_titulo_va_bajo_los_subtitulos_y_acaba_con_el_gancho():
    palabras = [
        Palabra("¿Sabes", 0.0, 0.4),
        Palabra("worktree?", 0.5, 1.2),
        Palabra("Es", 1.9, 2.0),
        Palabra("esto.", 2.1, 3.0),
    ]
    ass = generar_ass(palabras, 4.0, "¿Sabes qué es un worktree?")
    eventos = [l for l in ass.splitlines() if l.startswith("Dialogue")]
    tarjeta = [e for e in eventos if ",Titulo," in e]
    assert len(tarjeta) == 3  # fondo, título y barra
    assert all(
        e.split(",")[2] == "0:00:02.50" for e in tarjeta
    )  # 1,2 + 0,4 queda por debajo del mínimo
    assert "¿Sabes qué es\\Nun worktree?" in "".join(tarjeta)
    assert all(e.startswith("Dialogue: 2") for e in eventos if ",Karaoke," in e)


def test_la_tarjeta_se_retira_cuando_empiezan_los_subtitulos_y_no_se_repite_el_titulo():
    palabras = [
        Palabra(w, i * 0.5, i * 0.5 + 0.4)
        for i, w in enumerate(
            ["¿Sabes", "lo", "que", "es", "un", "worktree?", "Es", "una", "carpeta", "extra"]
        )
    ]
    ass = generar_ass(palabras, 8.0, "¿Sabes qué es un worktree?")
    eventos = [l for l in ass.splitlines() if l.startswith("Dialogue")]
    fin_tarjeta = next(e for e in eventos if ",Titulo," in e).split(",")[2]
    primer_karaoke = next(e for e in eventos if ",Karaoke," in e).split(",")[1]
    assert fin_tarjeta == primer_karaoke  # ni se solapan ni queda un hueco
    assert "worktree?" not in next(e for e in eventos if ",Karaoke," in e)


def test_el_final_del_gancho_esta_acotado():
    muchas = [Palabra("a", i, i + 0.5) for i in range(20)]
    assert fin_del_gancho(muchas) == 2.5  # sin punto: el mínimo
    largo = [Palabra("a", 0, 0.5), Palabra("fin.", 8.0, 9.0)]
    assert fin_del_gancho(largo) == 6.0


def test_los_subtitulos_quedan_dentro_de_la_zona_segura():
    ass = generar_ass(_palabras(2), 1.0)
    estilo = next(l for l in ass.splitlines() if l.startswith("Style: Karaoke"))
    assert [int(c) for c in estilo.split(",")[-4:-1]] == [
        MARGEN_IZQUIERDO,
        MARGEN_DERECHO,
        MARGEN_SUBTITULOS,
    ]
    assert (
        ALTO - MARGEN_SUBTITULOS <= ALTO - MARGEN_INFERIOR <= 1430
    )  # por encima de la interfaz de Instagram


def test_la_tarjeta_no_parte_palabras_largas():
    palabras = [Palabra("hola", 0.0, 0.4), Palabra("mundo", 0.5, 1.2)]
    ass = generar_ass(palabras, 3.0, "¿Qué es la automatización de desarrolladores?")
    tarjeta = "".join(l for l in ass.splitlines() if ",Titulo," in l)
    assert "automatización" in tarjeta
    assert "desarrolladores?" in tarjeta
