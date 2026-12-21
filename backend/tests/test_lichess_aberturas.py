import json
from collections import Counter

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text, update

from app.db.database import create_db_engine
from app.db.models import Game, LichessPuzzle
from app.services.aberturas import get_theory
from app.services.lichess_aberturas import OpeningFamilies
from tests.lichess_support import catalog, database, row, run, write_csv
from tests.puzzle_support import MutableClock, build_app, seed_game

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
OPENINGS = "/api/training/openings"
NEXT = f"{OPENINGS}/puzzle"
SICILIAN = "Sicilian_Defense Sicilian_Defense_Najdorf_Variation"
LONDON = "Queens_Pawn_Game Queens_Pawn_Game_London_System"


@pytest.mark.parametrize("opening, family", [
    (SICILIAN, "Sicilian Defense"),
    ("Queens_Pawn_Game", "Queen's Pawn Game"),
    ("Caro-Kann_Defense", "Caro-Kann Defense"),
    ("Grunfeld_Defense", "Grünfeld Defense"),
    (LONDON, "London System"),
    ("Queens_Pawn_Game Queens_Pawn_Game_Accelerated_London_System", "London System"),
    ("Indian_Defense Indian_Defense_London_System", "London System"),
    ("Queens_Pawn_Game Queens_Pawn_Game_Colle_System", "Colle System"),
    ("Queens_Pawn_Game Queens_Pawn_Game_Chigorin_Variation", "Queen's Pawn Game"),
    ("Indian_Defense Indian_Defense_Budapest_Defense", "Indian Defense"),
    ("Sicilian_Defense Sicilian_Defense_London_System", "Sicilian Defense"),
    ("Russian_Game Russian_Game_Classical_Attack", "Petrov's Defense"),
    ("Englund_Gambit_Complex", "Englund Gambit"),
    ("Giuoco_Piano", "Italian Game"),
    ("Kings_Indian_Attack_with_e6", "King's Indian Attack"),
    ("Crab_Opening", "Crab Opening"),
    ("Kings_Pawn", "King's Pawn Game"),
    ("Kings_Pawn Kings_Pawn_Game_Leonardis_Variation", "King's Pawn Game"),
    ("System System_Double_Duck_Formation", "Bird Opening"),
    ("System_Double_Duck_Formation", "Bird Opening"),
    ("System System_Unknown_Setup", "System Unknown Setup"),
    ("Gedults_Opening", "Gedults Opening"),
    ("Guatemala_Defense", "Guatemala Defense"),
    ("Bronstein_Gambit", "Bronstein Gambit"),
])
def test_familia_do_lichess_casa_com_a_do_app(opening, family):
    assert OpeningFamilies(get_theory()).of_opening(opening) == family


def sicilians(count, **options):
    return [row(f"s{n:03}", opening=SICILIAN, **options) for n in range(count)]


def imported(tmp_path, monkeypatch, rows, *args, name="lichess.db"):
    url = database(tmp_path, monkeypatch, name)
    assert run(write_csv(tmp_path, rows), *args) == 0
    return catalog(create_db_engine(url))


def test_cota_por_abertura_nao_muda_a_amostra_dos_temas(tmp_path, monkeypatch):
    rows = sicilians(30) + [row(f"f{n:03}") for n in range(30)]
    without = imported(tmp_path, monkeypatch, rows, "--por-tema", 5, "--por-abertura", 0, name="sem.db")
    with_quota = imported(tmp_path, monkeypatch, rows, "--por-tema", 5, "--por-abertura", 12, name="com.db")
    themed = {key: item["catalog_theme"] for key, item in with_quota.items() if item["catalog_theme"]}
    assert themed == {key: item["catalog_theme"] for key, item in without.items()} and len(themed) == 5
    assert sum(bool(item["opening"]) for item in with_quota.values()) == 12


def test_cota_conta_o_que_o_tema_ja_trouxe(tmp_path, monkeypatch):
    rows = sicilians(10) + [row(f"c{n:03}", "crushing", opening=SICILIAN) for n in range(20)]
    args = ("--por-tema", 10, "--rating", "1400-1599", "--por-abertura")
    stored = imported(tmp_path, monkeypatch, rows, *args, 8)
    assert len(stored) == 10 and all(item["catalog_theme"] == "fork" for item in stored.values())
    stored = imported(tmp_path, monkeypatch, rows, *args, 13, name="mais.db")
    assert Counter(item["catalog_theme"] for item in stored.values()) == {"fork": 10, "": 3}


def test_puzzle_sem_tema_do_catalogo_entra_pela_abertura(tmp_path, monkeypatch, capsys):
    rows = [row("semtema", "crushing short", opening=SICILIAN), row("semnada", "crushing short")]
    stored = imported(tmp_path, monkeypatch, rows)
    assert list(stored) == ["semtema"] and stored["semtema"]["catalog_theme"] == ""
    output = capsys.readouterr().out
    assert "0 puzzles escolhidos em 0 temas" in output and "Mais 1 puzzles" in output


def test_cota_por_familia_inclui_o_london_e_espalha_por_rating(tmp_path, monkeypatch):
    rows = [row(f"q{n:02}", "crushing", opening="Queens_Pawn_Game", rating=1500) for n in range(10)]
    rows += [row(f"l{n:02}", "crushing", opening=LONDON, rating=650) for n in range(10)]
    rows += [row(f"h{n:02}", "crushing", opening=LONDON, rating=1050) for n in range(10)]
    stored = imported(tmp_path, monkeypatch, rows, "--por-abertura", 4, "--rating", "600-1199")
    assert Counter(item["rating"] for item in stored.values()) == {650: 3, 1050: 1}
    stored = imported(tmp_path, monkeypatch, rows, "--por-abertura", 4, name="todos.db")
    assert Counter(item["opening"] for item in stored.values()) == {"Queens_Pawn_Game": 4, LONDON: 4}


def test_por_abertura_vai_para_o_registro_e_recusa_negativo(tmp_path, monkeypatch):
    url = database(tmp_path, monkeypatch)
    path = write_csv(tmp_path, sicilians(3))
    with pytest.raises(SystemExit):
        run(path, "--por-abertura", -1)
    assert run(path, "--por-abertura", 7) == 0
    with create_db_engine(url).connect() as connection:
        params = connection.execute(text("SELECT params FROM lichess_imports")).scalar_one()
    assert json.loads(params)["per_opening"] == 7


def source(lichess_id, opening, theme="", rating=1200):
    return LichessPuzzle(
        lichess_id=lichess_id, fen=START, moves="e2e4 e7e5", rating=rating, popularity=95, nb_plays=5000,
        tags="crushing opening", opening=opening, catalog_theme=theme,
    )


def setup(tmp_path, *puzzles):
    app = build_app(tmp_path, username="alice", clock=MutableClock())
    with app.state.session_factory.begin() as session:
        session.add_all(puzzles)
    return TestClient(app), app


def games(app, family, count, username="alice"):
    for number in range(count):
        game_id = seed_game(app, ["e2e4"], uuid=f"{username}-{family}-{number}", username=username)
        with app.state.session_factory.begin() as session:
            session.execute(update(Game).where(Game.id == game_id).values(opening_family=family))


def listed(client):
    response = client.get(OPENINGS)
    assert response.status_code == 200, response.text
    return response.json()


def serve(client, family):
    response = client.post(NEXT, json={"family": family})
    assert response.status_code == 200, response.text
    return response.json()["puzzle"]


def solve(client, puzzle_id, **body):
    response = client.post(f"/api/puzzles/{puzzle_id}/attempts", json=body or {"move": "e7e5"})
    assert response.status_code == 200, response.text
    return response.json()


def test_lista_vem_na_ordem_das_suas_partidas(tmp_path):
    client, app = setup(
        tmp_path, source("c1", "Caro-Kann_Defense"), source("s1", SICILIAN), source("s2", "Sicilian_Defense", "fork"),
        source("f1", "French_Defense"), source("f2", "French_Defense"), source("x", None, "fork"),
    )
    games(app, "Caro-Kann Defense", 2)
    games(app, "French Defense", 1, username="bob")
    body = listed(client)
    assert body["available"] is True
    assert body["openings"] == [
        {"family": "Caro-Kann Defense", "total": 1, "solved": 0, "games": 2},
        {"family": "French Defense", "total": 2, "solved": 0, "games": 0},
        {"family": "Sicilian Defense", "total": 2, "solved": 0, "games": 0},
    ]


def test_ordem_e_mais_partidas_depois_mais_puzzles_e_so_por_fim_o_nome(tmp_path):
    client, app = setup(
        tmp_path, source("c1", "Caro-Kann_Defense"), source("s1", SICILIAN), source("f1", "French_Defense"),
        source("i1", "Italian_Game"), source("i2", "Italian_Game"),
    )
    games(app, "Caro-Kann Defense", 1)
    games(app, "Sicilian Defense", 2)
    ordem = [(item["family"], item["games"], item["total"]) for item in listed(client)["openings"]]
    assert ordem == [
        ("Sicilian Defense", 2, 1), ("Caro-Kann Defense", 1, 1), ("Italian Game", 0, 2), ("French Defense", 0, 1),
    ]


def test_sem_puzzle_com_abertura_a_lista_vem_vazia(tmp_path):
    client, _ = setup(tmp_path, source("x", None, "fork"))
    body = listed(client)
    assert (body["available"], body["openings"]) == (False, [])


def test_proximo_puzzle_e_so_da_familia_pedida(tmp_path):
    client, _ = setup(
        tmp_path, source("l1", LONDON), source("q1", "Queens_Pawn_Game", rating=1201),
        source("s1", SICILIAN, rating=1202), source("x", None, "fork", rating=1203),
    )
    assert {serve(client, "London System")["rating"] for _ in range(8)} == {1200}
    assert {serve(client, "Queen's Pawn Game")["rating"] for _ in range(8)} == {1201}
    assert serve(client, "Sicilian Defense")["kind"] == "lichess"


def test_tentativa_conta_resolvido_e_esgota_a_abertura(tmp_path):
    client, _ = setup(tmp_path, source("s1", SICILIAN), source("s2", "Sicilian_Defense"), source("f", "French_Defense"))
    first = serve(client, "Sicilian Defense")
    assert client.get(f"/api/puzzles/{first['id']}/hint").json()["square"] == "e7"
    assert solve(client, first["id"])["correct"]
    second = serve(client, "Sicilian Defense")
    assert second["id"] != first["id"]
    solve(client, second["id"], give_up=True)
    counts = {item["family"]: item["solved"] for item in listed(client)["openings"]}
    assert counts == {"Sicilian Defense": 1, "French Defense": 0}
    assert serve(client, "Sicilian Defense")["id"] == second["id"]


def test_abertura_toda_resolvida_da_404(tmp_path):
    client, _ = setup(tmp_path, source("s1", SICILIAN), source("f", "French_Defense"))
    solve(client, serve(client, "Sicilian Defense")["id"])
    response = client.post(NEXT, json={"family": "Sicilian Defense"})
    assert response.status_code == 404 and response.json()["error"]["code"] == "catalog_empty"


def test_erros_do_proximo_puzzle(tmp_path):
    client, _ = setup(tmp_path)
    response = client.post(NEXT, json={"family": "Sicilian Defense"})
    assert response.status_code == 409 and response.json()["error"]["code"] == "catalog_not_imported"
    (tmp_path / "outro").mkdir()
    client, _ = setup(tmp_path / "outro", source("s1", SICILIAN))
    assert client.post(NEXT, json={"family": "Nada"}).status_code == 404
    for body in ({}, {"family": ""}, {"family": "x" * 101}, {"family": "Sicilian Defense", "today": "ontem"}):
        assert client.post(NEXT, json=body).status_code == 422, body


def test_temas_nao_contam_os_extras_da_abertura(tmp_path):
    client, _ = setup(tmp_path, source("a", SICILIAN, "fork"), source("b", SICILIAN))
    themes = {item["theme"]: item["total"] for item in client.get("/api/training/catalog").json()["themes"]}
    assert themes["fork"] == 1 and sum(themes.values()) == 1
    assert listed(client)["openings"][0]["total"] == 2


def test_reimportar_preserva_tentativas_e_resolvidos(tmp_path, monkeypatch):
    client, app = setup(tmp_path, source("s001", SICILIAN, "fork"))
    solve(client, serve(client, "Sicilian Defense")["id"])
    url = f"sqlite:///{app.state.session_factory.kw['bind'].url.database}"
    monkeypatch.setenv("DATABASE_URL", url)
    assert run(write_csv(tmp_path, sicilians(5)), "--por-abertura", 5) == 0
    assert listed(client)["openings"] == [{"family": "Sicilian Defense", "total": 5, "solved": 1, "games": 0}]
    assert client.get("/api/training/catalog").json()["stats"]["attempts"] == 1
