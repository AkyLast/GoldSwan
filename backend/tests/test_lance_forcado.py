import chess
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.db.models import Move
from app.services.consulta_partidas import is_forced
from tests.puzzle_support import build_app, seed_game

CHECK_THEN_ONLY_REPLY = "g1h3 b8c6 e2e3 f7f6 d1h5 g7g6".split()
TWO_REPLIES = "e2e4 d7d5 e4d5 d8d5".split()
CLASSES_MOVES = {2: {"sacrifice_value": 0}}

ONE_LEGAL_FEN = "7k/8/8/8/8/8/R7/K6r w - - 0 1"
PROMOTION_FEN = "8/P6k/8/8/8/8/8/K7 w - - 0 1"
FOUR_PROMOTIONS_FEN = "8/P6k/8/8/8/8/5qr1/7K w - - 0 1"
STALEMATE_FEN = "7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"


def detail(app, game_id):
    with TestClient(app) as client:
        return client.get(f"/api/games/{game_id}").json()


def forced_plies(data):
    return [move["ply"] for move in data["moves"] if move["forced"]]


@pytest.mark.parametrize(
    ("fen", "expected"),
    [
        (chess.STARTING_FEN, False),
        (PROMOTION_FEN, False),
        (FOUR_PROMOTIONS_FEN, False),
        (STALEMATE_FEN, False),
        ("4k3/8/8/8/8/8/4q3/4K3 w - - 0 1", True),
        ("7k/6Q1/6K1/8/8/8/8/8 b - - 0 1", False),
        ("k7/P7/8/8/8/8/6r1/r6K w - - 0 1", True),
        ("k7/1R6/8/8/8/8/8/K6R b - - 0 1", True),
    ],
    ids=["abertura", "peao_a_promover", "quatro_promocoes", "afogado", "xeque_com_uma_saida", "mate", "xeque_de_torre_com_uma_saida", "unica_saida_sem_xeque"],
)
def test_is_forced_so_com_um_lance_legal(fen, expected):
    assert is_forced(chess.Board(fen)) is expected


def test_promocao_tem_quatro_opcoes_e_nao_e_unica_jogada():
    board = chess.Board(FOUR_PROMOTIONS_FEN)
    assert board.legal_moves.count() == 4 and not is_forced(board)


def test_xeque_com_resposta_unica_marca_so_o_lance_forcado(tmp_path):
    app = build_app(tmp_path)
    game_id = seed_game(app, CHECK_THEN_ONLY_REPLY, analysis_version=2, extras={6: {"sacrifice_value": 0}})
    data = detail(app, game_id)
    assert forced_plies(data) == [6]
    assert data["moves"][5]["san"] == "g6"


def test_o_lance_forcado_mantem_a_mesma_classe_e_as_contagens(tmp_path):
    app = build_app(tmp_path)
    plain = seed_game(app, CHECK_THEN_ONLY_REPLY, uuid="a", analysis_version=2)
    data = detail(app, plain)
    assert data["moves"][5]["move_class"] == "best"
    counts = data["review"]["counts"]
    assert set(counts["user"]) == set(counts["opponent"]) == {
        "brilliant", "great", "best", "excellent", "good", "inaccuracy", "missed_opportunity", "mistake", "blunder"
    }
    assert counts["opponent"]["best"] == 3


def test_duas_jogadas_legais_nao_sao_forcadas(tmp_path):
    app = build_app(tmp_path)
    game_id = seed_game(app, TWO_REPLIES, analysis_version=2)
    assert forced_plies(detail(app, game_id)) == []


def test_partida_na_versao_1_e_sem_analise_tem_forced_falso(tmp_path):
    app = build_app(tmp_path)
    old = seed_game(app, CHECK_THEN_ONLY_REPLY, uuid="v1", analysis_version=1)
    none = seed_game(app, CHECK_THEN_ONLY_REPLY, uuid="sem", analysis=None)
    for game_id in (old, none):
        data = detail(app, game_id)
        assert len(data["moves"]) == 6
        assert all(move["forced"] is False for move in data["moves"])


def test_a_lista_de_partidas_nao_ganha_o_campo(tmp_path):
    app = build_app(tmp_path)
    seed_game(app, CHECK_THEN_ONLY_REPLY, analysis_version=2)
    with TestClient(app) as client:
        item = client.get("/api/games").json()["games"][0]
    assert "forced" not in item


def test_lance_forcado_sem_linha_em_moves_fica_com_forced_falso(tmp_path):
    app = build_app(tmp_path)
    game_id = seed_game(app, CHECK_THEN_ONLY_REPLY, analysis_version=2)
    with app.state.session_factory.begin() as session:
        session.execute(delete(Move).where(Move.game_id == game_id, Move.ply == 6))
    data = detail(app, game_id)
    assert len(data["moves"]) == 6
    assert data["moves"][5]["forced"] is False and data["moves"][4]["forced"] is False
