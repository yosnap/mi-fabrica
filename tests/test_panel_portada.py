"""Los cuatro bloques de la portada: cada uno falla por separado y todos filtran por el perfil."""

from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from fabrica.estado.valores import a_iso
from fabrica.panel import portada
from fabrica.panel.portada import Portada
from fabrica.settings import Settings

MADRID = ZoneInfo("Europe/Madrid")
JUEVES = datetime(2026, 11, 26, 10, 30, tzinfo=MADRID)
BLOQUES = ("pendiente", "salud", "gasto", "radar")


def fuentes(**cambios):
    base = {b: (lambda p, a, t, b=b: {"bloque": b, "perfil": p}) for b in BLOQUES}
    return {**base, **cambios}


def test_el_resumen_tiene_los_cuatro_bloques_del_perfil():
    r = Portada(fuentes=fuentes(), reloj=lambda: JUEVES).resumen("prueba", Settings())
    assert set(r) == set(BLOQUES)
    assert all(r[b]["perfil"] == "prueba" for b in BLOQUES)


def test_un_bloque_roto_es_none_y_los_demas_se_leen():
    def roto(p, a, t):
        raise RuntimeError("base caída")

    r = Portada(fuentes=fuentes(gasto=roto), reloj=lambda: JUEVES).resumen("prueba", Settings())
    assert r["gasto"] is None
    assert r["pendiente"] and r["salud"] and r["radar"]


def test_un_bloque_caido_no_frena_la_lectura_de_los_otros_ni_se_reintenta_al_momento():
    llamadas = []

    def roto(p, a, t):
        llamadas.append(1)
        raise RuntimeError("tiempo agotado")

    pagina = Portada(fuentes=fuentes(radar=roto), reloj=lambda: JUEVES)
    for _ in range(3):
        assert pagina.resumen("prueba", Settings())["radar"] is None
    assert len(llamadas) == 1


def test_la_cache_es_por_perfil():
    vistos = []
    pagina = Portada(
        fuentes=fuentes(salud=lambda p, a, t: vistos.append(p) or {}), reloj=lambda: JUEVES
    )
    pagina.resumen("prueba", Settings())
    pagina.resumen("otro", Settings())
    pagina.resumen("prueba", Settings())
    assert vistos == ["prueba", "otro"]


def test_la_semana_empieza_el_lunes_a_medianoche_de_madrid():
    assert portada.inicio_de_semana(JUEVES) == datetime(2026, 11, 23, 0, 0, tzinfo=MADRID)
    assert portada.inicio_de_hoy(JUEVES) == datetime(2026, 11, 26, 0, 0, tzinfo=MADRID)


@pytest.mark.parametrize(
    ("gastado", "tope", "esperado"),
    [("2", "4", 50), ("0", "4", 0), ("10", "4", 250), ("1", None, None), ("1", "0", None)],
)
def test_porcentaje_del_tope(gastado, tope, esperado):
    assert portada.porcentaje(Decimal(gastado), Decimal(tope) if tope else None) == esperado


def test_la_proxima_ejecucion_sigue_el_cron_en_la_zona_del_flujo():
    cuando = portada.proxima_ejecucion("0 3 * * *", "Europe/Madrid", JUEVES)
    assert cuando == datetime(2026, 11, 27, 3, 0, tzinfo=MADRID)
    assert portada.proxima_ejecucion("esto no es un cron", "Europe/Madrid", JUEVES) is None


class Cursor:
    def __init__(self, filas):
        self.filas = filas

    def fetchall(self):
        return self.filas

    def fetchone(self):
        return self.filas[0] if self.filas else None


def con_filas(monkeypatch, filas, sqls):
    class Con:
        def execute(self, sql, par=()):
            sqls.append((sql, par))
            return Cursor(filas)

    @contextmanager
    def falsa():
        yield Con()

    monkeypatch.setattr("fabrica.estado.repositorio.conexion", falsa)


def test_el_gasto_suma_hoy_y_la_semana_por_estacion_con_una_sola_consulta(monkeypatch):
    sqls = []
    con_filas(
        monkeypatch,
        [("guion", Decimal("0.50"), Decimal("1.50")), ("radar", Decimal(0), Decimal("0.25"))],
        sqls,
    )
    g = portada._gasto("prueba", Settings(), JUEVES)
    assert len(sqls) == 1 and "perfil = ?" in sqls[0][0] and "prueba" in sqls[0][1]
    assert g["hoy"] == {"guion": Decimal("0.50")}
    assert g["semana"] == {"guion": Decimal("1.50"), "radar": Decimal("0.25")}
    assert g["total_hoy"] == Decimal("0.50") and g["total_semana"] == Decimal("1.75")
    assert g["dias"] == 4


def test_el_tope_semanal_es_el_diario_por_los_dias_transcurridos(monkeypatch):
    from types import SimpleNamespace

    con_filas(monkeypatch, [("guion", Decimal(2), Decimal(6))], [])
    monkeypatch.setattr(
        "fabrica.perfiles.ficha.cargar",
        lambda perfil: SimpleNamespace(tope_diario_usd=Decimal(4)),
    )
    g = portada._gasto("prueba", Settings(), JUEVES)
    assert g["tope_hoy"] == Decimal(4) and g["tope_semana"] == Decimal(16)
    assert g["pct_hoy"] == 50 and g["pct_semana"] == 37


def test_sin_tope_en_la_ficha_no_hay_porcentaje(monkeypatch):
    con_filas(monkeypatch, [("guion", Decimal(2), Decimal(2))], [])
    g = portada._gasto("prueba", Settings(), JUEVES)
    assert g["tope_hoy"] is None and g["pct_hoy"] is None and g["tope_semana"] is None


def test_la_salud_dice_si_el_bot_escucha_y_cuando_fue_la_ultima_corrida(monkeypatch):
    con_filas(monkeypatch, [("fabrica-prueba-2026-11-25", "completada", a_iso(JUEVES))], [])
    monkeypatch.setattr(portada, "_proximas", lambda perfil, ahora: [])
    monkeypatch.setattr(
        "fabrica.panel.datos.bot_de_perfil",
        lambda perfil: {"estado": "escuchando", "texto": "Escuchando", "segundos": 12},
    )
    s = portada._salud("prueba", Settings(), JUEVES)
    assert s["servicio"] and s["bot"]["estado"] == "escuchando"
    assert s["ultima"]["id"] == "fabrica-prueba-2026-11-25" and s["proximas"] == []


def test_unas_programaciones_ilegibles_no_ocultan_el_resto_de_la_salud(monkeypatch):
    con_filas(monkeypatch, [], [])

    def rota(perfil, ahora):
        raise RuntimeError("dbos parado")

    monkeypatch.setattr(portada, "_proximas", rota)
    monkeypatch.setattr(
        "fabrica.panel.datos.bot_de_perfil",
        lambda perfil: {"estado": "sin_configurar", "texto": "Sin configurar", "segundos": None},
    )
    s = portada._salud("prueba", Settings(), JUEVES)
    assert s["proximas"] == [] and s["ultima"] is None


def test_las_proximas_ejecuciones_son_solo_las_del_perfil(monkeypatch):
    from dbos import DBOS

    programaciones = [
        {
            "schedule_name": "fabrica-nocturna-prueba",
            "schedule": "0 3 * * *",
            "cron_timezone": "Europe/Madrid",
        },
        {
            "schedule_name": "fabrica-nocturna-otro",
            "schedule": "0 4 * * *",
            "cron_timezone": "Europe/Madrid",
        },
        {
            "schedule_name": "radar-semanal-prueba",
            "schedule": "0 9 * * 1",
            "cron_timezone": "Europe/Madrid",
        },
    ]
    monkeypatch.setattr(
        DBOS,
        "list_schedules",
        lambda schedule_name_prefix="": [
            p for p in programaciones if p["schedule_name"].startswith(schedule_name_prefix)
        ],
        raising=False,
    )
    r = portada._proximas("prueba", JUEVES)
    assert [p["nombre"] for p in r] == ["Corrida nocturna", "Radar semanal"]
    assert r[0]["cuando"] == datetime(2026, 11, 27, 3, 0, tzinfo=MADRID)


def test_el_radar_usa_la_semana_del_servicio_y_su_gasto(monkeypatch):
    from fabrica.radar import repositorio
    from fabrica.radar.repositorio import JuicioGuardado

    pedidos = []
    juicio = JuicioGuardado(
        pieza_id=3,
        competidor="Canal",
        titulo="Pieza",
        url="https://y/1",
        puntuacion=9,
        categoria="oportunidad",
        motivo="encaja",
        coste_usd=Decimal("0.01"),
    )
    monkeypatch.setattr(
        repositorio,
        "listar",
        lambda perfil, semana, maximo=None: pedidos.append((perfil, semana)) or [juicio],
    )
    monkeypatch.setattr(repositorio, "gasto_desde", lambda perfil, inicio: Decimal("0.07"))
    r = portada._radar("prueba", Settings(), JUEVES)
    assert pedidos == [("prueba", JUEVES.date().replace(day=23))]
    assert (
        not r["vacio"] and r["piezas"][0]["competidor"] == "Canal" and r["coste"] == Decimal("0.07")
    )


def test_un_radar_sin_juicios_esta_vacio(monkeypatch):
    from fabrica.radar import repositorio

    monkeypatch.setattr(repositorio, "listar", lambda perfil, semana, maximo=None: [])
    monkeypatch.setattr(repositorio, "gasto_desde", lambda perfil, inicio: Decimal(0))
    assert portada._radar("prueba", Settings(), JUEVES)["vacio"] is True


def test_lo_pendiente_lista_corridas_en_espera_con_reel_y_flujo_y_las_ideas_propuestas(monkeypatch):
    from fabrica.panel import consultas, corridas

    sqls = []
    con_filas(
        monkeypatch,
        [("fabrica-prueba-2026-11-25", "esperando_aprobacion", a_iso(JUEVES), True)],
        sqls,
    )
    monkeypatch.setattr(corridas, "_flujo_activo", lambda run_id: True)
    monkeypatch.setattr(
        consultas,
        "ideas",
        lambda perfil, estado, n: ([{"id": 4, "titulo": "Idea", "puntuacion": 8}], 3, {}),
    )
    p = portada._pendiente("prueba", Settings(), JUEVES)
    assert "prueba" in sqls[0][1]
    assert p["corridas"][0]["reel"] is True and p["corridas"][0]["activo"] is True
    assert p["ideas"] == [{"id": 4, "titulo": "Idea", "puntuacion": 8}] and p["total_ideas"] == 3


def test_si_no_se_puede_comprobar_el_flujo_la_corrida_sigue_en_la_lista(monkeypatch):
    from fabrica.panel import consultas, corridas

    con_filas(
        monkeypatch,
        [("fabrica-prueba-2026-11-25", "esperando_aprobacion", a_iso(JUEVES), False)],
        [],
    )

    def cae(run_id):
        raise ConnectionError("sin base")

    monkeypatch.setattr(corridas, "_flujo_activo", cae)
    monkeypatch.setattr(consultas, "ideas", lambda perfil, estado, n: ([], 0, {}))
    assert portada._pendiente("prueba", Settings(), JUEVES)["corridas"][0]["activo"] is None


def test_la_hora_del_resumen_se_convierte_a_la_zona_de_los_ajustes():
    vistas = []
    Portada(
        fuentes=fuentes(salud=lambda p, a, t: vistas.append(t) or {}),
        reloj=lambda: datetime(2026, 11, 26, 23, 30, tzinfo=UTC),
    ).resumen("prueba", Settings())
    assert vistas[0].tzinfo == MADRID and vistas[0].day == 27


def test_con_la_base_caida_se_comprueba_una_vez_y_los_bloques_de_base_degradan_al_instante(
    monkeypatch,
):
    sondeos, lecturas = [], []

    def base():
        sondeos.append(1)
        raise OSError("base caída")

    def fuente(nombre):
        def leer(p, a, t):
            lecturas.append(nombre)
            return {"bloque": nombre}

        return leer

    for b in ("pendiente", "gasto", "radar"):
        monkeypatch.setitem(portada.FUENTES, b, fuente(b))
    monkeypatch.setitem(portada.FUENTES, "salud", fuente("salud"))
    pagina = Portada(reloj=lambda: JUEVES, base=base)
    r = pagina.resumen("prueba", Settings())
    assert r["pendiente"] is None and r["gasto"] is None and r["radar"] is None
    assert len(sondeos) == 1 and "pendiente" not in lecturas
    pagina.resumen("prueba", Settings())
    assert len(sondeos) == 1  # el freno evita volver a probar al momento


def test_la_salud_sin_base_conserva_bot_y_programaciones(monkeypatch):
    @contextmanager
    def caida():
        raise OSError("base caída")
        yield

    monkeypatch.setattr("fabrica.estado.repositorio.conexion", caida)
    monkeypatch.setattr(
        portada, "_proximas", lambda perfil, ahora: [{"nombre": "x", "cuando": JUEVES}]
    )
    monkeypatch.setattr(
        "fabrica.panel.datos.bot_de_perfil",
        lambda perfil: {"estado": "escuchando", "texto": "Escuchando", "segundos": 1},
    )
    s = portada._salud("prueba", Settings(), JUEVES)
    assert s["ultima"] is None and s["bot"]["estado"] == "escuchando" and s["proximas"]
