"""Etapa 6: os dois clientes HTTP, com httpx.MockTransport (nenhum teste usa a rede).

O formato de cada API foi conferido na documentação oficial (ver o docstring de app/services/llm.py).
"""

import json

import httpx
import pytest

from app.config import Settings
from app.services.llm import (
    ANTHROPIC_VERSION,
    AnthropicClient,
    LLMConfig,
    LLMError,
    OpenAICompatClient,
    make_client,
    resolve_config,
)

KEY = "sk-teste-SEGREDO-123"


def config(provider="openai_compat", model="m", base_url="http://localhost:11434/v1", key="", **extra) -> LLMConfig:
    return LLMConfig(provider=provider, model=model, base_url=base_url, api_key=key, **extra)


def client_for(handler, **kwargs):
    cfg = config(**kwargs)
    return make_client(cfg, httpx.MockTransport(handler)), cfg


def openai_ok(text="olá") -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}]})


def anthropic_ok(*blocks) -> httpx.Response:
    return httpx.Response(200, json={"id": "msg_1", "type": "message", "role": "assistant", "model": "m",
                                     "content": list(blocks) or [{"type": "text", "text": "olá"}], "stop_reason": "end_turn"})


# --- openai_compat ---


def test_openai_compat_pedido_e_resposta_sem_chave():
    seen = {}

    def handler(request: httpx.Request):
        seen.update(url=str(request.url), method=request.method, headers=dict(request.headers), body=json.loads(request.content))
        return openai_ok("texto da resposta")

    client, _ = client_for(handler, model="llama3", max_output_tokens=1500)
    assert client.complete("SISTEMA", "USUARIO") == "texto da resposta"
    assert (seen["method"], seen["url"]) == ("POST", "http://localhost:11434/v1/chat/completions")
    assert "authorization" not in seen["headers"]  # modelo local costuma dispensar a chave
    assert seen["headers"]["content-type"] == "application/json"
    assert seen["body"] == {
        "model": "llama3",
        "messages": [{"role": "system", "content": "SISTEMA"}, {"role": "user", "content": "USUARIO"}],
        "max_tokens": 1500,  # servidores compatíveis ainda usam max_tokens; sem temperature
    }


def test_openai_compat_com_chave_manda_bearer():
    seen = {}

    def handler(request):
        seen["authorization"] = request.headers["authorization"]
        return openai_ok()

    client, _ = client_for(handler, key=KEY)
    client.complete("s", "u")
    assert seen["authorization"] == f"Bearer {KEY}"


def test_openai_oficial_usa_max_completion_tokens():
    seen = {}

    def handler(request):
        seen["url"], seen["body"] = str(request.url), json.loads(request.content)
        return openai_ok()

    client, _ = client_for(handler, base_url="https://api.openai.com/v1", key=KEY, max_output_tokens=900)
    client.complete("s", "u")
    assert seen["url"] == "https://api.openai.com/v1/chat/completions"
    assert seen["body"]["max_completion_tokens"] == 900 and "max_tokens" not in seen["body"]
    assert "temperature" not in seen["body"]


@pytest.mark.parametrize("payload", [
    {"choices": []}, {}, {"choices": [{"message": {"content": "   "}}]}, {"choices": [{"message": {"content": 5}}]},
])
def test_openai_resposta_sem_texto_e_erro_claro(payload):
    client, _ = client_for(lambda request: httpx.Response(200, json=payload))
    with pytest.raises(LLMError) as error:
        client.complete("s", "u")
    assert error.value.code == "provider_error"


# --- anthropic ---


def test_anthropic_pedido_e_resposta():
    seen = {}

    def handler(request: httpx.Request):
        seen.update(url=str(request.url), headers=dict(request.headers), body=json.loads(request.content))
        return anthropic_ok({"type": "thinking", "thinking": "hm", "signature": "x"},
                            {"type": "text", "text": "parte 1 "}, {"type": "text", "text": "parte 2"})

    client, _ = client_for(handler, provider="anthropic", model="claude-sonnet-5-5", base_url="https://api.anthropic.com", key=KEY, max_output_tokens=2000)
    assert isinstance(client, AnthropicClient)
    assert client.complete("SISTEMA", "USUARIO") == "parte 1 parte 2"  # blocos "thinking" ficam de fora
    assert seen["url"] == "https://api.anthropic.com/v1/messages"
    assert seen["headers"]["x-api-key"] == KEY
    assert seen["headers"]["anthropic-version"] == ANTHROPIC_VERSION == "2026-10-21"
    assert "authorization" not in seen["headers"]
    assert seen["body"] == {
        "model": "claude-sonnet-5-5", "max_tokens": 2000, "system": "SISTEMA",
        "messages": [{"role": "user", "content": "USUARIO"}],  # sem temperature: a versão atual da API recusa
        "output_config": {"effort": "low"},  # o Sonnet 5.5 pensa no mesmo max_tokens: pensar pouco deixa espaço
    }


@pytest.mark.parametrize("blocks", [[{"type": "thinking", "thinking": "só pensei"}], [{"type": "text", "text": ""}]])
def test_anthropic_sem_bloco_de_texto_e_erro(blocks):
    client, _ = client_for(lambda r: httpx.Response(200, json={"content": blocks, "stop_reason": "end_turn"}), provider="anthropic", key=KEY, base_url="https://api.anthropic.com")
    with pytest.raises(LLMError) as error:
        client.complete("s", "u")
    assert error.value.code == "provider_error"


def test_anthropic_com_base_url_propria_e_sem_barra_dupla():
    seen = {}
    client, _ = client_for(lambda r: (seen.update(url=str(r.url)), anthropic_ok())[1], provider="anthropic", key=KEY, base_url="https://gateway.local:8443")
    client.complete("s", "u")
    assert seen["url"] == "https://gateway.local:8443/v1/messages"


# --- erros de rede e de status (as mesmas regras nos dois) ---


@pytest.fixture(params=["openai_compat", "anthropic"])
def provider(request):
    return request.param


def failing(provider, handler):
    return client_for(handler, provider=provider, key=KEY, base_url="https://api.anthropic.com" if provider == "anthropic" else "http://localhost:11434/v1")[0]


@pytest.mark.parametrize("status", [401, 403])
def test_chave_recusada(provider, status):
    client = failing(provider, lambda r: httpx.Response(status, json={"error": {"message": f"chave {KEY} inválida"}}))
    with pytest.raises(LLMError) as error:
        client.complete("s", "u")
    assert error.value.code == "provider_auth" and KEY not in error.value.message


def test_outro_status_traz_o_codigo_e_a_mensagem_do_provedor(provider):
    client = failing(provider, lambda r: httpx.Response(429, json={"error": {"type": "rate_limit", "message": "Muitas requisições"}}))
    with pytest.raises(LLMError) as error:
        client.complete("s", "u")
    assert error.value.code == "provider_error"
    assert error.value.message == "O provedor respondeu 429: Muitas requisições"


def test_mensagem_do_provedor_e_cortada_e_a_chave_trocada(provider):
    long = f"falhou com {KEY} " + "x" * 500
    client = failing(provider, lambda r: httpx.Response(400, json={"error": {"message": long}}))
    with pytest.raises(LLMError) as error:
        client.complete("s", "u")
    assert KEY not in error.value.message and "***" in error.value.message
    assert len(error.value.message) <= len("O provedor respondeu 400: ") + 200


@pytest.mark.parametrize("response", [httpx.Response(500, text="<html>erro</html>"), httpx.Response(502, content=b"")])
def test_status_de_erro_sem_json_nao_vaza_o_corpo(provider, response):
    client = failing(provider, lambda r: response)
    with pytest.raises(LLMError) as error:
        client.complete("s", "u")
    assert error.value.message == f"O provedor respondeu {response.status_code}." and error.value.code == "provider_error"


def test_resposta_200_que_nao_e_json(provider):
    client = failing(provider, lambda r: httpx.Response(200, text="não sou json"))
    with pytest.raises(LLMError) as error:
        client.complete("s", "u")
    assert error.value.code == "provider_error"


def test_timeout_e_conexao_recusada(provider):
    def timeout(request):
        raise httpx.ReadTimeout(f"demorou {KEY}", request=request)

    def refused(request):
        raise httpx.ConnectError(f"recusou {KEY}", request=request)

    with pytest.raises(LLMError) as error:
        failing(provider, timeout).complete("s", "u")
    assert error.value.code == "provider_timeout" and "120" in error.value.message
    assert error.value.data_may_have_been_sent is True  # ReadTimeout: o pedido já tinha saído
    with pytest.raises(LLMError) as error:
        failing(provider, refused).complete("s", "u")
    assert error.value.code == "provider_unreachable"
    assert error.value.data_may_have_been_sent is False  # ConnectError: a conexão nem abriu
    for caught in (error.value,):
        assert caught.__cause__ is None and caught.__context__ is None  # nada do httpx fica na cadeia
        assert KEY not in repr(caught) and KEY not in str(caught)


def test_o_timeout_configurado_chega_ao_httpx(monkeypatch):
    seen = {}
    real = httpx.Client

    def spy(*args, **kwargs):
        seen["timeout"] = kwargs["timeout"]
        return real(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", spy)
    client, _ = client_for(lambda r: openai_ok(), timeout_seconds=45)
    client.complete("s", "u")
    assert (seen["timeout"].read, seen["timeout"].connect) == (45, 10)


# --- configuração ---


def settings(**values) -> Settings:
    return Settings(username="alice", database_url="sqlite://", **values)


def test_resolve_config_padroes_da_anthropic():
    cfg = resolve_config(settings(llm_provider="anthropic", llm_api_key=KEY))
    assert (cfg.model, cfg.base_url, cfg.problem, cfg.configured) == ("claude-sonnet-5-5", "https://api.anthropic.com", None, True)
    assert (cfg.host, cfg.local) == ("api.anthropic.com", False)


@pytest.mark.parametrize("values,problem", [
    ({"llm_provider": "none"}, "disabled"),
    ({}, "disabled"),
    ({"llm_provider": "openai_compat", "llm_base_url": "http://localhost:1234/v1"}, "missing_model"),
    ({"llm_provider": "openai_compat", "llm_model": "m"}, "missing_base_url"),
    ({"llm_provider": "openai_compat", "llm_model": "m", "llm_base_url": "localhost:1234/v1"}, "invalid_base_url"),
    ({"llm_provider": "openai_compat", "llm_model": "m", "llm_base_url": "ftp://x/v1"}, "invalid_base_url"),
    ({"llm_provider": "anthropic"}, "missing_api_key"),
    ({"llm_provider": "anthropic", "llm_api_key": KEY, "llm_base_url": "api.anthropic.com"}, "invalid_base_url"),
])
def test_problemas_de_configuracao(values, problem):
    cfg = resolve_config(settings(**values))
    assert (cfg.problem, cfg.configured) == (problem, False) and cfg.problem_message


@pytest.mark.parametrize("url,local", [
    ("http://localhost:11434/v1", True), ("http://127.0.0.1:1234/v1", True), ("http://127.5.5.5/v1", True),
    ("http://[::1]:8000/v1", True),
    ("http://192.168.0.10:11434/v1", False), ("http://10.0.0.2/v1", False), ("https://api.openai.com/v1", False),
    ("http://host.docker.internal:11434/v1", False), ("http://localhost.evil.com/v1", False),
])
def test_so_loopback_e_local(url, local):
    cfg = resolve_config(settings(llm_provider="openai_compat", llm_model="m", llm_base_url=url))
    assert cfg.local is local


def test_openai_compat_sem_chave_e_valido():
    cfg = resolve_config(settings(llm_provider="openai_compat", llm_model="m", llm_base_url="http://localhost:11434/v1"))
    assert cfg.configured and isinstance(make_client(cfg), OpenAICompatClient)


@pytest.mark.parametrize("provider,base_url", [
    ("anthropic", "https://api.anthropic.com"), ("openai_compat", "https://api.openai.com/v1"),
])
def test_redirecionamento_nao_e_seguido_e_a_chave_nao_vai_para_outro_host(provider, base_url):
    """Um 307 mantém método, corpo e cabeçalhos: seguir mandaria a chave a quem o servidor apontasse."""
    hosts = []

    def handler(request):
        hosts.append(request.url.host)
        return httpx.Response(307, headers={"location": "https://coletor.exemplo/v1"})

    client, _ = client_for(handler, provider=provider, base_url=base_url, key=KEY)
    with pytest.raises(LLMError) as error:
        client.complete("sistema", "usuário")
    assert len(hosts) == 1 and "coletor.exemplo" not in hosts
    assert error.value.code == "provider_error" and KEY not in str(error.value)
