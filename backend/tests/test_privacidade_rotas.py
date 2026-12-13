"""B-R9: nenhuma FEN, usuário ou chave em log, URL de erro ou corpo de erro,
em todas as famílias de rota. Sem rede real."""

import logging
import socket

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import no_engine

FEN_SECRETO = "r1bqkbnr/SECRETO/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
USUARIO_SECRETO = "alice-secreta"
CHAVE_SECRETA = "sk-ant-SECRETO-1234567890abcdef"
SENSITIVE = (FEN_SECRETO, USUARIO_SECRETO, CHAVE_SECRETA)


def _refuse_connect(*args, **kwargs):
    raise AssertionError("tentou abrir conexão de rede")


def _app(tmp_path, username=USUARIO_SECRETO):
    return create_app(
        Settings(username=username, database_url=f"sqlite:///{tmp_path / 'p.db'}"),
        interactive_engine_factory=no_engine,
    )


def _sem_vazamento_em_logs(caplog):
    for record in caplog.records:
        if record.name.split(".")[0] in ("app", "uvicorn"):
            texto = record.getMessage() + (record.exc_text or "")
            for sensivel in SENSITIVE:
                assert sensivel not in texto, texto


@pytest.mark.parametrize(
    "metodo,caminho,kwargs",
    [
        ("get", "/api/engine/eval", {"params": {"fen": FEN_SECRETO, "depth": 14}}),
        ("get", "/api/engine/eval", {"params": {"fen": "lixo"}}),
        ("get", "/api/engine/status", {}),
        ("post", "/api/analysis/deep", {"json": {"fen": FEN_SECRETO}}),
        ("get", "/api/analysis/deep/nao-existe", {}),
        ("get", "/api/games/999999", {}),
        ("get", "/api/stats/errors", {}),
        ("get", "/api/stats/worst-moves", {"params": {"limit": 5}}),
        ("get", "/api/openings/position", {"params": {"line": "e2e4 e7e5"}}),
        ("get", "/api/tips/status", {}),
        ("get", "/api/training/map", {}),
    ],
)
def test_sem_dados_sensiveis_em_log_erro_ou_url(tmp_path, caplog, metodo, caminho, kwargs):
    caplog.set_level(logging.DEBUG)
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(socket.socket, "connect", _refuse_connect)
    monkeypatch.setattr(socket, "create_connection", _refuse_connect)
    monkeypatch.setattr(socket, "getaddrinfo", _refuse_connect)
    try:
        app = _app(tmp_path)
        with TestClient(app) as client:
            funcao = getattr(client, metodo)
            resposta = funcao(caminho, **kwargs)
            corpo = resposta.text
            for sensivel in SENSITIVE:
                assert sensivel not in corpo, (metodo, caminho, corpo)
    finally:
        monkeypatch.undo()
    _sem_vazamento_em_logs(caplog)


def test_erro_422_fen_nao_espelha_a_fen_no_corpo(tmp_path, caplog):
    """A mensagem de FEN invalida e generica: nunca espelha a FEN do cliente."""
    caplog.set_level(logging.DEBUG)
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(socket.socket, "connect", _refuse_connect)
    monkeypatch.setattr(socket, "create_connection", _refuse_connect)
    monkeypatch.setattr(socket, "getaddrinfo", _refuse_connect)
    try:
        app = _app(tmp_path)
        with TestClient(app) as client:
            resposta = client.get("/api/engine/eval", params={"fen": FEN_SECRETO + " 99 99"})
            assert resposta.status_code == 422, resposta.text
            corpo = resposta.json()
            assert corpo["error"]["code"] == "invalid_fen"
            assert FEN_SECRETO not in resposta.text
            assert USUARIO_SECRETO not in resposta.text
            assert CHAVE_SECRETA not in resposta.text
    finally:
        monkeypatch.undo()
    _sem_vazamento_em_logs(caplog)
