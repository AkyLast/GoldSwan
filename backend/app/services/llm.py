"""Clientes de LLM (etapa 6): texto entra, texto sai.

O resto do app só conhece `LLMClient.complete(system, user) -> str`. O JSON das dicas é pedido no prompt
e conferido por `dicas_validacao.py`: não usamos `response_format`, `tools` nem SDKs, porque nem todo
servidor compatível com a API da OpenAI (Ollama, LM Studio, vLLM) aceita esses recursos.

Formato das duas APIs conferido na documentação oficial (ver README, "Dicas com LLM"):
- OpenAI e compatíveis: POST {base_url}/chat/completions, `Authorization: Bearer`, texto em
  `choices[0].message.content`. Na OpenAI o limite de resposta é `max_completion_tokens` (`max_tokens`
  foi descontinuado e os modelos novos o recusam); nos demais servidores continua `max_tokens`.
- Anthropic: POST {base_url}/v1/messages, `x-api-key` e `anthropic-version`, texto nos blocos
  `content[*].text`. A versão atual da API recusa `temperature`, então nenhuma das duas manda temperatura.
  Nos modelos novos o pensamento gasta o mesmo `max_tokens` da resposta: por isso o padrão é alto e pedimos
  `output_config.effort = low` (só aos modelos que aceitam; ver `supports_effort`).

A chave nunca sai daqui: não vai em `repr`, em mensagem de erro nem em log (erros do httpx são
levantados fora do `except`, para que a cadeia de exceções não carregue a requisição).
"""

import ipaddress
import json
import logging
import re
import time
import urllib.request
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlsplit

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)

ANTHROPIC_DEFAULT_MODEL = "claude-sonnet-5-5"
ANTHROPIC_DEFAULT_URL = "https://api.anthropic.com"
ANTHROPIC_VERSION = "2026-10-21"
OPENAI_HOST = "api.openai.com"
CONNECT_TIMEOUT = 10  # segundos; a espera pela resposta é LLM_TIMEOUT_SECONDS
MESSAGE_LIMIT = 200  # caracteres de uma mensagem vinda do provedor
SENT_NOTE = " O resumo pode ter chegado ao provedor."
NOT_SENT_NOTE = " Nada foi enviado."
ANTHROPIC_EFFORT = "low"  # resumir estatísticas não precisa de raciocínio longo; menos pensamento = menos tokens gastos

# Modelos Anthropic que aceitam `output_config.effort` (documentação da API): a família 5 inteira e os
# Opus 4.6/4.7/4.8 e Sonnet 4.6. Haiku 4.5, Sonnet 4.5 e anteriores RECUSAM o campo (400), e um nome que não
# conhecemos fica sem ele: pedir sem effort só custa mais tokens, pedir com ele num modelo que recusa quebra tudo.
EFFORT_MODELS = re.compile(r"^claude-(?:(?:fable|mythos|opus|sonnet|haiku)-5(?:-\d+)?|opus-4-[678]|sonnet-4-6)$")

PROBLEM_MESSAGES = {
    "disabled": "O recurso de dicas está desligado. Defina LLM_PROVIDER no .env para ligá-lo.",
    "missing_model": "Defina LLM_MODEL no .env.",
    "missing_base_url": "Defina LLM_BASE_URL no .env (ex.: http://localhost:11434/v1).",
    "invalid_base_url": "LLM_BASE_URL precisa começar com http:// ou https://.",
    "insecure_base_url": (
        "LLM_BASE_URL usa http:// (sem criptografia) com uma chave e um servidor fora desta máquina: a chave e o "
        "resumo viajariam em texto aberto. Use https:// (ou um servidor em localhost)."
    ),
    "missing_api_key": "Defina LLM_API_KEY no .env.",
}


class LLMError(Exception):
    """Falha do provedor. `code` é um dos códigos de `generation.error` do contrato.

    `data_may_have_been_sent`: False só quando a conexão nem chegou a abrir (nada saiu da máquina). Qualquer
    falha depois disso (resposta cortada, conexão que cai, erro HTTP) pode ter entregue o resumo ao provedor.
    """

    def __init__(self, code: str, message: str, data_may_have_been_sent: bool = True):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data_may_have_been_sent = data_may_have_been_sent


def is_loopback(host: str | None) -> bool:
    """`localhost`, 127.0.0.0/8 e ::1. Rede interna (192.168.x.x) é outra máquina."""
    if host is None:
        return False
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def uses_proxy(base_url: str) -> bool:
    """O httpx (com `trust_env`) mandaria este destino por um proxy do ambiente?

    Lê as mesmas variáveis que ele (`HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY` e `NO_PROXY`). Destino local nunca usa
    proxy: o cliente ignora o ambiente nesse caso. Só diz sim ou não; a URL do proxy não sai daqui.
    """
    parts = urlsplit(base_url)
    host = parts.hostname
    if host is None or is_loopback(host):
        return False
    proxies = urllib.request.getproxies()
    if not (proxies.get(parts.scheme) or proxies.get("all")):
        return False
    return not urllib.request.proxy_bypass(host)


def supports_effort(model: str) -> bool:
    return EFFORT_MODELS.fullmatch(model) is not None


@dataclass(frozen=True)
class LLMConfig:
    """Configuração já resolvida (padrões aplicados). `problem` None = pronta para usar."""

    provider: str  # none | openai_compat | anthropic
    model: str
    base_url: str
    api_key: str = field(default="", repr=False)  # nunca aparece em repr
    timeout_seconds: int = 120
    max_output_tokens: int = 16000
    problem: str | None = None

    @property
    def configured(self) -> bool:
        return self.problem is None

    @property
    def problem_message(self) -> str | None:
        return PROBLEM_MESSAGES[self.problem] if self.problem else None

    @property
    def host(self) -> str | None:
        return (urlsplit(self.base_url).hostname or None) if self.base_url else None

    @property
    def local(self) -> bool:
        """Só loopback conta como "esta máquina". Rede interna (192.168.x.x) é outra máquina."""
        return is_loopback(self.host)

    @property
    def via_proxy(self) -> bool:
        """Verdadeiro se o proxy do ambiente vai carregar a chamada (só destino externo; sem expor o proxy)."""
        return uses_proxy(self.base_url) if self.base_url else False


def resolve_config(settings: Settings) -> LLMConfig:
    provider = settings.llm_provider
    model, base_url = settings.llm_model, settings.llm_base_url
    if provider == "anthropic":
        model = model or ANTHROPIC_DEFAULT_MODEL
        base_url = base_url or ANTHROPIC_DEFAULT_URL

    problem = None
    if provider == "none":
        problem = "disabled"
    elif not model:
        problem = "missing_model"
    elif not base_url:
        problem = "missing_base_url"
    elif urlsplit(base_url).scheme not in ("http", "https") or not urlsplit(base_url).hostname:
        problem = "invalid_base_url"
    elif provider == "anthropic" and not settings.llm_api_key:
        problem = "missing_api_key"
    elif urlsplit(base_url).scheme == "http" and settings.llm_api_key and not is_loopback(urlsplit(base_url).hostname):
        problem = "insecure_base_url"

    return LLMConfig(
        provider=provider,
        model=model,
        base_url=base_url,
        api_key=settings.llm_api_key,
        timeout_seconds=settings.llm_timeout_seconds,
        max_output_tokens=settings.llm_max_output_tokens,
        problem=problem,
    )


class LLMClient(Protocol):
    provider: str
    model: str

    def complete(self, system: str, user: str) -> str:
        """Devolve o texto da resposta ou levanta `LLMError`."""
        ...


def scrub(text: str, api_key: str) -> str:
    """Troca a chave, se aparecer no texto, por ***."""
    return text.replace(api_key, "***") if api_key else text


def redact(text: str, api_key: str) -> str:
    """Mensagem do provedor para o usuário: sem a chave, numa linha só e com no máximo 200 caracteres."""
    return " ".join(scrub(text, api_key).split())[:MESSAGE_LIMIT]


class HttpLLMClient:
    """Parte comum: enviar, traduzir falhas de rede e de status. Cada provedor monta o pedido e lê a resposta."""

    provider = ""

    def __init__(self, config: LLMConfig, transport: httpx.BaseTransport | None = None):
        self._config = config
        self.model = config.model
        self._transport = transport  # só os testes passam (httpx.MockTransport)

    def __repr__(self) -> str:
        return f"<{type(self).__name__} model={self.model!r}>"

    # --- o que cada provedor define ---

    def _request(self, system: str, user: str) -> tuple[str, dict, dict]:
        raise NotImplementedError

    def _text(self, data: dict) -> str:
        raise NotImplementedError

    def _stop(self, data: dict) -> str | None:
        """"truncated" (bateu no limite de tokens), "refused" (o provedor recusou responder) ou None."""
        raise NotImplementedError

    # --- comum ---

    def complete(self, system: str, user: str) -> str:
        url, headers, body = self._request(system, user)
        timeout = httpx.Timeout(self._config.timeout_seconds, connect=CONNECT_TIMEOUT)
        failure: LLMError | None = None
        started = time.monotonic()
        sent_bytes = len(json.dumps(body).encode())
        try:
            # Destino local: `trust_env=False`, ou um HTTP_PROXY do ambiente levaria o resumo de http://localhost
            # para fora da máquina, sem confirmação. Destino externo: o proxy do ambiente vale (adr-008) e o
            # /status avisa (`via_proxy`).
            with httpx.Client(
                timeout=timeout, transport=self._transport, follow_redirects=False, trust_env=not self._config.local
            ) as http:
                response = http.post(url, headers=headers, json=body)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, httpx.ProxyError, httpx.UnsupportedProtocol) as error:
            # Nenhum byte do pedido saiu: a conexão nem abriu. (ConnectTimeout é um TimeoutException.)
            failure = self._network_failure(error, sent=False)
        except httpx.HTTPError as error:  # leitura/escrita interrompida, protocolo, tempo de resposta...
            failure = self._network_failure(error, sent=True)
        if failure:
            self._log(failure.code, started, sent_bytes)
            # Levantado FORA do `except`: assim a exceção original do httpx não fica em `__context__`.
            raise failure
        self._log(response.status_code, started, sent_bytes, len(response.content))

        if response.status_code in (401, 403):
            raise LLMError("provider_auth", "O provedor recusou a chave (LLM_API_KEY) ou o acesso.")
        if 300 <= response.status_code < 400:
            # Não seguimos redirecionamento (levaria a chave e o resumo a outro endereço). A mensagem NÃO repete o
            # destino do `Location`: ele vem do servidor e poderia carregar um segredo (token na URL).
            raise LLMError(
                "provider_error",
                f"O provedor respondeu com um redirecionamento (HTTP {response.status_code}); confira LLM_BASE_URL.",
            )
        if response.status_code >= 400:
            raise LLMError(
                "provider_error",
                f"O provedor respondeu {response.status_code}" + self._error_detail(response),
            )
        try:
            data = response.json()
            stop, text = self._stop(data), self._text(data)
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            stop, text = None, ""
        if stop == "refused":
            raise LLMError("provider_refused", "O provedor recusou responder a este pedido (filtro de segurança do modelo).")
        if stop == "truncated":
            raise LLMError(
                "provider_truncated",
                f"A resposta foi cortada pelo limite de {self._config.max_output_tokens} tokens (LLM_MAX_OUTPUT_TOKENS). "
                "Modelos que \"pensam\" gastam esse limite antes de responder: aumente-o ou troque de modelo.",
            )
        if not text.strip():
            raise LLMError("provider_error", "A resposta do provedor não trouxe texto.")
        return text

    def _log(self, outcome, started: float, sent_bytes: int, received_bytes: int | None = None) -> None:
        """Só metadados: provedor, modelo, resultado, duração e tamanhos. Nunca prompt, resumo, resposta nem chave."""
        logger.info(
            "LLM provider=%s model=%s result=%s duration=%.1fs sent=%dB received=%s",
            self.provider, self.model, outcome, time.monotonic() - started, sent_bytes,
            f"{received_bytes}B" if received_bytes is not None else "-",
        )

    def _network_failure(self, error: httpx.HTTPError, *, sent: bool) -> LLMError:
        if isinstance(error, httpx.TimeoutException):
            where = "" if sent else " (a conexão nem abriu)"
            return LLMError(
                "provider_timeout",
                f"O provedor não respondeu em {self._config.timeout_seconds} s (LLM_TIMEOUT_SECONDS){where}."
                + (SENT_NOTE if sent else NOT_SENT_NOTE),
                data_may_have_been_sent=sent,
            )
        if sent:
            return LLMError(
                "provider_unreachable",
                "A conexão com o provedor caiu depois de aberta." + SENT_NOTE,
            )
        return LLMError(
            "provider_unreachable",
            "Não foi possível conectar ao provedor de LLM." + NOT_SENT_NOTE,
            data_may_have_been_sent=False,
        )

    def _error_detail(self, response: httpx.Response) -> str:
        """": mensagem" do corpo de erro ({"error": {"message": ...}}), se houver, já redigida."""
        try:
            message = response.json()["error"]["message"]
        except (ValueError, KeyError, TypeError):
            return "."
        return f": {redact(str(message), self._config.api_key)}" if message else "."


class OpenAICompatClient(HttpLLMClient):
    """OpenAI, Ollama, LM Studio, vLLM e outros que imitam `/chat/completions`."""

    provider = "openai_compat"

    def _request(self, system: str, user: str):
        config = self._config
        headers = {"Content-Type": "application/json"}
        if config.api_key:  # modelo local costuma dispensar a chave
            headers["Authorization"] = f"Bearer {config.api_key}"
        limit = "max_completion_tokens" if config.host == OPENAI_HOST else "max_tokens"
        body = {
            "model": config.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            limit: config.max_output_tokens,
        }
        return f"{config.base_url}/chat/completions", headers, body

    def _text(self, data: dict) -> str:
        content = data["choices"][0]["message"]["content"]
        return content if isinstance(content, str) else ""  # null quando o modelo recusa

    def _stop(self, data: dict) -> str | None:
        choice = data["choices"][0]
        if choice.get("finish_reason") == "content_filter" or choice["message"].get("refusal"):
            return "refused"
        # "length": acabou o limite de tokens (nos modelos de raciocínio o pensamento também gasta dele).
        return "truncated" if choice.get("finish_reason") == "length" else None


class AnthropicClient(HttpLLMClient):
    provider = "anthropic"

    def _request(self, system: str, user: str):
        config = self._config
        headers = {
            "Content-Type": "application/json",
            "x-api-key": config.api_key,
            "anthropic-version": ANTHROPIC_VERSION,
        }
        body = {
            "model": config.model,
            "max_tokens": config.max_output_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
        if supports_effort(config.model):  # modelos antigos recusam o campo (400); os novos gastam menos pensando
            body["output_config"] = {"effort": ANTHROPIC_EFFORT}
        return f"{config.base_url}/v1/messages", headers, body

    def _text(self, data: dict) -> str:
        # A resposta é uma lista de blocos; só os de tipo "text" interessam (pode haver "thinking").
        return "".join(block.get("text", "") for block in data["content"] if block.get("type") == "text")

    def _stop(self, data: dict) -> str | None:
        # `max_tokens` conta pensamento e resposta juntos: pode vir cortada (ou sem texto) com o pensamento gasto.
        return {"refusal": "refused", "max_tokens": "truncated"}.get(data.get("stop_reason"))


def make_client(config: LLMConfig, transport: httpx.BaseTransport | None = None) -> LLMClient:
    cls = AnthropicClient if config.provider == "anthropic" else OpenAICompatClient
    return cls(config, transport)
