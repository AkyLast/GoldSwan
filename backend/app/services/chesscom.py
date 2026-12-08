"""Cliente da API pública do Chess.com.

As requisições são feitas uma de cada vez (a API limita acessos em paralelo).
"""

import time
from collections.abc import Callable
from urllib.parse import quote

import httpx

BASE_URL = "https://api.chess.com/pub"
USER_AGENT = "GoldFish-ChessTrainer/0.1"  # genérico: sem dados pessoais
RETRY_WAITS = (5, 15, 45)  # segundos de espera após cada resposta 429
MAX_WAIT = 120


class ChessComError(Exception):
    pass


class UserNotFound(ChessComError):
    pass


class RateLimited(ChessComError):
    pass


class ChessComUnavailable(ChessComError):
    pass


class BadResponse(ChessComUnavailable):
    """O servidor respondeu, mas com erro HTTP ou conteúdo inválido para aquele endereço."""


class ChessComClient:
    def __init__(
        self,
        transport: httpx.BaseTransport | None = None,  # testes passam httpx.MockTransport
        sleep: Callable[[float], None] = time.sleep,  # testes passam uma função que não espera
    ):
        self._sleep = sleep
        self._http = httpx.Client(
            base_url=BASE_URL,
            headers={"User-Agent": USER_AGENT},
            timeout=30,
            follow_redirects=True,
            transport=transport,
        )

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self._http.close()

    def list_months(self, username: str) -> list[str]:
        """Meses em que há partidas, como "AAAA-MM", do mais antigo ao mais novo."""
        response = self._get(f"/player/{self._path(username)}/games/archives")
        if response.status_code == 404:
            raise UserNotFound(username)
        urls = self._read_list(response, "archives")
        # Cada item é uma URL terminada em .../games/AAAA/MM
        return sorted("-".join(url.rstrip("/").split("/")[-2:]) for url in urls)

    def get_month_games(self, username: str, month: str) -> list[dict]:
        year, number = month.split("-")
        response = self._get(f"/player/{self._path(username)}/games/{year}/{number}")
        return self._read_list(response, "games")

    @staticmethod
    def _path(username: str) -> str:
        return quote(username.lower(), safe="")

    def _get(self, path: str) -> httpx.Response:
        """GET que espera e tenta de novo quando recebe 429 (limite de requisições)."""
        for wait in (*RETRY_WAITS, None):
            try:
                response = self._http.get(path)
            except httpx.HTTPError as error:
                raise ChessComUnavailable(str(error)) from error

            if response.status_code != 429:
                return response
            if wait is not None:
                self._sleep(self._retry_after(response, default=wait))
        raise RateLimited(path)

    @staticmethod
    def _retry_after(response: httpx.Response, default: int) -> int:
        header = response.headers.get("Retry-After", "")
        return min(int(header), MAX_WAIT) if header.isdigit() else default

    @staticmethod
    def _read_list(response: httpx.Response, key: str) -> list:
        if response.status_code != 200:
            raise BadResponse(f"HTTP {response.status_code}")
        try:
            items = response.json()[key]
        except (ValueError, KeyError, TypeError) as error:
            raise BadResponse("resposta inesperada") from error
        if not isinstance(items, list):
            raise BadResponse("resposta inesperada")
        return items
