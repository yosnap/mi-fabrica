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


def test_programa_tambien_la_busqueda_de_videos_largos_con_una_cola_de_uno_en_uno(monkeypatch):
    colas: list[tuple] = []
    entradas: list[dict] = []
    monkeypatch.setattr(programacion.DBOS, "register_queue", lambda *a, **k: colas.append((a, k)))
    monkeypatch.setattr(programacion.DBOS, "apply_schedules", entradas.extend)
    programacion.aplicar_programacion()
    assert (("video-largo",), {"concurrency": 1}) in colas
    # Los shorts esperan aprobación días: su cola no limita la concurrencia.
    assert (("shorts-aprobacion",), {}) in colas
    busqueda = next(e for e in entradas if e["schedule_name"] == "fabrica-video-largo")
    assert busqueda["schedule"] == "30 2 * * *"
