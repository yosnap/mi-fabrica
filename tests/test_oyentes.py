import pytest

from fabrica.canales import oyentes
from fabrica.perfiles import ficha


def test_un_callback_con_el_run_id_de_otro_perfil_se_rechaza_y_no_envia_nada():
    enviados = []
    reenviar, *_ = oyentes.manejadores_de("ana", lambda r, m: enviados.append(r))
    with pytest.raises(oyentes.DecisionAjena):
        reenviar("fabrica-beto-2026-11-27", "aprobado", "Paulo")
    with pytest.raises(oyentes.DecisionAjena):
        reenviar("fabrica-2026-11-27", "aprobado", "Paulo")  # corrida antigua: es de codeia
    assert enviados == []


def test_un_callback_de_una_corrida_propia_se_reenvia():
    enviados = []
    reenviar, *_ = oyentes.manejadores_de("ana", lambda r, m: enviados.append((r, m["decision"])))
    reenviar("fabrica-ana-2026-11-27", "rechazado", "Paulo")
    assert enviados == [("fabrica-ana-2026-11-27", "rechazado")]


def test_las_corridas_antiguas_son_de_codeia():
    enviados = []
    reenviar, *_ = oyentes.manejadores_de("codeia", lambda r, m: enviados.append(r))
    reenviar("fabrica-2026-11-27", "aprobado", "Paulo")
    assert enviados == ["fabrica-2026-11-27"]


def test_competidores_e_ideas_se_deciden_con_el_perfil_del_oyente(monkeypatch):
    vistos = []
    monkeypatch.setattr(
        "fabrica.vigilancia.repositorio.decidir", lambda i, d: vistos.append(ficha.activo()) or True
    )
    monkeypatch.setattr(
        "fabrica.ideas.repositorio.decidir", lambda i, d: vistos.append(ficha.activo()) or True
    )
    _, competidor, idea, _ = oyentes.manejadores_de("ana", lambda *a: None)
    assert competidor(1, "aprobado") and idea(2, "guardada")
    assert vistos == ["ana", "ana"]
    assert ficha.activo() == "prueba"


def test_el_motivo_de_un_rechazo_ajeno_no_se_anota(monkeypatch):
    anotados = []
    monkeypatch.setattr(
        "fabrica.estado.repositorio.guardar_motivo", lambda r, t: anotados.append(r) or True
    )
    *_, motivo = oyentes.manejadores_de("ana", lambda *a: None)
    assert motivo("flojo", "Rechazado fabrica-beto-2026-11-27. ¿Qué ha fallado?") is None
    assert motivo("flojo", "Rechazado fabrica-ana-2026-11-27. ¿Qué ha fallado?")
    assert anotados == ["fabrica-ana-2026-11-27"]
