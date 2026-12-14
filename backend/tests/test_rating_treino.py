from datetime import date

from app.services.rating import Attempt, current_rating, delta_of, difficulty_of, points_of
from tests.test_treino import add, attempt, make_client, progress

SOLUTION = "g7g6"


def test_dificuldade_e_pontos():
    assert difficulty_of("hanging", "white", None) == "easy"
    assert difficulty_of("mate", "black", -1) == "easy"
    assert difficulty_of("mate", "white", 3) == "hard"
    assert difficulty_of("mate", "white", 2) == "medium"
    assert difficulty_of("fork", "white", None) == "medium"
    assert difficulty_of("fork", "white", -5) == "medium"
    assert difficulty_of("other", "white", None) == "hard"
    assert (points_of(None, "easy"), points_of(1500, "medium"), points_of(1500, "hard")) == (1050, 1500, 1650)


def test_elo_com_pontos_iguais_ao_rating_e_sequencia_fixa():
    assert (delta_of(1200, 1200, True), delta_of(1200, 1200, False)) == (8, -8)

    def one(result):
        return Attempt(1, date(2026, 12, 1), result, "fork", "opening", 1200, 1200, 1)

    sequence = [one("correct"), one("wrong"), one("correct"), one("hinted")]
    assert current_rating(sequence) == current_rating(list(sequence))
    assert current_rating([one("correct")]) == 1208
    assert current_rating([one("hinted")]) == current_rating([one("gave_up")]) == 1192
    assert current_rating([]) is None


def test_dica_grava_hinted_e_nao_sobe_a_caixa(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    puzzle_id = add(app, game_id)[0]
    with client:
        hint = client.get(f"/api/puzzles/{puzzle_id}/hint").json()
        before = client.get(f"/api/puzzles/{puzzle_id}").json()
        result = attempt(client, puzzle_id, move=SOLUTION, hinted=True).json()
        after = client.get(f"/api/puzzles/{puzzle_id}").json()
        stats = client.get("/api/training/stats").json()
        themes = client.get("/api/training/themes").json()

    assert hint == {"puzzle_id": puzzle_id, "square": "g7"}
    assert before["rating"]["current"] is None
    assert before["rating"]["gain"] > 0 > before["rating"]["loss"]
    assert result["correct"] is True and result["solution"]["uci"] == SOLUTION
    assert (progress(app, puzzle_id).box, progress(app, puzzle_id).hits) == (1, 0)
    assert after["rating"]["gain"] is None and after["rating"]["loss"] is None
    assert after["rating"]["current"] == stats["rating"]["current"]
    assert (stats["reviewed"], stats["correct"], stats["solved_total"]) == (1, 0, 0)
    assert [row["box"] for row in stats["by_box"]] == [1, 2, 3, 4, 5]
    assert sum(row["reviewed"] for row in stats["by_phase"]) == stats["reviewed"]
    assert sum(row["reviewed"] for row in stats["by_theme_phase"]) == stats["reviewed"]
    assert len(stats["rating"]["weekly"]) == 12 and len(themes["themes"]) == 6
    assert themes["recent_games"] == 20


def test_filtro_por_dificuldade(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    add(app, game_id, theme="hanging")
    add(app, game_id, start_ply=20, theme="other")
    with client:
        easy = client.get("/api/puzzles", params={"difficulty": "easy"}).json()
        hard = client.get("/api/puzzles", params={"difficulty": "hard"}).json()
        bad = client.get("/api/puzzles", params={"difficulty": "x"})

    assert [item["difficulty"] for item in easy["items"]] == ["easy"]
    assert [item["difficulty"] for item in hard["items"]] == ["hard"]
    assert easy["items"][0]["rating"] < hard["items"][0]["rating"]
    assert bad.status_code == 422
