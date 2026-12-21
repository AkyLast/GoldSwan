"""Etapa 5: rotas de puzzles e treino (lista, detalhe, tentativas, Leitner, fila, mapa, estatísticas)."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.models import PuzzleAttempt, TrainingProgress
from app.services.puzzles import PuzzleParams
from tests.puzzle_support import MATE_FEN, MutableClock, TODAY, build_app, make_puzzle, seed_game

CHESS = ["e2e4", "e7e5"]
CURRENT = PuzzleParams().version


def make_client(tmp_path, clock=None, **settings):
    clock = clock or MutableClock()
    app = build_app(tmp_path, clock=clock, **settings)
    # Já processada na versão atual: a geração em segundo plano não mexe nos puzzles semeados à mão.
    game_id = seed_game(app, CHESS, color="black", puzzle_version=CURRENT)
    return TestClient(app), app, game_id, clock


def add(app, game_id, count=1, start_ply=10, ply=None, **overrides):
    """`count` puzzles prontos; o `ply` só precisa ser diferente (ou fixo, com `ply=`)."""
    start_ply = ply if ply is not None else start_ply
    ids = []
    with app.state.session_factory.begin() as session:
        for n in range(count):
            ids.append(make_puzzle(session, game_id, ply=start_ply + n, **overrides).id)
    return ids


def attempt(client, puzzle_id, **body):
    return client.post(f"/api/puzzles/{puzzle_id}/attempts", json=body)


def progress(app, puzzle_id):
    with app.state.session_factory() as session:
        return session.get(TrainingProgress, puzzle_id)


# ---------------------------------------------------------------- vazio e erros comuns

ROUTES = ["/api/puzzles", "/api/puzzles/1", "/api/training/queue", "/api/training/map", "/api/training/stats", "/api/training/themes", "/api/puzzles/1/hint", "/api/training/journey"]


def test_banco_vazio_nao_e_erro(tmp_path):
    app = build_app(tmp_path)
    with TestClient(app) as client:
        generation = {"state": "idle", "total": 0, "pending": 0, "error": None, "skipped": 0}
        data = client.get("/api/puzzles").json()
        assert data["items"] == [] and data["total"] == 0 and data["generation"] == generation
        assert data["thresholds"] == {"inaccuracy": 5, "mistake": 10, "blunder": 20}
        queue = client.get("/api/training/queue").json()
        assert queue["items"] == [] and queue["counts"] == {"due": 0, "new_available": 0, "new_today": 0, "new_per_day": 5}
        training_map = client.get("/api/training/map").json()
        assert training_map["trails"] == [] and training_map["totals"]["puzzles"] == 0
        assert training_map["coverage"] == {"errors": 0, "puzzles": 0, "discarded": 0}
        stats = client.get("/api/training/stats?days=3").json()
        assert (stats["reviewed"], stats["accuracy"], stats["streak_days"], stats["by_theme"]) == (0, None, 0, [])
        assert [d["reviewed"] for d in stats["by_day"]] == [0, 0, 0]
        assert stats["by_day"][-1]["date"] == TODAY.isoformat()


def test_usuario_nao_configurado_409(tmp_path):
    app = build_app(tmp_path, username=None)
    with TestClient(app) as client:
        for route in ROUTES:
            response = client.get(route)
            assert (response.status_code, response.json()["error"]["code"]) == (409, "user_not_configured"), route
        assert attempt(client, 1, give_up=True).status_code == 409


def test_puzzle_inexistente_descartado_ou_de_outro_usuario_e_404(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    other = seed_game(app, CHESS, uuid="o", username="bob", puzzle_version=CURRENT)
    with app.state.session_factory.begin() as session:
        discarded = make_puzzle(session, game_id, ply=20, status="discarded", discard_reason="not_unique").id
        foreign = make_puzzle(session, other, ply=21).id
    with client:
        for puzzle_id in (999, discarded, foreign):
            for response in (client.get(f"/api/puzzles/{puzzle_id}"), attempt(client, puzzle_id, give_up=True)):
                assert (response.status_code, response.json()["error"]["code"]) == (404, "puzzle_not_found")
        assert client.get("/api/puzzles").json()["total"] == 0  # nenhum dos três aparece
        assert client.get("/api/puzzles/abc").status_code == 422
        assert client.get(f"/api/puzzles/{2**63}").status_code == 422


# ---------------------------------------------------------------- lista e detalhe


def test_lista_filtros_ordem_e_paginacao(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    with app.state.session_factory.begin() as session:
        a = make_puzzle(session, game_id, ply=10, theme="fork", phase="middlegame", loss=30.0).id
        b = make_puzzle(session, game_id, ply=11, theme="mate", phase="opening", loss=60.0).id
        c = make_puzzle(session, game_id, ply=12, theme="fork", phase="endgame", loss=15.0).id
    with client:
        ids = lambda query: [i["id"] for i in client.get(f"/api/puzzles{query}").json()["items"]]
        assert ids("") == [b, a, c]  # maior perda primeiro
        assert ids("?theme=fork") == [a, c]
        assert ids("?phase=opening") == [b]
        assert ids("?theme=fork&phase=endgame") == [c]
        assert ids("?limit=1&offset=1") == [a]
        assert client.get("/api/puzzles?limit=1").json()["total"] == 3
        assert ids(f"?game_id={game_id}") == [b, a, c]
        assert ids("?game_id=12345") == []
        assert ids("?kind=own_mistake") == [b, a, c]
        assert ids("?family=Kings Pawn Opening") == [b, a, c]
        assert ids("?family=Outra") == []
        assert ids("?epd=" + " ".join(MATE_FEN.split()[:4])) == [b, a, c]
        assert ids("?sort=recent") == [a, b, c]  # mesma partida: desempata por id
        assert ids("?state=new") == [b, a, c] and ids("?state=mastered") == []
        for bad in ("?theme=xx", "?phase=xx", "?kind=lichess", "?limit=0", "?limit=101", "?offset=-1", "?sort=zz", "?today=ontem"):
            response = client.get(f"/api/puzzles{bad}")
            assert (response.status_code, response.json()["error"]["code"]) == (422, "invalid_parameter"), bad


def test_pagina_fora_do_intervalo_devolve_vazia_sem_perder_o_total(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    with app.state.session_factory.begin() as session:
        [make_puzzle(session, game_id, ply=10 + n) for n in range(3)]
    with client:
        data = client.get("/api/puzzles?limit=1&offset=5").json()
        assert data["items"] == [] and data["total"] == 3
        data = client.get("/api/puzzles?offset=1000000").json()
        assert data["items"] == [] and data["total"] == 3


def test_item_tem_todos_os_campos_e_nunca_a_solucao(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    (puzzle_id,) = add(app, game_id, ply=6)
    with client:
        listed = client.get("/api/puzzles").json()["items"][0]
        detail = client.get(f"/api/puzzles/{puzzle_id}").json()
    assert listed == detail["puzzle"]
    assert listed == {
        "id": puzzle_id, "kind": "own_mistake", "game_id": game_id, "ply": 6, "move_number": 3,
        "fen": MATE_FEN, "epd": " ".join(MATE_FEN.split()[:4]), "color": "black", "tags": None,
        "last_move": {"uci": "d1h5", "san": "Qh5"}, "phase": "opening", "theme": "mate",
        "loss": 52.7, "classification": "blunder",
        "opening": {
            "eco": "C20", "name": "Kings Pawn Opening", "family": "Kings Pawn Opening",
            "in_theory": True, "line": "e2e4,e7e5,f1c4,b8c6,d1h5",
        },
        "locked": False, "progress": None, "difficulty": "medium", "rating": 1500,
    }
    assert detail["engine"] == {"version": "FakeLines 1.0", "depth": 18}
    assert detail["game"]["id"] == game_id and detail["game"]["opponent"] == "bob"
    # Sem vazamento: nenhuma pista da solução em lugar nenhum da resposta.
    raw = str(listed) + str(detail)
    for secret in ("g7g6", "solution", "line_uci", "g8f6", "h5f3"):
        assert secret not in raw, secret
    assert not {"mistake", "line", "solution"} & set(detail) & set(detail["puzzle"])


def test_item_sem_abertura_fora_do_indice_e_sem_lance_anterior(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    (puzzle_id,) = add(app, game_id, ply=50, opening_line=None, last_move_uci=None, last_move_san=None, loss=None)
    with client:
        item = client.get(f"/api/puzzles/{puzzle_id}").json()["puzzle"]
    assert (item["opening"], item["last_move"], item["loss"], item["classification"]) == (None, None, None, None)


# ---------------------------------------------------------------- tentativas e Leitner


def test_acerto_de_primeira_vai_para_a_caixa_2_e_revela_a_solucao(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    (pid,) = add(app, game_id)
    with client:
        body = attempt(client, pid, move="g7g6").json()
    assert body["correct"] and body["counted"] and not body["gave_up"]
    assert body["move"] == body["solution"] == {"uci": "g7g6", "san": "g6"}
    assert [m["san"] for m in body["line"]] == ["g6", "Qf3", "Nf6"]
    assert body["mistake"] == {"uci": "g8f6", "san": "Nf6"}
    assert body["progress"] == {
        "state": "reviewing", "box": 2, "due_on": (TODAY + timedelta(days=3)).isoformat(),
        "attempts": 1, "hits": 1, "last_on": TODAY.isoformat(),
    }
    assert body["today"] == TODAY.isoformat()


def test_erro_de_primeira_vai_para_a_caixa_1_sem_revelar_e_a_segunda_tentativa_nao_conta(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    (pid,) = add(app, game_id)
    with client:
        wrong = attempt(client, pid, move="a7a6").json()
        assert (wrong["correct"], wrong["counted"], wrong["move"]) == (False, True, {"uci": "a7a6", "san": "a6"})
        assert (wrong["solution"], wrong["line"], wrong["mistake"]) == (None, None, None)
        assert wrong["progress"]["box"] == 1 and wrong["progress"]["state"] == "learning"
        assert wrong["progress"]["due_on"] == (TODAY + timedelta(days=1)).isoformat()

        # Acertar depois de errar no mesmo dia revela, mas não vira "acerto de primeira".
        again = attempt(client, pid, move="g7g6").json()
        assert (again["correct"], again["counted"]) == (True, False)
        assert again["solution"]["uci"] == "g7g6"
        assert again["progress"]["box"] == 1 and again["progress"]["hits"] == 0
    with app.state.session_factory() as session:
        results = session.scalars(select(PuzzleAttempt.result).order_by(PuzzleAttempt.id)).all()
        counted = session.scalars(select(PuzzleAttempt.counted).order_by(PuzzleAttempt.id)).all()
    assert (results, counted) == (["wrong", "correct"], [True, False])


def test_ver_solucao_conta_como_erro_so_na_primeira_do_dia(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    (pid,) = add(app, game_id)
    with client:
        body = attempt(client, pid, give_up=True).json()
        assert (body["correct"], body["gave_up"], body["counted"], body["move"]) == (False, True, True, None)
        assert body["solution"]["uci"] == "g7g6" and body["progress"]["box"] == 1
        second = attempt(client, pid, give_up=True).json()
        assert second["counted"] is False and second["progress"]["attempts"] == 1


def test_caixas_e_intervalos_ao_longo_dos_dias(tmp_path):
    client, app, game_id, clock = make_client(tmp_path)
    (pid,) = add(app, game_id)
    expected = [(2, 3), (3, 7), (4, 14), (5, 30), (5, 30)]  # (caixa, dias) depois de cada acerto
    with client:
        for box, days in expected:
            body = attempt(client, pid, move="g7g6").json()
            assert body["counted"] and body["progress"]["box"] == box
            assert body["progress"]["due_on"] == (clock.today + timedelta(days=days)).isoformat()
            clock.advance(days)
        assert body["progress"]["state"] == "mastered"
        # Errar na caixa 5 volta para a 1.
        wrong = attempt(client, pid, move="a7a6").json()
        assert wrong["progress"]["box"] == 1
        assert wrong["progress"]["due_on"] == (clock.today + timedelta(days=1)).isoformat()
        assert wrong["progress"]["attempts"] == 6 and wrong["progress"]["hits"] == 5


def test_lance_ilegal_nao_e_tentativa(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    (pid,) = add(app, game_id)
    with client:
        response = attempt(client, pid, move="e2e4")  # é vez das pretas
        assert (response.status_code, response.json()["error"]["code"]) == (422, "illegal_move")
        assert attempt(client, pid, move="0000").json()["error"]["code"] == "illegal_move"
    assert progress(app, pid) is None
    with app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(PuzzleAttempt)) == 0


@pytest.mark.parametrize(
    "body",
    [{}, {"give_up": False}, {"move": "g7g6", "give_up": True}, {"move": "banana"}, {"move": "g7"}, {"move": 12}, {"move": "g7g6", "today": "x"}],
)
def test_corpo_invalido_422(tmp_path, body):
    client, app, game_id, _ = make_client(tmp_path)
    (pid,) = add(app, game_id)
    with client:
        response = attempt(client, pid, **body)
    assert (response.status_code, response.json()["error"]["code"]) == (422, "invalid_parameter")
    assert progress(app, pid) is None


def test_promocao_exige_a_letra(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    fen = "8/4P1k1/8/8/8/8/8/4K3 w - - 0 1"
    (pid,) = add(app, game_id, fen=fen, epd=" ".join(fen.split()[:4]), color="white", solution_uci="e7e8q", line_uci="e7e8q")
    with client:
        assert attempt(client, pid, move="e7e8").json()["error"]["code"] == "illegal_move"
        assert attempt(client, pid, move="e7e8Q").json()["correct"] is True  # maiúscula é aceita


# ---------------------------------------------------------------- "today"


def test_today_local_define_o_dia_e_o_agendamento(tmp_path):
    client, app, game_id, clock = make_client(tmp_path)
    (pid,) = add(app, game_id)
    tomorrow = (clock.today + timedelta(days=1)).isoformat()
    with client:
        body = attempt(client, pid, move="g7g6", today=tomorrow).json()
        assert body["today"] == tomorrow
        assert body["progress"]["due_on"] == (clock.today + timedelta(days=4)).isoformat()
        assert client.get(f"/api/training/queue?today={tomorrow}").json()["today"] == tomorrow
        assert client.get("/api/training/map").json()["today"] == clock.today.isoformat()  # sem today: UTC


@pytest.mark.parametrize("offset", [2, -2, 30])
def test_today_a_mais_de_um_dia_do_utc_e_422(tmp_path, offset):
    client, app, game_id, clock = make_client(tmp_path)
    (pid,) = add(app, game_id)
    far = (clock.today + timedelta(days=offset)).isoformat()
    with client:
        for response in (
            client.get(f"/api/training/queue?today={far}"),
            client.get(f"/api/puzzles?today={far}"),
            client.get(f"/api/training/map?today={far}"),
            client.get(f"/api/training/stats?today={far}"),
            attempt(client, pid, move="g7g6", today=far),
        ):
            assert (response.status_code, response.json()["error"]["code"]) == (422, "invalid_parameter")
    assert progress(app, pid) is None
    ok = (clock.today - timedelta(days=1)).isoformat()
    with client:
        assert client.get(f"/api/training/queue?today={ok}").status_code == 200


# ---------------------------------------------------------------- fila, desbloqueio, mapa


def test_desbloqueio_5_iniciais_e_mais_5_a_cada_3_resolvidos(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    losses = [50 - n for n in range(12)]
    with app.state.session_factory.begin() as session:
        ids = [make_puzzle(session, game_id, ply=10 + n, loss=float(loss), theme="fork", phase="middlegame").id for n, loss in enumerate(losses)]
    with client:
        locked = lambda: [i["locked"] for i in client.get("/api/puzzles?sort=loss&limit=100").json()["items"]]
        assert locked() == [False] * 5 + [True] * 7  # ordem: maior perda primeiro
        trail = lambda: client.get("/api/training/map").json()["trails"][0]
        assert (trail()["unlocked"], trail()["solved"]) == (5, 0)

        for pid in ids[:2]:
            attempt(client, pid, move="g7g6")
        assert trail()["unlocked"] == 5  # 2 resolvidos ainda não liberam
        attempt(client, ids[2], move="g7g6")
        assert (trail()["unlocked"], trail()["solved"]) == (10, 3)
        assert locked() == [False] * 10 + [True] * 2
        # Errar depois não tranca de novo: só conta quem já acertou alguma vez.
        attempt(client, ids[0], move="a7a6")  # mesmo dia: nem conta
        for pid in ids[3:6]:
            attempt(client, pid, move="g7g6")
        assert trail()["unlocked"] == 12 and trail()["total"] == 12  # limitado ao total
        assert client.get("/api/puzzles?locked=true").json()["total"] == 0


def test_tentar_puzzle_trancado_e_permitido_e_conta(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    with app.state.session_factory.begin() as session:
        ids = [make_puzzle(session, game_id, ply=10 + n, loss=float(50 - n)).id for n in range(7)]
    with client:
        assert client.get(f"/api/puzzles/{ids[6]}").json()["puzzle"]["locked"] is True
        body = attempt(client, ids[6], move="g7g6").json()
        assert body["correct"] and body["counted"]
        assert client.get("/api/training/map").json()["trails"][0]["solved"] == 1


def test_fila_vencidos_primeiro_depois_novos_com_cota_e_ordem_por_tema(tmp_path):
    client, app, game_id, clock = make_client(tmp_path)
    with app.state.session_factory.begin() as session:
        # 3 garfos, 2 cravadas, 4 "outro": ranking de temas = fork, pin, other (outro sempre por último).
        forks = [make_puzzle(session, game_id, ply=10 + n, theme="fork", loss=40.0 - n).id for n in range(3)]
        pins = [make_puzzle(session, game_id, ply=20 + n, theme="pin", loss=30.0 - n).id for n in range(2)]
        others = [make_puzzle(session, game_id, ply=30 + n, theme="other", loss=90.0 - n).id for n in range(4)]
    with client:
        # Só 5 novos por dia, na ordem dos temas (fork, pin), desbloqueados.
        queue = client.get("/api/training/queue").json()
        assert [i["id"] for i in queue["items"]] == forks + pins
        assert queue["counts"] == {"due": 0, "new_available": 5, "new_today": 0, "new_per_day": 5}

        # Estudar 2 hoje: errar uma (vence amanhã) e acertar outra (vence em 3 dias).
        attempt(client, forks[0], move="a7a6")
        attempt(client, pins[0], move="g7g6")
        today = client.get("/api/training/queue").json()
        assert today["counts"]["new_today"] == 2 and today["counts"]["new_available"] == 3  # cota: 5 - 2
        assert [i["id"] for i in today["items"] if i["progress"] is None] == [forks[1], forks[2], pins[1]]

        clock.advance(1)
        tomorrow = client.get("/api/training/queue").json()
        assert tomorrow["counts"]["due"] == 1  # só a errada: a certa volta em 3 dias
        ids = [i["id"] for i in tomorrow["items"]]
        assert ids[0] == forks[0]  # vencido antes de qualquer novo
        assert ids[1:] == [forks[1], forks[2], pins[1], others[0]] or ids[1:5] == [forks[1], forks[2], pins[1], others[0]]
        assert tomorrow["counts"]["new_today"] == 0

        clock.advance(2)  # dia 3: a caixa 2 vence
        assert client.get("/api/training/queue").json()["counts"]["due"] == 2
        assert client.get("/api/training/queue?limit=1").json()["items"][0]["id"] == forks[0]  # tema que mais erra


def test_fila_vencidos_ordenados_por_tema_atraso_e_caixa(tmp_path):
    client, app, game_id, clock = make_client(tmp_path)
    with app.state.session_factory.begin() as session:
        fork = make_puzzle(session, game_id, ply=10, theme="fork").id
        fork2 = make_puzzle(session, game_id, ply=11, theme="fork").id
        pin = make_puzzle(session, game_id, ply=12, theme="pin").id
        other = make_puzzle(session, game_id, ply=13, theme="other").id
    with client:
        for pid in (other, pin, fork2, fork):  # ordem de estudo não importa
            attempt(client, pid, move="a7a6")
            clock.advance(0)
        clock.advance(1)
        ids = [i["id"] for i in client.get("/api/training/queue").json()["items"]]
        assert ids == [fork, fork2, pin, other]  # fork (2 erros) > pin (1) > other; empate por id


def test_mapa_trilhas_perda_media_estados_e_cobertura(tmp_path):
    client, app, game_id, clock = make_client(tmp_path)
    with app.state.session_factory.begin() as session:
        a = make_puzzle(session, game_id, ply=10, theme="fork", phase="middlegame", loss=20.0).id
        make_puzzle(session, game_id, ply=11, theme="fork", phase="middlegame", loss=35.0)
        make_puzzle(session, game_id, ply=12, theme="mate", phase="opening", loss=50.0)
        make_puzzle(session, game_id, ply=13, theme="mate", phase="opening", status="discarded", discard_reason="not_unique")
        make_puzzle(session, game_id, ply=14, theme="mate", phase="opening", status="discarded", discard_reason="no_longer_candidate")
    with app.state.session_factory.begin() as session:
        from app.db.models import Move
        session.add_all(
            Move(game_id=game_id, ply=100 + n, move_number=50, color="black", san="a6", uci="a7a6",
                 fen_before=MATE_FEN, phase="opening", win_chance_loss=loss, best_uci="a7a5", best_san="a5")
            for n, loss in enumerate([12.0, 9.9, 30.0])
        )
        session.add(Move(game_id=game_id, ply=110, move_number=55, color="white", san="a3", uci="a2a3",
                         fen_before=MATE_FEN, phase="opening", win_chance_loss=80.0))  # do adversário
    with client:
        attempt(client, a, move="g7g6")
        data = client.get("/api/training/map").json()
    assert [(t["phase"], t["theme"]) for t in data["trails"]] == [("middlegame", "fork"), ("opening", "mate")]
    fork, mate = data["trails"]
    assert (fork["errors"], fork["total"], fork["avg_loss"], fork["solved"], fork["unlocked"]) == (2, 2, 27.5, 1, 2)
    assert fork["states"] == {"new": 1, "learning": 0, "reviewing": 1, "mastered": 0} and fork["due"] == 0
    assert (mate["errors"], mate["avg_loss"]) == (1, 50.0)
    assert data["totals"] == {"puzzles": 3, "new": 2, "learning": 0, "reviewing": 1, "mastered": 0, "due": 0}
    # Erros = lances do usuário (pretas) com perda >= 10: 12 e 30. Descartado "no_longer_candidate" não conta.
    assert data["coverage"] == {"errors": 2, "puzzles": 3, "discarded": 1}
    assert data["unlock"] == {"initial": 5, "step": 5, "per_solved": 3, "new_per_day": 5}


# ---------------------------------------------------------------- estatísticas


def test_estatisticas_contam_so_tentativas_contadas_com_zeros_e_sequencia(tmp_path):
    client, app, game_id, clock = make_client(tmp_path)
    with app.state.session_factory.begin() as session:
        fork = make_puzzle(session, game_id, ply=10, theme="fork").id
        pin = make_puzzle(session, game_id, ply=11, theme="pin").id
    with client:
        attempt(client, fork, move="g7g6")  # dia 0: acerto
        attempt(client, fork, move="a7a6")  # repetida: não conta
        attempt(client, pin, move="a7a6")  # dia 0: erro
        clock.advance(1)
        attempt(client, pin, give_up=True)  # dia 1: erro
        clock.advance(2)  # dia 2 sem treino, dia 3 hoje sem treino ainda
        stats = client.get("/api/training/stats?days=4").json()
    assert (stats["reviewed"], stats["correct"], stats["accuracy"]) == (3, 1, 0.3333)
    assert [(d["reviewed"], d["correct"]) for d in stats["by_day"]] == [(2, 1), (1, 0), (0, 0), (0, 0)]
    assert [d["date"] for d in stats["by_day"]][0] == TODAY.isoformat()
    assert stats["streak_days"] == 0  # hoje e ontem sem treino
    assert stats["by_theme"] == [
        {"theme": "pin", "reviewed": 2, "correct": 0, "accuracy": 0.0},
        {"theme": "fork", "reviewed": 1, "correct": 1, "accuracy": 1.0},
    ]


def test_sequencia_termina_hoje_ou_ontem(tmp_path):
    client, app, game_id, clock = make_client(tmp_path)
    (pid,) = add(app, game_id)
    with client:
        for _ in range(3):  # dias 0, 1 e 2
            attempt(client, pid, move="g7g6")
            clock.advance(1)
        assert client.get("/api/training/stats").json()["streak_days"] == 3  # hoje ainda sem treino: termina ontem
        attempt(client, pid, move="g7g6")
        assert client.get("/api/training/stats").json()["streak_days"] == 4
        clock.advance(2)
        assert client.get("/api/training/stats").json()["streak_days"] == 0
        assert client.get("/api/training/stats?days=0").status_code == 422
        assert client.get("/api/training/stats?days=366").status_code == 422


def test_progresso_aparece_na_lista_com_estado_e_filtros(tmp_path):
    client, app, game_id, clock = make_client(tmp_path)
    with app.state.session_factory.begin() as session:
        a = make_puzzle(session, game_id, ply=10).id
        b = make_puzzle(session, game_id, ply=11).id
        c = make_puzzle(session, game_id, ply=12).id
    with client:
        attempt(client, a, move="g7g6")
        attempt(client, b, move="a7a6")
        by = lambda q: [i["id"] for i in client.get(f"/api/puzzles{q}").json()["items"]]
        assert by("?state=reviewing") == [a] and by("?state=learning") == [b] and by("?state=new") == [c]
        assert by("?due=true") == []
        assert by("?sort=due") == [b, a, c]  # vence amanhã, em 3 dias, novo por último
        clock.advance(1)
        assert by("?due=true") == [b]
        item = client.get(f"/api/puzzles/{b}").json()["puzzle"]
        assert item["progress"]["state"] == "learning" and item["progress"]["due_on"] == clock.today.isoformat()
