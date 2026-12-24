import chess
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.db.models import Move
from app.services.analise import KnownMove, recheck_sacrifices
from app.services.classes import ClassRules, MoveFacts, classify_move, has_unique_forced_mate, is_sacrifice
from app.services.classificador import Evaluation
from app.services.stockfish import PositionResult
from tests.puzzle_support import seed_game
from tests.test_completar import (
    PUZZLE_VERSION,
    QUEEN_LOST,
    RecordingEngine,
    build,
    fresh_engine as fresh_engine,
    new_columns,
    seeded_queen_game,
    wait_idle,
)
from tests.test_recalculo_sacrificio import lines_at_calls, recheck

RULES = ClassRules()
QUEEN_MOVE = chess.Move.from_uci("d1g4")


@pytest.mark.parametrize("mover", ["white", "black"])
@pytest.mark.parametrize(
    ("before_mate", "second", "expected"),
    [
        (3, Evaluation(mate=5), True),
        (3, Evaluation(mate=4), False),
        (3, Evaluation(mate=3), False),
        (3, Evaluation(mate=2), False),
        (3, Evaluation(cp=500), True),
        (3, Evaluation(cp=-900), True),
        (3, Evaluation(mate=-2), True),
        (2, Evaluation(mate=4), True),
        (1, Evaluation(mate=3), True),
        (1, Evaluation(mate=2), False),
        (3, None, False),
        (0, Evaluation(cp=100), False),
        (-3, Evaluation(cp=100), False),
    ],
)
def test_mate_unico_so_quando_o_segundo_lance_nao_mantem_um_mate_curto(mover, before_mate, second, expected):
    sign = 1 if mover == "white" else -1
    before = Evaluation(mate=before_mate * sign)
    if second is not None and second.mate is not None:
        second = Evaluation(mate=second.mate * sign)
    elif second is not None:
        second = Evaluation(cp=second.cp * sign)
    assert has_unique_forced_mate(before, second, mover) is expected


def test_sem_mate_antes_nao_ha_mate_unico():
    assert has_unique_forced_mate(Evaluation(cp=900), Evaluation(cp=100), "white") is False


def mate_facts(**overrides):
    values = dict(
        loss=0.0, chance_before=100.0, chance_after=100.0, played_best=True, sacrifice_value=5, legal_moves=20,
        sacrifice_loss=0.0, sacrifice_depth=18, forced_mate=True,
    )
    values.update(overrides)
    return MoveFacts(**values)


MATE_TABLE = [
    ("mate unico com sacrificio medido", {}, "brilliant"),
    ("o mesmo sem mate unico", {"forced_mate": False}, "best"),
    ("mate unico, mas lance de rei", {"king_move": True}, "best"),
    ("mate unico, mas um so lance legal", {"legal_moves": 1}, "best"),
    ("mate unico, mas so entregou 1", {"sacrifice_value": 1}, "best"),
    ("mate unico, mas sem sacrificio", {"sacrifice_value": 0}, "best"),
    ("mate unico, mas perda medida 3,0", {"sacrifice_loss": 3.0}, "best"),
    ("mate unico, perda medida 2,9", {"sacrifice_loss": 2.9}, "brilliant"),
    ("mate unico, mas fora das 4 linhas", {"sacrifice_loss": None}, "best"),
    ("mate unico, mas nunca medido", {"sacrifice_loss": None, "sacrifice_depth": None}, "best"),
    ("mate unico, medido a profundidade menor", {"sacrifice_depth": 12}, "best"),
    ("mate unico, chance depois abaixo de 50", {"chance_after": 49.9}, "best"),
    ("chance 100 sem mate forcado", {"forced_mate": False, "chance_before": 100.0}, "best"),
    ("chance 99 sem mate forcado", {"forced_mate": False, "chance_before": 99.0}, "best"),
    ("chance 95,1 sem mate forcado", {"forced_mate": False, "chance_before": 95.1}, "best"),
    ("chance 90,1 sem mate forcado", {"forced_mate": False, "chance_before": 90.1}, "best"),
    ("chance 90 sem mate forcado ainda vale", {"forced_mate": False, "chance_before": 90.0}, "brilliant"),
    ("captura simples sem entrega, chance 100", {"forced_mate": False, "sacrifice_value": 0}, "best"),
]


@pytest.mark.parametrize(("name", "overrides", "expected"), MATE_TABLE, ids=[row[0] for row in MATE_TABLE])
def test_classe_com_mate_forcado_unico(name, overrides, expected):
    assert classify_move(mate_facts(**overrides), RULES) == expected


def test_is_sacrifice_acompanha_o_mate_forcado_unico():
    assert is_sacrifice(mate_facts(), RULES) is True
    assert is_sacrifice(mate_facts(forced_mate=False), RULES) is False
    assert is_sacrifice(mate_facts(sacrifice_depth=None, sacrifice_loss=None), RULES) is None


def set_evals(app, game_id, before_mate=3, second_cp=300, second_mate=None, depth=None, loss=None, ply=3):
    with app.state.session_factory.begin() as session:
        session.execute(
            update(Move).where(Move.game_id == game_id, Move.ply == ply).values(
                eval_before_cp=None if before_mate else 900, eval_before_mate=before_mate,
                eval_after_cp=None if before_mate else 900, eval_after_mate=before_mate and before_mate - 1,
                eval_second_cp=second_cp, eval_second_mate=second_mate, sacrifice_value=9,
                sacrifice_depth=depth, sacrifice_loss=loss,
            )
        )


def v3_game(app, **evals):
    game_id = seed_game(
        app, QUEEN_LOST, analysis_version=3, puzzle_version=PUZZLE_VERSION, engine_version=RecordingEngine.name
    )
    set_evals(app, game_id, **evals)
    return game_id


def status_of(client):
    return client.get("/api/analysis").json()


def queen_move(client, game_id):
    return client.get(f"/api/games/{game_id}").json()["moves"][2]


def test_partida_v3_com_mate_unico_sem_medida_vira_pendente_e_a_fila_mede_so_esse_lance(tmp_path):
    fen = chess.Board()
    for uci in QUEEN_LOST[:2]:
        fen.push_uci(uci)
    RecordingEngine.lines = {fen.fen(): [QUEEN_MOVE]}
    app = build(tmp_path)
    game_id = v3_game(app)
    with TestClient(app) as client:
        assert status_of(client)["pending_sacrifice"] == 1
        assert queen_move(client, game_id)["move_class"] != "brilliant"
        status = recheck(client, app)
        assert status["progress"] == {"games_total": 1, "games_done": 1, "games_failed": 0}
        assert status["pending_sacrifice"] == 0
        move = queen_move(client, game_id)
    version, columns = new_columns(app, game_id)
    assert version == 3
    assert [column[2:] for column in columns] == [(0, None, None), (0, None, None), (9, 0.0, 18), (0, None, None)]
    assert lines_at_calls() == [("lines_at", fen.fen(), 18)]
    assert move["move_class"] == "brilliant" and move["is_sacrifice"] is True and move["win_chance_loss"] == 0.0


@pytest.mark.parametrize(
    ("name", "evals"),
    [
        ("o segundo lance tambem da mate em 4", {"second_cp": None, "second_mate": 4}),
        ("o segundo lance da o mesmo mate", {"second_cp": None, "second_mate": 3}),
        ("o segundo lance da um mate mais curto", {"second_cp": None, "second_mate": 2}),
        ("sem mate forcado, so vantagem enorme", {"before_mate": None, "second_cp": 300}),
        ("o mate e das pretas", {"before_mate": -3}),
        ("ja medido a profundidade de hoje", {"depth": 18, "loss": 1.0}),
    ],
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_contra_exemplos_nao_ficam_pendentes_e_o_motor_nem_abre(tmp_path, name, evals):
    app = build(tmp_path)
    game_id = v3_game(app, **evals)
    with TestClient(app) as client:
        assert status_of(client)["pending_sacrifice"] == 0
        status = recheck(client, app)
        assert status["progress"] == {"games_total": 0, "games_done": 0, "games_failed": 0}
        assert queen_move(client, game_id)["move_class"] != "brilliant" or evals.get("depth")
    assert RecordingEngine.calls == []


def test_o_mate_do_segundo_lance_so_vale_do_lado_de_quem_joga(tmp_path):
    app = build(tmp_path)
    v3_game(app, second_cp=None, second_mate=-2)
    with TestClient(app) as client:
        assert status_of(client)["pending_sacrifice"] == 1


def test_segunda_linha_guardada_de_um_lance_que_nao_era_o_melhor_nao_vale(tmp_path):
    app = build(tmp_path)
    game_id = v3_game(app, depth=18, loss=0.0)
    with app.state.session_factory.begin() as session:
        session.execute(update(Move).where(Move.game_id == game_id, Move.ply == 3).values(best_uci="d1e2"))
    with TestClient(app) as client:
        assert queen_move(client, game_id)["move_class"] != "brilliant"


def test_segunda_linha_de_um_lance_que_nao_era_o_melhor_nao_deixa_a_partida_pendente(tmp_path):
    app = build(tmp_path)
    game_id = v3_game(app)
    with app.state.session_factory.begin() as session:
        session.execute(update(Move).where(Move.game_id == game_id, Move.ply == 3).values(best_uci="d1e2"))
    with TestClient(app) as client:
        assert status_of(client)["pending_sacrifice"] == 0


def test_lance_medido_com_mate_unico_ja_aparece_como_brilhante_na_consulta(tmp_path):
    app = build(tmp_path)
    game_id = v3_game(app, depth=18, loss=0.0)
    with TestClient(app) as client:
        assert queen_move(client, game_id)["move_class"] == "brilliant"
        assert status_of(client)["pending_sacrifice"] == 0


def test_lance_de_rei_com_mate_unico_nao_fica_pendente(tmp_path):
    app = build(tmp_path)
    game_id = seed_game(
        app, ["e2e4", "e7e5", "e1e2"], analysis_version=3, puzzle_version=PUZZLE_VERSION, engine_version=RecordingEngine.name
    )
    set_evals(app, game_id)
    with TestClient(app) as client:
        assert status_of(client)["pending_sacrifice"] == 0


def test_completar_a_versao_1_mede_o_lance_do_mate_unico(tmp_path):
    fen = chess.Board()
    for uci in QUEEN_LOST[:2]:
        fen.push_uci(uci)
    RecordingEngine.lines = {fen.fen(): [QUEEN_MOVE]}
    RecordingEngine.second_cp = 300
    app = build(tmp_path)
    game_id = seeded_queen_game(app)
    set_evals(app, game_id, second_cp=None, depth=None)
    with TestClient(app) as client:
        client.post("/api/analysis/complete")
        wait_idle(app)
        move = queen_move(client, game_id)
    assert new_columns(app, game_id)[1][2][2:] == (9, 0.0, 18)
    assert move["move_class"] == "brilliant"


class MateEngine(RecordingEngine):
    before_mate = 3
    after_mate = 2

    def evaluate(self, board):
        self.calls.append(("evaluate", board.fen()))
        ply = len(board.move_stack)
        best = chess.Move.from_uci(QUEEN_LOST[ply]) if ply < len(QUEEN_LOST) else None
        if ply == 2 and self.before_mate is not None:
            return PositionResult(Evaluation(mate=self.before_mate), best)
        if ply == 3 and self.before_mate is not None:
            return PositionResult(Evaluation(mate=self.after_mate), best)
        return PositionResult(Evaluation(cp=900 if ply in (2, 3) else 20), best)


def full_analysis(tmp_path, engine_class):
    fen = chess.Board()
    for uci in QUEEN_LOST[:2]:
        fen.push_uci(uci)
    RecordingEngine.lines = {fen.fen(): [QUEEN_MOVE]}
    RecordingEngine.second_cp = 300
    app = build(tmp_path, engine_factory=engine_class)
    game_id = seed_game(app, QUEEN_LOST, analysis=None)
    with TestClient(app) as client:
        client.post(f"/api/games/{game_id}/analysis?mode=full")
        wait_idle(app)
        return app, game_id, queen_move(client, game_id)


def test_analise_nova_com_mate_forcado_unico_mede_e_marca_brilhante(tmp_path):
    app, game_id, move = full_analysis(tmp_path, MateEngine)
    assert new_columns(app, game_id)[1][2][2:] == (9, 0.0, 18)
    assert move["move_class"] == "brilliant" and move["win_chance_before"] == 100.0


def test_analise_nova_com_chance_100_sem_mate_nao_mede_nem_marca(tmp_path):
    class CentipawnEngine(MateEngine):
        before_mate = None

    app, game_id, move = full_analysis(tmp_path, CentipawnEngine)
    assert new_columns(app, game_id)[1][2][2:] == (9, None, None)
    assert lines_at_calls() == [] and move["move_class"] != "brilliant"


def test_analise_nova_com_o_segundo_lance_tambem_mate_curto_nao_marca(tmp_path):
    RecordingEngine.second_cp = 300

    class ShortSecond(MateEngine):
        def evaluate_moves(self, board, moves, depth):
            result = super().evaluate_moves(board, moves, depth)
            return type(result)(Evaluation(mate=4), result.pv)

    app, game_id, move = full_analysis(tmp_path, ShortSecond)
    assert new_columns(app, game_id)[1][2][2:] == (9, None, None)
    assert lines_at_calls() == [] and move["move_class"] != "brilliant"


def test_recalculo_nao_mede_de_novo_o_lance_ja_medido_e_mede_o_de_profundidade_menor(tmp_path):
    pgn = '[Event "t"]\n\n1. e4 d6 2. Qg4 *\n'
    engines = []

    def engine_for():
        engines.append(1)
        return RecordingEngine()

    mate_before, mate_after = Evaluation(mate=3), Evaluation(mate=2)
    stale = [
        KnownMove(1, "e2e4", "e2e4", Evaluation(cp=20), Evaluation(cp=20)),
        KnownMove(2, "d7d6", "d7d6", Evaluation(cp=20), Evaluation(cp=20)),
        KnownMove(3, "d1g4", "d1g4", mate_before, mate_after, Evaluation(cp=300), 1.2, 18),
    ]
    result = recheck_sacrifices(pgn, stale, engine_for, lambda: False, None, RULES)
    assert result[3].sacrifice_loss == 1.2 and result[3].sacrifice_depth == 18 and engines == []
    stale[2] = KnownMove(3, "d1g4", "d1g4", mate_before, mate_after, Evaluation(cp=300), 1.2, 12)
    board = chess.Board()
    for uci in QUEEN_LOST[:2]:
        board.push_uci(uci)
    RecordingEngine.lines = {board.fen(): [QUEEN_MOVE]}
    result = recheck_sacrifices(pgn, stale, engine_for, lambda: False, None, RULES)
    assert result[3].sacrifice_depth == 18 and result[3].sacrifice_loss is not None and len(engines) == 1
