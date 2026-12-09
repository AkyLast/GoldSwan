"""Etapa 6: a chave do provedor nunca aparece em resposta, log, banco, exceção ou repr."""

import logging
import traceback

import httpx
import pytest
from fastapi.testclient import TestClient

from app.services.llm import LLMError, make_client
from tests.dicas_support import SECRET, FakeLLM, build_tips_app, reply, seed_basic, tip


def with_real_client(app, handler):
    """Troca o cliente falso pelo de verdade, falando com um transporte simulado (sem rede)."""
    seen = []

    def wrapped(request: httpx.Request):
        seen.append(dict(request.headers))
        return handler(request)

    manager = app.state.tips_manager
    manager._client_factory = lambda config: make_client(config, httpx.MockTransport(wrapped))
    return seen


def ok(request):
    text = reply(tip())
    return httpx.Response(200, json={"content": [{"type": "text", "text": text}], "stop_reason": "end_turn"})


def raise_timeout(request):
    raise httpx.ReadTimeout(f"tempo esgotado {SECRET}", request=request)


def raise_connect(request):
    raise httpx.ConnectError(f"recusou {SECRET}", request=request)


SCENARIOS = {
    "sucesso": ok,
    "401 com a chave no corpo": lambda r: httpx.Response(401, json={"error": {"message": f"chave inválida: {SECRET}"}}),
    "429 com a chave no corpo": lambda r: httpx.Response(429, json={"error": {"message": f"limite de {SECRET}"}}),
    "500 com HTML": lambda r: httpx.Response(500, text=f"<html>{SECRET}</html>"),
    "timeout": raise_timeout,
    "conexão recusada": raise_connect,
    "200 que não é JSON": lambda r: httpx.Response(200, text=f"não sou JSON {SECRET}"),
}


def everything_visible(app, client, tmp_path, caplog) -> str:
    """Todo texto que sai do app ou fica guardado depois de uma geração."""
    parts = []
    for path in ("/api/tips/status", "/api/tips/summary", "/api/tips", "/api/tips/batches"):
        parts.append(client.get(path).text)
    manager = app.state.tips_manager
    parts += [repr(app.state.settings), repr(manager), repr(manager.config), caplog.text, str(manager.status())]
    parts += [repr(make_client(manager.config))]
    for suffix in ("", "-wal", "-shm"):
        path = tmp_path / f"test.db{suffix}"
        if path.exists():
            parts.append(path.read_bytes().decode("latin-1"))
    return "\n".join(parts)


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_a_chave_nao_vaza_em_nenhum_cenario(tmp_path, caplog, name):
    caplog.set_level(logging.DEBUG)  # pega também os logs de depuração de qualquer biblioteca
    app = build_tips_app(tmp_path)
    seed_basic(app)
    client = TestClient(app)
    sent = with_real_client(app, SCENARIOS[name])

    response = client.post("/api/tips/generate", json={"confirm_send": True})
    app.state.tips_manager.wait(10)

    assert response.status_code == 202 and SECRET not in response.text
    assert SECRET not in everything_visible(app, client, tmp_path, caplog)
    assert sent and sent[0]["x-api-key"] == SECRET  # o cenário é válido: a chave de fato foi enviada ao provedor


def test_erro_inesperado_com_a_chave_na_mensagem_nao_vaza_nem_no_log(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    app = build_tips_app(tmp_path, FakeLLM(RuntimeError(f"explodiu com {SECRET}")))
    seed_basic(app)
    client = TestClient(app)
    client.post("/api/tips/generate", json={"confirm_send": True})
    app.state.tips_manager.wait(10)
    assert client.get("/api/tips/status").json()["generation"]["error"] == "internal_error"
    assert SECRET not in everything_visible(app, client, tmp_path, caplog)
    assert "RuntimeError" in caplog.text and "***" in caplog.text  # o erro foi registrado, só sem a chave


def test_erro_do_cliente_nao_carrega_a_chave_em_nenhuma_parte_da_cadeia(tmp_path):
    app = build_tips_app(tmp_path)
    config = app.state.tips_manager.config
    for handler in (raise_timeout, raise_connect, SCENARIOS["401 com a chave no corpo"], SCENARIOS["500 com HTML"]):
        client = make_client(config, httpx.MockTransport(handler))
        with pytest.raises(LLMError) as error:
            client.complete("sistema", "usuário")
        chain, current = [], error.value
        while current is not None:  # __cause__ e __context__ de toda a cadeia
            chain.append(current)
            current = current.__cause__ or current.__context__
        text = "".join("".join(traceback.format_exception(e)) + repr(e) + str(e) for e in chain)
        assert SECRET not in text and len(chain) == 1


def test_configuracao_nao_imprime_a_chave(tmp_path):
    app = build_tips_app(tmp_path)
    config = app.state.tips_manager.config
    assert config.api_key == SECRET  # ela existe em memória...
    for shown in (repr(app.state.settings), repr(config), str(config), repr(make_client(config))):
        assert SECRET not in shown  # ...mas não aparece em repr nem em str
    assert "api_key" not in repr(app.state.settings)
