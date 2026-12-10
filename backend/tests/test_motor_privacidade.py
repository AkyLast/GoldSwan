"""Etapa 8, privacidade: nada daqui abre rede, a FEN não vai para o log e o cache não entra nas dicas."""

import logging
import socket
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.db.models import PositionEval
from app.main import create_app
from tests.dicas_support import add_game, build_tips_app, seed_basic
from tests.motor_support import E4_FEN, FIXED_NOW, FakeEngines, make_settings

APP = Path(__file__).resolve().parents[1] / "app"
FORBIDDEN = ("httpx", "requests", "urllib", "aiohttp", "socket", "http.client", "smtplib")


@pytest.mark.parametrize("module", ["services/motor_interativo.py", "services/avaliacoes.py", "api/engine.py"])
def test_modulos_do_motor_interativo_nao_importam_nada_de_rede(module):
    source = (APP / module).read_text()
    imports = [line for line in source.splitlines() if line.startswith(("import ", "from "))]
    assert not [line for line in imports if any(name in line for name in FORBIDDEN)]


def test_nenhuma_conexao_de_rede_e_tentada_durante_uma_avaliacao(tmp_path, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("tentou abrir conexão de rede")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    engines = FakeEngines()
    app = create_app(make_settings(tmp_path), interactive_engine_factory=engines)
    with TestClient(app) as client:
        assert client.get("/api/engine/eval", params={"fen": E4_FEN, "multipv": 2}).json()["status"] == "ready"
        assert client.get("/api/engine/eval", params={"fen": E4_FEN, "multipv": 2}).json()["source"] == "cache"
        assert client.get("/api/engine/status").status_code == 200
        assert client.get("/api/engine/eval", params={"fen": "lixo"}).status_code == 422


def test_a_fen_nao_aparece_em_nenhum_log(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    engines = FakeEngines()
    engines.crash_first = 2  # inclui o caminho de falha: o aviso de queda também não pode vazar a posição
    app = create_app(make_settings(tmp_path), interactive_engine_factory=engines)
    with TestClient(app) as client:
        client.get("/api/engine/eval", params={"fen": E4_FEN})  # cai duas vezes: 503
        client.get("/api/engine/eval", params={"fen": E4_FEN})
        client.get("/api/engine/eval", params={"fen": "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4"})
        client.get("/api/engine/eval", params={"fen": "rnbqkbnr/lixo"})
    assert any("avaliação: depth=14" in r.getMessage() for r in caplog.records)  # o log de consulta existe
    # (o `httpx` do TestClient também registra a URL, mas é o cliente do teste; o servidor real é coberto
    # em test_motor_log_de_acesso.py)
    for record in (r for r in caplog.records if r.name.split(".")[0] in ("app", "uvicorn")):
        text = record.getMessage() + (record.exc_text or "")
        assert "rnbqkbnr" not in text and "4P3" not in text and "KQkq" not in text and "2n2n2" not in text, text


def test_o_cache_cheio_nao_muda_o_resumo_enviado_ao_llm(tmp_path):
    app = build_tips_app(tmp_path)
    seed_basic(app)
    client = TestClient(app)
    before = client.get("/api/tips/summary").json()
    with app.state.session_factory.begin() as session:
        session.add_all(
            PositionEval(
                epd=f"posicao{i}", depth=14, rank=1, cp=i, mate=None, pv_uci="e2e4 e7e5", engine_version="Stockfish 16",
                created_at=FIXED_NOW.replace(tzinfo=None),
            )
            for i in range(50)
        )
    after = client.get("/api/tips/summary").json()
    assert before == after  # o resumo inteiro (inclusive o hash) é igual
    assert "posicao" not in str(after) and "position_evals" not in str(after)


def test_erro_do_sqlalchemy_nao_traz_os_parametros_da_consulta(tmp_path):
    """`hide_parameters=True`: o texto de um erro de banco não pode conter a posição (parâmetro da consulta)."""
    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError

    from app.db.database import create_db_engine

    engine = create_db_engine(f"sqlite:///{tmp_path / 'p.db'}")
    try:
        with engine.begin() as connection:
            with pytest.raises(OperationalError) as caught:
                connection.execute(text("INSERT INTO tabela_que_nao_existe (epd) VALUES (:epd)"), {"epd": "rnbqkbnr/SEGREDO/8"})
    finally:
        engine.dispose()
    assert "SEGREDO" not in str(caught.value) and "rnbqkbnr" not in str(caught.value)
