from datetime import datetime, timedelta
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.services.diagnostico import Window, scan
from app.services.indice import INDEX_VERSION
from tests.dicas_support import add_game
from tests.puzzle_support import MutableClock, build_app

QUEEN_EN_PRISE = "4k3/8/8/3q4/8/8/8/3RK3 w - - 0 1"
PAWN_EN_PRISE = "4k3/8/8/3p4/8/8/8/3RK3 w - - 0 1"
KNIGHT_FORK = "r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1"


def game(number, color="white", result="loss", **values):
    values = {
        "time_class": "rapid", "index_version": INDEX_VERSION, "opening_family": "Italian Game",
        "theory_plies": 0, "theory_exit_uci": None,
    } | values
    end = datetime(2026, 12, 1) - timedelta(days=number)
    return SimpleNamespace(id=number, color=color, result=result, end_time=end, **values)


def row(ply, color, loss=0.0, **values):
    values = {
        "move_number": (ply + 1) // 2, "phase": "middlegame", "uci": "a2a3", "best_uci": None,
        "fen_before": KNIGHT_FORK, "eval_before_cp": 0, "eval_before_mate": None, "eval_after_cp": 0,
        "eval_after_mate": None,
    } | values
    return SimpleNamespace(ply=ply, color=color, win_chance_loss=loss, **values)


def scanned(games, moves=None, pgns=None):
    moves = moves or {}
    return scan(Window(games, {g.id: moves.get(g.id, []) for g in games}, pgns or {}))


def test_peca_pendurada_liga_so_com_captura_de_peca():
    def after_error(fen):
        return [row(30, "black", 20.0), row(31, "white", best_uci="d1d5", fen_before=fen)]

    on = scanned([game(1, "black"), game(2, "black")], {1: after_error(QUEEN_EN_PRISE)})[0]["hanging"]
    off = scanned([game(1, "black")], {1: after_error(PAWN_EN_PRISE)})[0]["hanging"]
    assert (on.applies, on.occurrences, on.out_of, on.severity) == (True, 1, 2, 0.5)
    assert off.applies is False


def test_garfo_perdido_precisa_de_tres():
    missed = [row(ply, "white", 20.0, best_uci="d5c7") for ply in (1, 3, 5)]
    found = row(7, "white", uci="d5c7", best_uci="d5c7")

    findings, _, themes, _ = scanned([game(1)], {1: [*missed, found]})
    fork = findings["missed_fork"]
    assert (fork.applies, fork.occurrences, fork.out_of, fork.value) == (True, 3, 4, 0.25)
    assert themes["fork"] == 3
    assert scanned([game(1)], {1: missed[:2]})[0]["missed_fork"].applies is False


def test_finais_abaixo_do_geral():
    endgame = [row(1, "white", phase="endgame")]
    games = [game(n) for n in range(1, 6)] + [game(n, result="win") for n in range(6, 11)]
    on = scanned(games, {n: endgame for n in range(1, 6)})[0]["endgame"]
    off = scanned(games, {n: endgame for n in range(6, 11)})[0]["endgame"]
    assert (on.applies, on.value, on.severity, on.occurrences) == (True, 0.0, 1.0, 5)
    assert off.applies is False


def clocked(plies):
    cycle = ["Nf3", "Nc6", "Ng1", "Nb8"]
    moves = []
    for index in range(plies):
        clock = "0:01:40" if index < plies // 2 else "0:00:10"
        moves.append(f"{cycle[index % 4]} {{[%clk {clock}]}}")
    return f'[Event "x"]\n\n{" ".join(moves)} *'


def test_tempo_baixo_compara_com_a_taxa_geral():
    def moves(errors):
        return [row(ply, "white", 20.0 if ply in errors else 0.0) for ply in range(1, 100, 2)]

    late = {81, 83, 85, 87}
    on = scanned([game(1)], {1: moves(late)}, {1: clocked(100)})[0]["low_time"]
    off = scanned([game(1)], {1: moves({3, 5, 81, 83})}, {1: clocked(100)})[0]["low_time"]
    untimed = scanned([game(1)], {1: moves(late)}, {1: '[Event "x"]\n\n1. Nf3 Nc6 *'})[0]["low_time"]
    assert (on.applies, on.occurrences, on.target) == (True, 4, {"game_id": 1, "ply": 81})
    assert on.out_of >= 20 and on.severity > 0
    assert off.applies is False
    assert (untimed.applies, untimed.out_of) == (False, 0)


def test_saida_da_teoria_so_conta_a_propria_e_cedo():
    def exits(plies, total=3):
        return [game(n, theory_plies=plies, theory_exit_uci="a2a3") for n in range(1, total + 1)]

    on = scanned(exits(4))[1][("Italian Game", "white")]
    assert (on.applies, on.value, on.severity) == (True, 3, 0.7)
    assert scanned(exits(5))[1] == {}
    assert scanned(exits(20))[1][("Italian Game", "white")].applies is False
    assert scanned(exits(4, total=2))[1][("Italian Game", "white")].applies is False


def test_vantagem_nao_convertida():
    winning = [row(1, "white", eval_after_cp=800), row(3, "white", 30.0, eval_after_cp=0)]
    on = scanned([game(n) for n in range(1, 6)], {n: winning for n in range(1, 6)})[0]["conversion"]
    games = [game(1)] + [game(n, result="win") for n in range(2, 6)]
    off = scanned(games, {n: winning for n in range(1, 6)})[0]["conversion"]
    assert (on.applies, on.value, on.target) == (True, 0.0, {"game_id": 1, "ply": 3})
    assert off.applies is False


def test_rota_sem_analise_e_com_item_e_pratica(tmp_path):
    app = build_app(tmp_path, clock=MutableClock())
    with TestClient(app) as client:
        add_game(app, "1. e4 e5", analysis=None)
        empty = client.get("/api/stats/diagnosis").json()
        add_game(app, "1. e4 d5 2. Qg4 Bxg4", losses={3: 40.0})
        body = client.get("/api/stats/diagnosis").json()
        again = client.get("/api/stats/diagnosis").json()
        bad = client.get("/api/stats/diagnosis", params={"games": 4})

    assert empty == {
        "based_on": {"games": 0, "analyzed": 0, "from": None, "to": None}, "items": [], "missed_themes": [],
    }
    assert body["based_on"]["analyzed"] == 1 and again == body
    hanging = next(item for item in body["items"] if item["id"] == "hanging")
    assert (hanging["occurrences"], hanging["previous"], hanging["priority"]) == (1, None, "high")
    assert hanging["practice"] == {"label": "Resolver puzzles de peça pendurada", "done": 0, "goal": 10}
    assert bad.status_code == 422
