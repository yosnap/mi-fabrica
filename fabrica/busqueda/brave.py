"""Buscador sobre la API de Brave Search."""

import time

import httpx

from fabrica.busqueda import Resultado

URL = "https://api.search.brave.com/res/v1/web/search"
PAUSA_SEGUNDOS = 1.2  # Brave limita las peticiones por segundo; se espacian las consultas
REINTENTOS_429 = 3


class BuscadorBrave:
    def __init__(
        self,
        clave: str,
        transporte: httpx.BaseTransport | None = None,
        pausa: float = PAUSA_SEGUNDOS,
    ) -> None:
        if not clave:
            raise ValueError("Falta BRAVE_API_KEY en ~/.config/mi-fabrica/env")
        self._http = httpx.Client(
            headers={"X-Subscription-Token": clave, "Accept": "application/json"},
            timeout=30,
            transport=transporte,
        )
        self._pausa = pausa
        self._ultima = 0.0

    def _get(self, params: dict) -> httpx.Response:
        for intento in range(REINTENTOS_429 + 1):
            espera = self._ultima + self._pausa - time.monotonic()
            if espera > 0:
                time.sleep(espera)
            r = self._http.get(URL, params=params)
            self._ultima = time.monotonic()
            if r.status_code != 429 or intento == REINTENTOS_429:
                return r
            time.sleep(self._pausa * (intento + 2))
        return r

    def buscar(self, consulta: str, cuantos: int = 8) -> list[Resultado]:
        # freshness=pw limita a la última semana: se buscan novedades, no artículos eternos.
        r = self._get({"q": consulta, "count": cuantos, "freshness": "pw"})
        r.raise_for_status()
        return [
            Resultado(
                titulo=x.get("title", ""),
                url=x["url"],
                resumen=x.get("description", ""),
                antiguedad=x.get("age", ""),
            )
            for x in r.json().get("web", {}).get("results", [])
        ]
