from datetime import date
from types import SimpleNamespace

from fabrica.__main__ import corrida_antigua_de_hoy


class Cliente:
    def __init__(self, ids):
        self.ids = ids

    def list_workflows(self, workflow_id_prefix):
        return [
            SimpleNamespace(workflow_id=i) for i in self.ids if i.startswith(workflow_id_prefix)
        ]


def test_la_corrida_de_hoy_con_id_antiguo_cuenta_para_codeia():
    assert corrida_antigua_de_hoy(Cliente(["fabrica-2026-11-27"]), "codeia", date(2026, 11, 27))


def test_no_cuenta_otro_dia_ni_otro_perfil():
    cliente = Cliente(["fabrica-2026-11-27", "fabrica-2026-11-27-101010"])
    assert not corrida_antigua_de_hoy(cliente, "codeia", date(2026, 11, 28))
    assert not corrida_antigua_de_hoy(cliente, "otro", date(2026, 11, 27))
    assert not corrida_antigua_de_hoy(
        Cliente(["fabrica-2026-11-27-101010"]), "codeia", date(2026, 11, 27)
    )
