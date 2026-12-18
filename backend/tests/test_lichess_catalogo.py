from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.db.models import LichessPuzzle, Puzzle, PuzzleAttempt, TrainingProgress
from app.schemas import MissedTheme
from app.services import catalogo
from app.services.lichess_temas import CATALOG_THEMES
from tests.puzzle_support import TODAY, MutableClock, build_app, seed_game

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
TWO_MATES_FEN = "6k1/5ppp/8/8/8/8/5PPP/RR4K1 b - - 0 1"
AFTER_KING_MOVE = "7k/5ppp/8/8/8/8/5PPP/RR4K1 w - - 1 2"
CATALOG = "/api/training/catalog"


def source(lichess_id, theme="fork", rating=1200, fen=START, moves="e2e4 e7e5 g1f3 b8c6", tags=None):
    return LichessPuzzle(
        lichess_id=lichess_id, fen=fen, moves=moves, rating=rating, popularity=95, nb_plays=5000,
        tags=tags or f"{theme} middlegame", opening=None, catalog_theme=theme,
    )


def setup(tmp_path, *puzzles, username="alice", clock=None):
    app = build_app(tmp_path, username=username, clock=clock or MutableClock())
    with app.state.session_factory.begin() as session:
        session.add_all(puzzles)
    return TestClient(app), app


def serve(client, theme="fork"):
    response = client.post(f"{CATALOG}/{theme}/puzzle")
    assert response.status_code == 200, response.text
    return response.json()


def attempt(client, puzzle_id, **body):
    response = client.post(f"/api/puzzles/{puzzle_id}/attempts", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def theme_of(body, name):
    return next(item for item in body["themes"] if item["theme"] == name)


def count(app, model):
    with app.state.session_factory() as session:
        return len(session.scalars(select(model)).all())


def test_sem_importacao_nao_ha_temas_e_pedir_puzzle_da_409(tmp_path):
    client, app = setup(tmp_path)
    body = client.get(CATALOG).json()
    assert (body["available"], body["imported_at"], body["themes"]) == (False, None, [])
    assert body["stats"] == {"rating": None, "attempts": 0, "solved": 0, "accuracy": None}
    response = client.post(f"{CATALOG}/fork/puzzle")
    assert response.status_code == 409 and response.json()["error"]["code"] == "catalog_not_imported"
    assert count(app, Puzzle) == 0


def test_catalogo_lista_os_42_temas_com_grupo_e_total(tmp_path):
    client, _ = setup(tmp_path, source("a"), source("b"), source("c", "mateIn1"))
    body = client.get(CATALOG).json()
    assert body["available"] is True
    assert [item["theme"] for item in body["themes"]] == list(CATALOG_THEMES)
    assert theme_of(body, "fork") == {"theme": "fork", "group": "tactics", "total": 2, "solved": 0, "missed_recent": 0}
    assert theme_of(body, "mateIn1")["group"] == "mates" and theme_of(body, "pin")["total"] == 0


def test_puzzle_servido_e_a_posicao_depois_do_lance_do_adversario_sem_solucao(tmp_path):
    client, app = setup(tmp_path, source("a", rating=1900, tags="fork opening short"))
    detail = serve(client)
    item = detail["puzzle"]
    assert item["kind"] == "lichess" and item["color"] == "black"
    assert item["fen"] == "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
    assert item["last_move"] == {"uci": "e2e4", "san": "e4"}
    assert (item["theme"], item["phase"], item["rating"], item["difficulty"]) == ("fork", "opening", 1900, "hard")
    assert item["tags"] == ["fork", "opening", "short"]
    assert [item[name] for name in ("game_id", "ply", "loss", "classification", "opening", "progress")] == [None] * 6
    assert item["locked"] is False and detail["game"] is None and detail["engine"] is None
    assert "g1f3" not in str(detail) and "e7e5" not in str(detail)
    assert client.get(f"/api/puzzles/{item['id']}").json()["puzzle"] == item
    assert client.get(f"/api/puzzles/{item['id']}/hint").json()["square"] == "e7"
    assert serve(client)["puzzle"]["id"] == item["id"] and count(app, Puzzle) == 1


def test_tentativa_certa_revela_a_linha_e_conta_no_tema(tmp_path):
    client, _ = setup(tmp_path, source("a"), source("b"))
    puzzle_id = serve(client)["puzzle"]["id"]
    result = attempt(client, puzzle_id, move="e7e5")
    assert result["correct"] and result["counted"] and result["mistake"] is None
    assert [move["uci"] for move in result["line"]] == ["e7e5", "g1f3", "b8c6"]
    body = client.get(CATALOG).json()
    assert theme_of(body, "fork")["solved"] == 1
    assert body["stats"]["attempts"] == 1 and body["stats"]["solved"] == 1 and body["stats"]["accuracy"] == 1.0
    assert body["stats"]["rating"] == 1208


def test_resolvido_nao_volta_e_tema_esgotado_da_404(tmp_path):
    client, _ = setup(tmp_path, source("a"), source("b"))
    seen = []
    for _ in range(2):
        puzzle_id = serve(client)["puzzle"]["id"]
        seen.append(puzzle_id)
        attempt(client, puzzle_id, move="e7e5")
    assert len(set(seen)) == 2
    response = client.post(f"{CATALOG}/fork/puzzle")
    assert response.status_code == 404 and response.json()["error"]["code"] == "catalog_empty"
    assert client.post(f"{CATALOG}/pin/puzzle").status_code == 404


def test_nao_tentado_vem_antes_do_errado_e_o_errado_volta_no_fim(tmp_path):
    client, _ = setup(tmp_path, source("a"), source("b", rating=2500))
    first = serve(client)["puzzle"]
    assert first["rating"] == 1200
    attempt(client, first["id"], give_up=True)
    second = serve(client)["puzzle"]
    assert second["rating"] == 2500
    attempt(client, second["id"], move="e7e5")
    assert serve(client)["puzzle"]["id"] == first["id"]


@pytest.mark.parametrize("ratings, expected", [
    ((1100, 1301), 1100), ((999, 1400), 1400), ((799, 1600), 1600), ((600, 2500), None),
])
def test_janela_de_rating_cresce_aos_poucos(tmp_path, ratings, expected):
    client, _ = setup(tmp_path, *[source(f"p{index}", rating=value) for index, value in enumerate(ratings)])
    served = {serve(client)["puzzle"]["rating"] for _ in range(12)}
    assert served == ({expected} if expected else set(ratings))


def test_escolha_segue_o_rating_de_taticas(tmp_path):
    client, app = setup(tmp_path, source("forte", "pin", rating=1700), source("a", rating=1300), source("b", rating=1000))
    with app.state.session_factory() as session:
        assert catalogo.choose_puzzle(session, "alice", "fork").rating in (1300, 1000)
    attempt(client, serve(client, "pin")["puzzle"]["id"], move="e7e5")
    rating = client.get(CATALOG).json()["stats"]["rating"]
    assert rating > 1200
    with app.state.session_factory() as session:
        assert {catalogo.choose_puzzle(session, "alice", "fork").rating for _ in range(12)} == {1300}


def test_outro_mate_vale_no_puzzle_de_mate(tmp_path):
    client, _ = setup(tmp_path, source("m", "mateIn1", fen=TWO_MATES_FEN, moves="g8h8 a1a8", tags="mate mateIn1"))
    puzzle_id = serve(client, "mateIn1")["puzzle"]["id"]
    assert attempt(client, puzzle_id, move="b1b7")["correct"] is False
    result = attempt(client, puzzle_id, move="b1b8", today=(TODAY + timedelta(days=1)).isoformat())
    assert result["correct"] is True and result["move"]["san"] == "Rb8#"
    assert result["solution"]["san"] == "Ra8#"


def test_mate_nao_vale_quando_a_solucao_gravada_nao_da_mate(tmp_path):
    client, _ = setup(tmp_path, source("q", fen=TWO_MATES_FEN, moves="g8h8 h2h3"))
    puzzle_id = serve(client)["puzzle"]["id"]
    assert attempt(client, puzzle_id, move="a1a8")["correct"] is False


def test_puzzle_proprio_com_outro_mate_continua_errado(tmp_path):
    client, app = setup(tmp_path)
    game_id = seed_game(app, [])
    with app.state.session_factory.begin() as session:
        session.add(Puzzle(
            game_id=game_id, ply=7, status="ready", fen=AFTER_KING_MOVE, epd="e", color="white", phase="endgame",
            theme="mate", loss=20.0, solution_uci="a1a8", line_uci="a1a8", generation="g",
            generated_at=MutableClock()().replace(tzinfo=None),
        ))
    with app.state.session_factory() as session:
        puzzle_id = session.scalar(select(Puzzle.id))
    assert attempt(client, puzzle_id, move="b1b8")["correct"] is False


def test_outro_dono_nao_ve_a_copia_nem_o_progresso(tmp_path):
    client, _ = setup(tmp_path, source("a"))
    puzzle_id = serve(client)["puzzle"]["id"]
    attempt(client, puzzle_id, move="e7e5")
    other = TestClient(build_app(tmp_path, username="bruno", clock=MutableClock()))
    assert other.get(f"/api/puzzles/{puzzle_id}").status_code == 404
    assert other.post(f"/api/puzzles/{puzzle_id}/attempts", json={"move": "e7e5"}).status_code == 404
    body = other.get(CATALOG).json()
    assert body["stats"]["solved"] == 0 and theme_of(body, "fork")["solved"] == 0
    assert serve(other)["puzzle"]["id"] != puzzle_id


def test_maiusculas_no_usuario_valem_o_mesmo_dono(tmp_path):
    client, _ = setup(tmp_path, source("a"), username="Alice")
    puzzle_id = serve(client)["puzzle"]["id"]
    assert client.get(f"/api/puzzles/{puzzle_id}").status_code == 200


def test_copia_repetida_devolve_a_mesma_linha(tmp_path):
    client, app = setup(tmp_path, source("a"))
    with app.state.session_factory() as session:
        item = catalogo.choose_puzzle(session, "alice", "fork")
        first = catalogo.copy_puzzle(session, "alice", item, MutableClock()().replace(tzinfo=None)).id
        session.commit()
        second = catalogo.copy_puzzle(session, "alice", item, MutableClock()().replace(tzinfo=None)).id
        session.commit()
    assert first == second and count(app, Puzzle) == 1


def test_copia_nao_entra_nos_seus_puzzles_nem_no_mapa(tmp_path):
    client, app = setup(tmp_path, source("a"))
    puzzle_id = serve(client)["puzzle"]["id"]
    attempt(client, puzzle_id, give_up=True)
    assert client.get("/api/puzzles").json()["total"] == 0
    assert client.get("/api/puzzles", params={"kind": "lichess"}).status_code == 422
    assert client.get("/api/training/map").json()["totals"]["puzzles"] == 0
    assert count(app, PuzzleAttempt) == 1 and count(app, TrainingProgress) == 1


def test_reimportar_nao_apaga_a_copia_ja_treinada(tmp_path):
    client, app = setup(tmp_path, source("a"))
    puzzle_id = serve(client)["puzzle"]["id"]
    with app.state.session_factory.begin() as session:
        session.execute(text("DELETE FROM lichess_puzzles"))
    assert client.get(f"/api/puzzles/{puzzle_id}").status_code == 200
    assert client.get(CATALOG).json()["available"] is False


@pytest.mark.parametrize("path, body", [
    (f"{CATALOG}/sobrecarga/puzzle", None),
    (f"{CATALOG}/fork/puzzle", {"today": "ontem"}),
    (f"{CATALOG}/fork/puzzle", {"today": "2020-01-01"}),
])
def test_parametros_invalidos(tmp_path, path, body):
    client, app = setup(tmp_path, source("a"))
    response = client.post(path, json=body) if body else client.post(path)
    assert response.status_code == 422 and response.json()["error"]["code"] == "invalid_parameter"
    assert count(app, Puzzle) == 0


def test_sem_usuario_da_409(tmp_path):
    client, _ = setup(tmp_path, source("a"), username=None)
    assert client.get(CATALOG).status_code == 409
    assert client.post(f"{CATALOG}/fork/puzzle").status_code == 409


@pytest.mark.parametrize("tags, theme", [
    (["backRankMate", "fork"], "mate"), (["skewer", "fork"], "fork"), (["pin"], "pin"),
    (["hangingPiece"], "hanging"), (["skewer"], "skewer"), (["sacrifice"], "other"),
])
def test_tema_do_app_pelas_tags(tags, theme):
    assert catalogo.app_theme(tags) == theme


def test_erros_recentes_das_partidas_aparecem_nos_temas(tmp_path):
    client, app = setup(tmp_path, source("a"))
    recent = [MissedTheme(theme="mate", missed=3, allowed=0), MissedTheme(theme="hanging", missed=2, allowed=0),
              MissedTheme(theme="other", missed=9, allowed=0)]
    with app.state.session_factory() as session:
        body = catalogo.build_catalog(session, "alice", recent).model_dump()
    assert theme_of(body, "mateIn3")["missed_recent"] == 3 and theme_of(body, "backRankMate")["missed_recent"] == 3
    assert theme_of(body, "hangingPiece")["missed_recent"] == 2 and theme_of(body, "sacrifice")["missed_recent"] == 0
