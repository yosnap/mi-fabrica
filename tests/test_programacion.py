from fabrica.orquestacion import programacion


def test_la_cola_escalona_las_corridas_en_vez_de_lanzarlas_a_la_vez(monkeypatch):
    registros: list[tuple] = []
    monkeypatch.setattr(
        programacion.DBOS, "register_queue", lambda *a, **k: registros.append((a, k))
    )
    monkeypatch.setattr(programacion.DBOS, "apply_schedules", lambda entradas: None)
    programacion.aplicar_programacion()
    (nombre,), kw = registros[0]
    assert nombre == programacion.COLA
    assert kw["limiter"] == {"limit": 1, "period": programacion.ESPACIO_ENTRE_CORRIDAS_S}
