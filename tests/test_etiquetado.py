from fabrica.publicacion.etiquetado import linea_voz_ia


def test_linea_fija_de_voz_generada_con_ia():
    assert linea_voz_ia() == "Voz generada con IA a partir de mi propia voz."
