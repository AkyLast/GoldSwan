from datetime import datetime

import chess
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.db.models import Game, GameAnalysis, Move
from app.services.chave_classes import accuracy_key
from app.services.classificador import Evaluation, game_phase
from app.services.comparacao import StandingCache, fingerprint
from app.services.consulta_partidas import build_moves
from app.services.revisao import (
    annotate,
    better_than,
    grade_of,
    headline,
    highlights,
    mean_losses,
)
from app.services.temas import detect_theme
from tests.dicas_support import add_game
from tests.puzzle_support import MutableClock, build_app

QUIET = "4k3/8/8/8/8/8/8/R3K3 w - - 0 1"
BACK_RANK = "6k1/5ppp/8/8/8/8/8/R3K3 w - - 0 1"
LADDER = "7k/8/8/8/8/8/R7/1R2K3 w - - 0 1"
BISHOP = "4k3/8/8/3b4/8/8/8/3RK3 w - - 0 1"


def played(fen, ucis, facts=None, color="white"):
    facts = facts or {}
    board = chess.Board(fen)
    pgn = f'[Event "x"]\n[SetUp "1"]\n[FEN "{fen}"]\n\n{board.variation_san([chess.Move.from_uci(u) for u in ucis])} *'
    analyzed = {}
    for ply, uci in enumerate(ucis, start=1):
        move = chess.Move.from_uci(uci)
        values = {"best": uci, "loss": 0.0, "mate": None, "sacrifice": None, **facts.get(ply, {})}
        best = chess.Move.from_uci(values["best"]) if values["best"] else None
        analyzed[ply] = Move(
            ply=ply, move_number=board.fullmove_number, color="white" if board.turn else "black",
            san=board.san(move), uci=uci, fen_before=board.fen(), phase=game_phase(board),
            best_uci=values["best"], best_san=board.san(best) if best else None,
            eval_before_cp=None if values["mate"] is not None else 0, eval_before_mate=values["mate"],
            eval_after_cp=0, win_chance_loss=values["loss"], sacrifice_value=values["sacrifice"],
        )
        board.push(move)
    boards = []
    moves = build_moves(Game(color=color, pgn=pgn), analyzed, 2, boards=boards)
    annotate(moves, boards, analyzed, 0)
    return moves, boards, analyzed


def kinds(fen, ucis, facts=None, color="white"):
    return [(item.ply, item.kind) for item in highlights(*played(fen, ucis, facts, color))]


@pytest.mark.parametrize(
    "fen,uci,facts,kind",
    [
        (BACK_RANK, "a1a8", {"mate": 1}, "mate"),
        ("r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1", "d5c7", {}, "fork"),
        ("q3k3/8/8/8/8/8/8/4K2R w - - 0 1", "h1h8", {}, "skewer"),
        ("4k3/3n4/8/8/8/8/8/3BK3 w - - 0 1", "d1a4", {}, "pin"),
        (BISHOP, "d1d5", {}, "hanging"),
        (QUIET, "a1a7", {}, "rook_seventh"),
        ("4k3/8/8/8/8/8/8/3QK3 w - - 0 1", "d1d4", {"sacrifice": 9}, "queen_sacrifice"),
    ],
)
def test_cada_tipo_de_destaque(fen, uci, facts, kind):
    assert kinds(fen, [uci], {1: facts}) == [(1, kind)]


@pytest.mark.parametrize(
    "fen,uci,facts",
    [
        (QUIET, "a1a2", {}),
        ("4k3/8/8/8/8/8/8/3QK3 w - - 0 1", "d1d4", {"sacrifice": 5}),
        (QUIET, "a1a7", {"best": "a1a2"}),
        (QUIET, "a1a7", {"loss": 2.0}),
        ("4k3/8/8/3q4/8/8/8/3RK3 w - - 0 1", "d1d5", {}),
    ],
    ids=["sem tema", "sacrificio pequeno", "nao e o melhor", "perdeu chance", "captura obvia"],
)
def test_lance_que_nao_e_destaque(fen, uci, facts):
    assert kinds(fen, [uci], {1: facts}) == []


def test_recaptura_nao_e_destaque_e_lance_do_adversario_nao_entra():
    fen = "4k3/8/2p5/3b4/8/8/8/3RK3 w - - 0 1"
    assert kinds(fen, ["d1d5", "c6d5"], color="black") == []
    assert kinds(QUIET, ["a1a7"], color="black") == []


THREAT = "r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3"
MATE_IN_ONE_FOR_BLACK = "6k1/8/8/8/8/8/r4PPP/6K1 b - - 0 1"


def test_defender_ameaca_de_mate_nao_e_destaque():
    assert kinds(THREAT, ["g7g6"], color="black") == []


def test_defesa_que_tambem_e_garfo_entra_como_garfo():
    fen = "6k1/5ppp/8/3Q3n/6B1/8/8/4R1K1 b - - 0 1"
    assert detect_theme(chess.Board(fen), chess.Move.from_uci("h5f6"), Evaluation(cp=0)) == "mate"
    assert kinds(fen, ["h5f6"], color="black") == [(1, "fork")]


def test_mate_dado_ou_forcado_continua_destaque():
    assert kinds(MATE_IN_ONE_FOR_BLACK, ["a2a1"], {1: {"mate": -1}}, color="black") == [(1, "mate")]
    assert kinds(LADDER, ["a2a7"], {1: {"mate": 2}}) == [(1, "mate")]


def test_lances_seguidos_do_mesmo_mate_contam_uma_vez():
    assert kinds(LADDER, ["a2a7", "h8g8", "b1b8"], {1: {"mate": 2}, 3: {"mate": 1}}) == [(1, "mate")]


def test_mate_perdido_e_achado_de_novo_conta_outra_vez():
    ucis = ["a2a7", "h8g8", "a7a6", "g8h8", "a6a7", "h8g8", "b1b8"]
    facts = {1: {"mate": 5}, 5: {"mate": 2}, 7: {"mate": 1}}
    assert kinds(LADDER, ucis, facts) == [(1, "mate"), (5, "mate")]


def test_no_maximo_oito_destaques():
    ucis = []
    for _ in range(5):
        ucis += ["a2a7", "e8d8", "a7a2", "d8e8", "a2a7", "e8d8", "a7a2", "d8e8"]
    assert len(kinds("4k3/8/8/8/8/8/R7/4K3 w - - 0 1", ucis)) == 8


@pytest.mark.parametrize(
    "loss,grade",
    [
        (0, "best"), (0.99, "best"), (1, "excellent"), (1.99, "excellent"), (2, "good"), (4.99, "good"),
        (5, "inaccuracy"), (9.99, "inaccuracy"), (10, "mistake"), (19.99, "mistake"), (20, "blunder"), (80, "blunder"),
    ],
)
def test_cada_grau(loss, grade):
    assert grade_of(loss) == grade


def test_meio_jogo_separa_tatica_de_estrategia():
    fen = "rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 20"
    ucis = ["e4d5", "g8f6", "f1b5", "c7c6", "a2a3"]
    facts = {1: {"loss": 4.0}, 3: {"loss": 8.0}, 5: {"loss": 30.0}}
    moves, boards, analyzed = played(fen, ucis, facts)
    assert mean_losses(moves, boards, analyzed, by_user=True) == {"tactics": 6.0, "strategy": 30.0}


def comment(fen, ucis, facts, ply=1):
    return played(fen, ucis, facts)[0][ply - 1].comment


def test_frase_de_cada_regra():
    assert comment(BACK_RANK, ["e1d2"], {1: {"best": "a1a8", "loss": 30, "mate": 1}}) == "Havia mate com Ra8#."
    forced = comment(LADDER, ["e1d2"], {1: {"best": "a2a7", "loss": 30, "mate": 2}})
    assert forced == "Havia mate forçado começando por Ra7."
    took = comment(BISHOP, ["e1e2"], {1: {"best": "d1d5", "loss": 12}})
    assert took == "O melhor lance era Rxd5, que capturava um bispo."
    hung = comment("3rk3/8/8/8/8/8/8/3QK3 w - - 0 1", ["d1d3", "d8d3"], {1: {"best": "d1e2", "loss": 40}})
    assert hung == "Esse lance permite Rxd3, que captura a dama em d3."
    plain = comment(QUIET, ["a1a2"], {1: {"best": "a1a7", "loss": 6}})
    assert plain == "O melhor lance era Ra7."


def test_sem_erro_nao_ha_frase_nem_efeito():
    moves = played(BISHOP, ["e1e2", "d5e4"], {1: {"best": "d1d5", "loss": 4.9}})[0]
    assert moves[0].comment is None and moves[0].effects == []


def effects(fen, ucis):
    moves = played(fen, ucis, {1: {"best": None, "loss": 40}})[0]
    return [(effect.kind, effect.from_square, effect.to_square) for effect in moves[0].effects]


def test_efeitos_da_resposta():
    assert effects("3rk3/8/8/8/8/8/8/3QK3 w - - 0 1", ["d1d3", "d8d3"]) == [("capture", "d8", "d3")]
    assert effects("4k3/8/8/8/3n4/8/8/R3K2R w - - 0 1", ["h1h2", "d4c2"]) == [("fork", "d4", "c2")]
    assert effects("r5k1/8/8/8/8/8/5PPP/6K1 w - - 0 1", ["g1h1", "a8a1"]) == [("mate", "a8", "a1")]


@pytest.mark.parametrize(
    "accuracy,average,means,text",
    [
        (80.0, 75.0, {}, "Você se manteve na sua média: precisão 80,0, média 75,0."),
        (80.1, 75.0, {}, "Você jogou acima da sua média: precisão 80,1, média 75,0."),
        (60.0, 75.0, {"opening": 0.5, "endgame": 12.0}, "Você jogou abaixo da sua média: precisão 60,0, média 75,0. O ponto mais fraco foi o final."),
        (90.0, 90.0, {"tactics": 3.0, "strategy": 1.0}, "Você se manteve na sua média: precisão 90,0, média 90,0. O ponto mais fraco foi a tática."),
        (99.0, 99.0, {"opening": 0.2}, "Você se manteve na sua média: precisão 99,0, média 99,0."),
        (None, 80.0, {}, "Nesta partida não há lances seus para avaliar."),
    ],
)
def test_manchete(accuracy, average, means, text):
    assert headline(accuracy, average, means) == text


def test_comparacao_com_as_outras_partidas():
    others = [10.0] * 4 + [20.0] * 2 + [30.0] * 4
    assert better_than(20.0, others, higher_is_better=True) == 50
    assert better_than(30.0, others, higher_is_better=True) == 80
    assert better_than(30.0, others, higher_is_better=False) == 20
    assert better_than(5.0, others, higher_is_better=False) == 100
    assert better_than(20.0, others[:9], higher_is_better=True) is None
    assert better_than(None, others, higher_is_better=True) is None


ITALIAN = "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5"


def make_client(tmp_path):
    app = build_app(tmp_path, clock=MutableClock())
    return TestClient(app), app


def complete(app, moves=ITALIAN, version=2, **options):
    game_id = add_game(app, moves, **options)
    with app.state.session_factory.begin() as session:
        session.get(GameAnalysis, game_id).analysis_version = version
    return game_id


def detail(client, game_id):
    return client.get(f"/api/games/{game_id}").json()


def test_lances_de_livro_no_detalhe(tmp_path):
    client, app = make_client(tmp_path)
    analyzed = complete(app, losses={3: 12.0, 4: 9.0})
    pending = add_game(app, ITALIAN, analysis=None)
    with client:
        app.state.class_count_manager.wait(timeout=60)
        body = detail(client, analyzed)
        unanalyzed = detail(client, pending)

    assert [move["in_book"] for move in body["moves"]] == [True, True, False, True, True, True]
    assert body["review"]["book"] == {"user": 2, "opponent": 3}
    assert sum(body["review"]["counts"]["user"].values()) == 3
    assert sum(body["review"]["counts_off_book"]["user"].values()) == 1
    assert body["review"]["counts_off_book"]["user"]["mistake"] == 1
    assert sum(body["review"]["counts_off_book"]["opponent"].values()) == 0
    assert all(move["in_book"] for move in unanalyzed["moves"])
    assert unanalyzed["review"] == {
        "available": False, "counts": None, "counts_off_book": None, "book": {"user": 3, "opponent": 3},
    }
    assert unanalyzed["insights"] is None


def test_partida_sem_indice_nao_tem_lance_de_livro(tmp_path):
    client, app = make_client(tmp_path)
    game_id = add_game(app, ITALIAN, analysis=None)
    with client:
        app.state.index_manager.wait(timeout=60)
        with app.state.session_factory.begin() as session:
            session.get(Game, game_id).index_version = 0
        body = detail(client, game_id)
    assert not any(move["in_book"] for move in body["moves"])


def test_analise_rapida_tem_frase_e_nao_tem_resumo(tmp_path):
    client, app = make_client(tmp_path)
    game_id = complete(app, "1. e4 e5 2. Qh5 Nc6 3. Qxe5+ Nxe5", version=1, losses={5: 60.0})
    with client:
        body = detail(client, game_id)
    assert body["insights"] is None
    assert body["moves"][4]["comment"] == "Esse lance permite Nxe5, que captura a dama em e5."
    assert body["moves"][4]["effects"] == [{"kind": "capture", "from": "c6", "to": "e5"}]
    assert body["review"]["counts"] is None


def test_resumo_no_detalhe(tmp_path):
    client, app = make_client(tmp_path)
    game_id = complete(app, "1. e4 e5 2. Qh5 Nc6 3. Qxe5+ Nxe5", losses={5: 60.0})
    with client:
        app.state.class_count_manager.wait(timeout=60)
        body = detail(client, game_id)

    insights = body["insights"]
    assert body["moves"][4]["effects"] == [{"kind": "capture", "from": "c6", "to": "e5"}]
    assert insights["headline"].startswith("Você se manteve na sua média: precisão ")
    assert insights["headline"].endswith(". O ponto mais fraco foi a abertura.")
    assert insights["highlights"] == []
    assert insights["phase_grades"]["user"] == {"opening": "blunder", "tactics": None, "strategy": None, "endgame": None}
    assert insights["phase_grades"]["opponent"]["opening"] == "best"
    assert insights["standing"] == {
        "games": 0,
        "items": {name: {"better_than": None} for name in ("accuracy", "opening", "middlegame", "endgame", "blunders")},
    }


def test_posicao_entre_as_proprias_partidas(tmp_path):
    client, app = make_client(tmp_path)
    mine = complete(app, losses={3: 8.0})
    for index in range(12):
        complete(app, losses={3: 30.0} if index < 6 else {})
    complete(app, username="carol", losses={3: 90.0})
    stale = complete(app, losses={3: 90.0})
    add_game(app, ITALIAN, analysis=None)
    with client:
        app.state.class_count_manager.wait(timeout=60)
        with app.state.session_factory.begin() as session:
            session.get(GameAnalysis, stale).accuracy_key = "antiga"
        standing = detail(client, mine)["insights"]["standing"]

    assert standing["games"] == 12
    assert standing["items"] == {
        "accuracy": {"better_than": 50},
        "opening": {"better_than": 50},
        "middlegame": {"better_than": None},
        "endgame": {"better_than": None},
        "blunders": {"better_than": 75},
    }


def test_comparacao_fica_guardada_ate_a_analise_mudar(tmp_path):
    client, app = make_client(tmp_path)
    mine = complete(app, losses={3: 8.0})
    for _ in range(10):
        complete(app, losses={3: 30.0})
    statements = []
    engine = app.state.session_factory.kw["bind"]

    def hook(conn, cursor, statement, *rest):
        statements.append(statement)

    def standing():
        statements.clear()
        event.listen(engine, "before_cursor_execute", hook)
        try:
            body = detail(client, mine)["insights"]["standing"]
        finally:
            event.remove(engine, "before_cursor_execute", hook)
        return body, sum("GROUP BY games.id" in statement for statement in statements)

    with client:
        app.state.class_count_manager.wait(timeout=60)
        first, first_queries = standing()
        again, cached_queries = standing()
        complete(app, losses={})
        app.state.class_count_manager.start()
        app.state.class_count_manager.wait(timeout=60)
        with app.state.session_factory.begin() as session:
            newest = session.query(GameAnalysis).order_by(GameAnalysis.game_id.desc()).first()
            newest.accuracy_user, newest.accuracy_key = 100.0, accuracy_key()
        changed, changed_queries = standing()

    assert (first_queries, cached_queries, changed_queries) == (1, 0, 1)
    assert again == first and first["games"] == 10
    assert changed["games"] == 11
    assert changed["items"]["blunders"]["better_than"] < first["items"]["blunders"]["better_than"]


def reanalyzed(session, analysis):
    analysis.analyzed_at = datetime(2026, 12, 13)


def failed(session, analysis):
    analysis.status = "failed"


def reclassified(session, analysis):
    analysis.accuracy_key = None


def recounted(session, analysis):
    analysis.accuracy_user = analysis.accuracy_user - 1


def deleted(session, analysis):
    session.delete(session.get(Game, analysis.game_id))


@pytest.mark.parametrize("change", [reanalyzed, failed, reclassified, recounted, deleted])
def test_toda_mudanca_de_analise_invalida_a_comparacao(tmp_path, change):
    client, app = make_client(tmp_path)
    complete(app, losses={3: 8.0})
    complete(app, losses={3: 30.0})
    with client:
        app.state.class_count_manager.wait(timeout=60)
    with app.state.session_factory.begin() as session:
        before = fingerprint(session, "alice")
        change(session, session.query(GameAnalysis).order_by(GameAnalysis.game_id.desc()).first())
        session.flush()
        assert fingerprint(session, "alice") != before


def losses_of(session, game_id):
    return session.query(Move).filter(Move.game_id == game_id, Move.color == "white").order_by(Move.ply).all()


def rewritten_losses(session, ids):
    for move in losses_of(session, ids[0]):
        move.win_chance_loss = 95.0


def rewritten_losses_with_old_date(session, ids):
    rewritten_losses(session, ids)
    session.get(GameAnalysis, ids[0]).analyzed_at = datetime(2026, 1, 5)


def swapped_between_games(session, ids):
    first, second = losses_of(session, ids[0])[1], losses_of(session, ids[1])[1]
    first.win_chance_loss, second.win_chance_loss = second.win_chance_loss, first.win_chance_loss


def swapped_between_phases(session, ids):
    moves = losses_of(session, ids[0])
    moves[0].win_chance_loss, moves[1].win_chance_loss = moves[1].win_chance_loss, moves[0].win_chance_loss


@pytest.mark.parametrize(
    "change", [rewritten_losses, rewritten_losses_with_old_date, swapped_between_games, swapped_between_phases]
)
def test_reanalise_de_partida_antiga_invalida_a_comparacao(tmp_path, change):
    client, app = make_client(tmp_path)
    ids = [complete(app, losses={3: 8.0}), complete(app, losses={3: 30.0}), complete(app, losses={3: 1.0})]
    with client:
        app.state.class_count_manager.wait(timeout=60)
    cache = StandingCache()
    with app.state.session_factory() as session:
        before = fingerprint(session, "alice")
        cache.others(session, "alice", ids[2])
        assert fingerprint(session, "alice") == before
    with app.state.session_factory.begin() as session:
        change(session, ids)
    with app.state.session_factory() as session:
        assert fingerprint(session, "alice") != before
        assert cache.others(session, "alice", ids[2]) == StandingCache().others(session, "alice", ids[2])


def test_analise_de_outro_usuario_nao_entra_na_comparacao(tmp_path):
    client, app = make_client(tmp_path)
    mine = complete(app, losses={3: 8.0})
    with client:
        app.state.class_count_manager.wait(timeout=60)
        complete(app, losses={3: 30.0}, username="outra")
        app.state.class_count_manager.start()
        app.state.class_count_manager.wait(timeout=60)
    with app.state.session_factory() as session:
        assert StandingCache().others(session, "alice", mine) == []
        assert len(StandingCache().others(session, "outra", mine)) == 1


def test_com_menos_de_dez_partidas_nao_compara(tmp_path):
    client, app = make_client(tmp_path)
    mine = complete(app)
    for _ in range(9):
        complete(app)
    with client:
        app.state.class_count_manager.wait(timeout=60)
        standing = detail(client, mine)["insights"]["standing"]
    assert standing["games"] == 9
    assert all(item == {"better_than": None} for item in standing["items"].values())
