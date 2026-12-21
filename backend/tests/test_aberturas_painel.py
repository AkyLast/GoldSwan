from fastapi.testclient import TestClient

from app.db.models import Game, GameAnalysis
from app.services.chave_classes import accuracy_key
from tests.dicas_support import add_game
from tests.puzzle_support import MutableClock, build_app

SHORT = "1. e4 e5 2. Nf3 Nc6"


def seed(app, family, plies, *, exit_uci="a2a3", accuracy=None, color="white"):
    game_id = add_game(app, SHORT, color=color, analysis="done" if accuracy is not None else None)
    with app.state.session_factory.begin() as session:
        game = session.get(Game, game_id)
        game.opening_family = game.opening_name = family
        game.theory_plies, game.theory_exit_uci = plies, exit_uci
        if accuracy is not None:
            analysis = session.get(GameAnalysis, game_id)
            analysis.accuracy_user, analysis.accuracy_opponent, analysis.accuracy_key = accuracy, 50.0, accuracy_key()
    return game_id


def make_client(tmp_path):
    app = build_app(tmp_path, clock=MutableClock())
    return TestClient(app), app


def two_families(app):
    seed(app, "Alfa", 6, accuracy=80.0)
    seed(app, "Alfa", 9, accuracy=70.0)
    seed(app, "Alfa", 14)
    seed(app, "Beta", 4, exit_uci=None)


def ranking(client, **params):
    return client.get("/api/openings/ranking", params={"color": "white", **params}).json()


def rows(client, **params):
    body = client.get("/api/stats/openings", params=params).json()
    return {(row["name"], row["color"]): (row["accuracy"], row["theory_until_move"]) for row in body["openings"]}


def test_precisao_e_teoria_por_linha(tmp_path):
    client, app = make_client(tmp_path)
    two_families(app)
    seed(app, "Alfa", 1, color="black", accuracy=55.5)
    with client:
        by_family = {row["family"]: row for row in ranking(client)["openings"]}
        table = rows(client)

    assert (by_family["Alfa"]["accuracy"], by_family["Alfa"]["theory_until_move"]) == (75.0, 5)
    assert (by_family["Beta"]["accuracy"], by_family["Beta"]["theory_until_move"]) == (None, 2)
    assert table == {("Alfa", "white"): (75.0, 5), ("Beta", "white"): (None, 2), ("Alfa", "black"): (55.5, 1)}


def test_resumo_de_teoria_do_ranking_nao_depende_de_limit_nem_min_games(tmp_path):
    client, app = make_client(tmp_path)
    two_families(app)
    seed(app, "Alfa", 2, color="black")
    expected = {"games": 4, "avg_moves": 4.1, "left_before_move_6": 2}
    with client:
        assert ranking(client)["theory"] == expected
        assert ranking(client, limit=1)["theory"] == expected
        few = ranking(client, min_games=50)
        black = ranking(client, color="black")["theory"]

    assert few["openings"] == [] and few["theory"] == expected
    assert black == {"games": 1, "avg_moves": 1.0, "left_before_move_6": 1}


def test_partida_pendente_de_indice_nao_entra_na_teoria(tmp_path):
    client, app = make_client(tmp_path)
    two_families(app)
    pending = seed(app, "Alfa", 40)
    with client:
        app.state.index_manager.wait(timeout=60)
        with app.state.session_factory.begin() as session:
            session.get(Game, pending).index_version = 0
        body = ranking(client)
        table = rows(client)

    assert body["theory"]["games"] == 4
    assert {row["family"]: row["theory_until_move"] for row in body["openings"]} == {"Alfa": 5, "Beta": 2}
    assert table["Alfa", "white"][1] == 5


def test_sem_partidas(tmp_path):
    client, _app = make_client(tmp_path)
    with client:
        assert ranking(client)["theory"] == {"games": 0, "avg_moves": None, "left_before_move_6": 0}
        assert client.get("/api/stats/openings").json() == {"openings": []}
