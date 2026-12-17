import re
from datetime import date, datetime, timedelta

import pytest

from app.config import Settings
from app.main import create_app
from tests.contrato_support import anulaveis_de, diferencas_de, esquema_da_resposta, exemplo_de, propriedades_de
from tests.dicas_support import add_game
from tests.test_painel_partidas import SHORT, make_client, scored, set_accuracy

FT = pytest.mark.xfail(strict=True, reason="FT: a timeline ainda é de 12 semanas fixas (sem from, to, granularity, points nem delta)")

LAST = date(2026, 12, 1)
FEN_RE = re.compile(r"[prnbqkPRNBQK1-8]{1,8}(/[prnbqkPRNBQK1-8]{1,8}){7} [wb] ")


def at(day, hour=12, minute=0, second=0):
    return datetime(day.year, day.month, day.day, hour, minute, second)


def jogo(app, day, *, result="win", time_class="rapid", **hora):
    return add_game(app, SHORT, end_time=at(day, **hora), result=result, time_class=time_class, analysis=None)


def jogos(app, days, **options):
    return [jogo(app, day, **options) for day in days]


def timeline(client, **params):
    resposta = client.get("/api/stats/timeline", params=params)
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def resumo(corpo):
    return [(p["start"], p["end"], p["games"], p["partial"]) for p in corpo["points"]]


def cabecalho(corpo):
    return corpo["granularity"], corpo["from"], corpo["to"], corpo["games"], len(corpo["points"])


def conferir_invariantes(corpo):
    assert sum(point["games"] for point in corpo["points"]) == corpo["games"]
    assert corpo["weeks"] == corpo["points"]


@FT
def test_quatro_dias_de_historico_viram_quatro_pontos_por_dia(tmp_path):
    client, app = make_client(tmp_path)
    jogo(app, date(2026, 11, 28), result="win")
    jogo(app, date(2026, 11, 28), result="loss")
    jogo(app, date(2026, 11, 28), result="draw")
    jogos(app, [date(2026, 11, 29)] * 2)
    jogo(app, date(2026, 11, 30))
    jogos(app, [LAST] * 5)
    with client:
        corpo = timeline(client)
    assert cabecalho(corpo) == ("day", "2026-11-28", "2026-12-01", 11, 4)
    assert resumo(corpo) == [
        ("2026-11-28", "2026-11-28", 3, False), ("2026-11-29", "2026-11-29", 2, False),
        ("2026-11-30", "2026-11-30", 1, False), ("2026-12-01", "2026-12-01", 5, False),
    ]
    assert [p["score"] for p in corpo["points"]] == [0.5, 1.0, 1.0, 1.0]
    assert [p["analyzed_games"] for p in corpo["points"]] == [0, 0, 0, 0]
    assert set(corpo) == {"granularity", "from", "to", "games", "points", "weeks"}
    assert set(corpo["points"][0]) == {"start", "end", "games", "score", "analyzed_games", "accuracy", "partial"}
    conferir_invariantes(corpo)


@FT
def test_uma_partida_so_vira_um_ponto_por_dia(tmp_path):
    client, app = make_client(tmp_path)
    jogo(app, LAST)
    with client:
        corpo = timeline(client)
    assert cabecalho(corpo) == ("day", "2026-12-01", "2026-12-01", 1, 1)
    assert resumo(corpo) == [("2026-12-01", "2026-12-01", 1, False)]


@FT
@pytest.mark.parametrize(
    "dias,passo,pontos",
    [(16, "day", 16), (17, "week", 4), (112, "week", 17), (113, "month", 5)],
    ids=["16 dias: dia", "17 dias: semana", "112 dias: semana", "113 dias: mes"],
)
def test_limiares_da_granularidade_automatica(tmp_path, dias, passo, pontos):
    client, app = make_client(tmp_path)
    primeiro = LAST - timedelta(days=dias - 1)
    jogos(app, [primeiro, LAST])
    with client:
        corpo = timeline(client)
    assert corpo["granularity"] == passo
    assert (corpo["from"], corpo["to"], corpo["games"]) == (primeiro.isoformat(), "2026-12-01", 2)
    assert len(corpo["points"]) == pontos
    conferir_invariantes(corpo)


@FT
def test_semana_iso_vai_de_segunda_a_domingo_em_utc(tmp_path):
    client, app = make_client(tmp_path)
    jogo(app, date(2026, 11, 2))
    jogo(app, date(2026, 11, 22), hour=23, minute=59, second=59)
    jogo(app, date(2026, 11, 23), hour=0)
    with client:
        corpo = timeline(client)
    assert corpo["granularity"] == "week"
    assert resumo(corpo) == [
        ("2026-11-02", "2026-11-08", 1, False), ("2026-11-09", "2026-11-15", 0, False),
        ("2026-11-16", "2026-11-22", 1, False), ("2026-11-23", "2026-11-29", 1, True),
    ]
    conferir_invariantes(corpo)


@FT
def test_semana_que_cruza_o_ano_fica_inteira_num_so_ponto(tmp_path):
    client, app = make_client(tmp_path)
    jogos(app, [date(2026, 12, 14), date(2026, 12, 30), date(2027, 1, 2)])
    with client:
        corpo = timeline(client)
    assert corpo["granularity"] == "week"
    assert resumo(corpo) == [
        ("2026-12-14", "2026-12-20", 1, False), ("2026-12-21", "2026-12-27", 0, False),
        ("2026-12-28", "2027-01-03", 2, True),
    ]
    assert (corpo["from"], corpo["to"]) == ("2026-12-14", "2027-01-02")


@FT
def test_mes_civil_separa_31_de_janeiro_de_1_de_fevereiro_e_conhece_o_29_de_fevereiro(tmp_path):
    client, app = make_client(tmp_path)
    jogo(app, date(2027, 9, 15))
    jogo(app, date(2028, 1, 31), hour=23, minute=59, second=59)
    jogo(app, date(2028, 2, 1), hour=0)
    jogo(app, date(2028, 2, 29))
    with client:
        corpo = timeline(client)
    assert corpo["granularity"] == "month"
    assert resumo(corpo) == [
        ("2027-09-01", "2027-09-30", 1, True), ("2027-10-01", "2027-10-31", 0, False),
        ("2027-11-01", "2027-11-30", 0, False), ("2027-12-01", "2027-12-31", 0, False),
        ("2028-01-01", "2028-01-31", 1, False), ("2028-02-01", "2028-02-29", 2, False),
    ]
    assert (corpo["from"], corpo["to"]) == ("2027-09-15", "2028-02-29")
    conferir_invariantes(corpo)


@FT
def test_trinta_meses_de_historico_cortam_nos_vinte_e_quatro_mais_recentes(tmp_path):
    client, app = make_client(tmp_path)
    dias = [date(2025 + (6 + n) // 12, (6 + n) % 12 + 1, 15) for n in range(30)]
    jogos(app, dias)
    with client:
        corpo = timeline(client)
    assert corpo["granularity"] == "month"
    assert cabecalho(corpo) == ("month", "2026-01-01", "2027-12-15", 24, 24)
    assert corpo["points"][0]["start"] == "2026-01-01" and corpo["points"][-1]["end"] == "2027-12-31"
    assert [p["games"] for p in corpo["points"]] == [1] * 24
    assert [p["partial"] for p in corpo["points"]] == [False] * 23 + [True]
    conferir_invariantes(corpo)


@FT
def test_buraco_entre_partidas_vira_ponto_vazio_com_nulos(tmp_path):
    client, app = make_client(tmp_path)
    scored(app, 80.0, end_time=at(date(2026, 10, 1)), result="win")
    scored(app, 60.0, end_time=at(date(2026, 11, 6)), result="loss")
    with client:
        corpo = timeline(client)
    assert corpo["granularity"] == "week"
    assert [p["games"] for p in corpo["points"]] == [1, 0, 0, 0, 0, 1]
    vazio = corpo["points"][2]
    assert vazio == {
        "start": "2026-10-12", "end": "2026-10-18", "games": 0, "score": None, "analyzed_games": 0,
        "accuracy": None, "partial": False,
    }
    assert (corpo["points"][0]["score"], corpo["points"][0]["accuracy"]) == (1.0, 80.0)
    assert (corpo["points"][-1]["score"], corpo["points"][-1]["accuracy"]) == (0.0, 60.0)
    conferir_invariantes(corpo)


@FT
def test_sem_partidas_a_resposta_e_vazia_e_com_nulos(tmp_path):
    client, _app = make_client(tmp_path)
    with client:
        corpo = timeline(client)
    assert corpo == {"granularity": None, "from": None, "to": None, "games": 0, "points": [], "weeks": []}


@FT
def test_filtro_sem_nenhuma_partida_tambem_e_vazio(tmp_path):
    client, app = make_client(tmp_path)
    jogos(app, [LAST], time_class="rapid")
    with client:
        corpo = timeline(client, time_class="blitz")
    assert corpo == {"granularity": None, "from": None, "to": None, "games": 0, "points": [], "weeks": []}


@FT
@pytest.mark.parametrize("params", [{"from": "2026-12-05"}, {"to": "2026-11-01"}, {"from": "2026-12-02", "to": "2026-12-09"}])
def test_periodo_fora_das_partidas_e_vazio(tmp_path, params):
    client, app = make_client(tmp_path)
    jogos(app, [date(2026, 11, 20), LAST])
    with client:
        corpo = timeline(client, **params)
    assert corpo == {"granularity": None, "from": None, "to": None, "games": 0, "points": [], "weeks": []}


@FT
def test_fim_da_janela_e_o_menor_entre_to_e_a_ultima_partida(tmp_path):
    client, app = make_client(tmp_path)
    jogos(app, [date(2026, 11, 27), date(2026, 11, 28), date(2026, 11, 30), LAST])
    with client:
        depois = timeline(client, to="2026-12-20")
        antes = timeline(client, to="2026-11-28")
    assert cabecalho(depois) == ("day", "2026-11-27", "2026-12-01", 4, 5)
    assert depois["points"][-1]["games"] == 1 and depois["points"][-1]["end"] == "2026-12-01"
    assert cabecalho(antes) == ("day", "2026-11-27", "2026-11-28", 2, 2)
    conferir_invariantes(depois)
    conferir_invariantes(antes)


@FT
def test_inicio_da_janela_e_o_maior_entre_from_e_a_primeira_partida(tmp_path):
    client, app = make_client(tmp_path)
    jogos(app, [date(2026, 11, 27), date(2026, 11, 28), date(2026, 11, 30), LAST])
    with client:
        antes = timeline(client, **{"from": "2026-01-01"})
        depois = timeline(client, **{"from": "2026-11-28"})
    assert cabecalho(antes) == ("day", "2026-11-27", "2026-12-01", 4, 5)
    assert cabecalho(depois) == ("day", "2026-11-28", "2026-12-01", 3, 4)
    conferir_invariantes(depois)


@FT
def test_partida_fora_do_periodo_nao_conta_em_nenhum_ponto(tmp_path):
    client, app = make_client(tmp_path)
    jogos(app, [date(2026, 10, 1), date(2026, 11, 10), date(2026, 11, 20), date(2026, 12, 20)])
    with client:
        corpo = timeline(client, **{"from": "2026-11-05", "to": "2026-11-25"})
    assert cabecalho(corpo) == ("week", "2026-11-05", "2026-11-25", 2, 4)
    assert resumo(corpo) == [
        ("2026-11-02", "2026-11-08", 0, True), ("2026-11-09", "2026-11-15", 1, False),
        ("2026-11-16", "2026-11-22", 1, False), ("2026-11-23", "2026-11-29", 0, True),
    ]
    conferir_invariantes(corpo)


@FT
def test_ritmo_muda_a_primeira_e_a_ultima_data(tmp_path):
    client, app = make_client(tmp_path)
    jogo(app, date(2026, 11, 20), time_class="rapid")
    jogos(app, [date(2026, 11, 25), date(2026, 11, 30)], time_class="blitz")
    with client:
        rapid = timeline(client, time_class="rapid")
        blitz = timeline(client, time_class="blitz")
        todos = timeline(client)
    assert cabecalho(rapid) == ("day", "2026-11-20", "2026-11-20", 1, 1)
    assert cabecalho(blitz) == ("day", "2026-11-25", "2026-11-30", 2, 6)
    assert cabecalho(todos) == ("day", "2026-11-20", "2026-11-30", 3, 11)


@FT
def test_dia_e_em_utc_e_a_virada_da_meia_noite_separa_os_pontos(tmp_path):
    client, app = make_client(tmp_path)
    jogo(app, date(2026, 11, 30), hour=23, minute=59, second=59)
    jogo(app, LAST, hour=0)
    jogo(app, LAST, hour=1, minute=30)
    with client:
        corpo = timeline(client)
    assert resumo(corpo) == [("2026-11-30", "2026-11-30", 1, False), ("2026-12-01", "2026-12-01", 2, False)]


@FT
def test_ponto_traz_aproveitamento_analisadas_e_precisao_so_do_que_esta_dentro(tmp_path):
    client, app = make_client(tmp_path)
    scored(app, 80.0, end_time=at(date(2026, 11, 29)), result="win")
    scored(app, 60.0, end_time=at(date(2026, 11, 29), hour=13), result="loss")
    jogo(app, date(2026, 11, 29), result="draw")
    scored(app, 40.0, end_time=at(date(2026, 11, 30)), result="loss")
    scored(app, 99.0, end_time=at(date(2026, 12, 1)), result="win")
    with client:
        corpo = timeline(client, **{"to": "2026-11-30"})
    primeiro, segundo = corpo["points"]
    assert (primeiro["games"], primeiro["score"], primeiro["analyzed_games"], primeiro["accuracy"]) == (3, 0.5, 2, 70.0)
    assert (segundo["games"], segundo["score"], segundo["analyzed_games"], segundo["accuracy"]) == (1, 0.0, 1, 40.0)
    assert corpo["games"] == 4


@FT
def test_granularidade_forcada_semana_com_quatro_dias_tem_pontas_parciais(tmp_path):
    client, app = make_client(tmp_path)
    jogos(app, [date(2026, 11, 28), date(2026, 11, 29), date(2026, 11, 30), LAST])
    with client:
        corpo = timeline(client, granularity="week")
    assert corpo["granularity"] == "week"
    assert resumo(corpo) == [("2026-11-23", "2026-11-29", 2, True), ("2026-11-30", "2026-12-06", 2, True)]
    conferir_invariantes(corpo)


@FT
def test_granularidade_forcada_dia_acima_de_cento_e_vinte_corta_nos_mais_recentes(tmp_path):
    client, app = make_client(tmp_path)
    primeiro_mantido = LAST - timedelta(days=119)
    jogos(app, [LAST - timedelta(days=620), LAST - timedelta(days=200), primeiro_mantido, LAST])
    with client:
        corpo = timeline(client, granularity="day")
    assert cabecalho(corpo) == ("day", primeiro_mantido.isoformat(), "2026-12-01", 2, 120)
    assert corpo["points"][0]["games"] == 1 and corpo["points"][-1]["games"] == 1
    conferir_invariantes(corpo)


@FT
def test_granularidade_forcada_semana_acima_de_cento_e_quatro_corta_nos_mais_recentes(tmp_path):
    client, app = make_client(tmp_path)
    primeira_semana = date(2026, 11, 30) - timedelta(weeks=103)
    jogos(app, [date(2023, 1, 1), primeira_semana - timedelta(days=1), primeira_semana, LAST])
    with client:
        corpo = timeline(client, granularity="week")
    assert primeira_semana.weekday() == 0
    assert cabecalho(corpo) == ("week", primeira_semana.isoformat(), "2026-12-01", 2, 104)
    assert corpo["points"][0]["start"] == primeira_semana.isoformat()
    conferir_invariantes(corpo)


@FT
def test_granularidade_forcada_mes_corta_nos_vinte_e_quatro_e_nunca_da_422(tmp_path):
    client, app = make_client(tmp_path)
    dias = [date(2025 + (6 + n) // 12, (6 + n) % 12 + 1, 15) for n in range(30)]
    jogos(app, dias)
    with client:
        resposta = client.get("/api/stats/timeline", params={"granularity": "month"})
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert cabecalho(corpo) == ("month", "2026-01-01", "2027-12-15", 24, 24)
    conferir_invariantes(corpo)


@FT
def test_granularidade_forcada_dia_ou_mes_vale_mesmo_quando_a_automatica_seria_outra(tmp_path):
    client, app = make_client(tmp_path)
    jogos(app, [date(2026, 10, 1), LAST])
    with client:
        dia = timeline(client, granularity="day")
        mes = timeline(client, granularity="month")
        auto = timeline(client, granularity="auto")
    assert cabecalho(dia) == ("day", "2026-10-01", "2026-12-01", 2, 62)
    assert cabecalho(mes) == ("month", "2026-10-01", "2026-12-01", 2, 3)
    assert auto["granularity"] == "week"
    assert resumo(mes) == [("2026-10-01", "2026-10-31", 1, False), ("2026-11-01", "2026-11-30", 0, False), ("2026-12-01", "2026-12-31", 1, True)]


@FT
def test_weeks_corta_nos_mais_recentes_e_recalcula_from_e_games(tmp_path):
    client, app = make_client(tmp_path)
    jogos(app, [date(2026, 11, 2), date(2026, 11, 10), date(2026, 11, 17), date(2026, 11, 24), LAST])
    with client:
        completo = timeline(client)
        cortado = timeline(client, weeks=3)
    assert cabecalho(completo) == ("week", "2026-11-02", "2026-12-01", 5, 5)
    assert cabecalho(cortado) == ("week", "2026-11-16", "2026-12-01", 3, 3)
    assert resumo(cortado) == [
        ("2026-11-16", "2026-11-22", 1, False), ("2026-11-23", "2026-11-29", 1, False),
        ("2026-11-30", "2026-12-06", 1, True),
    ]
    conferir_invariantes(cortado)


@FT
def test_weeks_doze_numa_janela_de_dezesseis_dias_deixa_doze_pontos_e_recalcula(tmp_path):
    client, app = make_client(tmp_path)
    jogos(app, [LAST - timedelta(days=n) for n in range(16)])
    with client:
        completo = timeline(client)
        corpo = timeline(client, weeks=12)
    assert cabecalho(completo) == ("day", "2026-11-16", "2026-12-01", 16, 16)
    assert cabecalho(corpo) == ("day", "2026-11-20", "2026-12-01", 12, 12)
    assert corpo["points"][0]["start"] == "2026-11-20"
    conferir_invariantes(corpo)


@FT
def test_weeks_maior_que_os_pontos_nao_muda_nada(tmp_path):
    client, app = make_client(tmp_path)
    jogos(app, [date(2026, 11, 29), date(2026, 11, 30), LAST])
    with client:
        sem = timeline(client)
        com = timeline(client, weeks=52)
    assert sem == com
    assert cabecalho(com) == ("day", "2026-11-29", "2026-12-01", 3, 3)


@FT
def test_weeks_nunca_empurra_o_inicio_para_antes_do_from_pedido(tmp_path):
    client, app = make_client(tmp_path)
    jogos(app, [date(2026, 11, 2), date(2026, 11, 10), date(2026, 11, 17), date(2026, 11, 24), LAST])
    with client:
        sem_corte = timeline(client, weeks=4, **{"from": "2026-11-12"})
        com_corte = timeline(client, weeks=3, **{"from": "2026-11-12"})
    assert sem_corte["from"] == "2026-11-12" and sem_corte["points"][0]["start"] == "2026-11-09"
    assert sem_corte["points"][0]["partial"] is True
    assert com_corte["from"] == "2026-11-16" and len(com_corte["points"]) == 3
    conferir_invariantes(sem_corte)
    conferir_invariantes(com_corte)


@pytest.mark.parametrize("weeks,status", [(0, 422), (53, 422), (1, 200), (52, 200)])
def test_weeks_continua_aceitando_de_um_a_cinquenta_e_dois(tmp_path, weeks, status):
    client, app = make_client(tmp_path)
    jogos(app, [LAST])
    with client:
        assert client.get("/api/stats/timeline", params={"weeks": weeks}).status_code == status


@FT
def test_weeks_e_alias_de_points_em_todos_os_casos(tmp_path):
    client, app = make_client(tmp_path)
    jogos(app, [date(2026, 8, 1), date(2026, 10, 1), LAST])
    with client:
        for params in ({}, {"granularity": "month"}, {"granularity": "day"}, {"weeks": 2}, {"time_class": "blitz"}):
            corpo = timeline(client, **params)
            assert corpo["weeks"] == corpo["points"], params


@FT
def test_partial_so_nas_pontas_e_nunca_em_dia(tmp_path):
    client, app = make_client(tmp_path)
    jogos(app, [date(2026, 10, 7), date(2026, 10, 20), date(2026, 11, 4), date(2026, 11, 18), date(2026, 12, 2)])
    with client:
        semana = timeline(client, granularity="week")
        dia = timeline(client, granularity="day", weeks=20)
    flags = [p["partial"] for p in semana["points"]]
    assert flags[0] is True and flags[-1] is True and not any(flags[1:-1])
    assert not any(p["partial"] for p in dia["points"])


@FT
@pytest.mark.parametrize(
    "params",
    [{"from": "2026-12-05", "to": "2026-12-01"}, {"from": "2026-13-01"}, {"to": "ontem"}, {"granularity": "year"}, {"granularity": ""}],
    ids=["from depois de to", "from invalido", "to invalido", "granularidade desconhecida", "granularidade vazia"],
)
def test_parametros_invalidos_dao_422(tmp_path, params):
    client, app = make_client(tmp_path)
    jogos(app, [LAST])
    with client:
        resposta = client.get("/api/stats/timeline", params=params)
    assert resposta.status_code == 422


@FT
def test_from_depois_de_to_diz_parametro_invalido(tmp_path):
    client, _app = make_client(tmp_path)
    with client:
        corpo = client.get("/api/stats/timeline", params={"from": "2026-12-05", "to": "2026-12-01"}).json()
    assert corpo["error"]["code"] == "invalid_parameter"


def test_ritmo_desconhecido_continua_dando_422(tmp_path):
    client, _app = make_client(tmp_path)
    with client:
        assert client.get("/api/stats/timeline", params={"time_class": "xadrez"}).status_code == 422


@FT
def test_resposta_nao_traz_fen_usuario_nem_adversario(tmp_path):
    client, app = make_client(tmp_path)
    scored(app, 70.0, end_time=at(date(2026, 11, 20)))
    scored(app, 80.0, end_time=at(LAST))
    with client:
        texto = client.get("/api/stats/timeline").text
    assert "points" in texto
    assert not FEN_RE.search(texto)
    assert "alice" not in texto.lower() and "bob" not in texto.lower()


def anular(app, game_id):
    set_accuracy(app, game_id, None)


def partidas_analisadas(app, recentes, anteriores, base=LAST, valores_recentes=None, valores_anteriores=None):
    ids = []
    for indice in range(recentes):
        valor = (valores_recentes or [80.0] * recentes)[indice]
        ids.append(scored(app, valor, end_time=at(base - timedelta(days=indice % 5))))
    for indice in range(anteriores):
        valor = (valores_anteriores or [70.0] * anteriores)[indice]
        ids.append(scored(app, valor, end_time=at(base - timedelta(days=35 + indice % 5))))
    return ids


def acuracia(client, **params):
    resposta = client.get("/api/stats/summary", params=params)
    assert resposta.status_code == 200, resposta.text
    return resposta.json()["accuracy"]


@FT
def test_delta_ok_com_cinco_partidas_analisadas_em_cada_janela(tmp_path):
    client, app = make_client(tmp_path)
    partidas_analisadas(app, 5, 5)
    with client:
        corpo = acuracia(client)
    assert (corpo["recent"], corpo["recent_games"], corpo["previous"], corpo["previous_games"]) == (80.0, 5, 70.0, 5)
    assert (corpo["delta"], corpo["delta_state"]) == (10.0, "ok")


@FT
def test_delta_negativo_e_a_diferenca_com_sinal(tmp_path):
    client, app = make_client(tmp_path)
    partidas_analisadas(app, 5, 5, valores_recentes=[60.0] * 5, valores_anteriores=[75.5] * 5)
    with client:
        corpo = acuracia(client)
    assert (corpo["delta"], corpo["delta_state"]) == (-15.5, "ok")


@FT
@pytest.mark.parametrize("recentes,anteriores", [(4, 5), (5, 4), (4, 4), (1, 9), (9, 1)])
def test_delta_com_menos_de_cinco_analisadas_em_alguma_janela_e_poucas_partidas(tmp_path, recentes, anteriores):
    client, app = make_client(tmp_path)
    partidas_analisadas(app, recentes, anteriores)
    with client:
        corpo = acuracia(client)
    assert corpo["recent_games"] == recentes and corpo["previous_games"] == anteriores
    assert corpo["delta"] is None and corpo["delta_state"] == "few_games"


@FT
def test_delta_sem_partida_analisada_no_mes_anterior_e_historico_curto(tmp_path):
    client, app = make_client(tmp_path)
    partidas_analisadas(app, 8, 0)
    with client:
        corpo = acuracia(client)
    assert corpo["previous_games"] == 0 and corpo["recent_games"] == 8
    assert corpo["delta"] is None and corpo["delta_state"] == "short_history"


@FT
def test_delta_sem_partida_analisada_no_ultimo_mes_e_sem_recentes(tmp_path):
    client, app = make_client(tmp_path)
    partidas_analisadas(app, 0, 8)
    jogo(app, LAST)
    with client:
        corpo = acuracia(client)
    assert corpo["recent_games"] == 0 and corpo["previous_games"] == 8
    assert corpo["delta"] is None and corpo["delta_state"] == "no_recent"


@FT
def test_delta_sem_nenhuma_partida_analisada_cai_em_sem_recentes_e_nao_em_historico_curto(tmp_path):
    client, app = make_client(tmp_path)
    jogos(app, [LAST])
    with client:
        corpo = acuracia(client)
    assert (corpo["recent_games"], corpo["previous_games"]) == (0, 0)
    assert corpo["delta"] is None and corpo["delta_state"] == "no_recent"


@FT
def test_delta_sem_nenhuma_partida_no_banco(tmp_path):
    client, _app = make_client(tmp_path)
    with client:
        corpo = acuracia(client)
    assert corpo["delta"] is None and corpo["delta_state"] == "no_recent"


@FT
def test_delta_sai_dos_valores_sem_arredondar(tmp_path):
    client, app = make_client(tmp_path)
    partidas_analisadas(
        app, 5, 5, valores_recentes=[80.0, 80.0, 80.0, 80.0, 80.2], valores_anteriores=[70.0, 70.0, 70.0, 70.0, 70.3]
    )
    with client:
        corpo = acuracia(client)
    assert (corpo["recent"], corpo["previous"]) == (80.0, 70.1)
    assert corpo["delta"] == 10.0


@FT
def test_delta_ignora_from_e_to_do_resumo_como_recent_e_previous(tmp_path):
    client, app = make_client(tmp_path)
    partidas_analisadas(app, 5, 5)
    with client:
        sem = acuracia(client)
        com = acuracia(client, **{"from": "2026-11-20", "to": "2026-11-25"})
    assert (com["recent"], com["previous"], com["delta"], com["delta_state"]) == (
        sem["recent"], sem["previous"], sem["delta"], sem["delta_state"],
    )
    assert com["delta"] == 10.0


@FT
def test_delta_no_limite_exato_de_cinco_nao_conta_partida_sem_precisao_gravada(tmp_path):
    client, app = make_client(tmp_path)
    ids = partidas_analisadas(app, 5, 5)
    anular(app, ids[0])
    with client:
        corpo = acuracia(client)
    assert corpo["recent_games"] == 4
    assert corpo["delta"] is None and corpo["delta_state"] == "few_games"


@pytest.fixture
def openapi(tmp_path):
    return create_app(Settings(username="alice", database_url=f"sqlite:///{tmp_path / 'c.db'}")).openapi()


def parametros(openapi):
    return {p["name"]: p for p in openapi["paths"]["/api/stats/timeline"]["get"].get("parameters", [])}


@FT
def test_contrato_da_rota_aceita_from_to_granularity_e_weeks_sem_padrao(openapi):
    assert set(parametros(openapi)) == {"weeks", "time_class", "from", "to", "granularity"}
    weeks = parametros(openapi)["weeks"]["schema"]
    opcoes = weeks["anyOf"] if "anyOf" in weeks else [weeks]
    inteiro = next(o for o in opcoes if o.get("type") == "integer")
    assert (inteiro["minimum"], inteiro["maximum"]) == (1, 52)
    assert weeks.get("default") is None
    granularidade = parametros(openapi)["granularity"]["schema"]
    assert granularidade["enum"] == ["auto", "day", "week", "month"] and granularidade["default"] == "auto"


@FT
def test_contrato_da_resposta_tem_os_campos_novos_e_os_anulaveis(openapi):
    esquema = esquema_da_resposta(openapi, "/api/stats/timeline")
    assert set(propriedades_de(openapi, esquema)) == {"granularity", "from", "to", "games", "points", "weeks"}
    assert anulaveis_de(openapi, esquema) == {
        "granularity", "from", "to", "points[].score", "points[].accuracy", "weeks[].score", "weeks[].accuracy",
    }


@FT
def test_exemplo_documentado_da_timeline_bate_com_o_esquema_nos_dois_sentidos(openapi):
    exemplo = exemplo_de(("## GET /api/stats/timeline", 0, None))
    assert {"granularity", "from", "to", "games", "points", "weeks"} <= set(exemplo)
    assert "partial" in exemplo["points"][0]
    assert not diferencas_de(openapi, esquema_da_resposta(openapi, "/api/stats/timeline"), exemplo)


@FT
def test_contrato_do_resumo_tem_delta_e_seus_estados(openapi):
    esquema = esquema_da_resposta(openapi, "/api/stats/summary")
    exemplo = exemplo_de(("## GET /api/stats/summary", 0, None))
    assert {"delta", "delta_state"} <= set(exemplo["accuracy"])
    assert not diferencas_de(openapi, esquema, exemplo)
    precisao = openapi["components"]["schemas"]["AccuracySummary"]["properties"]
    assert precisao["delta_state"]["enum"] == ["ok", "short_history", "few_games", "no_recent"]
    assert "accuracy.delta" in anulaveis_de(openapi, esquema)
    assert "accuracy.delta_state" not in anulaveis_de(openapi, esquema)
