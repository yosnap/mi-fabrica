def test_restaura_la_web_con_comillas_pegadas():
    from fabrica.marca import WEB
    from fabrica.voz.elevenlabs import Palabra
    from fabrica.voz.pronunciacion import restaurar

    palabras = [Palabra('"Codeía', 0, 1), Palabra("punto", 1, 2), Palabra('dev".', 2, 3)]
    assert [p.texto for p in restaurar(palabras)] == [f'"{WEB}".']
