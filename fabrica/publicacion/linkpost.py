"""Cliente de la API REST de Linkpost (https://linkpost.app/api/v1): cuentas, subida de medios y posts.

Autentica con la clave `lp_...` de Developers > API. Todo post se crea como borrador (sin consent, nada
sale hasta que se aprueba en Linkpost) salvo que el flujo pida de forma explícita publicar. Los errores
nunca incluyen la clave."""

import mimetypes
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

BASE = "https://linkpost.app/api/v1"
ZONA_POR_DEFECTO = "Europe/Madrid"

# Formato de Linkpost según el formato de la fábrica y la red; se usa el primero que la cuenta admita.
FORMATOS_LINKPOST: dict[str, dict[str, list[str]]] = {
    "reel": {
        "instagram": ["reel"],
        "facebook": ["reel", "video"],
        "youtube": ["video", "short"],
        "tiktok": ["video"],
        "x": ["video"],
        "linkedin": ["video"],
    },
    "short": {
        "instagram": ["reel"],
        "facebook": ["reel", "video"],
        "youtube": ["short", "video"],
        "tiktok": ["video"],
        "x": ["video"],
        "linkedin": ["video"],
    },
    "carrusel": {
        "instagram": ["carousel"],
        "facebook": ["carousel", "image"],
        "tiktok": ["carousel", "image"],
        "linkedin": ["document", "carousel"],
        "x": ["image"],
    },
}
FORMATOS_CON_ALT = {"image", "carousel"}  # el texto alternativo es de las fotos
ALT_MAX = 1000
FORMATO_POR_DEFECTO = {"reel": ["video"], "short": ["video"], "carrusel": ["carousel", "image"]}


class ErrorLinkpost(RuntimeError):
    """La petición no surtió efecto (rechazada, límite de peticiones, sin conexión)."""

    def __init__(self, mensaje: str, espera: int | None = None) -> None:
        super().__init__(mensaje)
        self.espera = espera  # segundos que pide esperar Linkpost (429)


class ErrorIncierto(ErrorLinkpost):
    """La petición pudo llegar a Linkpost y no se sabe si surtió efecto (corte, timeout, cuerpo ilegible)."""


def _errores_422(cuerpo: dict) -> str:
    errores = cuerpo.get("errors")
    if not isinstance(errores, dict):
        return ""
    partes = []
    for campo, mensajes in errores.items():
        lista = mensajes if isinstance(mensajes, list) else [mensajes]
        partes.append(f"{campo}: {'; '.join(str(m) for m in lista)}")
    return " | ".join(partes)


def _mensaje(r: httpx.Response) -> str:
    try:
        cuerpo = r.json()
    except ValueError:
        return r.text[:300]
    if not isinstance(cuerpo, dict):
        return str(cuerpo)[:300]
    texto = str(cuerpo.get("message") or "")
    detalle = _errores_422(cuerpo)
    return (f"{texto} ({detalle})" if detalle else texto or str(cuerpo))[:500]


def _espera(r: httpx.Response) -> int | None:
    try:
        return int(r.headers["Retry-After"])
    except (KeyError, ValueError):
        return None


def _nombres_de_formatos(formatos: object) -> set[str]:
    """Formatos que admite una cuenta, sea una lista de textos o de objetos con su nombre."""
    nombres: set[str] = set()
    for f in formatos if isinstance(formatos, list) else []:
        if isinstance(f, str):
            nombres.add(f)
        elif isinstance(f, dict):
            nombres.update(
                str(f[k])
                for k in ("format", "key", "id", "name", "slug")
                if isinstance(f.get(k), str)
            )
    return nombres


def formato_linkpost(formato_fabrica: str, red: str, admitidos: set[str]) -> str:
    """Formato de Linkpost para una red; el primero preferido que la cuenta admita (o el primero si no lo dice)."""
    preferidos = FORMATOS_LINKPOST[formato_fabrica].get(red) or FORMATO_POR_DEFECTO[formato_fabrica]
    return next((f for f in preferidos if f in admitidos), preferidos[0])


class LinkPost:
    def __init__(
        self,
        token: str,
        transporte: httpx.BaseTransport | None = None,
        zona: str = ZONA_POR_DEFECTO,
    ) -> None:
        if not token:
            raise ErrorLinkpost("Falta LINKPOST_API_KEY en el env del perfil")
        self._http = httpx.Client(
            base_url=BASE,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=60,
            transport=transporte,
        )
        self._transporte = transporte
        self._zona = zona
        self._cuentas: dict[int, dict] = {}  # id -> cuenta, tras resolver_cuentas
        self._tipos: dict[str, str] = {}  # id de subida -> content type

    def _llamar(self, metodo: str, ruta: str, **kw: Any) -> Any:
        try:
            r = self._http.request(metodo, ruta, **kw)
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:  # no llegó a salir
            raise ErrorLinkpost(f"{metodo} {ruta}: {type(e).__name__}") from None
        except httpx.HTTPError as e:
            raise ErrorIncierto(f"{metodo} {ruta}: {type(e).__name__}") from None
        if r.status_code == 429:
            espera = _espera(r)
            cuando = f"; reintenta en {espera} s" if espera is not None else ""
            raise ErrorLinkpost(f"{metodo} {ruta}: 429 límite de peticiones{cuando}", espera)
        if r.status_code >= 400:
            raise ErrorLinkpost(f"{metodo} {ruta}: {r.status_code} {_mensaje(r)}")
        try:
            return r.json() if r.content else {}
        except ValueError:
            raise ErrorIncierto(
                f"{metodo} {ruta}: {r.status_code} con cuerpo que no es JSON"
            ) from None

    def cuentas(self) -> list[dict]:
        r = self._llamar("GET", "/accounts")
        lista = r.get("data", r.get("accounts")) if isinstance(r, dict) else r
        if not isinstance(lista, list):
            raise ErrorIncierto("GET /accounts: respuesta sin lista de cuentas")
        return lista

    def resolver_cuentas(self, deseadas: list[tuple[str, str]]) -> dict[tuple[str, str], int]:
        """Id de cada cuenta pedida como (platform, nombre). Falla si alguna no está conectada."""
        todas = self.cuentas()
        por_clave = {(c.get("platform"), c.get("name")): c for c in todas}
        faltan = [d for d in deseadas if d not in por_clave]
        if faltan:
            raise ErrorLinkpost(f"Cuentas no conectadas en Linkpost: {faltan}")
        self._cuentas.update({por_clave[d]["id"]: por_clave[d] for d in deseadas})
        return {d: por_clave[d]["id"] for d in deseadas}

    def subir(self, ruta: Path) -> str:
        """Sube un fichero en dos pasos (permiso y envío de los bytes) y devuelve el id de la subida."""
        mime = mimetypes.guess_type(ruta.name)[0] or "application/octet-stream"
        datos = ruta.read_bytes()
        permiso = self._llamar(
            "POST",
            "/uploads",
            json={"filename": ruta.name, "content_type": mime, "size": len(datos)},
        )
        if isinstance(permiso, dict) and isinstance(permiso.get("data"), dict):
            permiso = permiso["data"]  # la API real envuelve la respuesta en `data`
        if (
            not isinstance(permiso, dict)
            or not isinstance(permiso.get("id"), str)
            or not isinstance(permiso.get("upload_url"), str)
        ):
            raise ErrorLinkpost(
                f"subida de {ruta.name}: Linkpost no devolvió el id ni la URL de subida"
            )
        try:
            # La URL de subida es de otro servidor: no lleva la clave.
            with httpx.Client(transport=self._transporte, timeout=120) as cliente:
                r = cliente.request(
                    permiso.get("method", "PUT"),
                    permiso["upload_url"],
                    content=datos,
                    headers=permiso.get("headers") or {"Content-Type": mime},
                )
        except httpx.HTTPError as e:
            raise ErrorLinkpost(f"subida de {ruta.name}: {type(e).__name__}") from None
        if r.status_code >= 400:
            raise ErrorLinkpost(f"subida de {ruta.name}: {r.status_code}")
        self._tipos[permiso["id"]] = mime
        return permiso["id"]

    def _formato_de_fabrica(self, adjuntos: list[str], formato: str = "reel") -> str:
        """`short` solo cuenta si hay vídeo; sin vídeo es un carrusel, y con vídeo, `short` o `reel`."""
        tipos = [self._tipos.get(a, "") for a in adjuntos]
        if not any(t.startswith("video/") for t in tipos):
            return "carrusel"
        return "short" if formato == "short" else "reel"

    def _cuerpo(
        self,
        cuenta_id: int,
        contenido: str,
        publicar_en: datetime,
        adjuntos: list[str],
        borrador: bool,
        formato_pieza: str = "reel",
        alts: list[str] | None = None,
    ) -> dict[str, Any]:
        cuenta = self._cuentas.get(cuenta_id, {"id": cuenta_id})
        red = str(cuenta.get("platform") or "")
        fabrica = self._formato_de_fabrica(adjuntos, formato_pieza)
        formato = formato_linkpost(fabrica, red, _nombres_de_formatos(cuenta.get("formats")))
        if fabrica == "carrusel" and len(adjuntos) == 1:
            es_pdf = self._tipos.get(adjuntos[0]) == "application/pdf"
            formato = "document" if es_pdf else "image"
        cuerpo: dict[str, Any] = {
            "account_id": cuenta_id,
            "format": formato,
            "title": contenido,
            "scheduled_at": publicar_en.astimezone(UTC).isoformat(timespec="seconds"),
            "timezone": self._zona,
        }
        cuerpo["upload_ids"] = adjuntos
        if alts and formato in FORMATOS_CON_ALT:
            # Un texto por foto y en el mismo orden que los ficheros; la API admite hasta 1000 caracteres.
            cuerpo["alt"] = [str(a)[:ALT_MAX] for a in alts[: len(adjuntos)]]
        if red == "tiktok":
            cuerpo["mode"] = "inbox"  # el autor termina la publicación dentro de TikTok
        if red == "youtube":
            cuerpo["privacy_level"] = "private" if borrador else "public"
        if borrador:
            cuerpo["status"] = (
                "draft"  # sin consent: no publica nada hasta que se apruebe en Linkpost
            )
        else:
            cuerpo["consent"] = True
        return cuerpo

    def crear_post(
        self,
        cuentas: list[int],
        contenido: str,
        publicar_en: datetime,
        adjuntos: list[str] | None = None,
        opciones: dict | None = None,
        borrador: bool = True,
        formato: str = "reel",
    ) -> dict:
        """Un post por cuenta (la API admite una cuenta por post), borrador por defecto.

        `publicar_en` debe llevar zona horaria. `formato` es el de la fábrica (`reel` o `short`).
        De `opciones` (las de SocialBu) solo se usa `media_alt_text`: va como `alt` (un texto por foto, en orden,
        hasta 1000 caracteres) en los posts de imagen o carrusel. La documentación de Linkpost solo describe `alt[]`
        junto a `files[]`, no con `upload_ids`; si lo ignorase, el post sale igualmente sin texto alternativo.
        `document_title` no tiene equivalente en la API (LinkedIn muestra el nombre del fichero) y se descarta.
        Si falla una cuenta tras haber creado otras, el fallo es incierto: ya hay posts creados."""
        if publicar_en.tzinfo is None:
            raise ValueError("publicar_en debe llevar zona horaria")
        if not adjuntos:
            raise ErrorLinkpost("Linkpost necesita al menos un fichero subido para crear el post")
        alts = (opciones or {}).get("media_alt_text")
        alts = [str(a) for a in alts] if isinstance(alts, list) else None
        posts: list[Any] = []
        for cuenta in cuentas:
            cuerpo = self._cuerpo(cuenta, contenido, publicar_en, adjuntos, borrador, formato, alts)
            try:
                posts.append(self._llamar("POST", "/posts", json=cuerpo))
            except ErrorLinkpost as e:
                if not posts:
                    raise
                raise ErrorIncierto(
                    f"Creados {len(posts)} de {len(cuentas)} posts antes del fallo: {e}"
                ) from None
        return {"posts": posts}

    def borrar_post(self, post_id: str, programado: bool = False) -> None:
        """Quita un borrador o un post fallido; con `programado`, cancela uno ya programado."""
        if programado:
            self._llamar("DELETE", f"/posts/{post_id}")
        else:
            self._llamar("POST", f"/posts/{post_id}/remove")
