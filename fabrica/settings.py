"""Configuración de la fábrica. Los secretos se leen del entorno o de ~/.config/mi-fabrica/env."""

import json
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

FICHERO_USUARIO = Path.home() / ".config" / "mi-fabrica" / "env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=FICHERO_USUARIO, extra="ignore")

    # Fichero SQLite de la fábrica (SQLITE_RUTA para cambiarlo); en la carpeta de datos del usuario.
    sqlite_ruta: Path = FICHERO_USUARIO.parent / "fabrica.sqlite"
    # Fichero SQLite del sistema de DBOS (DBOS_SQLITE_RUTA); aparte del de la fábrica para que no se
    # serialicen sus escrituras.
    dbos_sqlite_ruta: Path = FICHERO_USUARIO.parent / "dbos.sqlite"
    # Un perfil por proveedor de modelos; `llm_proveedor` elige el activo (vacío: claude_sdk).
    llm_proveedor: str = ""
    anthropic_api_key: str = ""
    anthropic_base_url: str = ""
    openrouter_api_key: str = ""
    openrouter_base_url: str = ""
    kie_api_key: str = ""
    kie_base_url: str = ""
    openai_compat_api_key: str = ""
    openai_compat_base_url: str = ""
    # Opcionales: fuerzan un modelo concreto para un nivel (si no, se usa el de MODELOS).
    llm_modelo_razonamiento: str = ""
    llm_modelo_texto: str = ""
    llm_modelo_simple: str = ""
    brave_api_key: str = ""
    # Vigilancia de competencia: YouTube Data API v3 (Reddit no necesita clave).
    youtube_api_key: str = ""
    # Reddit bloquea (403) los listados públicos: apagado hasta tener acceso por OAuth.
    reddit_activo: bool = False
    # TikTok por yt-dlp (sin clave): vigila las cuentas que Paulo añade a mano.
    tiktok_activo: bool = True
    # Miniaturas A/B del vídeo largo: llevan la foto de Paulo y ahora no se quieren; se encienden con MINIATURAS_ACTIVAS=true.
    miniaturas_activas: bool = False
    # Si el guion no pasa el control de calidad se para; con true se produce y se pregunta igualmente.
    producir_aunque_no_pase: bool = False
    socialbu_api_key: str = ""
    # Linkpost (alternativa a SocialBu, se elige por perfil): clave lp_... de Developers > API.
    linkpost_api_key: str = ""
    # Voz del reel: la clave y el id de la voz clonada («Paulo 1») en ElevenLabs.
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = ""
    # Almacén de guías en PDF (se elige con `almacen_guias` en perfil.toml). Bunny Storage: clave de la
    # zona, nombre de la zona, región (vacía: la de por defecto), carpeta y URL pública de la pull zone.
    bunny_storage_clave: str = ""
    bunny_storage_zona: str = ""
    bunny_storage_region: str = ""
    bunny_storage_carpeta: str = ""
    bunny_url_publica: str = ""
    # Google Drive: ruta al JSON de la cuenta de servicio y carpeta compartida con ella.
    drive_cuenta_servicio: str = ""
    drive_carpeta_id: str = ""
    # "borrador": los posts se crean como borradores en SocialBu y los lanzas tú.
    # "programar": se programan a la hora indicada, hora de Madrid.
    publicacion_modo: str = "borrador"
    hora_publicacion: str = "09:00"
    telegram_bot_token: str = ""
    telegram_chat_id: int | None = None
    zona_horaria: str = "Europe/Madrid"
    cron_nocturno: str = "0 1 * * *"
    # La corrida nocturna está en pausa hasta tener una investigación de competencia y una redacción
    # que Paulo dé por publicables. `fabrica correr` sigue funcionando a mano.
    corrida_nocturna_activa: bool = False
    dias_caducidad_aprobacion: int = 7
    # Panel visual: solo escucha en 127.0.0.1 y en un puerto fijo.
    panel_activo: bool = True
    puerto_panel: int = Field(8742, ge=1024, le=65535)
    # Competencia: vigilar a los aprobados cada madrugada y revisar la lista (cuentas nuevas y las que flojean) el día 1 de cada mes.
    cron_vigilancia: str = "0 4 * * *"
    cron_descubrimiento: str = "0 5 1 * *"
    # Vídeo largo: carpeta donde dejas el .mp4 para que se edite solo, hora de la edición y ubicación
    # de la skill `directos-codeia`, de la que se usan los scripts.
    video_largo_dir: Path = Path("/Volumes/EVO990/Video Projects/Codeia/Para editar")
    cron_video_largo: str = "30 2 * * *"
    # Los shorts del vídeo largo no salen solos mientras Paulo no dé por buena su calidad.
    shorts_automaticos: bool = False
    directos_skill_dir: Path = Path.home() / ".claude" / "skills" / "directos-codeia"
    artefactos_dir: Path = Path("artefactos")
    fotos_dir: Path = FICHERO_USUARIO.parent / "fotos"
    # Música de fondo del reel: se usa una pista de esta carpeta si hay alguna (mp3, m4a o wav).
    musica_dir: Path = FICHERO_USUARIO.parent / "musica"
    # MCP del cerebro de AgoraOne (opcional, por stdio; vacío: el cerebro no se consulta).
    cerebro_mcp_comando: str = ""
    cerebro_mcp_args: str = ""
    cerebro_mcp_data_dir: str = ""
    cerebro_mcp_timeout_s: float = Field(20.0, gt=0, le=120)


PROVEEDORES = (
    "claude_sdk",
    "anthropic",
    "openrouter",
    "kie",
    "kie_gemini",
    "kie_gpt",
    "openai_compat",
)
# Proveedores que no usan clave ni URL: el SDK de Claude tira de la sesión del CLI de Claude Code.
SIN_CLAVE = ("claude_sdk",)
PROVEEDOR_POR_DEFECTO = "claude_sdk"
URL_POR_DEFECTO = {
    "anthropic": "https://api.anthropic.com",
    "openrouter": "https://openrouter.ai/api",
    "kie": "https://api.kie.ai/anthropic",
    "kie_gemini": "https://api.kie.ai/gemini-4-argon-openai/v1",
    "kie_gpt": "https://api.kie.ai/openai/v1",
    "openai_compat": "",
}


def proveedor_activo(a: Settings) -> tuple[str, str, str]:
    """Devuelve (nombre, clave, url_base) del proveedor elegido en `llm_proveedor`.

    Una variable presente pero vacía se trata como no definida: se usa el valor por defecto.
    Los proveedores sin clave devuelven clave y URL vacías.
    """
    nombre = (a.llm_proveedor or PROVEEDOR_POR_DEFECTO).strip().lower()
    if nombre not in PROVEEDORES:
        raise ValueError(f"LLM_PROVEEDOR debe ser uno de: {', '.join(PROVEEDORES)}")
    if nombre in SIN_CLAVE:
        return nombre, "", ""
    # Gemini y GPT en KIE usan la misma cuenta (clave) que los Claude de KIE, solo cambia la ruta.
    base = "kie" if nombre.startswith("kie_") else nombre
    url = getattr(a, f"{base}_base_url") or URL_POR_DEFECTO[nombre]
    return nombre, getattr(a, f"{base}_api_key"), url


def proveedor_listo(a: Settings) -> bool:
    """El proveedor activo tiene lo que necesita: su clave, o nada si no la usa."""
    nombre, clave, _ = proveedor_activo(a)
    return nombre in SIN_CLAVE or bool(clave)


MODELOS = {
    "claude_sdk": {
        "razonamiento": "claude-sonnet-5-5",
        "texto": "claude-sonnet-5-5",
        "simple": "claude-haiku-5-5",
    },
    "anthropic": {
        "razonamiento": "claude-opus-5-5",
        "texto": "claude-sonnet-5-5",
        "simple": "claude-haiku-5-5",
    },
    "openrouter": {
        "razonamiento": "anthropic/claude-opus-5.5",
        "texto": "anthropic/claude-sonnet-5.5",
        "simple": "anthropic/claude-haiku-5.5",
    },
    "kie": {
        "razonamiento": "claude-opus-5-5",
        "texto": "claude-sonnet-5-5",
        "simple": "claude-haiku-5-5",
    },
    "kie_gemini": {
        "razonamiento": "gemini-4-argon-openai",
        "texto": "gemini-4-argon-openai",
        "simple": "gemini-4-argon-openai",
    },
    "kie_gpt": {
        "razonamiento": "gpt-6-1-sol",
        "texto": "gpt-6-1-terra",
        "simple": "gpt-6-1-terra",
    },
    "openai_compat": {},
}


def modelo_para(nivel: str, a: Settings) -> str:
    """Modelo del nivel pedido (razonamiento, texto o simple) para el proveedor activo."""
    forzado = getattr(a, f"llm_modelo_{nivel}")
    if forzado:
        return forzado
    nombre = proveedor_activo(a)[0]
    try:
        return MODELOS[nombre][nivel]
    except KeyError:
        raise ValueError(
            f"Define LLM_MODELO_{nivel.upper()} en ~/.config/mi-fabrica/env para '{nombre}'"
        ) from None


# Los interruptores del panel se guardan aparte del fichero de las claves, para no reescribir secretos.
FICHERO_AJUSTES = FICHERO_USUARIO.parent / "panel-ajustes.json"
OPCIONES_PUBLICACION = ("borrador", "programar")
# Lo único que el panel puede cambiar: ajuste -> valores admitidos.
INTERRUPTORES: dict[str, tuple] = {
    "corrida_nocturna_activa": (True, False),
    "shorts_automaticos": (True, False),
    "producir_aunque_no_pase": (True, False),
    "publicacion_modo": OPCIONES_PUBLICACION,
}


def ajustes_del_panel() -> dict:
    """Valores elegidos en el panel. Un fichero ilegible o un valor ajeno se ignoran: nunca tumban la fábrica."""
    try:
        datos = json.loads(FICHERO_AJUSTES.read_text(encoding="utf-8"))
        valores = datos.get("valores", {})
    except (OSError, ValueError, AttributeError):
        return {}
    if not isinstance(valores, dict):
        return {}
    return {
        k: v
        for k, v in valores.items()
        if k in INTERRUPTORES and any(v == ok and type(v) is type(ok) for ok in INTERRUPTORES[k])
    }


def cargar() -> Settings:
    return Settings(**ajustes_del_panel())


def url_dbos(a: Settings) -> str:
    """URL SQLite del sistema de DBOS; crea la carpeta del fichero si no existe."""
    ruta = a.dbos_sqlite_ruta.resolve()
    if "?" in str(ruta) or "#" in str(ruta):
        raise ValueError("DBOS_SQLITE_RUTA no puede llevar '?' ni '#'")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{ruta}"


def base_viva(a: Settings) -> bool:
    """Si el fichero SQLite de la fábrica existe y se puede leer (abrir no basta: un fichero roto
    también se abre)."""
    import sqlite3

    if not a.sqlite_ruta.is_file():
        return False
    try:
        con = sqlite3.connect(f"{a.sqlite_ruta.resolve().as_uri()}?mode=ro", uri=True)
        try:
            con.execute("select count(*) from sqlite_master").fetchone()
        finally:
            con.close()
    except sqlite3.Error:
        return False
    return True
