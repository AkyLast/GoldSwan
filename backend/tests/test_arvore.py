"""Etapa 4: árvore de aberturas, partidas por posição, ranking e repertório."""

import threading
from datetime import datetime

import chess
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text

from app.db.models import Game, Move
from app.services.indice import apply_index
from tests.conftest import build_test_app

# Posição de partida da maioria dos testes: depois de 1. d4 d5 (vez das brancas).
LINE = "d2d4,d7d5"


def add_game(
    app,
    moves: str,
    *,
    color: str = "white",
    result: str = "win",
    day: int = 1,
    time_class: str = "rapid",
    evals: dict[int, tuple[int | None, int | None]] | None = None,  # ply -> (cp, mate) depois
    username: str = "alice",
) -> int:
    pgn = f'[Event "x"]\n\n{moves} *'
    with app.state.session_factory.begin() as session:
        game = Game(
            username=username,
            uuid=f"{username}-{session.query(Game).count()}",
            url="u",
            end_time=datetime(2026, 12, day, 12, 0),
            color=color,
            opponent="bob",
            result=result,
            result_detail="x",
            rated=True,
            time_class=time_class,
            time_control="600",
            pgn=pgn,
            raw_json="{}",
        )
        apply_index(game)
        session.add(game)
        session.flush()
        for ply, (cp, mate) in (evals or {}).items():
            session.add(
                Move(
                    game_id=game.id, ply=ply, move_number=(ply + 1) // 2,
                    color="white" if ply % 2 else "black", san="x", uci="x",
                    fen_before=chess.STARTING_FEN, eval_after_cp=cp, eval_after_mate=mate,
                    phase="opening", win_chance_loss=0.0,
                )
            )
        return game.id


@pytest.fixture
def app(tmp_path):
    return build_test_app(tmp_path)


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        app.state.index_manager.wait(10)
        yield test_client


def get(client, path: str, **params) -> dict:
    response = client.get(f"/api{path}", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def by_uci(body: dict) -> dict:
    return {move["uci"]: move for move in body["moves"]}


def test_position_counts_theory_and_ended_here(app, client):
    add_game(app, "1. d4 d5 2. Bf4 Nf6", result="win", day=1)
    add_game(app, "1. d4 d5 2. a3 e6", result="loss", day=2)
    last = add_game(app, "1. d4 d5 2. a3 c6", result="draw", day=3)
    add_game(app, "1. d4 d5", result="loss", day=4)  # terminou na posição
    add_game(app, "1. d4 d5 2. Bf4", color="black")  # outra cor: não conta
    add_game(app, "1. d4 d5 2. Bf4", username="outro")  # outro usuário: não conta

    body = get(client, "/openings/position", color="white", line=LINE)
    assert body["user_to_move"] is True and body["in_theory"] is True
    assert [m["san"] for m in body["line"]] == ["d4", "d5"]
    assert body["fen"] == "rnbqkbnr/ppp1pppp/8/3p4/3P4/8/PPP1PPPP/RNBQKBNR w KQkq - 0 2"
    assert body["opening"]["name"] == "Queen's Pawn Game"
    assert body["stats"] == {
        "games": 4, "wins": 1, "draws": 1, "losses": 2, "score": 0.375, "ended_here": 1
    }

    moves = by_uci(body)
    assert [m["uci"] for m in body["moves"][:2]] == ["a2a3", "c1f4"]  # mais jogados primeiro
    assert (moves["a2a3"]["games"], moves["a2a3"]["in_theory"]) == (2, False)
    assert moves["a2a3"]["opening"]["name"] == "Queen's Pawn Game"  # herdado da linha
    assert moves["c1f4"]["opening"]["family"] == "London System"
    never = moves["c2c4"]  # teoria nunca jogada
    assert (never["games"], never["score"], never["in_theory"]) == (0, None, True)
    assert never["opening"]["name"] == "Queen's Gambit"

    exits = body["theory_exits"]
    # a3 (2 partidas, usuário); Nf6 após 2.Bf4 também sai da base (adversário).
    assert (exits["by_user"], exits["by_opponent"], exits["none"]) == (2, 1, 1)
    assert exits["top"][0] == {
        "ply": 3, "move_number": 2, "by_user": True, "uci": "a2a3", "san": "a3",
        "games": 2, "score": 0.25, "example": {"game_id": last, "ply": 3},
        "line": [{"uci": "d2d4", "san": "d4"}, {"uci": "d7d5", "san": "d5"}],
    }


def test_average_win_chance_is_from_the_user_side_and_handles_mate(app, client):
    # Usuário de brancas: mate a favor (100) e avaliação 0 (50). Uma sem análise.
    add_game(app, "1. d4 d5 2. Bf4", evals={3: (None, 5)})
    add_game(app, "1. d4 d5 2. Bf4", evals={3: (0, None)})
    add_game(app, "1. d4 d5 2. Bf4")
    move = by_uci(get(client, "/openings/position", color="white", line=LINE))["c1f4"]
    assert (move["games"], move["analyzed_games"], move["avg_win_chance"]) == (3, 2, 75.0)

    # Usuário de pretas, olhando o lance do ADVERSÁRIO: mate das brancas vale 0 para ele.
    add_game(app, "1. d4 d5 2. Bf4", color="black", evals={3: (None, 2)})
    move = by_uci(get(client, "/openings/position", color="black", line=LINE))["c1f4"]
    assert (move["analyzed_games"], move["avg_win_chance"]) == (1, 0.0)


def test_transpositions_share_the_numbers_and_filters_apply(app, client):
    add_game(app, "1. d4 d5 2. c4 e6", day=1, time_class="blitz")
    add_game(app, "1. c4 e6 2. d4 d5", day=20)
    line = "d2d4,d7d5,c2c4,e7e6"
    assert get(client, "/openings/position", color="white", line=line)["stats"]["games"] == 2
    blitz = get(client, "/openings/position", color="white", line=line, time_class="blitz")
    assert blitz["stats"]["games"] == 1
    recent = get(client, "/openings/position", color="white", line=line, **{"from": "2026-12-10"})
    assert recent["stats"]["games"] == 1


def test_position_games(app, client):
    older = add_game(app, "1. d4 d5 2. a3 e6", result="loss", day=1)
    newer = add_game(app, "1. d4 d5", day=2)

    body = get(client, "/openings/position/games", color="white", line=LINE)
    assert body["total"] == 2
    assert [g["id"] for g in body["games"]] == [newer, older]
    assert (body["games"][0]["move"], body["games"][0]["ply"]) == (None, 3)
    assert body["games"][0]["theory_exit"] is None
    assert body["games"][1]["move"] == {"uci": "a2a3", "san": "a3"}
    assert body["games"][1]["theory_exit"] == {
        "ply": 3, "move_number": 2, "by_user": True, "uci": "a2a3", "san": "a3"
    }

    filtered = get(client, "/openings/position/games", color="white", line=LINE, move="a2a3")
    assert [g["id"] for g in filtered["games"]] == [older]
    page = get(client, "/openings/position/games", color="white", line=LINE, limit=1, offset=1)
    assert (page["total"], [g["id"] for g in page["games"]]) == (2, [older])


def test_ranking_groups_families_and_gives_the_most_played_entry_line(app, client):
    add_game(app, "1. d4 d5 2. Bf4", result="win")
    add_game(app, "1. d4 d5 2. Nf3 Nf6 3. Bf4", result="loss")
    add_game(app, "1. d4 d5 2. Nf3 Nf6 3. Bf4", result="loss")
    add_game(app, "1. e4 c5", result="win")
    add_game(app, "")  # sem lances: "Desconhecida" não entra

    openings = get(client, "/openings/ranking", color="white")["openings"]
    assert [(o["family"], o["games"]) for o in openings] == [
        ("London System", 3), ("Sicilian Defense", 1)
    ]
    assert [m["san"] for m in openings[0]["line"]] == ["d4", "d5", "Nf3", "Nf6", "Bf4"]
    assert openings[0]["score"] == 0.3333
    assert len(get(client, "/openings/ranking", color="white", min_games=2)["openings"]) == 1


def test_empty_database(client):
    body = get(client, "/openings/position", color="white")
    assert body["stats"]["games"] == 0 and body["stats"]["score"] is None
    assert body["line"] == [] and body["opening"] is None
    assert len(body["moves"]) == 20 and all(m["games"] == 0 for m in body["moves"])
    assert body["theory_exits"] == {"by_user": 0, "by_opponent": 0, "none": 0, "top": []}
    assert body["index"] == {"state": "idle", "total_games": 0, "pending_games": 0}
    assert get(client, "/openings/ranking", color="black")["openings"] == []
    assert get(client, "/openings/position/games", color="black")["games"] == []
    assert get(client, "/repertoire", color="white")["entries"] == []
    assert get(client, "/repertoire/deviations", color="white")["total"] == 0
    # Fora da base e nunca jogada.
    out = get(client, "/openings/position", color="white", line="a2a3,h7h5,a3a4,h5h4,a4a5,h4h3")
    assert out["moves"] == [] and out["in_theory"] is False


@pytest.mark.parametrize(
    "path",
    [
        "/openings/position",
        "/openings/ranking",
        "/openings/position?color=green",
        "/openings/position?color=white&line=e2e5",
        "/openings/position?color=white&line=0000",
        "/openings/position?color=white&line=e2e4,",
        "/openings/position?color=white&line=" + ",".join(["g1f3,g8f6,f3g1,f6g8"] * 11),
        "/openings/position?color=white&time_class=classical",
        "/openings/position/games?color=white&move=e2e5",
        "/openings/position/games?color=white&limit=101",
        "/openings/ranking?color=white&from=2026-12-10&to=2026-12-01",
        "/repertoire",
        "/repertoire/deviations",
    ],
)
def test_invalid_parameters(client, path):
    response = client.get(f"/api{path}")
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "invalid_parameter"


def test_requires_configured_user(tmp_path):
    app = build_test_app(tmp_path, username=None)
    with TestClient(app) as client:
        for path in ("/openings/index", "/openings/position?color=white", "/repertoire?color=white"):
            assert client.get(f"/api{path}").json()["error"]["code"] == "user_not_configured"


def put(client, line: list[str], move: str, color: str = "white"):
    return client.put("/api/repertoire", json={"color": color, "line": line, "move": move})


def test_repertoire_save_replace_remove(app, client):
    add_game(app, "1. d4 d5 2. Bf4")
    add_game(app, "1. d4 d5 2. a3")
    saved = put(client, ["d2d4", "d7d5"], "c1f4")
    assert saved.status_code == 200
    assert saved.json()["move"] == {"uci": "c1f4", "san": "Bf4"}
    assert saved.json()["updated_at"] == "2026-12-08T12:00:00Z"

    [entry] = get(client, "/repertoire", color="white")["entries"]
    assert (entry["followed"], entry["deviated"]) == (1, 1)
    assert entry["opening"]["name"] == "Queen's Pawn Game"
    node = get(client, "/openings/position", color="white", line=LINE)
    assert node["repertoire_move"] == {"uci": "c1f4", "san": "Bf4"}
    assert by_uci(node)["c1f4"]["in_repertoire"] is True
    assert get(client, "/repertoire", color="black")["entries"] == []

    put(client, ["d2d4", "d7d5"], "a2a3")  # troca
    [entry] = get(client, "/repertoire", color="white")["entries"]
    assert (entry["move"]["uci"], entry["followed"]) == ("a2a3", 1)

    # Mesma posição por outra ordem de lances: continua sendo uma marca só.
    put(client, ["d2d4", "d7d5", "c2c4", "e7e6"], "b1c3")
    put(client, ["c2c4", "e7e6", "d2d4", "d7d5"], "g1f3")
    entries = get(client, "/repertoire", color="white")["entries"]
    assert [e["move"]["uci"] for e in entries] == ["g1f3", "a2a3"]  # ordenadas pela linha

    url = f"/api/repertoire?color=white&line={LINE}"
    assert client.delete(url).json() == {"removed": True}
    assert client.delete(url).json() == {"removed": False}


@pytest.mark.parametrize(
    "body",
    [
        {"color": "white", "line": ["d2d4"], "move": "d7d5"},  # vez do adversário
        {"color": "black", "line": [], "move": "e2e4"},
        {"color": "white", "line": [], "move": "e2e5"},  # ilegal
        {"color": "white", "line": ["e2e5"], "move": "e2e4"},
        {"color": "white", "line": []},  # incompleto
        {"color": "white", "line": ["g1f3"] * 40, "move": "e2e4"},
    ],
)
def test_repertoire_rejects_bad_mark(client, body):
    response = client.put("/api/repertoire", json=body)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "invalid_parameter"


def test_deviations_count_once_per_game_at_the_first_one(app, client):
    put(client, [], "d2d4")
    put(client, ["d2d4", "d7d5"], "c1f4")
    followed = add_game(app, "1. d4 d5 2. Bf4", day=1)
    twice = add_game(app, "1. e4 e5", day=2)  # desvia logo no lance 1
    second = add_game(app, "1. d4 d5 2. a3", result="loss", day=3)
    add_game(app, "1. d4 d5", day=4)  # terminou na posição: não segue nem desvia nela
    add_game(app, "1. d4 Nf6 2. a3", day=5)  # o adversário foi por outro caminho

    body = get(client, "/repertoire/deviations", color="white")
    assert (body["marked_positions"], body["games_reached"], body["total"]) == (2, 5, 2)
    assert [d["game"]["id"] for d in body["deviations"]] == [second, twice]
    assert body["deviations"][0] == {
        "game": {
            "id": second, "end_time": "2026-12-03T12:00:00Z", "opponent": "bob",
            "result": "loss", "time_class": "rapid",
        },
        "ply": 3,
        "move_number": 2,
        "line": [{"uci": "d2d4", "san": "d4"}, {"uci": "d7d5", "san": "d5"}],
        "played": {"uci": "a2a3", "san": "a3"},
        "expected": {"uci": "c1f4", "san": "Bf4"},
    }
    assert followed not in [d["game"]["id"] for d in body["deviations"]]
    page = get(client, "/repertoire/deviations", color="white", limit=1, offset=1)
    assert [d["game"]["id"] for d in page["deviations"]] == [twice]
    assert get(client, "/repertoire/deviations", color="white", to="2026-12-02")["total"] == 1


def test_deviation_line_keeps_repeated_moves(app, client):
    # game_positions pula posições repetidas; o caminho do desvio precisa vir inteiro.
    put(client, ["g1f3", "g8f6", "f3g1", "f6g8", "e2e4", "e7e5"], "g1f3")
    add_game(app, "1. Nf3 Nf6 2. Ng1 Ng8 3. e4 e5 4. a3")
    [deviation] = get(client, "/repertoire/deviations", color="white")["deviations"]
    assert [m["san"] for m in deviation["line"]] == ["Nf3", "Nf6", "Ng1", "Ng8", "e4", "e5"]
    assert (deviation["ply"], deviation["played"]["san"]) == (7, "a3")


def test_partida_que_repete_posicao_conta_somente_a_primeira_vez(app, client):
    # A partida volta à posição inicial no lance 5 e à de 1. Nf3 no lance 6: cada uma vale uma vez.
    repetida = add_game(app, "1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3 Nf6")
    simples = add_game(app, "1. Nf3 Nf6")

    body = get(client, "/openings/position", color="white", line="")
    assert body["user_to_move"] is True
    assert body["stats"]["games"] == 2  # uma por partida, não uma por passagem
    moves = by_uci(body)
    assert moves["g1f3"]["games"] == 2

    games = get(client, "/openings/position/games", color="white", line="")
    assert games["total"] == 2
    assert {g["id"] for g in games["games"]} == {repetida, simples}


def test_repertoire_put_422_fora_da_vez_do_usuario(client):
    # Na posição inicial é vez das brancas: pretas não podem marcar ali.
    response = client.put("/api/repertoire", json={"color": "black", "line": [], "move": "d2d4"})
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "invalid_parameter"

    # Depois de 1. d4 é vez das pretas: brancas não podem marcar ali.
    response = client.put(
        "/api/repertoire", json={"color": "white", "line": ["d2d4"], "move": "e7e5"}
    )
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "invalid_parameter"


def test_chance_media_do_usuario_de_pretas_no_proprio_mate_e_no_lance_do_adversario(app, client):
    # Lance do usuário: 1. f3 e5 2. g4 Qh4#. Mate no tabuleiro (mate = 0) vale 100 para quem o deu.
    add_game(app, "1. f3 e5 2. g4 Qh4#", color="black", result="win", evals={4: (None, 0)})
    mate = by_uci(get(client, "/openings/position", color="black", line="f2f3,e7e5,g2g4"))["d8h4"]
    assert (mate["analyzed_games"], mate["avg_win_chance"]) == (1, 100.0)

    # Lance do adversário: +200 para as brancas é 67,6 para elas, logo 32,4 para o usuário.
    add_game(app, "1. d4 d5 2. Bf4", color="black", evals={3: (200, None)})
    opponent = by_uci(get(client, "/openings/position", color="black", line=LINE))["c1f4"]
    assert (opponent["analyzed_games"], opponent["avg_win_chance"]) == (1, 32.4)


def test_saida_da_teoria_vale_a_ultima_apos_volta_por_transposicao(app, client):
    # Partida A sai da teoria em 2... Nf6 e nunca mais volta.
    primeira = add_game(app, "1. d4 d5 2. Bf4 Nf6")
    # Partida B sai em 2... Nf6, volta em 3. Nf3 e sai de novo em 3... c6: vale a última saída.
    segunda = add_game(app, "1. d4 d5 2. Bf4 Nf6 3. Nf3 c6")

    body = get(client, "/openings/position/games", color="white", line=LINE)
    games = {g["id"]: g for g in body["games"]}
    assert games[primeira]["theory_exit"] == {
        "ply": 4,
        "move_number": 2,
        "by_user": False,
        "uci": "g8f6",
        "san": "Nf6",
    }
    assert games[segunda]["theory_exit"] == {
        "ply": 6,
        "move_number": 3,
        "by_user": False,
        "uci": "c7c6",
        "san": "c6",
    }


def test_trocar_e_remover_marca_atualiza_desvios(app, client):
    put(client, ["d2d4", "d7d5"], "c1f4")  # marca Bf4
    segue = add_game(app, "1. d4 d5 2. Bf4", day=1)
    desvia = add_game(app, "1. d4 d5 2. a3", result="loss", day=3)

    body = get(client, "/repertoire/deviations", color="white")
    assert [d["game"]["id"] for d in body["deviations"]] == [desvia]
    assert body["total"] == 1

    put(client, ["d2d4", "d7d5"], "a2a3")  # troca a marca: a3 passa a ser a seguida
    body = get(client, "/repertoire/deviations", color="white")
    assert [d["game"]["id"] for d in body["deviations"]] == [segue]
    assert body["total"] == 1

    url = f"/api/repertoire?color=white&line={LINE}"
    assert client.delete(url).json() == {"removed": True}
    assert get(client, "/repertoire/deviations", color="white")["total"] == 0


def test_filtros_ritmo_e_periodo_aplicados_aos_lances(app, client):
    add_game(app, "1. d4 d5 2. a3 e6", day=1, time_class="blitz")
    add_game(app, "1. d4 d5 2. a3 e6", day=20, time_class="rapid")

    moves = by_uci(get(client, "/openings/position", color="white", line=LINE))
    assert moves["a2a3"]["games"] == 2

    blitz = by_uci(get(client, "/openings/position", color="white", line=LINE, time_class="blitz"))
    assert blitz["a2a3"]["games"] == 1

    recente = by_uci(
        get(client, "/openings/position", color="white", line=LINE, **{"from": "2026-12-10"})
    )
    assert recente["a2a3"]["games"] == 1


def test_simultaneous_marks_on_the_same_position(app, client):
    # Uma barreira segura os dois PUT logo antes do INSERT: nenhum viu a marca do outro.
    barrier = threading.Barrier(2, timeout=10)

    def wait_for_the_other(_conn, _cursor, statement, *_args):
        if statement.startswith("INSERT INTO repertoire_moves"):
            barrier.wait()

    engine = app.state.session_factory.kw["bind"]
    event.listen(engine, "before_cursor_execute", wait_for_the_other)
    responses = []
    threads = [
        threading.Thread(target=lambda uci=uci: responses.append(put(client, [], uci)))
        for uci in ("d2d4", "e2e4")
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    event.remove(engine, "before_cursor_execute", wait_for_the_other)

    assert [response.status_code for response in responses] == [200, 200]
    [entry] = get(client, "/repertoire", color="white")["entries"]
    assert entry["move"]["uci"] in ("d2d4", "e2e4")


def test_same_exit_move_from_different_positions_is_told_apart_by_the_line(app, client):
    starts = {"1. d4 d5": ["d4", "d5"], "1. e4 e5": ["e4", "e5"], "1. c4 c5": ["c4", "c5"]}
    games = {add_game(app, f"{start} 2. h3"): sans for start, sans in starts.items()}
    exits = get(client, "/openings/position", color="white")["theory_exits"]
    assert exits["by_user"] == 3
    assert [(row["san"], row["ply"], row["games"]) for row in exits["top"]] == [("h3", 3, 1)] * 3
    for row in exits["top"]:  # a linha é a da partida de exemplo, sem o lance de saída
        assert [move["san"] for move in row["line"]] == games[row["example"]["game_id"]]


def test_exit_line_is_complete_when_the_game_repeated_a_position(app, client):
    add_game(app, "1. Nf3 Nf6 2. Ng1 Ng8 3. e4 e5 4. h3")
    [row] = get(client, "/openings/position", color="white")["theory_exits"]["top"]
    assert row["san"] == "h3"
    assert [m["san"] for m in row["line"]] == ["Nf3", "Nf6", "Ng1", "Ng8", "e4", "e5"]


def test_wal_settings(app):
    with app.state.session_factory() as session:
        assert session.execute(text("PRAGMA wal_autocheckpoint")).scalar() == 10000
        assert session.execute(text("PRAGMA journal_size_limit")).scalar() == 64 * 1024 * 1024


def test_reading_that_stops_inside_the_base_is_an_unknown_exit(app, client):
    # Vaivém de cavalos: depois de 40 meios-lances volta à posição inicial, que está na base.
    shuffle = " ".join(f"{n}. Nf3 Nf6 {n + 1}. Ng1 Ng8" for n in range(1, 23, 2))
    cut = add_game(app, shuffle, day=1)
    broken = add_game(app, "1. e4 e5 2. Ke8", day=2)  # lance ilegal logo depois de 1...e5
    add_game(app, "1. e4 e5", day=3)  # terminou de fato na base
    add_game(app, "1. d4 d5 2. h3", day=4)  # saiu

    body = get(client, "/openings/position", color="white")
    exits = body["theory_exits"]
    assert body["stats"]["games"] == 4
    assert (exits["by_user"], exits["by_opponent"], exits["none"]) == (1, 0, 1)
    assert [row["san"] for row in exits["top"]] == ["h3"]  # "e5" não é uma saída

    games = get(client, "/openings/position/games", color="white")["games"]
    unknown = {g["id"]: g["theory_exit"] for g in games if g["id"] in (cut, broken)}
    assert unknown == {cut: None, broken: None}


def test_stops_inside_the_base_but_exit_before_is_still_known(app, client):
    add_game(app, "1. d4 d5 2. h3 Ke6")  # lance ilegal, mas já tinha saído em 2.h3
    exits = get(client, "/openings/position", color="white")["theory_exits"]
    assert (exits["by_user"], exits["by_opponent"], exits["none"]) == (1, 0, 0)
    assert exits["top"][0]["san"] == "h3"
