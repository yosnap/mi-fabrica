"""Reddit por sus listados públicos en JSON, sin clave. Reddit bloquea a veces las peticiones
automáticas: ese caso se informa como ErrorFuente y la vigilancia sigue con las demás fuentes.
"""

from datetime import UTC, datetime

import httpx

from fabrica.vigilancia.modelos import Candidato, ErrorFuente, Pieza, parseo_seguro

BASE = "https://www.reddit.com"
USER_AGENT = "mi-fabrica/0.9 (vigilancia de nicho propia)"
PUBLICACIONES_POR_SUB = 15


class Reddit:
    def __init__(self, http: httpx.Client | None = None) -> None:
        self._http = http or httpx.Client(
            timeout=30, headers={"User-Agent": USER_AGENT}, follow_redirects=True
        )

    def _get(self, ruta: str, **params: str | int) -> dict:
        try:
            r = self._http.get(f"{BASE}/{ruta}", params={**params, "raw_json": 1})
        except httpx.HTTPError as e:
            raise ErrorFuente(f"reddit {ruta}: {type(e).__name__}") from None
        if r.status_code != 200:
            raise ErrorFuente(f"reddit {ruta}: HTTP {r.status_code}")
        try:
            return r.json()
        except ValueError:
            raise ErrorFuente(f"reddit {ruta}: la respuesta no es JSON") from None

    @parseo_seguro
    def buscar_subreddits(self, consulta: str, maximo: int = 8) -> list[Candidato]:
        datos = self._get("subreddits/search.json", q=consulta, limit=maximo)
        return [
            Candidato(
                plataforma="reddit",
                identificador=d["display_name"].lower(),
                nombre=f"r/{d['display_name']}",
                url=f"{BASE}/r/{d['display_name']}/",
                descripcion=(d.get("public_description") or d.get("title") or "")[:300],
                seguidores=d.get("subscribers"),
            )
            for d in (c["data"] for c in datos.get("data", {}).get("children", []))
            if not d.get("over18")
        ]

    @parseo_seguro
    def piezas_recientes(self, subreddit: str, maximo: int = PUBLICACIONES_POR_SUB) -> list[Pieza]:
        """Lo más votado de la semana en el subreddit."""
        datos = self._get(f"r/{subreddit}/top.json", t="week", limit=maximo)
        return [
            Pieza(
                plataforma="reddit",
                id_externo=d["id"],
                url=f"{BASE}{d['permalink']}",
                titulo=d["title"],
                publicado=datetime.fromtimestamp(d["created_utc"], UTC),
                vistas=None,  # Reddit no publica las visitas de cada publicación
                likes=d.get("score"),
                comentarios=d.get("num_comments"),
            )
            for d in (c["data"] for c in datos.get("data", {}).get("children", []))
        ]
