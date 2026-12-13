import logging
import re
import socket
from contextlib import contextmanager

import chess
import chess.engine
import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.chesscom import ChessComClient
from app.services.classificador import Evaluation
from app.services.llm import make_client
from app.services.stockfish import EngineNotFound, PositionResult, StockfishEngine
from tests.classificacao_support import FullModeMixin
from tests.conftest import make_pgn, make_raw_game, no_engine
from tests.dicas_support import add_game, reply, tip
from tests.motor_support import MIDDLE_FEN, FakeEngines, wait_until
from tests.profunda_support import FakeDeepEngines
from tests.puzzle_support import MATE_FEN, NOW, ForbiddenLLM, make_puzzle

USUARIO = "usuario-secreto"
CHAVE = "sk-ant-CHAVE-SECRETA-1234567890abcdef"
FEN = MIDDLE_FEN
FEN_INVALIDA = FEN.replace(" w ", " x ")
QUALQUER_FEN = re.compile(r"(?:[pnbrqkPNBRQK1-8]{1,8}(?:/|%2F)){7}[pnbrqkPNBRQK1-8]{1,8}", re.I)
PARTIDA = "1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7#"


@pytest.fixture(autouse=True)
def sem_rede(monkeypatch):
    def recusar(*args, **kwargs):
        raise AssertionError("rede real usada")

    monkeypatch.setattr(socket.socket, "connect", recusar)
    monkeypatch.setattr(socket, "create_connection", recusar)
    monkeypatch.setattr(socket, "getaddrinfo", recusar)


class MotorDeLote(FullModeMixin):
    name = "FakeStockfish 1.0"

    def __init__(self, falha=None):
        self.falha = falha

    def new_game(self):
        pass

    def evaluate(self, board):
        if self.falha:
            return self.falha(board)
        return PositionResult(Evaluation(cp=20), next(iter(board.legal_moves), None))

    def close(self):
        pass


def queda_do_processo(board):
    return chess.engine.EngineTerminatedError("o processo morreu")


def erro_do_python_chess(board):
    return chess.engine.EngineError(chess.IllegalMoveError(f"illegal uci: 'e2e5' in {board.fen()}"))


class Processo:
    def __init__(self, erro):
        self.erro = erro

    def analyse(self, board, *args, **kwargs):
        raise self.erro(board)

    def quit(self):
        pass

    def close(self):
        pass


def stockfish_quebrado(erro):
    motor = StockfishEngine.__new__(StockfishEngine)
    motor._engine, motor._limit, motor._game, motor.name = Processo(erro), None, object(), "FakeStockfish 1.0"
    return motor


def montar(tmp_path, caplog, *, settings=None, chesscom=None, llm=None, **fabricas):
    transporte = httpx.MockTransport(chesscom or (lambda _: httpx.Response(404)))
    llm_client = (lambda config: make_client(config, httpx.MockTransport(llm))) if llm else (lambda _: ForbiddenLLM())
    opcoes = {"llm_provider": "anthropic", "llm_model": "claude-teste", "llm_api_key": CHAVE, **(settings or {})}
    app = create_app(
        Settings(username=USUARIO, database_url=f"sqlite:///{tmp_path / 'p.db'}", analysis_depth=8, **opcoes),
        client_factory=lambda: ChessComClient(transport=transporte, sleep=lambda _: None),
        clock=lambda: NOW,
        llm_client_factory=llm_client,
        **{
            "engine_factory": MotorDeLote,
            "puzzle_engine_factory": no_engine,
            "interactive_engine_factory": FakeEngines(),
            "deep_engine_factory": FakeDeepEngines(),
            **fabricas,
        },
    )
    caplog.set_level(logging.DEBUG, logger="app")
    return app


def semear(app, *, analysis="done"):
    partida = add_game(app, PARTIDA, color="black", result="loss", losses={6: 55.0}, username=USUARIO, analysis=analysis)
    if analysis:
        with app.state.session_factory.begin() as session:
            make_puzzle(session, partida, ply=6, fen=MATE_FEN)
    return partida


def sem_segredos(texto):
    assert USUARIO not in texto.lower()
    assert CHAVE not in texto


def conferir_resposta(resposta, status, codigo=None):
    assert resposta.status_code == status, resposta.text
    sem_segredos(resposta.text + str(resposta.headers))
    if status >= 400:
        assert resposta.json()["error"]["code"] == codigo, resposta.text
        assert not QUALQUER_FEN.search(resposta.text), resposta.text


def conferir_logs(caplog):
    formatador = logging.Formatter()
    for registro in caplog.records:
        texto = f"{registro.name}: {formatador.format(registro)}"
        sem_segredos(texto)
        assert not QUALQUER_FEN.search(texto), texto


@contextmanager
def cliente(app, caplog):
    with TestClient(app) as client:
        yield client
    conferir_logs(caplog)


LEITURAS = {
    "partidas": ("/api/games", {}, lambda c: c["total"] == 1),
    "partida": ("/api/games/{id}", {}, lambda c: any(m["fen_before"] == FEN for m in c["moves"])),
    "resumo": ("/api/stats/summary", {}, lambda c: c["total"] == 1),
    "aberturas": ("/api/stats/openings", {}, lambda c: c["openings"]),
    "erros": ("/api/stats/errors", {}, lambda c: c["overall"]["blunders"]["count"] == 1),
    "piores": ("/api/stats/worst-moves", {"limit": 5}, lambda c: c["moves"][0]["fen_before"] == MATE_FEN),
    "indice": ("/api/openings/index", {}, lambda c: c),
    "ranking": ("/api/openings/ranking", {"color": "black"}, lambda c: c),
    "posicao": ("/api/openings/position", {"color": "black", "line": "e2e4,e7e5"}, lambda c: c),
    "posicao-partidas": ("/api/openings/position/games", {"color": "black", "line": "e2e4,e7e5"}, lambda c: c["total"] == 1),
    "repertorio": ("/api/repertoire", {"color": "black"}, lambda c: c["entries"]),
    "desvios": ("/api/repertoire/deviations", {"color": "black"}, lambda c: c),
    "puzzles": ("/api/puzzles", {}, lambda c: c["total"] == 1),
    "fila": ("/api/training/queue", {}, lambda c: c),
    "mapa": ("/api/training/map", {}, lambda c: c),
    "treino": ("/api/training/stats", {}, lambda c: c),
    "dicas-estado": ("/api/tips/status", {}, lambda c: c["api_key_set"]),
    "dicas-resumo": ("/api/tips/summary", {}, lambda c: not c["empty"]),
    "dicas": ("/api/tips", {}, lambda c: c["tips"] == []),
    "dicas-lotes": ("/api/tips/batches", {}, lambda c: c["batches"] == []),
}


@pytest.mark.parametrize("nome", LEITURAS)
def test_leituras_com_dados_nao_expoem_segredos(tmp_path, caplog, nome):
    caminho, parametros, tem_dados = LEITURAS[nome]
    app = montar(tmp_path, caplog)
    partida = semear(app)
    with cliente(app, caplog) as client:
        app.state.index_manager.wait(timeout=60)
        salvo = client.put("/api/repertoire", json={"color": "black", "line": ["e2e4"], "move": "e7e5"})
        conferir_resposta(salvo, 200)
        resposta = client.get(caminho.format(id=partida), params=parametros)
        conferir_resposta(resposta, 200)
        assert tem_dados(resposta.json()), resposta.text


ERROS = {
    "partida-inexistente": ("get", "/api/games/999999", {}, 404, "game_not_found"),
    "puzzle-inexistente": ("get", "/api/puzzles/999999", {}, 404, "puzzle_not_found"),
    "fen-invalida": ("get", "/api/engine/eval", {"params": {"fen": FEN_INVALIDA}}, 422, "invalid_fen"),
    "fen-longa": ("get", "/api/engine/eval", {"params": {"fen": FEN + " " * 100}}, 422, "invalid_parameter"),
    "profundidade": ("get", "/api/engine/eval", {"params": {"fen": FEN, "depth": 99}}, 422, "invalid_parameter"),
    "outro-site": ("get", "/api/engine/eval", {"params": {"fen": FEN}, "headers": {"Origin": "http://evil.example"}}, 403, "forbidden_origin"),
    "profunda-invalida": ("post", "/api/analysis/deep", {"json": {"fen": FEN_INVALIDA}}, 422, "invalid_fen"),
    "profunda-parametro": ("post", "/api/analysis/deep", {"json": {"fen": FEN, "depth": 999}}, 422, "invalid_parameter"),
    "envio-sem-confirmacao": ("post", "/api/tips/generate", {"json": {}}, 409, "send_confirmation_required"),
    "analise-inexistente": ("post", "/api/games/999999/analysis", {}, 404, "game_not_found"),
}


@pytest.mark.parametrize("nome", ERROS)
def test_corpo_de_erro_nao_espelha_a_entrada(tmp_path, caplog, nome):
    metodo, caminho, opcoes, status, codigo = ERROS[nome]
    app = montar(tmp_path, caplog)
    semear(app)
    with cliente(app, caplog) as client:
        conferir_resposta(client.request(metodo.upper(), caminho, **opcoes), status, codigo)


@pytest.mark.parametrize(
    "falha,codigo", [(None, None), ("missing", "engine_not_found"), ("crash_always", "engine_failed")], ids=["ok", "ausente", "queda"]
)
def test_motor_interativo_nao_registra_a_fen(tmp_path, caplog, falha, codigo):
    motores = FakeEngines()
    if falha:
        setattr(motores, falha, True)
    app = montar(tmp_path, caplog, interactive_engine_factory=motores)
    with cliente(app, caplog) as client:
        resposta = client.get("/api/engine/eval", params={"fen": FEN, "wait_ms": 5000})
        if falha:
            conferir_resposta(resposta, 503, codigo)
        else:
            conferir_resposta(resposta, 200)
            assert resposta.json()["epd"] == chess.Board(FEN).epd()
        estado = client.get("/api/engine/status")
        conferir_resposta(estado, 200)
        assert not QUALQUER_FEN.search(estado.text), estado.text


@pytest.mark.parametrize(
    "falha,codigo", [(None, None), ("missing", "engine_not_found"), ("explode", "engine_failed")], ids=["ok", "ausente", "excecao"]
)
def test_analise_profunda_nao_registra_a_fen(tmp_path, caplog, falha, codigo):
    motores = FakeDeepEngines()
    if falha:
        setattr(motores, falha, True)
    app = montar(tmp_path, caplog, deep_engine_factory=motores)
    with cliente(app, caplog) as client:
        resposta = client.post("/api/analysis/deep", json={"fen": FEN})
        conferir_resposta(resposta, 200)
        endereco = f"/api/analysis/deep/{resposta.json()['id']}"
        wait_until(lambda: client.get(endereco).json()["status"] not in ("queued", "running"), 30)
        final = client.get(endereco)
        conferir_resposta(final, 200)
        erro = final.json()["error"]
        if codigo:
            assert erro["code"] == codigo, final.text
            assert not QUALQUER_FEN.search(erro["message"])
        else:
            assert erro is None and final.json()["lines"], final.text


@pytest.mark.parametrize("caminho", ["/api/analysis", "/api/games/{id}/analysis"], ids=["fila", "partida"])
def test_analise_em_lote_nao_registra_segredos(tmp_path, caplog, caminho):
    app = montar(tmp_path, caplog)
    partida = semear(app, analysis=None)
    with cliente(app, caplog) as client:
        conferir_resposta(client.post(caminho.format(id=partida)), 202)
        assert app.state.analysis_manager.wait(timeout=60)
        estado = client.get("/api/analysis")
        conferir_resposta(estado, 200)
        assert estado.json()["progress"]["games_done"] == 1, estado.text
        conferir_resposta(client.post("/api/analysis/complete"), 202)
        assert app.state.analysis_manager.wait(timeout=60)
        conferir_resposta(client.post("/api/analysis/stop"), 200)


@pytest.mark.parametrize(
    "caminho", ["/api/analysis", "/api/analysis/complete", "/api/games/{id}/analysis"], ids=["fila", "completar", "partida"]
)
def test_analise_sem_motor_nao_vaza(tmp_path, caplog, caminho):
    def ausente():
        raise EngineNotFound("sem Stockfish nos testes")

    app = montar(tmp_path, caplog, engine_factory=ausente)
    partida = semear(app, analysis=None)
    add_game(app, PARTIDA, username=USUARIO)
    with cliente(app, caplog) as client:
        conferir_resposta(client.post(caminho.format(id=partida)), 503, "engine_not_found")


FALHAS_DO_MOTOR = [
    pytest.param(queda_do_processo, id="queda"),
    pytest.param(
        erro_do_python_chess,
        id="python-chess",
        marks=pytest.mark.xfail(
            strict=True,
            raises=AssertionError,
            reason="StockfishEngine repassa o texto do python-chess, com a FEN, e ele é escrito no log",
        ),
    ),
]


@pytest.mark.parametrize("erro", FALHAS_DO_MOTOR)
def test_falha_do_motor_na_fila_nao_vaza(tmp_path, caplog, erro):
    motor = stockfish_quebrado(erro)
    app = montar(tmp_path, caplog, engine_factory=lambda: MotorDeLote(motor.evaluate))
    semear(app, analysis=None)
    with TestClient(app) as client:
        conferir_resposta(client.post("/api/analysis"), 202)
        assert app.state.analysis_manager.wait(timeout=60)
        estado = client.get("/api/analysis")
    if estado.status_code != 200 or estado.json()["progress"]["games_failed"] != 1:
        pytest.fail(f"a falha do motor não aconteceu: {estado.text}")
    conferir_resposta(estado, 200)
    conferir_logs(caplog)


@pytest.mark.parametrize("erro", FALHAS_DO_MOTOR)
def test_falha_do_motor_nos_puzzles_nao_vaza(tmp_path, caplog, erro):
    app = montar(tmp_path, caplog, puzzle_engine_factory=lambda: stockfish_quebrado(erro))
    add_game(app, PARTIDA, color="black", result="loss", losses={6: 55.0}, username=USUARIO)
    with TestClient(app) as client:
        wait_until(lambda: client.get("/api/puzzles").json()["generation"]["state"] != "running", 60)
        lista = client.get("/api/puzzles")
    if not any(registro.name == "app.services.geracao_puzzles" for registro in caplog.records):
        pytest.fail(f"a geração de puzzles não falhou: {lista.text}")
    conferir_resposta(lista, 200)
    conferir_logs(caplog)


def chesscom_falso(falha=None):
    partidas = [
        make_raw_game(uuid="boa", white=USUARIO, pgn=make_pgn(moves="1. e4 c5 1-0")),
        make_raw_game(uuid="de-outros", white="carol", black="dave"),
        {"uuid": "incompleta", "rules": "chess"},
    ]

    def responder(request):
        if falha == "timeout":
            raise httpx.ConnectTimeout("tempo esgotado", request=request)
        if isinstance(falha, int):
            return httpx.Response(falha)
        if request.url.path.endswith("/archives"):
            return httpx.Response(200, json={"archives": [f"https://api.chess.com/pub/player/{USUARIO}/games/2026/12"]})
        if falha == "mes":
            return httpx.Response(500)
        return httpx.Response(200, json={"games": partidas})

    return responder


@pytest.mark.parametrize(
    "falha,codigo",
    [
        (404, "user_not_found"),
        (500, "chesscom_unavailable"),
        (429, "rate_limited"),
        ("timeout", "chesscom_unavailable"),
        ("mes", "chesscom_unavailable"),
        (None, None),
    ],
    ids=["404", "500", "429", "timeout", "mes-falhou", "sucesso"],
)
def test_sync_nao_vaza_usuario(tmp_path, caplog, falha, codigo):
    app = montar(tmp_path, caplog, chesscom=chesscom_falso(falha))
    with cliente(app, caplog) as client:
        conferir_resposta(client.post("/api/sync"), 202)
        assert app.state.sync_manager.wait(timeout=60)
        estado = client.get("/api/sync")
        conferir_resposta(estado, 200)
        if codigo:
            assert estado.json()["error"]["code"] == codigo, estado.text
        else:
            assert estado.json()["state"] == "completed", estado.text
            assert estado.json()["progress"]["games_added"] == 1, estado.text
            assert estado.json()["progress"]["games_ignored"] == 2, estado.text


PROVEDORES = {
    "anthropic": ({"llm_provider": "anthropic"}, "x-api-key"),
    "openai": ({"llm_provider": "openai_compat", "llm_base_url": "https://llm.invalid/v1"}, "authorization"),
}


def provedor(falha, chaves_recebidas, cabecalho):
    def responder(request):
        chaves_recebidas.append(request.headers.get(cabecalho, ""))
        if falha == "timeout":
            raise httpx.ReadTimeout("tempo esgotado", request=request)
        if falha == "excecao":
            raise RuntimeError(f"falhou com {request.headers.get(cabecalho)}")
        if falha == "ok":
            texto = reply(tip())
            return httpx.Response(
                200, json={"content": [{"type": "text", "text": texto}], "choices": [{"message": {"content": texto}}]}
            )
        return httpx.Response(falha, json={"error": {"message": f"chave recusada: {CHAVE}"}})

    return responder


@pytest.mark.parametrize("nome", PROVEDORES)
@pytest.mark.parametrize(
    "falha,codigo",
    [(401, "provider_auth"), (500, "provider_error"), ("timeout", "provider_timeout"), ("excecao", "internal_error"), ("ok", None)],
    ids=["401", "500", "timeout", "excecao", "sucesso"],
)
def test_chave_do_provedor_nao_vaza(tmp_path, caplog, nome, falha, codigo):
    settings, cabecalho = PROVEDORES[nome]
    chaves_recebidas = []
    app = montar(tmp_path, caplog, settings=settings, llm=provedor(falha, chaves_recebidas, cabecalho))
    semear(app)
    with cliente(app, caplog) as client:
        conferir_resposta(client.post("/api/tips/generate", json={"confirm_send": True}), 202)
        app.state.tips_manager.wait(timeout=60)
        estado = client.get("/api/tips/status")
        conferir_resposta(estado, 200)
        assert chaves_recebidas and CHAVE in chaves_recebidas[0]
        assert estado.json()["generation"]["error"] == codigo, estado.text
        lista = client.get("/api/tips")
        conferir_resposta(lista, 200)
        assert bool(lista.json()["tips"]) == (codigo is None), lista.text
