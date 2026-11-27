import threading
import time

from fabrica.orquestacion import programacion
from fabrica.orquestacion.serie import produccion_en_serie


def test_dos_producciones_a_la_vez_van_una_detras_de_otra():
    activas, maximo = [], []

    def producir():
        with produccion_en_serie():
            activas.append(1)
            maximo.append(len(activas))
            time.sleep(0.15)
            activas.pop()

    hilos = [threading.Thread(target=producir) for _ in range(3)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(10)
    assert maximo == [1, 1, 1]


def test_el_turno_se_suelta_al_salir_aunque_falle():
    try:
        with produccion_en_serie():
            raise RuntimeError("falla la producción")
    except RuntimeError:
        pass
    with produccion_en_serie():
        pass


def test_la_cola_no_limita_la_concurrencia_porque_las_corridas_esperan_aprobacion_dentro(
    monkeypatch,
):
    # Con concurrency=1 una corrida pendiente de aprobar (hasta 7 días) bloquearía a las demás: la
    # serie se consigue con el turno de producción, que se suelta al empezar la espera.
    colas: dict = {}
    monkeypatch.setattr(
        programacion.DBOS, "register_queue", lambda nombre, **k: colas.update({nombre: k})
    )
    monkeypatch.setattr(programacion.DBOS, "apply_schedules", lambda e: None)
    monkeypatch.setattr(programacion, "aplicar_nocturna", lambda: None)
    programacion.aplicar_programacion()
    assert "concurrency" not in colas[programacion.COLA]
