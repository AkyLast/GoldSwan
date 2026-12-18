from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from app.db.models import Game, GameAnalysis, PuzzleAttempt
from app.services.chave_classes import accuracy_key
from app.services.consulta_partidas import PGN_TAIL, last_move_number
from tests.dicas_support import add_game
from tests.puzzle_support import MutableClock, build_app, make_puzzle

SHORT = "1. e4 e5 2. Nf3 Nc6"
LAST = datetime(2026, 12, 1, 12, 0)


def make_client(tmp_path, clock=None):
    app = build_app(tmp_path, clock=clock or MutableClock())
    return TestClient(app), app


def set_accuracy(app, game_id, value):
    with app.state.session_factory.begin() as session:
        analysis = session.get(GameAnalysis, game_id)
        analysis.accuracy_user, analysis.accuracy_opponent, analysis.accuracy_key = value, 50.0, accuracy_key()


def scored(app, value, **options):
    game_id = add_game(app, SHORT, **options)
    set_accuracy(app, game_id, value)
    return game_id


def test_resumo_vazio(tmp_path):
    client, _app = make_client(tmp_path)
    with client:
        body = client.get("/api/stats/summary").json()
    assert body["first_game_at"] is None and body["last_game_at"] is None
    assert body["by_time_class"] == []
    assert body["accuracy"] == {
        "average": None, "games": 0, "recent": None, "recent_games": 0, "previous": None, "previous_games": 0,
        "delta": None, "delta_state": "no_recent",
    }


def test_resumo_por_ritmo_e_datas_seguem_os_filtros(tmp_path):
    client, app = make_client(tmp_path)
    add_game(app, SHORT, time_class="blitz", result="win", end_time=LAST - timedelta(days=10), analysis=None)
    add_game(app, SHORT, time_class="blitz", result="loss", end_time=LAST, analysis=None)
    add_game(app, SHORT, time_class="rapid", result="draw", end_time=LAST - timedelta(days=5), analysis=None)
    with client:
        body = client.get("/api/stats/summary").json()
        only_blitz = client.get("/api/stats/summary", params={"time_class": "blitz"}).json()
        cut = client.get("/api/stats/summary", params={"to": "2026-11-28"}).json()

    assert body["by_time_class"] == [
        {"time_class": "blitz", "total": 2, "wins": 1, "draws": 0, "losses": 1, "score": 0.5},
        {"time_class": "rapid", "total": 1, "wins": 0, "draws": 1, "losses": 0, "score": 0.5},
    ]
    assert sum(item["total"] for item in body["by_time_class"]) == body["total"]
    assert body["first_game_at"] == "2026-11-21T12:00:00Z" and body["last_game_at"] == "2026-12-01T12:00:00Z"
    assert [item["time_class"] for item in only_blitz["by_time_class"]] == ["blitz"]
    assert cut["last_game_at"] == "2026-11-26T12:00:00Z"


def test_precisao_media_e_a_media_das_partidas_da_lista(tmp_path):
    client, app = make_client(tmp_path)
    add_game(app, "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5", losses={1: 12.0, 3: 4.0})
    add_game(app, "1. d4 d5 2. c4 e6", losses={3: 30.0})
    add_game(app, "1. c4 e5 2. Nc3 Nf6", color="black", losses={2: 7.0})
    add_game(app, SHORT, analysis=None)
    add_game(app, SHORT, analysis="failed")
    with client:
        app.state.class_count_manager.wait(timeout=60)
        games = client.get("/api/games").json()["games"]
        body = client.get("/api/stats/summary").json()

    values = [game["accuracy"]["user"] for game in games if game["accuracy"]]
    assert len(values) == 3
    assert body["accuracy"]["games"] == 3
    assert body["accuracy"]["average"] == round(sum(values) / 3, 1)


def test_janelas_de_30_dias_ancoradas_na_ultima_partida(tmp_path):
    client, app = make_client(tmp_path)
    scored(app, 90.0, end_time=LAST)
    scored(app, 70.0, end_time=LAST - timedelta(days=29))
    scored(app, 60.0, end_time=LAST - timedelta(days=30))
    scored(app, 40.0, end_time=LAST - timedelta(days=59))
    scored(app, 10.0, end_time=LAST - timedelta(days=60))
    scored(app, 99.0, end_time=LAST, time_class="blitz")
    with client:
        everything = client.get("/api/stats/summary", params={"time_class": "rapid"}).json()["accuracy"]
        old = client.get("/api/stats/summary", params={"time_class": "rapid", "to": "2026-10-31"}).json()["accuracy"]

    assert everything == {
        "average": 54.0, "games": 5, "recent": 80.0, "recent_games": 2, "previous": 50.0, "previous_games": 2,
        "delta": None, "delta_state": "few_games",
    }
    assert old["games"] == 2 and old["average"] == 25.0
    assert (old["recent"], old["previous"]) == (80.0, 50.0)


def test_precisao_de_regra_antiga_nao_entra_na_media(tmp_path):
    client, app = make_client(tmp_path)
    scored(app, 90.0)
    stale = scored(app, 10.0)
    with client:
        app.state.class_count_manager.wait(timeout=60)
        with app.state.session_factory.begin() as session:
            session.get(GameAnalysis, stale).accuracy_key = "antiga"
        accuracy = client.get("/api/stats/summary").json()["accuracy"]
    assert accuracy["games"] == 1 and accuracy["average"] == 90.0


def rename(app, game_id, **values):
    with app.state.session_factory.begin() as session:
        game = session.get(Game, game_id)
        for name, value in values.items():
            setattr(game, name, value)


def test_busca_por_adversario_ou_abertura(tmp_path):
    client, app = make_client(tmp_path)
    sicilian = add_game(app, "1. e4 c5 2. Nf3 d6", opponent="Fulano", analysis=None)
    italian = add_game(app, "1. e4 e5 2. Nf3 Nc6 3. Bc4", opponent="beltrano", result="loss", analysis=None)
    literal = add_game(app, "1. d4 d5", opponent="100%certo", analysis=None)
    rename(app, sicilian, opening_name="Defesa Alfa: Variante Beta", opening_family="Defesa Alfa")
    rename(app, italian, opening_name="Jogo Gama", opening_family="Jogo Gama")
    rename(app, literal, opening_name="Delta_um", opening_family="Delta")

    def found(**params):
        body = client.get("/api/games", params=params).json()
        assert body["total"] == len(body["games"])
        return {game["id"] for game in body["games"]}

    with client:
        assert found(q="fula") == {sicilian}
        assert found(q="VARIANTE bet") == {sicilian}
        assert found(q="gama") == {italian}
        assert found(q="%") == {literal}
        assert found(q="_") == {literal}
        assert found(q="a", result="loss") == {italian}
        assert found(q="a", opponent="ful") == {sicilian}
        assert found(q="nada disso") == set()
        assert client.get("/api/games", params={"q": ""}).status_code == 422
        assert client.get("/api/games", params={"q": "x" * 51}).status_code == 422


def pgn_with_clocks(full_moves: int, ends_on_white: bool = False) -> str:
    headers = '[Event "Live Chess"]\n[Date "2026.12.01"]\n[UTCTime "12.00.00"]\n[Link "https://exemplo/1"]\n\n'
    parts = []
    for number in range(1, full_moves + 1):
        white, black = ("Nf3", "Nc6") if number % 2 else ("Ng1", "Nb8")
        parts.append(f"{number}. {white} {{[%clk 0:09:{number % 60:02d}.{number % 10}]}}")
        if number < full_moves or not ends_on_white:
            parts.append(f"{number}... {black} {{[%clk 0:08:59.9]}}")
    return headers + " ".join(parts) + " 1-0\n"


def test_numero_do_ultimo_lance_em_qualquer_corte():
    for full_moves, ends_on_white in ((1, True), (1, False), (7, True), (40, False), (123, True)):
        pgn = pgn_with_clocks(full_moves, ends_on_white)
        shortest = len(pgn) - pgn.rfind(f"{full_moves}. N")
        for size in range(shortest, len(pgn) + 1):
            assert last_move_number(pgn[-size:]) == full_moves, pgn[-size:]
    for tail in ("", "1-0", '[Date "2026.12.01"]\n\n1-0', 'te "2026.12.01"]\n\n*', ".9]} 0-1"):
        assert last_move_number(tail) == 0, tail


def test_move_count_na_lista_e_no_detalhe(tmp_path):
    client, app = make_client(tmp_path)
    long_game = add_game(app, SHORT, analysis=None)
    black_ends = add_game(app, SHORT, analysis=None)
    empty = add_game(app, SHORT, analysis=None)
    rename(app, long_game, pgn=pgn_with_clocks(90, ends_on_white=True))
    rename(app, black_ends, pgn=pgn_with_clocks(3))
    rename(app, empty, pgn='[Event "x"]\n[Date "2026.12.01"]\n\n1-0')
    assert len(pgn_with_clocks(90)) > PGN_TAIL
    with client:
        listed = {game["id"]: game["move_count"] for game in client.get("/api/games").json()["games"]}
        details = {game_id: client.get(f"/api/games/{game_id}").json() for game_id in listed}

    assert listed == {long_game: 90, black_ends: 3, empty: 0}
    assert {game_id: body["game"]["move_count"] for game_id, body in details.items()} == listed
    assert details[black_ends]["moves"][-1]["move_number"] == 3


def practice(app, days_ago, clock):
    game_id = add_game(app, SHORT)
    with app.state.session_factory.begin() as session:
        puzzle = make_puzzle(session, game_id, ply=2)
        for offset in days_ago:
            day = clock.today - timedelta(days=offset)
            session.add(PuzzleAttempt(
                puzzle_id=puzzle.id, attempted_at=datetime.combine(day, datetime.min.time()), attempted_on=day,
                move_uci=None, result="gave_up", counted=True,
            ))


def test_estatisticas_de_treino_ate_um_ano_e_recorde_de_sequencia(tmp_path):
    clock = MutableClock()
    client, app = make_client(tmp_path, clock)
    practice(app, [1, 2, 10, 11, 12, 13, 200, 201], clock)
    with client:
        body = client.get("/api/training/stats", params={"days": 112}).json()
        year = client.get("/api/training/stats", params={"days": 365}).json()
        too_much = client.get("/api/training/stats", params={"days": 366})

    assert len(body["by_day"]) == 112 and len(year["by_day"]) == 365
    assert body["streak_days"] == 2 and body["best_streak_days"] == 4
    assert body["reviewed"] == 6 and year["reviewed"] == 8
    assert too_much.status_code == 422


def test_recorde_de_sequencia_sem_treino(tmp_path):
    client, _app = make_client(tmp_path)
    with client:
        assert client.get("/api/training/stats").json()["best_streak_days"] == 0


def test_serie_semanal(tmp_path):
    client, app = make_client(tmp_path)
    scored(app, 80.0, end_time=LAST, result="win")
    scored(app, 60.0, end_time=LAST - timedelta(days=6, hours=11), result="loss")
    add_game(app, SHORT, end_time=LAST - timedelta(days=6), result="draw", analysis=None)
    scored(app, 40.0, end_time=LAST - timedelta(days=7), result="loss")
    scored(app, 20.0, end_time=LAST - timedelta(days=100), result="win")
    add_game(app, SHORT, end_time=LAST + timedelta(days=40), time_class="blitz", analysis=None)
    with client:
        rapid = client.get("/api/stats/timeline", params={"weeks": 3, "time_class": "rapid"}).json()
        everything = client.get("/api/stats/timeline").json()
        bounds = [client.get("/api/stats/timeline", params={"weeks": weeks}).status_code for weeks in (0, 53, 1, 52)]

    assert (rapid["granularity"], rapid["from"], rapid["to"], rapid["games"]) == ("week", "2026-11-16", "2026-12-01", 4)
    assert rapid["weeks"] == rapid["points"] == [
        {
            "start": "2026-11-16", "end": "2026-11-22", "games": 0, "score": None, "analyzed_games": 0,
            "accuracy": None, "partial": False,
        },
        {
            "start": "2026-11-23", "end": "2026-11-29", "games": 3, "score": 0.1667, "analyzed_games": 2,
            "accuracy": 50.0, "partial": False,
        },
        {
            "start": "2026-11-30", "end": "2026-12-06", "games": 1, "score": 1.0, "analyzed_games": 1,
            "accuracy": 80.0, "partial": True,
        },
    ]
    assert (everything["granularity"], everything["from"], everything["to"]) == ("month", "2026-08-23", "2027-01-10")
    assert len(everything["points"]) == 6 and everything["points"][-1]["end"] == "2027-01-31"
    assert everything["games"] == sum(point["games"] for point in everything["points"]) == 6
    assert bounds == [422, 422, 200, 200]


def test_serie_sem_partidas(tmp_path):
    client, _app = make_client(tmp_path)
    with client:
        assert client.get("/api/stats/timeline").json() == {
            "granularity": None, "from": None, "to": None, "games": 0, "points": [], "weeks": [],
        }
