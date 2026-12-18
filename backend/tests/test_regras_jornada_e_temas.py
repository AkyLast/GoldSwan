from datetime import UTC, date, datetime, timedelta

import pytest

from tests.puzzle_support import TODAY, MutableClock, make_puzzle, seed_game
from tests.test_regras_rating_treino import gravar
from tests.test_treino import CHESS, CURRENT, add, attempt, make_client

SOLUCAO = "g7g6"


def jornada(client, **consulta):
    resposta = client.get("/api/training/journey", params=consulta)
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def resolver(client, ids):
    for puzzle in ids:
        assert attempt(client, puzzle, move=SOLUCAO).json()["counted"] is True


def test_tudo_resolvido_nao_tem_no_atual(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    ids = add(app, game_id, count=3)
    with client:
        resolver(client, ids)
        corpo = jornada(client)
    assert (corpo["level"], corpo["total"]) == (4, 3)
    assert [no["state"] for no in corpo["nodes"]] == ["done"] * 3
    assert [no["position"] for no in corpo["nodes"]] == [1, 2, 3]
    assert {no["puzzle_id"] for no in corpo["nodes"]} == set(ids)


def test_um_unico_puzzle_e_o_atual(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    ids = add(app, game_id, count=1)
    with client:
        corpo = jornada(client)
    assert corpo["nodes"] == [{"position": 1, "puzzle_id": ids[0], "state": "current", "theme": None}]
    assert (corpo["level"], corpo["total"]) == (1, 1)


def test_janela_de_nos_com_cinco_feitos_o_atual_e_dez_adiante(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    ids = add(app, game_id, count=8)
    outros = add(app, game_id, count=12, start_ply=40, theme="pin", phase="endgame")
    with client:
        resolver(client, ids)
        corpo = jornada(client)
    posicoes = [no["position"] for no in corpo["nodes"]]
    assert corpo["level"] == 9 and corpo["total"] == 20
    assert posicoes == list(range(4, 20))
    assert [no["state"] for no in corpo["nodes"]][:6] == ["done"] * 5 + ["current"]
    assert len({no["puzzle_id"] for no in corpo["nodes"]}) == len(corpo["nodes"])
    assert all(no["puzzle_id"] in set(ids) | set(outros) for no in corpo["nodes"])


def test_resolvidos_seguem_a_data_do_primeiro_treino_e_nao_o_id(tmp_path):
    client, app, game_id, clock = make_client(tmp_path)
    a, b, c, resto = add(app, game_id, count=4)
    with client:
        attempt(client, c, move=SOLUCAO)
        clock.advance(1)
        attempt(client, a, move=SOLUCAO)
        clock.advance(1)
        attempt(client, b, move=SOLUCAO)
        corpo = jornada(client)
    assert [no["puzzle_id"] for no in corpo["nodes"]] == [c, a, b, resto]
    assert [no["state"] for no in corpo["nodes"]] == ["done", "done", "done", "current"]


def test_vencido_vem_antes_do_novo_e_trancado_por_ultimo(tmp_path):
    client, app, game_id, clock = make_client(tmp_path)
    ids = add(app, game_id, count=8, theme="fork", phase="middlegame")
    with client:
        attempt(client, ids[2], move="a7a6")
        clock.advance(2)
        corpo = jornada(client, today=clock.today.isoformat())
    ordem = [no["puzzle_id"] for no in corpo["nodes"]]
    estados = [no["state"] for no in corpo["nodes"]]
    assert ordem[0] == ids[2] and estados[0] == "current"
    assert estados[1:] == ["open"] * 4 + ["locked"] * 3
    assert set(ordem) == set(ids)


def test_estado_trancado_so_depois_do_limite_da_trilha(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    add(app, game_id, count=5, theme="fork", phase="middlegame")
    with client:
        cinco = jornada(client)
    add(app, game_id, count=1, start_ply=60, theme="fork", phase="middlegame", loss=1.0)
    with client:
        seis = jornada(client)
    assert [no["state"] for no in cinco["nodes"]] == ["current"] + ["open"] * 4
    assert [no["state"] for no in seis["nodes"]] == ["current"] + ["open"] * 4 + ["locked"]


def test_puzzle_do_dia_empate_de_tema_vai_para_o_nome_e_other_fica_por_ultimo(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    add(app, game_id, count=3, theme="other", phase="endgame")
    garfos = add(app, game_id, count=2, start_ply=30, theme="fork")
    add(app, game_id, count=2, start_ply=50, theme="pin")
    with client:
        corpo = jornada(client)
    assert corpo["daily"]["theme"] == "fork" and corpo["daily"]["puzzle_id"] in garfos


def test_puzzle_do_dia_so_com_other_ainda_escolhe(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    ids = add(app, game_id, count=2, theme="other", phase="endgame")
    with client:
        corpo = jornada(client)
    assert corpo["daily"]["theme"] == "other" and corpo["daily"]["puzzle_id"] in ids
    assert corpo["daily"]["difficulty"] == "hard" and corpo["daily"]["phase"] == "endgame"


def test_puzzle_do_dia_gira_com_a_data_e_repete_no_mesmo_dia(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    ids = sorted(add(app, game_id, count=3, theme="fork"))
    amanha = TODAY + timedelta(days=1)
    with client:
        hoje = jornada(client, today=TODAY.isoformat())["daily"]["puzzle_id"]
        de_novo = jornada(client, today=TODAY.isoformat())["daily"]["puzzle_id"]
        depois = jornada(client, today=amanha.isoformat())["daily"]["puzzle_id"]
    assert hoje == de_novo == ids[TODAY.toordinal() % 3]
    assert depois == ids[amanha.toordinal() % 3] and depois != hoje


def test_puzzle_gerado_hoje_nao_e_o_do_dia(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    add(app, game_id, count=2, generated_at=datetime.combine(TODAY, datetime.min.time()) + timedelta(hours=3))
    with client:
        corpo = jornada(client)
    assert corpo["total"] == 2
    assert corpo["daily"] == {"puzzle_id": None, "theme": None, "phase": None, "difficulty": None, "done": False}


def test_metas_do_dia_e_da_semana_comecam_na_segunda(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    ids = add(app, game_id, count=2)
    segunda = TODAY - timedelta(days=TODAY.weekday())
    gravar(app, ids[0], segunda - timedelta(days=1), "correct")
    gravar(app, ids[0], segunda, "wrong")
    gravar(app, ids[1], TODAY - timedelta(days=1), "correct")
    gravar(app, ids[1], TODAY, "correct")
    gravar(app, ids[0], TODAY, "hinted", minute=5)
    gravar(app, ids[0], TODAY, "correct", counted=False, minute=6)
    with client:
        corpo = jornada(client)
    assert corpo["goal"] == {"done": 2, "target": 8}
    assert corpo["week_challenge"] == {"done": 4, "target": 20}


def test_semana_comeca_no_proprio_dia_quando_hoje_e_segunda(tmp_path):
    segunda = date(2026, 12, 7)
    client, app, game_id, _ = make_client(tmp_path, MutableClock(datetime(2026, 12, 7, 12, tzinfo=UTC)))
    (puzzle,) = add(app, game_id, count=1)
    gravar(app, puzzle, segunda - timedelta(days=1), "wrong")
    gravar(app, puzzle, segunda, "wrong")
    with client:
        corpo = jornada(client, today=segunda.isoformat())
    assert corpo["week_challenge"]["done"] == 1 and corpo["goal"]["done"] == 1


def test_jornada_ignora_puzzles_de_outro_usuario_e_descartados(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    outra = seed_game(app, CHESS, uuid="o", username="bob", puzzle_version=CURRENT)
    with app.state.session_factory.begin() as session:
        make_puzzle(session, outra, ply=21)
        make_puzzle(session, game_id, ply=22, status="discarded", discard_reason="not_unique")
        proprio = make_puzzle(session, game_id, ply=23).id
    with client:
        corpo = jornada(client)
    assert corpo["total"] == 1 and [no["puzzle_id"] for no in corpo["nodes"]] == [proprio]


@pytest.mark.parametrize("hoje", ["2026-12-20", "2026-13-01", "ontem", "2026-12-9", ""])
def test_data_invalida_ou_distante_e_422(tmp_path, hoje):
    client, _app, _game, _ = make_client(tmp_path)
    with client:
        resposta = client.get("/api/training/journey", params={"today": hoje})
    assert resposta.status_code == 422 and resposta.json()["error"]["code"] == "invalid_parameter"


def temas(client):
    resposta = client.get("/api/training/themes")
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def test_temas_sempre_os_seis_na_ordem_do_contrato_mesmo_sem_nada(tmp_path):
    client, _app, _game, _ = make_client(tmp_path)
    with client:
        corpo = temas(client)
    assert [item["theme"] for item in corpo["themes"]] == ["mate", "fork", "skewer", "pin", "hanging", "other"]
    assert all(
        (item["total"], item["solved"], item["accuracy"], item["rating"], item["missed_recent"], item["allowed_recent"])
        == (0, 0, None, None, 0, 0)
        for item in corpo["themes"]
    )
    assert corpo["recent_games"] == 20


def test_temas_total_resolvidos_e_exatidao_por_tema(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    garfos = add(app, game_id, count=3, theme="fork")
    mates = add(app, game_id, count=1, start_ply=30, theme="mate")
    with client:
        attempt(client, garfos[0], move=SOLUCAO)
        attempt(client, garfos[1], move="a7a6")
        attempt(client, garfos[2], give_up=True)
        corpo = temas(client)
    por_tema = {item["theme"]: item for item in corpo["themes"]}
    assert (por_tema["fork"]["total"], por_tema["fork"]["solved"], por_tema["fork"]["accuracy"]) == (3, 1, 0.3333)
    assert (por_tema["mate"]["total"], por_tema["mate"]["solved"], por_tema["mate"]["accuracy"]) == (1, 0, None)
    assert por_tema["fork"]["rating"] is None and mates


def test_rating_do_tema_so_com_cinco_tentativas(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    (puzzle,) = add(app, game_id, count=1, theme="pin")
    for atras in range(4, 0, -1):
        gravar(app, puzzle, TODAY - timedelta(days=atras), "wrong")
    with client:
        quatro = {item["theme"]: item for item in temas(client)["themes"]}["pin"]
    gravar(app, puzzle, TODAY, "correct")
    with client:
        cinco = {item["theme"]: item for item in temas(client)["themes"]}["pin"]
    assert quatro["rating"] is None and isinstance(cinco["rating"], int)
    assert quatro["accuracy"] == 0.0 and cinco["accuracy"] == 0.2


def test_temas_descartados_e_de_outro_usuario_nao_contam(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    outra = seed_game(app, CHESS, uuid="o", username="bob", puzzle_version=CURRENT)
    with app.state.session_factory.begin() as session:
        make_puzzle(session, outra, ply=21, theme="fork")
        make_puzzle(session, game_id, ply=22, theme="fork", status="discarded", discard_reason="not_unique")
    with client:
        corpo = temas(client)
    assert all(item["total"] == 0 for item in corpo["themes"])
