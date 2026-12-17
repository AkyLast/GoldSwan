from datetime import date, datetime, timedelta

import pytest

from app.db.models import PuzzleAttempt
from app.services.rating import (
    MIN_ATTEMPTS, Attempt, delta_of, difficulty_of, history, points_of, preview, rating_summary, rating_until,
    ratings_by,
)
from tests.puzzle_support import TODAY, make_puzzle
from tests.test_treino import add, attempt, make_client

DIA = date(2026, 12, 1)


def elo(rating, pontos, acertou):
    esperado = 1 / (1 + 10 ** ((pontos - rating) / 400))
    return rating + 16 * ((1 if acertou else 0) - esperado)


def passo(result, pontos=1500, day=DIA, theme="fork", phase="opening", start=1500, box=1):
    return Attempt(1, day, result, theme, phase, pontos, start, box)


def gravar(app, puzzle_id, day, result, counted=True, minute=0):
    with app.state.session_factory.begin() as session:
        session.add(PuzzleAttempt(
            puzzle_id=puzzle_id, attempted_at=datetime.combine(day, datetime.min.time()) + timedelta(minutes=minute),
            attempted_on=day, move_uci=None if result == "gave_up" else "g7g6", result=result, counted=counted,
        ))


@pytest.mark.parametrize(
    "tema,cor,mate,esperado",
    [
        ("hanging", "white", None, "easy"),
        ("hanging", "white", 5, "easy"),
        ("hanging", "black", -5, "easy"),
        ("mate", "white", 1, "easy"),
        ("mate", "black", -1, "easy"),
        ("mate", "white", -1, "medium"),
        ("mate", "black", 1, "medium"),
        ("mate", "white", 0, "medium"),
        ("mate", "white", 2, "medium"),
        ("mate", "black", -2, "medium"),
        ("mate", "white", 3, "hard"),
        ("mate", "black", -7, "hard"),
        ("mate", "white", -3, "medium"),
        ("fork", "white", 4, "hard"),
        ("fork", "white", 1, "easy"),
        ("fork", "white", 2, "medium"),
        ("pin", "black", None, "medium"),
        ("skewer", "white", None, "medium"),
        ("other", "white", None, "hard"),
        ("other", "white", 1, "easy"),
        ("other", "black", -2, "hard"),
    ],
)
def test_dificuldade_em_cada_borda(tema, cor, mate, esperado):
    assert difficulty_of(tema, cor, mate) == esperado


@pytest.mark.parametrize(
    "rating,dificuldade,pontos",
    [(None, "easy", 1050), (None, "medium", 1200), (None, "hard", 1350), (0, "medium", 1200), (1, "easy", -149), (2800, "hard", 2950)],
)
def test_pontos_do_puzzle(rating, dificuldade, pontos):
    assert points_of(rating, dificuldade) == pontos


def test_elo_confere_com_conta_independente_em_sequencia_mista():
    resultados = ["correct", "wrong", "hinted", "correct", "gave_up", "correct"]
    pontos = [1350, 1500, 1050, 1200, 1500, 1650]
    passos = [passo(r, p) for r, p in zip(resultados, pontos, strict=True)]
    rating = 1500.0
    esperado = []
    for r, p in zip(resultados, pontos, strict=True):
        rating = elo(rating, p, r == "correct")
        esperado.append(rating)
    obtido = [valor for _, valor in history(passos)]
    assert obtido == pytest.approx(esperado)
    assert history([]) == []


def test_ganho_e_perda_da_previa_somam_o_passo_k():
    ganho, perda = preview([], 1500, 1500)
    assert (ganho, perda) == (8, -8)
    ganho, perda = preview([], 1050, 1500)
    assert ganho > 0 > perda and ganho - perda == 16
    assert delta_of(1200, 1200 + 400, True) > delta_of(1200, 1200 - 400, True)


def test_rating_por_grupo_so_com_cinco_tentativas():
    quatro = [passo("correct") for _ in range(MIN_ATTEMPTS - 1)]
    cinco = quatro + [passo("wrong")]
    assert ratings_by(quatro, lambda a: a.theme) == {}
    assert set(ratings_by(cinco, lambda a: a.theme)) == {"fork"}
    mistos = quatro + [passo("correct", theme="pin")]
    assert ratings_by(mistos, lambda a: a.theme) == {}


def test_resumo_do_rating_semana_a_semana_e_sem_tentativa():
    hoje = date(2026, 12, 9)
    vazio = rating_summary([], hoje, hoje - timedelta(days=29))
    assert vazio["current"] is None and vazio["delta"] is None
    assert [item["date"] for item in vazio["weekly"]] == [hoje - timedelta(days=7 * n) for n in range(11, -1, -1)]
    assert all(item["rating"] is None for item in vazio["weekly"])
    primeira = [passo("correct", day=hoje - timedelta(days=3), start=1300, pontos=1300)]
    resumo = rating_summary(primeira, hoje, hoje - timedelta(days=29))
    assert resumo["current"] == round(elo(1300, 1300, True)) and resumo["delta"] == resumo["current"] - 1300
    assert [item["rating"] for item in resumo["weekly"]][:-1] == [None] * 11
    assert resumo["weekly"][-1]["rating"] == resumo["current"]


def test_rating_ate_o_dia_inclui_o_proprio_dia():
    passos = history([passo("correct", day=DIA), passo("wrong", day=DIA + timedelta(days=2))])
    assert rating_until(passos, DIA - timedelta(days=1)) is None
    assert rating_until(passos, DIA) == round(passos[0][1])
    assert rating_until(passos, DIA + timedelta(days=1)) == round(passos[0][1])
    assert rating_until(passos, DIA + timedelta(days=2)) == round(passos[1][1])


def estatisticas(client, **consulta):
    resposta = client.get("/api/training/stats", params={"today": TODAY.isoformat(), **consulta})
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def cenario(tmp_path):
    client, app, game_id, clock = make_client(tmp_path)
    with app.state.session_factory.begin() as session:
        fork = make_puzzle(session, game_id, ply=10, theme="fork", phase="middlegame").id
        pin = make_puzzle(session, game_id, ply=11, theme="pin", phase="opening").id
        end = make_puzzle(session, game_id, ply=12, theme="other", phase="endgame").id
    return client, app, {"fork": fork, "pin": pin, "end": end}


def test_sem_tentativa_o_rating_e_as_caixas_vem_vazios(tmp_path):
    client, _app, _ = cenario(tmp_path)
    with client:
        corpo = estatisticas(client)
    assert corpo["rating"]["current"] is None and corpo["rating"]["delta"] is None
    assert len(corpo["rating"]["weekly"]) == 12 and all(item["rating"] is None for item in corpo["rating"]["weekly"])
    assert corpo["by_theme_phase"] == [] and corpo["by_phase"] == []
    assert corpo["by_box"] == [{"box": n, "reviewed": 0, "correct": 0, "accuracy": None} for n in range(1, 6)]
    assert (corpo["solved_total"], corpo["previous_accuracy"], corpo["best_streak_days"]) == (0, None, 0)


def test_caixa_da_tentativa_e_a_do_puzzle_naquele_momento(tmp_path):
    client, app, ids = cenario(tmp_path)
    puzzle = ids["fork"]
    for numero, resultado in enumerate(["correct", "correct", "wrong", "hinted", "correct"]):
        gravar(app, puzzle, TODAY - timedelta(days=5 - numero), resultado)
    with client:
        por_caixa = {item["box"]: item for item in estatisticas(client)["by_box"]}
    assert [(por_caixa[n]["reviewed"], por_caixa[n]["correct"]) for n in range(1, 6)] == [
        (3, 2), (1, 1), (1, 0), (0, 0), (0, 0),
    ]


def test_acerto_com_dica_nao_conta_como_acerto_nas_estatisticas(tmp_path):
    client, app, ids = cenario(tmp_path)
    gravar(app, ids["fork"], TODAY, "hinted")
    gravar(app, ids["pin"], TODAY, "correct")
    with client:
        corpo = estatisticas(client)
    assert (corpo["reviewed"], corpo["correct"], corpo["accuracy"], corpo["solved_total"]) == (2, 1, 0.5, 1)


def test_fases_e_celulas_so_as_presentes_na_ordem_do_contrato(tmp_path):
    client, app, ids = cenario(tmp_path)
    gravar(app, ids["end"], TODAY, "wrong")
    gravar(app, ids["fork"], TODAY, "correct", minute=1)
    gravar(app, ids["pin"], TODAY, "correct", minute=2)
    with client:
        corpo = estatisticas(client)
    assert [item["phase"] for item in corpo["by_phase"]] == ["opening", "middlegame", "endgame"]
    assert [(item["theme"], item["phase"]) for item in corpo["by_theme_phase"]] == [
        ("fork", "middlegame"), ("pin", "opening"), ("other", "endgame"),
    ]
    assert all(item["rating"] is None for item in corpo["by_phase"] + corpo["by_theme_phase"])


def test_rating_de_fase_aparece_exatamente_na_quinta_tentativa(tmp_path):
    client, app, ids = cenario(tmp_path)
    for numero in range(MIN_ATTEMPTS - 1):
        gravar(app, ids["fork"], TODAY - timedelta(days=numero + 1), "correct")
    with client:
        antes = estatisticas(client)
    gravar(app, ids["fork"], TODAY, "wrong")
    with client:
        depois = estatisticas(client)
    assert antes["by_phase"][0]["rating"] is None and antes["by_theme_phase"][0]["rating"] is None
    assert isinstance(depois["by_phase"][0]["rating"], int) and isinstance(depois["by_theme_phase"][0]["rating"], int)


def test_janela_anterior_fecha_um_dia_antes_da_atual(tmp_path):
    client, app, ids = cenario(tmp_path)
    gravar(app, ids["fork"], TODAY - timedelta(days=14), "correct")
    gravar(app, ids["fork"], TODAY - timedelta(days=13), "wrong")
    gravar(app, ids["pin"], TODAY - timedelta(days=7), "correct")
    gravar(app, ids["pin"], TODAY - timedelta(days=6), "correct")
    gravar(app, ids["end"], TODAY, "wrong")
    with client:
        corpo = estatisticas(client, days=7)
    assert (corpo["reviewed"], corpo["correct"]) == (2, 1)
    assert corpo["previous_accuracy"] == 0.5
    assert corpo["solved_total"] == 2


def test_recorde_de_sequencia_ignora_a_janela_e_quebra_no_dia_sem_treino(tmp_path):
    client, app, ids = cenario(tmp_path)
    for atras in (40, 39, 38, 37, 20, 19):
        gravar(app, ids["fork"], TODAY - timedelta(days=atras), "wrong")
    with client:
        curto = estatisticas(client, days=3)
        longo = estatisticas(client, days=60)
    assert curto["best_streak_days"] == longo["best_streak_days"] == 4
    assert curto["streak_days"] == 0


def test_tentativa_nao_contada_nao_entra_em_nada(tmp_path):
    client, app, ids = cenario(tmp_path)
    gravar(app, ids["fork"], TODAY, "correct", counted=False)
    with client:
        corpo = estatisticas(client)
    assert (corpo["reviewed"], corpo["solved_total"], corpo["rating"]["current"], corpo["best_streak_days"]) == (0, 0, None, 0)
    assert corpo["by_theme"] == []


def test_limites_de_dias_e_tamanho_da_serie(tmp_path):
    client, _app, _ = cenario(tmp_path)
    with client:
        um = estatisticas(client, days=1)
        ano = estatisticas(client, days=365)
        invalidos = [client.get("/api/training/stats", params={"days": valor}).status_code for valor in (0, 366, "x", -1)]
    assert [item["date"] for item in um["by_day"]] == [TODAY.isoformat()]
    assert len(ano["by_day"]) == 365 and ano["by_day"][0]["date"] == (TODAY - timedelta(days=364)).isoformat()
    assert invalidos == [422, 422, 422, 422]


def test_mesmo_dia_com_puzzles_de_pontos_diferentes_nao_depende_da_ordem_de_insercao(tmp_path):
    client, app, ids = cenario(tmp_path)
    gravar(app, ids["pin"], TODAY, "correct", minute=1)
    gravar(app, ids["fork"], TODAY, "wrong", minute=2)
    with client:
        primeiro = estatisticas(client)
        segundo = estatisticas(client)
    assert primeiro == segundo
    esperado = elo(elo(1500, 1500, True), 1500, False)
    assert primeiro["rating"]["current"] == round(esperado)


def test_dica_e_tentativa_com_dica_pela_rota(tmp_path):
    client, app, ids = cenario(tmp_path)
    with client:
        for papel, puzzle in ids.items():
            dica = client.get(f"/api/puzzles/{puzzle}/hint").json()
            assert dica == {"puzzle_id": puzzle, "square": "g7"}
        resposta = attempt(client, ids["fork"], move="g7g6", hinted=True).json()
        outra = attempt(client, ids["fork"], move="g7g6", hinted=True).json()
        errada = attempt(client, ids["pin"], move="a7a6", hinted=True).json()
        corpo = estatisticas(client)
    assert (resposta["correct"], resposta["counted"]) == (True, True)
    assert outra["counted"] is False
    assert (errada["correct"], errada["counted"]) == (False, True) and errada["solution"] is None
    assert (corpo["reviewed"], corpo["correct"]) == (2, 0)
    assert corpo["by_box"][0]["reviewed"] == 2


def test_dica_de_promocao_devolve_so_a_origem(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    fen = "8/4P3/8/8/8/8/k7/4K3 w - - 0 1"
    ids = add(app, game_id, fen=fen, epd=" ".join(fen.split()[:4]), color="white", solution_uci="e7e8q", line_uci="e7e8q")
    with client:
        assert client.get(f"/api/puzzles/{ids[0]}/hint").json() == {"puzzle_id": ids[0], "square": "e7"}


def test_dica_de_puzzle_alheio_ou_descartado_e_404(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    with app.state.session_factory.begin() as session:
        descartado = make_puzzle(session, game_id, ply=30, status="discarded", discard_reason="not_unique").id
    with client:
        assert client.get(f"/api/puzzles/{descartado}/hint").status_code == 404
        assert client.get("/api/puzzles/999/hint").json()["error"]["code"] == "puzzle_not_found"
        assert client.get("/api/puzzles/-1/hint").status_code in (404, 422)
