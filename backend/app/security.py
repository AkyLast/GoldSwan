"""Proteção contra páginas de OUTROS sites mexendo no app (o app não tem login, só abre em 127.0.0.1).

Dois ataques, duas verificações em TODA requisição:

1. **Navegação/requisição entre sites (CSRF)**: uma página qualquer da internet pode fazer o seu navegador
   chamar `http://127.0.0.1:8000/api/...` (uma `<img>`, um `fetch` sem ler a resposta...). O navegador marca
   essas chamadas com `Sec-Fetch-Site: cross-site` (ou `same-site`, ex.: outra porta do localhost). Só passam
   `same-origin` (o nosso front) e `none` (digitar o endereço, favorito). Sem o cabeçalho (curl, testes,
   navegador muito antigo) passa: não há como saber, e quem usa curl não é o alvo do ataque.
2. **DNS rebinding**: o site malicioso aponta o nome dele (`evil.com`) para 127.0.0.1 e, a partir daí, o
   navegador considera as chamadas "da mesma origem". Mas o cabeçalho `Host` continua `evil.com`: só aceitamos
   `localhost`, `127.0.0.1`, `[::1]` (qualquer porta) e os nomes de `API_ALLOWED_HOSTS` (quem abre o app na
   rede local, ver README).

Dentro do Docker o nginx repassa o `Host` sem a porta (`$host`) e os cabeçalhos `Sec-Fetch-*` do navegador.
O healthcheck do compose chama `http://127.0.0.1:8000/api/health` direto: `Host` local, sem `Sec-Fetch-Site`.
"""

import logging
import re
from urllib.parse import urlsplit

from starlette.exceptions import HTTPException

from app.api.errors import PAYLOAD_TOO_LARGE, error_response

logger = logging.getLogger(__name__)

# Nomes sempre aceitos. Os testes acrescentam "testserver" (o Host do TestClient) em tests/conftest.py.
LOCAL_HOSTS: tuple[str, ...] = ("localhost", "127.0.0.1", "[::1]")
ALLOWED_FETCH_SITES = frozenset({"same-origin", "none"})
FORBIDDEN_ORIGIN = ("forbidden_origin", "Requisição de outro site recusada: só o próprio app pode chamar esta API.")
MAX_BODY_BYTES = 1024 * 1024

HOST_HEADER = re.compile(r"^(\[[0-9a-f:.]+\]|[a-z0-9]([a-z0-9._-]*[a-z0-9])?\.?)(:\d{1,5})?$")
HOST_NAME = re.compile(r"^(\[[0-9a-f:.]+\]|[a-z0-9]([a-z0-9._-]*[a-z0-9])?)$")


def host_without_port(header: str) -> str | None:
    """Nome do `Host` em minúsculas, sem a porta e sem o ponto final. `None` se não parece um host."""
    text = header.strip().lower()
    match = HOST_HEADER.match(text)
    if match is None:
        return None
    return match.group(1).rstrip(".")


def parse_allowed_hosts(text: str) -> tuple[str, ...]:
    """`API_ALLOWED_HOSTS`: nomes separados por vírgula (`meupc.local, 192.168.0.10`). Só o nome: sem porta,
    sem `http://`, sem curinga. IPv6 aceita com ou sem colchetes. Levanta `ValueError` se algum for inválido."""
    names = []
    for raw in text.split(","):
        item = raw.strip().lower()
        if not item:
            continue
        if item.count(":") > 1 and not item.startswith("["):
            item = f"[{item}]"  # IPv6 sem colchetes
        if HOST_NAME.match(item) is None:
            raise ValueError(
                f"API_ALLOWED_HOSTS no .env: {raw.strip()!r} não é um nome de host válido "
                "(use só o nome ou o IP, sem porta nem http://, separados por vírgula)"
            )
        names.append(item.rstrip("."))
    return tuple(dict.fromkeys(names))


class RequestGuard:
    """Middleware ASGI puro (não mexe em corpo nem em resposta): responde 403 sem chegar na rota."""

    def __init__(self, app, extra_hosts: tuple[str, ...] = ()):
        self.app = app
        self.extra_hosts = frozenset(extra_hosts)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            refusal = self.refusal(scope["headers"])
            if refusal is not None:
                code, message = refusal
                logger.warning("Requisição recusada (%s)", code)  # nada do que veio na requisição vai ao log
                await error_response(403, code, message)(scope, receive, send)
                return
        await self.app(scope, receive, send)

    def refusal(self, headers: list[tuple[bytes, bytes]]) -> tuple[str, str] | None:
        hosts = [value for name, value in headers if name == b"host"]
        name = host_without_port(hosts[0].decode("latin-1")) if len(hosts) == 1 else None  # 0 ou 2+ Host: recusa
        if name is None or (name not in LOCAL_HOSTS and name not in self.extra_hosts):  # LOCAL_HOSTS lido a cada vez (testes)
            return (
                "forbidden_host",
                "Endereço não permitido. Para abrir o app por outro nome (rede local), ponha-o em API_ALLOWED_HOSTS no .env.",
            )
        for header, value in headers:
            if header == b"sec-fetch-site" and value.decode("latin-1").strip().lower() not in ALLOWED_FETCH_SITES:
                return FORBIDDEN_ORIGIN
        origins = [value for header, value in headers if header == b"origin"]
        if origins and (len(origins) > 1 or not self.origin_allowed(origins[0].decode("latin-1"))):
            return FORBIDDEN_ORIGIN
        return None

    def origin_allowed(self, origin: str) -> bool:
        parts = urlsplit(origin.strip())
        if parts.scheme not in ("http", "https") or not parts.netloc or parts.path or parts.query or parts.fragment:
            return False
        name = host_without_port(parts.netloc)
        return name is not None and (name in LOCAL_HOSTS or name in self.extra_hosts)


class BodyLimit:
    def __init__(self, app, max_bytes: int = MAX_BODY_BYTES):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declared = next((value for name, value in scope["headers"] if name == b"content-length"), b"")
        if declared.isdigit() and int(declared) > self.max_bytes:
            await error_response(413, *PAYLOAD_TOO_LARGE)(scope, receive, send)
            return
        received = 0

        async def limited():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise HTTPException(413)
            return message

        await self.app(scope, limited, send)
