import logging
import socket

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.chesscom import ChessComClient
from tests.conftest import no_engine
from tests.motor_support import FakeEngines

FEN_VALIDA = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1"
FEN_INVALIDA = "r1bqkbnr/lixo"
USUARIO = "usuario-secreto"
CHAVE = "sk-ant-CHAVE-SECRETA-1234567890abcdef"
SENSITIVE = (FEN_VALIDA, FEN_INVALIDA, USUARIO, CHAVE)


def _recuse_rede(monkeypatch):
    def recuse(*args, **kwargs):
        raise AssertionError("rede real usada")

    monkeypatch.setattr(socket.socket, "connect", recuse)
    monkeypatch.setattr(socket, "create_connection", recuse)
    monkeypatch.setattr(socket, "getaddrinfo", recuse)


def _app_motor(tmp_path):
    engines = FakeEngines()
    return create_app(
        Settings(
            username=USUARIO,
            database_url=f"sqlite:///{tmp_path / 'p.db'}",
            llm_api_key=CHAVE,
        ),
        interactive_engine_factory=engines,
    )


def _sem_vazamento_em_qualquer_log(caplog):
    for record in caplog.records:
        try:
            texto = record.getMessage() + (record.exc_text or "")
        except (TypeError, ValueError):
            texto = str(record.msg) + (record.exc_text or "")
        for sensivel in SENSITIVE:
            assert sensivel not in texto, (record.name, texto)


@pytest.mark.parametrize(
    "metodo,caminho,kwargs",
    [
        ("get", "/api/engine/eval", {"params": {"fen": FEN_VALIDA, "depth": 14}}),
        ("get", "/api/engine/eval", {"params": {"fen": FEN_INVALIDA}}),
        ("get", "/api/engine/status", {}),
        ("post", "/api/analysis/deep", {"json": {"fen": FEN_VALIDA}}),
        ("get", "/api/analysis/deep/nao-existe", {}),
        ("get", "/api/games/999999", {}),
        ("get", "/api/stats/errors", {}),
        ("get", "/api/stats/worst-moves", {"params": {"limit": 5}}),
        ("get", "/api/openings/position", {"params": {"line": "e2e4 e7e5"}}),
        ("get", "/api/tips/status", {}),
        ("post", "/api/tips/generate", {"json": {}}),
        ("get", "/api/training/map", {}),
        ("get", "/api/puzzles", {}),
        ("get", "/api/repertoire", {}),
    ],
)
def test_sem_dados_sensiveis_em_log_erro_ou_url(tmp_path, caplog, monkeypatch, metodo, caminho, kwargs):
    caplog.set_level(logging.DEBUG)
    _recuse_rede(monkeypatch)
    app = _app_motor(tmp_path)
    with TestClient(app) as client:
        funcao = getattr(client, metodo)
        resposta = funcao(caminho, **kwargs)
        corpo = resposta.text
        for sensivel in SENSITIVE:
            assert sensivel not in corpo, (metodo, caminho, corpo)
    _sem_vazamento_em_qualquer_log(caplog)


def test_erro_422_fen_nao_espelha_a_fen(tmp_path, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    _recuse_rede(monkeypatch)
    app = _app_motor(tmp_path)
    with TestClient(app) as client:
        resposta = client.get("/api/engine/eval", params={"fen": FEN_INVALIDA})
        assert resposta.status_code == 422, resposta.text
        corpo = resposta.json()
        assert corpo["error"]["code"] == "invalid_fen"
        for sensivel in SENSITIVE:
            assert sensivel not in resposta.text
    _sem_vazamento_em_qualquer_log(caplog)


def _handler(codigo):
    def handler(request: httpx.Request) -> httpx.Response:
        if codigo == "timeout":
            raise httpx.ConnectTimeout("tempo esgotado")
        return httpx.Response(codigo)
    return handler


@pytest.mark.parametrize("codigo", ["404", "500", "timeout"])
def test_sync_nao_vaza_usuario_com_transporte_falso(tmp_path, caplog, monkeypatch, codigo):
    caplog.set_level(logging.DEBUG)
    _recuse_rede(monkeypatch)
    transport = httpx.MockTransport(_handler(codigo))

    def client_factory():
        return ChessComClient(transport=transport, sleep=lambda segundos: None)

    app = create_app(
        Settings(
            username=USUARIO,
            database_url=f"sqlite:///{tmp_path / 's.db'}",
            llm_api_key=CHAVE,
        ),
        client_factory=client_factory,
        interactive_engine_factory=no_engine,
    )
    with TestClient(app) as client:
        resposta = client.post("/api/sync")
        assert resposta.status_code == 202, (codigo, resposta.text)
        assert client.app.state.sync_manager.wait(timeout=60)
        estado = client.get("/api/sync")
        corpo = estado.text
        for sensivel in (USUARIO, CHAVE):
            assert sensivel not in corpo, (codigo, corpo)
    _sem_vazamento_em_qualquer_log(caplog)
