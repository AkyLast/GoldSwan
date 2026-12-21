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


def source(lichess_id, theme="fork", rating=1200, fen=START, moves="e2e4 e7e5", tags=None):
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
    assert "e7e5" not in str(detail)
    assert client.get(f"/api/puzzles/{item['id']}").json()["puzzle"] == item
    assert client.get(f"/api/puzzles/{item['id']}/hint").json()["square"] == "e7"
    assert serve(client)["puzzle"]["id"] == item["id"] and count(app, Puzzle) == 1


def test_tentativa_certa_revela_a_linha_e_conta_no_tema(tmp_path):
    client, _ = setup(tmp_path, source("a"), source("b"))
    puzzle_id = serve(client)["puzzle"]["id"]
    result = attempt(client, puzzle_id, move="e7e5")
    assert result["correct"] and result["counted"] and result["mistake"] is None
    assert [move["uci"] for move in result["line"]] == ["e7e5"]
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


LONG = dict(fen=START, moves="e2e4 e7e5 g1f3 b8c6 f1b5 a7a6")


def played(client, puzzle_id, *moves, **body):
    return attempt(client, puzzle_id, moves=list(moves), **body)


def test_acerto_parcial_devolve_a_resposta_do_adversario_e_nao_grava(tmp_path):
    client, app = setup(tmp_path, source("a", **LONG))
    puzzle_id = serve(client)["puzzle"]["id"]
    first = played(client, puzzle_id, "e7e5")
    assert first["correct"] and not first["finished"] and not first["counted"] and not first["gave_up"]
    assert first["move"] == {"uci": "e7e5", "san": "e5"} and first["reply"] == {"uci": "g1f3", "san": "Nf3"}
    assert first["solution"] is None and first["line"] is None and first["progress"] is None
    second = played(client, puzzle_id, "e7e5", "b8c6")
    assert not second["finished"] and second["reply"] == {"uci": "f1b5", "san": "Bb5"}
    assert count(app, PuzzleAttempt) == 0 and count(app, TrainingProgress) == 0
    last = played(client, puzzle_id, "e7e5", "b8c6", "a7a6", duration_ms=900)
    assert last["correct"] and last["finished"] and last["counted"] and last["reply"] is None
    assert [move["uci"] for move in last["line"]] == ["e7e5", "g1f3", "b8c6", "f1b5", "a7a6"]
    with app.state.session_factory() as session:
        row = session.scalars(select(PuzzleAttempt)).one()
        assert (row.move_uci, row.result, row.duration_ms) == ("a7a6", "correct", 900)


def test_erro_no_segundo_passo_grava_wrong_e_da_para_tentar_de_novo(tmp_path):
    client, app = setup(tmp_path, source("a", **LONG))
    puzzle_id = serve(client)["puzzle"]["id"]
    wrong = played(client, puzzle_id, "e7e5", "g8f6")
    assert not wrong["correct"] and wrong["finished"] and wrong["counted"]
    assert wrong["solution"] is None and wrong["line"] is None and wrong["reply"] is None
    assert wrong["move"] == {"uci": "g8f6", "san": "Nf6"} and wrong["progress"]["box"] == 1
    again = played(client, puzzle_id, "e7e5", "b8c6", "a7a6")
    assert again["correct"] and not again["counted"]
    with app.state.session_factory() as session:
        rows = session.scalars(select(PuzzleAttempt).order_by(PuzzleAttempt.id)).all()
        assert [(row.move_uci, row.result, row.counted) for row in rows] == [("g8f6", "wrong", True), ("a7a6", "correct", False)]


def test_o_primeiro_lance_errado_vale_mesmo_com_outros_depois(tmp_path):
    client, _ = setup(tmp_path, source("a", **LONG))
    puzzle_id = serve(client)["puzzle"]["id"]
    result = played(client, puzzle_id, "d7d5", "b8c6", "a7a6")
    assert not result["correct"] and result["move"]["uci"] == "d7d5"


def test_move_sozinho_no_catalogo_vale_como_um_lance(tmp_path):
    client, app = setup(tmp_path, source("a", **LONG))
    puzzle_id = serve(client)["puzzle"]["id"]
    result = attempt(client, puzzle_id, move="e7e5")
    assert result["correct"] and not result["finished"] and count(app, PuzzleAttempt) == 0


def test_desistir_no_meio_mostra_a_linha_inteira(tmp_path):
    client, _ = setup(tmp_path, source("a", **LONG))
    puzzle_id = serve(client)["puzzle"]["id"]
    result = attempt(client, puzzle_id, give_up=True)
    assert result["gave_up"] and result["finished"] and len(result["line"]) == 5


def test_desistir_ou_errar_no_catalogo_nao_conta_como_resolvido(tmp_path):
    client, app = setup(tmp_path, source("a"), source("b"))
    first = serve(client)["puzzle"]["id"]
    assert attempt(client, first, give_up=True)["gave_up"]
    body = client.get(CATALOG).json()
    assert body["stats"]["attempts"] == 1 and body["stats"]["solved"] == 0 and body["stats"]["accuracy"] == 0.0
    assert theme_of(body, "fork")["solved"] == 0
    with app.state.session_factory() as session:
        assert session.scalar(select(TrainingProgress.attempts).where(TrainingProgress.puzzle_id == first)) == 1
        assert session.scalar(select(TrainingProgress.hits).where(TrainingProgress.puzzle_id == first)) == 0


def test_mate_alternativo_so_no_ultimo_passo(tmp_path):
    fen = "6k1/5ppp/8/8/8/8/5PPP/RR4K1 b - - 0 1"
    client, _ = setup(tmp_path, source("m", "mateIn2", fen=fen, moves="g8h8 a1a7 h8g8 b1b8", tags="mate mateIn2"))
    puzzle_id = serve(client, "mateIn2")["puzzle"]["id"]
    assert played(client, puzzle_id, "b1b8")["correct"] is False
    assert played(client, puzzle_id, "a1a7")["reply"]["uci"] == "h8g8"
    assert played(client, puzzle_id, "a1a7", "a7a8")["correct"] is True


def test_promocao_e_roque_na_sequencia(tmp_path):
    fen = "4k3/1P6/8/8/8/8/8/4K2R b K - 0 1"
    client, _ = setup(tmp_path, source("p", fen=fen, moves="e8e7 e1g1 e7e6 b7b8q"))
    puzzle_id = serve(client)["puzzle"]["id"]
    assert played(client, puzzle_id, "e1g1")["reply"]["uci"] == "e7e6"
    assert played(client, puzzle_id, "e1g1", "b7b8n")["correct"] is False
    result = played(client, puzzle_id, "e1g1", "b7b8q")
    assert result["finished"] and result["correct"] and result["move"]["san"].startswith("b8=Q")


@pytest.mark.parametrize("body, code", [
    ({"moves": ["e2e4"]}, "illegal_move"),
    ({"moves": ["e7e5", "e7e5"]}, "illegal_move"),
    ({"moves": ["zz"]}, "invalid_parameter"),
    ({"moves": []}, "invalid_parameter"),
    ({"moves": ["e7e5"] * 21}, "invalid_parameter"),
    ({"moves": ["e7e5", "b8c6", "a7a6", "a6a5"]}, "invalid_parameter"),
    ({"moves": ["e7e5"], "move": "e7e5"}, "invalid_parameter"),
    ({"moves": ["e7e5"], "give_up": True}, "invalid_parameter"),
    ({}, "invalid_parameter"),
])
def test_tentativas_recusadas_nao_gravam(tmp_path, body, code):
    client, app = setup(tmp_path, source("a", **LONG))
    puzzle_id = serve(client)["puzzle"]["id"]
    response = client.post(f"/api/puzzles/{puzzle_id}/attempts", json=body)
    assert response.status_code == 422 and response.json()["error"]["code"] == code
    assert count(app, PuzzleAttempt) == 0


def test_dica_por_passo(tmp_path):
    client, _ = setup(tmp_path, source("a", **LONG))
    puzzle_id = serve(client)["puzzle"]["id"]
    hint = f"/api/puzzles/{puzzle_id}/hint"
    assert [client.get(hint, params={"done": done}).json()["square"] for done in (0, 1, 2)] == ["e7", "b8", "a7"]
    assert client.get(hint).json()["square"] == "e7"
    for done in (3, -1, 21):
        assert client.get(hint, params={"done": done}).status_code == 422


def test_seus_puzzles_recusam_moves_e_done(tmp_path):
    client, app = setup(tmp_path)
    game_id = seed_game(app, [])
    with app.state.session_factory.begin() as session:
        session.add(Puzzle(
            game_id=game_id, ply=7, status="ready", fen=AFTER_KING_MOVE, epd="e", color="white", phase="endgame",
            theme="mate", loss=20.0, solution_uci="a1a8", line_uci="a1a8 h8g8 b1b8", generation="g",
            generated_at=MutableClock()().replace(tzinfo=None),
        ))
    with app.state.session_factory() as session:
        puzzle_id = session.scalar(select(Puzzle.id))
    response = client.post(f"/api/puzzles/{puzzle_id}/attempts", json={"moves": ["a1a8"]})
    assert response.status_code == 422 and response.json()["error"]["code"] == "invalid_parameter"
    assert client.get(f"/api/puzzles/{puzzle_id}/hint", params={"done": 1}).status_code == 422
    result = attempt(client, puzzle_id, move="a1a8")
    assert result["correct"] and result["finished"] and result["reply"] is None


def queue(client, day=TODAY):
    return client.get("/api/training/queue", params={"today": day.isoformat()}).json()


def test_errado_volta_na_fila_quando_vence_e_certo_de_primeira_nao(tmp_path):
    client, _ = setup(tmp_path, source("a"), source("b", "pin"))
    missed = serve(client)["puzzle"]["id"]
    attempt(client, missed, give_up=True)
    attempt(client, serve(client, "pin")["puzzle"]["id"], move="e7e5")
    assert queue(client)["counts"]["due"] == 0
    later = MutableClock()() + timedelta(days=40)
    client.app.state.clock.now = later
    body = queue(client, later.date())
    assert body["counts"]["due"] == 1 and [item["id"] for item in body["items"]] == [missed]
    assert body["items"][0]["kind"] == "lichess" and body["counts"]["new_today"] == 0


def test_fila_ordena_catalogo_e_proprios_sem_tema_proprio(tmp_path):
    client, app = setup(tmp_path, source("a", tags="pin middlegame"))
    game_id = seed_game(app, [])
    puzzle_id = serve(client)["puzzle"]["id"]
    attempt(client, puzzle_id, give_up=True)
    with app.state.session_factory.begin() as session:
        session.add(Puzzle(
            game_id=game_id, ply=7, status="ready", fen=AFTER_KING_MOVE, epd="e", color="white", phase="endgame",
            theme="mate", loss=20.0, solution_uci="a1a8", line_uci="a1a8", generation="g",
            generated_at=MutableClock()().replace(tzinfo=None),
        ))
    client.app.state.clock.now = MutableClock()() + timedelta(days=1)
    body = queue(client, TODAY + timedelta(days=1))
    assert body["counts"]["due"] == 1 and body["counts"]["new_available"] == 1
    assert [item["kind"] for item in body["items"]] == ["lichess", "own_mistake"]


def test_fila_nao_mostra_o_catalogo_de_outro_dono(tmp_path):
    client, _ = setup(tmp_path, source("a"))
    attempt(client, serve(client)["puzzle"]["id"], give_up=True)
    other = TestClient(build_app(tmp_path, username="bruno", clock=MutableClock()))
    later = MutableClock()() + timedelta(days=40)
    other.app.state.clock.now = later
    assert queue(other, later.date())["counts"]["due"] == 0


def test_catalogo_conta_na_atividade_mas_nao_no_rating_nem_no_mapa(tmp_path):
    client, _ = setup(tmp_path, source("a"), source("b"))
    before = client.get("/api/training/stats").json()
    for _ in range(2):
        attempt(client, serve(client)["puzzle"]["id"], move="e7e5")
    journey = client.get("/api/training/journey").json()
    assert journey["goal"]["done"] == 2 and journey["week_challenge"]["done"] == 2
    assert journey["total"] == 0 and journey["level"] == 1
    stats = client.get("/api/training/stats").json()
    assert stats["streak_days"] == 1 and stats["best_streak_days"] == 1
    for name in ("reviewed", "correct", "accuracy", "by_day", "by_theme", "by_phase", "rating", "solved_total"):
        assert stats[name] == before[name], name
    themes = client.get("/api/training/themes").json()["themes"]
    assert all(item["rating"] is None and item["total"] == 0 and item["accuracy"] is None for item in themes)


def test_outro_dono_nao_herda_a_atividade(tmp_path):
    client, _ = setup(tmp_path, source("a"))
    attempt(client, serve(client)["puzzle"]["id"], move="e7e5")
    other = TestClient(build_app(tmp_path, username="bruno", clock=MutableClock()))
    assert other.get("/api/training/journey").json()["goal"]["done"] == 0
    assert other.get("/api/training/stats").json()["streak_days"] == 0
