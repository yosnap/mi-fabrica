"""Corrida del radar de un perfil: lee la semana de YouTube, juzga lo pendiente y monta el resumen."""

import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from fabrica.canales.bots import bot_para_avisos
from fabrica.llm.claude_sdk import ClienteClaudeSDK
from fabrica.llm.clientes import ClienteLLM
from fabrica.llm.consumo import TopeDiarioSuperado, formatear_usd
from fabrica.perfiles import ficha
from fabrica.perfiles.ficha import ConfigRadar
from fabrica.radar import repositorio as repo
from fabrica.radar.juzgar import JuicioDescartado, juzgar
from fabrica.radar.modelos import JuicioGuardado
from fabrica.settings import MODELOS, Settings, cargar
from fabrica.vigilancia import repositorio as competidores
from fabrica.vigilancia.modelos import ErrorFuente
from fabrica.vigilancia.youtube import YouTube

log = logging.getLogger("fabrica.radar")

DIAS_DE_LA_SEMANA = 7
# Vídeos que se leen por canal y corrida: acota la cuota de YouTube y las llamadas al modelo.
MAX_PIEZAS_POR_COMPETIDOR = 10
# Descartes seguidos que cortan la corrida: señal de que el modelo no responde (p. ej. cuota agotada).
MAX_DESCARTES_SEGUIDOS = 3
# Marca anterior a cualquier consumo: el gasto de la corrida es el total de ahora menos el de antes.
_ORIGEN = datetime(2000, 1, 1, tzinfo=UTC)


@dataclass
class ResultadoRadar:
    perfil: str
    semana: date
    juzgadas: int = 0
    ya_juzgadas: int = 0
    gasto: Decimal = Decimal(0)
    avisos: list[str] = field(default_factory=list)
    descartes: list[str] = field(default_factory=list)


def lunes_de(momento: datetime) -> date:
    """Lunes de la semana de `momento`: identifica la semana en la que se juzga."""
    dia = momento.date()
    return dia - timedelta(days=dia.weekday())


def _modelo(a: Settings) -> str:
    return a.llm_modelo_texto or MODELOS["claude_sdk"]["texto"]


def _config(perfil: str) -> ConfigRadar:
    config = ficha.cargar(perfil).radar
    if config is None or not config.criterios or not config.categorias:
        raise ficha.FichaInvalida(
            f"El perfil {perfil} no tiene el bloque [radar] completo en su perfil.toml"
        )
    return config


def _leer_semana(a: Settings, desde: datetime, resultado: ResultadoRadar, youtube: YouTube | None):
    """Guarda los vídeos de la semana de los canales aprobados. Un canal roto no frena a los demás."""
    if youtube is None:
        resultado.avisos.append(
            "Sin fuente nueva: falta la clave de YouTube (se juzga lo ya guardado)"
        )
        return
    for c in competidores.por_estado("aprobado"):
        if c.plataforma != "youtube":
            continue
        try:
            piezas = youtube.piezas_recientes(c.identificador, MAX_PIEZAS_POR_COMPETIDOR)
        except ErrorFuente as e:
            resultado.avisos.append(f"{c.nombre}: {e}")
            continue
        recientes = [p for p in piezas if p.publicado and p.publicado >= desde]
        competidores.guardar_piezas(c.id, recientes)


def correr_radar(
    perfil: str,
    *,
    ahora: datetime | None = None,
    llm: ClienteLLM | None = None,
    youtube: YouTube | None = None,
) -> str:
    """Corre el radar del perfil y devuelve el texto del resumen. No envía nada fuera.

    `llm` y `youtube` solo se pasan en los tests; por defecto Claude con la suscripción y la
    clave de YouTube de los ajustes."""
    config = _config(perfil)
    a = cargar()
    zona = ZoneInfo(a.zona_horaria)
    ahora = ahora or datetime.now(zona)
    semana = lunes_de(ahora.astimezone(zona))
    desde = ahora - timedelta(days=DIAS_DE_LA_SEMANA)
    resultado = ResultadoRadar(perfil, semana)
    with ficha.en_perfil(perfil):
        if youtube is None and a.youtube_api_key:
            youtube = YouTube(a.youtube_api_key)
        try:
            _leer_semana(a, desde, resultado, youtube)
        except Exception as e:
            log.exception("No se pudo leer la semana de YouTube")
            resultado.avisos.append(f"Lectura de YouTube fallida: {type(e).__name__}")
        llm = llm or ClienteClaudeSDK()
        _juzgar_pendientes(perfil, config, llm, _modelo(a), desde, resultado)
    return montar_resumen(config, resultado, repo.listar(perfil, semana, config.piezas_resumen))


def _juzgar_pendientes(
    perfil: str,
    config: ConfigRadar,
    llm: ClienteLLM,
    modelo: str,
    desde: datetime,
    r: ResultadoRadar,
) -> None:
    pendientes = repo.pendientes(perfil, r.semana, desde)
    r.ya_juzgadas = repo.contar(perfil, r.semana)
    if not pendientes:
        return
    try:
        base = repo.gasto_desde(perfil, _ORIGEN)
    except Exception as e:
        log.exception("No se pudo medir el gasto del radar")
        r.avisos.append(f"No se juzga nada: no se pudo medir el gasto ({type(e).__name__})")
        return
    seguidos = 0
    for n, pieza in enumerate(pendientes):
        if r.gasto >= config.tope_corrida_usd:
            r.avisos.append(
                f"Tope de la corrida alcanzado ({formatear_usd(config.tope_corrida_usd)}): "
                f"{len(pendientes) - n} piezas sin juzgar hasta la próxima corrida"
            )
            return
        try:
            juicio = juzgar(llm, modelo, config, pieza)
            seguidos = 0
        except TopeDiarioSuperado as e:
            r.avisos.append(f"{e}; {len(pendientes) - n} piezas sin juzgar")
            return
        except JuicioDescartado as e:
            r.descartes.append(str(e))
            seguidos += 1
            if seguidos >= MAX_DESCARTES_SEGUIDOS:
                r.avisos.append(f"Se corta la corrida tras {seguidos} juicios fallidos seguidos")
                return
            continue
        try:
            total = repo.gasto_desde(perfil, _ORIGEN)
        except Exception as e:
            log.exception("No se pudo medir el gasto del radar")
            repo.guardar(perfil, pieza.pieza_id, r.semana, juicio, None)
            r.juzgadas += 1
            r.avisos.append(f"Se corta la corrida: no se pudo medir el gasto ({type(e).__name__})")
            return
        coste = total - base - r.gasto
        r.gasto = total - base
        if repo.guardar(perfil, pieza.pieza_id, r.semana, juicio, coste):
            r.juzgadas += 1


def montar_resumen(config: ConfigRadar, r: ResultadoRadar, mejores: list[JuicioGuardado]) -> str:
    lineas = [
        f"Radar de la competencia, semana del {r.semana.strftime('%d/%m/%Y')}",
        (
            f"{r.juzgadas} piezas juzgadas ahora, {r.ya_juzgadas} ya lo estaban; "
            f"gasto de la corrida: {formatear_usd(r.gasto)}"
        ),
    ]
    if mejores:
        lineas.append(f"\nLas {len(mejores)} mejores:")
        for i, j in enumerate(mejores, start=1):
            lineas.append(
                f"\n{i}. {j.puntuacion}/10 · {j.categoria} · {j.competidor}\n"
                f"{j.titulo}\n{j.url}\n{j.motivo}"
            )
    else:
        lineas.append("\nNo hay piezas juzgadas esta semana.")
    if r.descartes:
        lineas.append(f"\nPiezas descartadas por respuesta no válida: {len(r.descartes)}")
    lineas += [f"\nAviso: {a}" for a in r.avisos]
    return "\n".join(lineas)


def enviar_resumen(perfil: str, texto: str) -> bool:
    """Manda el resumen al bot del perfil. False si el perfil no tiene bot."""
    bot = bot_para_avisos(perfil)
    if bot is None:
        return False
    bot.enviar_texto(texto[:4000])
    return True
