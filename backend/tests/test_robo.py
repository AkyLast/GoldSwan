import chess
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.models import PositionEval
from app.services.classificador import Evaluation, win_chance
from app.services.robo import GameOver, IllegalGame, NotBotTurn, choose_move, replay_game, strength_of
from app.services.stockfish import StockfishEngine, StopFlag
from tests.motor_support import FakeEngines
from tests.puzzle_support import build_app
from tests.test_stockfish_real import STOCKFISH_BIN

FOOLS_MATE = ["f2f3", "e7e5", "g2g4", "d8h4"]


def test_lances_vez_e_fim_de_jogo():
    assert replay_game(chess.Board(), ["e2e4"], "black").turn == chess.BLACK
    for moves in (["e2e5"], ["0000"], ["xx"]):
        with pytest.raises(IllegalGame):
            replay_game(chess.Board(), moves, "black")
    with pytest.raises(NotBotTurn):
        replay_game(chess.Board(), [], "black")
    with pytest.raises(GameOver):
        replay_game(chess.Board(), FOOLS_MATE, "white")
    with pytest.raises(GameOver):
        replay_game(chess.Board(), ["g1f3", "g8f6", "f3g1", "f6g8"] * 2, "white")


def test_forca_cresce_com_o_nivel():
    low, high = strength_of(400), strength_of(1319)
    assert low.depth < high.depth and low.lines > high.lines
    assert low.temperature > high.temperature and low.miss > high.miss
    assert strength_of(600).temperature < low.temperature


def test_rota_do_robo_reproduz_com_semente_e_nao_grava(tmp_path):
    app = build_app(tmp_path, bot_engine_factory=FakeEngines())
    body = {"moves": ["e2e4"], "level": 500, "color": "black", "seed": 7}
    with TestClient(app) as client:
        first = client.post("/api/bot/move", json=body)
        second = client.post("/api/bot/move", json=body)
        errors = [
            client.post("/api/bot/move", json=body | change).json()["error"]["code"]
            for change in ({"level": 399}, {"level": "x"}, {"color": "white"}, {"moves": ["e2e5"]}, {"start_fen": "x"})
        ]
        with app.state.session_factory() as session:
            saved = session.scalar(select(func.count()).select_from(PositionEval))

    assert first.status_code == 200 and first.json()["uci"] == second.json()["uci"]
    assert chess.Move.from_uci(first.json()["uci"]) in replay_game(chess.Board(), ["e2e4"], "black").legal_moves
    assert errors == [
        "bot_level_invalid", "bot_level_invalid", "not_bot_turn", "invalid_position", "invalid_position",
    ]
    assert saved == 0


class MuteEngine:
    def search(self, *args, **kwargs):
        return []

    def close(self):
        pass


@pytest.mark.parametrize("level", ["max", 500])
def test_motor_sem_linha_vira_503_e_booleano_nao_e_nivel(tmp_path, level):
    app = build_app(tmp_path, bot_engine_factory=MuteEngine)
    body = {"moves": [], "level": level, "color": "white"}
    with TestClient(app) as client:
        mute = client.post("/api/bot/move", json=body)
        boolean = client.post("/api/bot/move", json=body | {"level": True})

    assert (mute.status_code, mute.json()["error"]["code"]) == (503, "engine_failed")
    assert (boolean.status_code, boolean.json()["error"]["code"]) == (422, "invalid_parameter")


@pytest.mark.skipif(STOCKFISH_BIN is None, reason="Stockfish não instalado")
def test_nivel_400_perde_mais_que_a_forca_maxima():
    engine = StockfishEngine(STOCKFISH_BIN, 10)
    lines = ["e2e4 e7e5 g1f3 b8c6 f1c4 g8f6", "d2d4 d7d5 c2c4 e7e6 b1c3 g8f6", "e2e4 c7c5 g1f3 d7d6 d2d4 c5d4"]
    lost = {400: 0.0, "max": 0.0}
    try:
        for text in lines:
            board = chess.Board()
            for uci in text.split():
                board.push_uci(uci)
            best = engine.search(board, 12, 1, 5.0, StopFlag())[0].evaluation
            for level in lost:
                for seed in range(4):
                    move = choose_move(engine, board, level, seed)
                    assert move in board.legal_moves
                    after = board.copy()
                    after.push(move)
                    reply = engine.search(after, 12, 1, 5.0, StopFlag())
                    value = reply[0].evaluation if reply else Evaluation(mate=0)
                    lost[level] += win_chance(best, "white") - win_chance(value, "white")
        assert engine.play_limited(chess.Board(), 1500, 0.1) in chess.Board().legal_moves
    finally:
        engine.close()
    assert lost[400] > lost["max"]
