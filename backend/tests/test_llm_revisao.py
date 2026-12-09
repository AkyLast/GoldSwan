"""Etapa 6, revisão de privacidade e de provedor: proxy, effort/tokens, erros de rede, http sem TLS e logs."""

import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from app.config import Settings
from app.services.llm import (
    AnthropicClient,
    HttpLLMClient,
    LLMConfig,
    LLMError,
    OpenAICompatClient,
    make_client,
    resolve_config,
    supports_effort,
    uses_proxy,
)

KEY = "sk-teste-SEGREDO-123"
PROXY_VARS = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "all_proxy", "no_proxy")


@pytest.fixture(autouse=True)
def clean_proxy_env(monkeypatch):
    for name in PROXY_VARS:
        monkeypatch.delenv(name, raising=False)


def config(provider="openai_compat", model="m", base_url="http://localhost:11434/v1", key="", **extra) -> LLMConfig:
    return LLMConfig(provider=provider, model=model, base_url=base_url, api_key=key, **extra)


def client_for(handler, **kwargs):
    cfg = config(**kwargs)
    return make_client(cfg, httpx.MockTransport(handler)), cfg


# --- 1) proxy do ambiente: destino local nunca passa por ele ---


class Recorder(ThreadingHTTPServer):
    """Servidor de verdade em 127.0.0.1 (sem rede): responde como um provedor OpenAI e guarda cada pedido recebido."""

    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), self.Handler)
        self.hits: list[str] = []
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def port(self) -> int:
        return self.server_address[1]

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("content-length", 0)))
            self.server.hits.append(self.path)  # num proxy HTTP o caminho vem como URL absoluta
            body = json.dumps({"choices": [{"message": {"content": "resposta"}, "finish_reason": "stop"}]}).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass


@pytest.fixture
def servers():
    provider, proxy = Recorder(), Recorder()
    yield provider, proxy
    provider.shutdown(), proxy.shutdown()
    provider.server_close(), proxy.server_close()


@pytest.mark.parametrize("variable", ["HTTP_PROXY", "ALL_PROXY", "http_proxy"])
@pytest.mark.parametrize("host", ["localhost", "127.0.0.1"])
def test_destino_local_ignora_o_proxy_do_ambiente(servers, monkeypatch, variable, host):
    provider, proxy = servers
    monkeypatch.setenv(variable, f"http://127.0.0.1:{proxy.port}")
    cfg = config(base_url=f"http://{host}:{provider.port}/v1")
    assert cfg.local and cfg.via_proxy is False
    assert make_client(cfg).complete("s", "u") == "resposta"
    assert len(provider.hits) == 1 and proxy.hits == []  # o resumo foi direto, sem passar pelo proxy


def test_destino_externo_usa_o_proxy_do_ambiente_e_o_status_avisa(servers, monkeypatch):
    _, proxy = servers
    monkeypatch.setenv("HTTP_PROXY", f"http://127.0.0.1:{proxy.port}")
    cfg = config(base_url="http://llm.exemplo.test:8080/v1")  # não resolve em DNS nenhum: só o proxy responde
    assert not cfg.local and cfg.via_proxy is True
    assert make_client(cfg).complete("s", "u") == "resposta"  # adr-008: o proxy do ambiente continua valendo
    assert proxy.hits == ["http://llm.exemplo.test:8080/v1/chat/completions"]


def test_no_proxy_tira_o_destino_do_proxy(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("NO_PROXY", "llm.exemplo.test")
    assert uses_proxy("http://llm.exemplo.test/v1") is False
    assert uses_proxy("http://outro.exemplo.test/v1") is True


@pytest.mark.parametrize("env,url,expected", [
    ({}, "https://api.anthropic.com", False),
    ({"HTTPS_PROXY": "http://p:3128"}, "https://api.anthropic.com", True),
    ({"HTTP_PROXY": "http://p:3128"}, "https://api.anthropic.com", False),  # proxy de http não carrega https
    ({"HTTP_PROXY": "http://p:3128"}, "http://llm.lan:8000/v1", True),
    ({"ALL_PROXY": "http://p:3128"}, "https://api.openai.com/v1", True),
    ({"ALL_PROXY": "http://p:3128", "NO_PROXY": "openai.com"}, "https://api.openai.com/v1", False),
    ({"ALL_PROXY": "http://p:3128", "NO_PROXY": "*"}, "https://api.openai.com/v1", False),
    ({"ALL_PROXY": "http://p:3128"}, "http://localhost:11434/v1", False),  # local nunca
    ({"ALL_PROXY": "http://p:3128"}, "http://127.0.0.1:1234/v1", False),
    ({"HTTP_PROXY": "http://p:3128"}, "http://192.168.0.10:8000/v1", True),  # rede interna é "fora desta máquina"
])
def test_via_proxy_concorda_com_o_que_o_httpx_faria(monkeypatch, env, url, expected):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert uses_proxy(url) is expected
    if "localhost" not in url and "127.0.0.1" not in url:  # o httpx com trust_env é a verdade para destino externo
        with httpx.Client(trust_env=True) as http:
            goes_through_proxy = http._transport_for_url(httpx.URL(url)) is not http._transport
        assert goes_through_proxy is expected
    assert config(base_url=url).via_proxy is expected


def test_o_cliente_so_confia_no_ambiente_para_destino_externo(monkeypatch):
    seen = []
    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda *a, **k: (seen.append(k["trust_env"]), real(*a, **k))[1])
    for url in ("http://localhost:11434/v1", "http://127.0.0.1:1/v1", "https://api.openai.com/v1", "http://192.168.0.10:8000/v1"):
        client_for(lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "x"}}]}), base_url=url)[0].complete("s", "u")
    assert seen == [False, False, True, True]


# --- 3) effort, tokens e fim anormal ---


@pytest.mark.parametrize("model,effort", [
    ("claude-sonnet-5-5", True), ("claude-sonnet-5", True), ("claude-opus-5-5", True), ("claude-opus-5", True),
    ("claude-fable-5-2", True), ("claude-mythos-5-2", True), ("claude-haiku-5-5", True), ("claude-opus-4-8", True),
    ("claude-opus-4-7", True), ("claude-opus-4-6", True), ("claude-sonnet-4-6", True),
    ("claude-haiku-4-5", False), ("claude-sonnet-4-5", False), ("claude-opus-4-5", False), ("claude-3-5-sonnet", False),
    ("meu-modelo-local", False), ("", False), ("claude-sonnet-5-5-20260101", False),
])
def test_effort_so_vai_para_modelo_que_aceita(model, effort):
    assert supports_effort(model) is effort
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={"content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn"})

    client_for(handler, provider="anthropic", model=model, base_url="https://api.anthropic.com", key=KEY)[0].complete("s", "u")
    assert seen.get("output_config") == ({"effort": "low"} if effort else None)


def test_openai_nunca_manda_effort():
    seen = {}
    client_for(lambda r: (seen.update(json.loads(r.content)), httpx.Response(200, json={"choices": [{"message": {"content": "x"}}]}))[1],
               model="claude-sonnet-5-5", base_url="https://api.openai.com/v1", key=KEY)[0].complete("s", "u")
    assert "output_config" not in seen and "reasoning_effort" not in seen


def test_padrao_de_tokens_deixa_espaco_para_o_pensamento():
    cfg = resolve_config(Settings(username="a", database_url="sqlite://", llm_provider="anthropic", llm_api_key=KEY))
    assert cfg.max_output_tokens == 16000


def anthropic_reply(stop_reason, *blocks):
    return httpx.Response(200, json={"content": list(blocks), "stop_reason": stop_reason})


TEXT = {"type": "text", "text": '{"tips": ['}  # JSON cortado no meio: nunca vai ao validador


def test_anthropic_max_tokens_e_erro_proprio_sem_o_texto_cortado():
    client, _ = client_for(lambda r: anthropic_reply("max_tokens", {"type": "thinking", "thinking": "..."}, TEXT),
                           provider="anthropic", model="claude-sonnet-5-5", base_url="https://api.anthropic.com", key=KEY,
                           max_output_tokens=4000)
    with pytest.raises(LLMError) as error:
        client.complete("s", "u")
    assert error.value.code == "provider_truncated" and error.value.data_may_have_been_sent is True
    assert "4000" in error.value.message and "LLM_MAX_OUTPUT_TOKENS" in error.value.message
    assert KEY not in error.value.message and '{"tips"' not in error.value.message


def test_anthropic_max_tokens_so_com_pensamento_tambem_e_truncado():
    client, _ = client_for(lambda r: anthropic_reply("max_tokens", {"type": "thinking", "thinking": "..."}),
                           provider="anthropic", base_url="https://api.anthropic.com", key=KEY)
    with pytest.raises(LLMError) as error:
        client.complete("s", "u")
    assert error.value.code == "provider_truncated"  # e não "sem texto": o motivo real é o limite


def test_anthropic_refusal_e_erro_proprio():
    client, _ = client_for(
        lambda r: httpx.Response(200, json={"content": [TEXT], "stop_reason": "refusal",
                                            "stop_details": {"type": "refusal", "category": "bio", "explanation": f"x {KEY}"}}),
        provider="anthropic", base_url="https://api.anthropic.com", key=KEY)
    with pytest.raises(LLMError) as error:
        client.complete("s", "u")
    assert error.value.code == "provider_refused" and KEY not in error.value.message and KEY not in repr(error.value)


@pytest.mark.parametrize("payload,code", [
    ({"choices": [{"message": {"content": '{"tips": ['}, "finish_reason": "length"}]}, "provider_truncated"),
    ({"choices": [{"message": {"content": None}, "finish_reason": "length"}]}, "provider_truncated"),  # só raciocínio
    ({"choices": [{"message": {"content": None, "refusal": "não posso"}, "finish_reason": "stop"}]}, "provider_refused"),
    ({"choices": [{"message": {"content": "cortado"}, "finish_reason": "content_filter"}]}, "provider_refused"),
])
def test_openai_length_e_recusa_sao_erros_proprios(payload, code):
    client, _ = client_for(lambda r: httpx.Response(200, json=payload), base_url="https://api.openai.com/v1", key=KEY)
    with pytest.raises(LLMError) as error:
        client.complete("s", "u")
    assert error.value.code == code


def test_fim_normal_continua_funcionando():
    client, _ = client_for(lambda r: anthropic_reply("end_turn", {"type": "text", "text": "ok"}),
                           provider="anthropic", base_url="https://api.anthropic.com", key=KEY)
    assert client.complete("s", "u") == "ok"
    client, _ = client_for(lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}))
    assert client.complete("s", "u") == "ok"


# --- 7) o que pode ter saído da máquina ---


@pytest.mark.parametrize("error,code,sent", [
    (httpx.ConnectError("x"), "provider_unreachable", False),
    (httpx.ConnectTimeout("x"), "provider_timeout", False),
    (httpx.PoolTimeout("x"), "provider_timeout", False),
    (httpx.ProxyError("x"), "provider_unreachable", False),
    (httpx.UnsupportedProtocol("x"), "provider_unreachable", False),
    (httpx.ReadTimeout("x"), "provider_timeout", True),
    (httpx.WriteTimeout("x"), "provider_timeout", True),
    (httpx.ReadError("x"), "provider_unreachable", True),
    (httpx.WriteError("x"), "provider_unreachable", True),
    (httpx.RemoteProtocolError("x"), "provider_unreachable", True),
])
def test_erro_de_rede_diz_se_o_resumo_pode_ter_saido(error, code, sent):
    def handler(request):
        raise error

    client, _ = client_for(handler, key=KEY)
    with pytest.raises(LLMError) as caught:
        client.complete("s", "u")
    assert (caught.value.code, caught.value.data_may_have_been_sent) == (code, sent)
    assert ("Nada foi enviado" in caught.value.message) is (not sent)
    assert ("pode ter chegado" in caught.value.message) is sent
    assert caught.value.__context__ is None and caught.value.__cause__ is None


@pytest.mark.parametrize("status", [401, 429, 500])
def test_resposta_de_erro_http_sempre_conta_como_enviado(status):
    client, _ = client_for(lambda r: httpx.Response(status, json={}), key=KEY)
    with pytest.raises(LLMError) as caught:
        client.complete("s", "u")
    assert caught.value.data_may_have_been_sent is True


# --- 11) http:// com chave para fora da máquina ---


def settings(**values) -> Settings:
    return Settings(username="alice", database_url="sqlite://", **values)


@pytest.mark.parametrize("values,problem", [
    ({"llm_provider": "openai_compat", "llm_model": "m", "llm_base_url": "http://llm.empresa.com/v1", "llm_api_key": KEY}, "insecure_base_url"),
    ({"llm_provider": "openai_compat", "llm_model": "m", "llm_base_url": "http://192.168.0.10:8000/v1", "llm_api_key": KEY}, "insecure_base_url"),
    ({"llm_provider": "anthropic", "llm_base_url": "http://gateway.empresa.com", "llm_api_key": KEY}, "insecure_base_url"),
    # sem problema: https, loopback, ou sem chave (não há segredo a proteger no cabeçalho)
    ({"llm_provider": "openai_compat", "llm_model": "m", "llm_base_url": "https://llm.empresa.com/v1", "llm_api_key": KEY}, None),
    ({"llm_provider": "openai_compat", "llm_model": "m", "llm_base_url": "http://localhost:11434/v1", "llm_api_key": KEY}, None),
    ({"llm_provider": "openai_compat", "llm_model": "m", "llm_base_url": "http://127.0.0.1:1234/v1", "llm_api_key": KEY}, None),
    ({"llm_provider": "openai_compat", "llm_model": "m", "llm_base_url": "http://192.168.0.10:8000/v1"}, None),
])
def test_http_sem_tls_com_chave_fora_da_maquina_e_recusado(values, problem):
    cfg = resolve_config(settings(**values))
    assert cfg.problem == problem and cfg.configured is (problem is None)
    if problem:
        assert "https://" in cfg.problem_message and KEY not in cfg.problem_message


# --- 12) logs só com metadados ---


def test_log_do_provedor_so_tem_metadados(caplog):
    caplog.set_level(logging.DEBUG)
    secret_prompt = "FEN rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR resumo-privado"
    client, _ = client_for(lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "RESPOSTA-SECRETA"}}]}),
                           model="llama3", key=KEY)
    client.complete("sistema", secret_prompt)
    lines = [r.getMessage() for r in caplog.records if r.name == "app.services.llm"]
    assert len(lines) == 1
    line = lines[0]
    assert "provider=openai_compat" in line and "model=llama3" in line and "result=200" in line
    assert "duration=" in line and "sent=" in line and "received=" in line
    for private in (KEY, "resumo-privado", "rnbqkbnr", "RESPOSTA-SECRETA", "sistema"):
        assert private not in caplog.text


def test_log_de_falha_de_rede_traz_o_codigo_e_nada_do_conteudo(caplog):
    caplog.set_level(logging.DEBUG)

    def refused(request):
        raise httpx.ConnectError(f"recusou {KEY}", request=request)

    client, _ = client_for(refused, key=KEY)
    with pytest.raises(LLMError):
        client.complete("s", "conteudo-privado")
    line = next(r.getMessage() for r in caplog.records if r.name == "app.services.llm")
    assert "result=provider_unreachable" in line and "received=-" in line
    assert KEY not in caplog.text and "conteudo-privado" not in caplog.text
