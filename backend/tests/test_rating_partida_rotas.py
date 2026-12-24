import json
import math
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.config import load_settings
from app.db.models import Game, GameAnalysis, Move
from app.services import rating_partida, rating_partida_leitura
from app.services.indice import INDEX_VERSION
from app.services.precisao_partida import PrecisaoDoLado, precisao_da_partida
from app.services.rating_partida import ARQUIVOS_CURVA, CurvaInvalida, carregar_curva, ler_curva
from tests.conftest import build_test_app, make_pgn

INICIO = datetime(2026, 11, 1, 12, 0)
LONGA = [25] + [int(30 + 60 * math.sin(i / 4)) + (-400 if i == 37 else 0) for i in range(1, 61)]
OUTRA = [20] + [int(50 * math.sin(i / 3)) + (250 if i in (8, 33) else 0) for i in range(1, 41)]
CURTA = [20, 30, 25, 40, 35, 50, 45, 60, 55, 70, 65]
CAPIVARADAS = [0] + [-400 if i % 2 else 0 for i in range(1, 31)]


def partida(username="alice", *, uuid, minutos=0, color="white", user_rating=1000, opponent_rating=1000, time_class="rapid"):
    return Game(
        username=username, uuid=uuid, url=f"https://www.chess.com/game/live/{uuid}",
        end_time=INICIO + timedelta(minutes=minutos), color=color, opponent="bob",
        user_rating=user_rating, opponent_rating=opponent_rating, result="win", result_detail="win", rated=True,
        time_class=time_class, time_control="600", eco="C50", eco_url=None, opening_name="Italian Game",
        opening_family="Italian Game", pgn=make_pgn(), raw_json="{}", index_version=INDEX_VERSION,
    )


def lances(game_id, sequencia):
    linhas = []
    for ply in range(1, len(sequencia)):
        linhas.append(Move(
            game_id=game_id, ply=ply, move_number=(ply + 1) // 2, color="white" if ply % 2 else "black",
            san="e4", uci="e2e4", fen_before="8/8/8/8/8/8/8/8 w - - 0 1", phase="opening",
            eval_before_cp=sequencia[ply - 1], eval_before_mate=None,
            eval_after_cp=sequencia[ply], eval_after_mate=None,
            best_uci="e2e4", best_san="e4", win_chance_loss=0.0,
        ))
    return linhas


def analise(game_id, status="done", depth=12, version=2):
    return GameAnalysis(
        game_id=game_id, status=status, error=None, engine_version="Stockfish 16", depth=depth,
        analyzed_at=INICIO, analysis_version=version,
    )


def semear(app, especificacoes):
    ids = []
    with app.state.session_factory.begin() as session:
        for jogo, sequencia, estado in especificacoes:
            session.add(jogo)
            session.flush()
            ids.append(jogo.id)
            if estado is not None:
                session.add(estado(jogo.id))
                if sequencia:
                    session.add_all(lances(jogo.id, sequencia))
    return ids


def pedir(client, ids):
    resposta = client.get("/api/game-ratings", params=[("ids", i) for i in ids])
    assert resposta.status_code == 200, resposta.text
    assert resposta.headers["cache-control"] == "no-store"
    return resposta.json()


def app_com(tmp_path, **settings):
    app = build_test_app(tmp_path, **settings)
    return app, TestClient(app)


def precisao_esperada(sequencia, cor):
    return round(precisao_da_partida("done", lances(0, sequencia), cor).precisao, 1)


def curva_v1():
    return ler_curva(ARQUIVOS_CURVA["1.0"])


def curva_v1_1():
    return ler_curva(ARQUIVOS_CURVA["1.1"])


def com_mate_das_brancas(game_id):
    linhas = lances(game_id, LONGA[:22])
    linhas[-1].eval_after_cp, linhas[-1].eval_after_mate = None, 0
    return linhas


def test_padrao_e_label_sem_numero_de_rating(tmp_path):
    app, client = app_com(tmp_path)
    [jogo] = semear(app, [(partida(uuid="a"), LONGA, analise)])
    corpo = pedir(client, [jogo])
    assert corpo["version"] == "rp1.1.1.p1"
    assert (corpo["publication"], corpo["publication_configured"], corpo["anchor"]) == ("label", "label", "recorded")
    assert corpo["median_adjust"] == 0.0 and corpo["mate_zero_compat_colab"] is False
    [item] = corpo["items"]
    assert (item["game_id"], item["status"], item["reason"]) == (jogo, "ok", None)
    usuario = item["user"]
    assert usuario["status"] == "ok"
    assert usuario["accuracy"] == precisao_esperada(LONGA, "white")
    assert usuario["expected_accuracy"] is not None and usuario["diff_pp"] is not None
    assert (usuario["estimate"], usuario["bound"], usuario["band"], usuario["floor_applied"]) == (None, None, None, False)
    assert (usuario["anchor_rating"], usuario["recorded_rating"]) == (1000, 1000)
    assert (usuario["curve_platform"], usuario["curve_depth"], usuario["analysis_depth"]) == ("chesscom", 14, 12)
    assert usuario["warnings"] == ["depth_below_curve"]


def test_off_nao_mostra_nada_e_nem_consulta_o_banco(tmp_path):
    app, client = app_com(tmp_path, rating_publication="off")
    [jogo] = semear(app, [(partida(uuid="a"), LONGA, analise)])
    consultas = contar_consultas(app, client, [jogo, 999])
    corpo = pedir(client, [jogo, 999])
    assert consultas == []
    assert corpo["publication"] == "off"
    assert [(i["status"], i["reason"], i["user"], i["opponent"]) for i in corpo["items"]] == [("unavailable", "publication_off", None, None)] * 2


def test_full_com_a_curva_v1_vira_label(tmp_path, monkeypatch):
    monkeypatch.setattr(rating_partida, "carregar_curva", curva_v1)
    app, client = app_com(tmp_path, rating_publication="full")
    [jogo] = semear(app, [(partida(uuid="a"), LONGA, analise)])
    corpo = pedir(client, [jogo])
    assert (corpo["publication"], corpo["publication_configured"]) == ("label", "full")
    assert corpo["items"][0]["user"]["estimate"] is None


def test_full_com_curva_1_1_mostra_estimativa_e_faixa(tmp_path, monkeypatch):
    monkeypatch.setattr(rating_partida, "carregar_curva", curva_v1_1)
    app, client = app_com(tmp_path, rating_publication="full")
    [jogo] = semear(app, [(partida(uuid="a", user_rating=1010), LONGA, analise)])
    corpo = pedir(client, [jogo])
    assert (corpo["publication"], corpo["version"]) == ("full", "rp1.1.1.p1")
    usuario = corpo["items"][0]["user"]
    esperado = rating_partida.estimar("chesscom", 1010, precisao_da_partida("done", lances(0, LONGA), "white").precisao)
    assert usuario["estimate"] == esperado.estimativa
    assert usuario["bound"] == esperado.limite
    assert usuario["floor_applied"] is esperado.piso_aplicado
    assert usuario["band"] == {"low": 750, "high": 1250}



def test_full_com_piso_e_saturacao_por_baixo(tmp_path, monkeypatch):
    monkeypatch.setattr(rating_partida, "carregar_curva", curva_v1_1)
    app, client = app_com(tmp_path, rating_publication="full")
    piso, saturado = semear(app, [
        (partida(uuid="p", user_rating=300), CAPIVARADAS, analise),
        (partida(uuid="s", user_rating=450), CAPIVARADAS, analise),
    ])
    a, b = (i["user"] for i in pedir(client, [piso, saturado])["items"])
    assert (a["estimate"], a["bound"], a["floor_applied"]) == (100, "upper", True)
    assert (b["estimate"], b["bound"], b["floor_applied"]) == (150, "upper", False)
    assert a["band"] == {"low": 100, "high": 550}


def test_label_nunca_mostra_o_piso(tmp_path, monkeypatch):
    monkeypatch.setattr(rating_partida, "carregar_curva", curva_v1_1)
    app, client = app_com(tmp_path)
    [jogo] = semear(app, [(partida(uuid="p", user_rating=300), CAPIVARADAS, analise)])
    usuario = pedir(client, [jogo])["items"][0]["user"]
    assert usuario["status"] == "ok"
    assert (usuario["estimate"], usuario["bound"], usuario["floor_applied"], usuario["band"]) == (None, None, False, None)


def test_precisao_invalida_vira_invalid_accuracy(tmp_path, monkeypatch):
    def nan(status, lances, cor, **_):
        return PrecisaoDoLado("ok", precisao=float("nan"), lances=30)

    monkeypatch.setattr(rating_partida_leitura, "precisao_da_partida", nan)
    app, client = app_com(tmp_path)
    [jogo] = semear(app, [(partida(uuid="a"), LONGA, analise)])
    item = pedir(client, [jogo])["items"][0]
    assert item["status"] == "ok"
    for lado in (item["user"], item["opponent"]):
        assert (lado["status"], lado["reason"], lado["accuracy"], lado["expected_accuracy"], lado["estimate"]) == (
            "unavailable", "invalid_accuracy", None, None, None,
        )


@pytest.mark.parametrize(
    "curva, compat", [(curva_v1, True), (curva_v1_1, False)], ids=["curva 1.0 reproduz o mate do Colab", "curva 1.1 corrige"]
)
def test_modo_do_mate_acompanha_a_versao_da_curva(tmp_path, monkeypatch, curva, compat):
    monkeypatch.setattr(rating_partida, "carregar_curva", curva)
    app, client = app_com(tmp_path)
    with app.state.session_factory.begin() as session:
        jogo = partida(uuid="m")
        session.add(jogo)
        session.flush()
        session.add(analise(jogo.id))
        session.add_all(com_mate_das_brancas(jogo.id))
        game_id = jogo.id
    corpo = pedir(client, [game_id])
    esperado = precisao_da_partida("done", com_mate_das_brancas(0), "white", mate_zero_compat_colab=compat).precisao
    outro = precisao_da_partida("done", com_mate_das_brancas(0), "white", mate_zero_compat_colab=not compat).precisao
    assert corpo["mate_zero_compat_colab"] is compat
    assert corpo["items"][0]["user"]["accuracy"] == round(esperado, 1) != round(outro, 1)


def test_full_saturado_por_cima_marca_lower(tmp_path, monkeypatch):
    monkeypatch.setattr(rating_partida, "carregar_curva", curva_v1_1)
    app, client = app_com(tmp_path, rating_publication="full")
    [jogo] = semear(app, [(partida(uuid="p", user_rating=1000), [20] * 41, analise)])
    usuario = pedir(client, [jogo])["items"][0]["user"]
    assert usuario["accuracy"] == 100.0
    assert (usuario["estimate"], usuario["bound"], usuario["floor_applied"]) == (1300, "lower", False)


@pytest.fixture
def curva_no_disco(tmp_path, monkeypatch):
    def gravar(versao):
        dados = json.loads(ARQUIVOS_CURVA["1.1"].read_text(encoding="utf-8"))
        dados["version"] = versao
        arquivo = tmp_path / f"curva_{versao}.json"
        arquivo.write_text(json.dumps(dados), encoding="utf-8")
        monkeypatch.setattr(rating_partida, "ARQUIVOS_CURVA", {"1.1": arquivo})
        rating_partida.carregar_curva.cache_clear()

    yield gravar
    rating_partida.carregar_curva.cache_clear()


def test_curva_1_1_no_disco_libera_o_full(tmp_path, curva_no_disco):
    curva_no_disco("1.1")
    app, client = app_com(tmp_path / "app", rating_publication="full")
    [jogo] = semear(app, [(partida(uuid="a"), LONGA, analise)])
    corpo = pedir(client, [jogo])
    assert (corpo["publication"], corpo["version"]) == ("full", "rp1.1.1.p1")
    assert corpo["items"][0]["user"]["estimate"] is not None


def test_curva_de_versao_desconhecida_vira_curve_invalid(tmp_path, curva_no_disco):
    curva_no_disco("1.5")
    app, client = app_com(tmp_path / "app", rating_publication="full")
    [jogo] = semear(app, [(partida(uuid="a"), LONGA, analise)])
    corpo = pedir(client, [jogo])
    assert (corpo["publication"], corpo["version"]) == ("label", "rp1.invalid.p1")
    assert corpo["items"][0]["reason"] == "curve_invalid"


def test_curva_que_nao_e_utf8_vira_curve_invalid(tmp_path, monkeypatch):
    arquivo = tmp_path / "curva_quebrada.json"
    arquivo.write_bytes(b'{"version": "1.1", "chesscom": \xff\xfe}')
    monkeypatch.setattr(rating_partida, "ARQUIVOS_CURVA", {"1.1": arquivo})
    rating_partida.carregar_curva.cache_clear()
    try:
        app, client = app_com(tmp_path / "app", rating_publication="full")
        [jogo] = semear(app, [(partida(uuid="a"), LONGA, analise)])
        corpo = pedir(client, [jogo])
    finally:
        rating_partida.carregar_curva.cache_clear()
    assert (corpo["publication"], corpo["version"]) == ("label", "rp1.invalid.p1")
    assert corpo["items"][0]["reason"] == "curve_invalid"


@pytest.mark.parametrize("publicacao", ["off", "label", "full"])
def test_resposta_sem_dados_da_partida(tmp_path, monkeypatch, publicacao):
    monkeypatch.setattr(rating_partida, "carregar_curva", curva_v1_1)
    app, client = app_com(tmp_path, rating_publication=publicacao)
    [jogo] = semear(app, [(partida(uuid="uuid-secreto"), LONGA, analise)])
    texto = client.get("/api/game-ratings", params={"ids": jogo}).text
    for segredo in ("alice", "bob", "uuid-secreto", "chess.com", "Italian", "[Event", "e4", "8/8/8"):
        assert segredo not in texto


def test_ajuste_da_mediana_vem_da_configuracao(tmp_path, monkeypatch):
    monkeypatch.setattr(rating_partida, "carregar_curva", curva_v1_1)
    app, client = app_com(tmp_path, rating_publication="full", rating_median_adjust=-100.0)
    [jogo] = semear(app, [(partida(uuid="a"), LONGA, analise)])
    corpo = pedir(client, [jogo])
    precisao = precisao_da_partida("done", lances(0, LONGA), "white").precisao
    assert corpo["median_adjust"] == -100.0
    assert corpo["items"][0]["user"]["estimate"] == rating_partida.estimar("chesscom", 1000, precisao, ajuste_mediana=-100).estimativa


def test_usuario_e_adversario_nao_se_trocam(tmp_path):
    app, client = app_com(tmp_path)
    [jogo] = semear(app, [(partida(uuid="a", color="black", user_rating=900, opponent_rating=1300), LONGA, analise)])
    item = pedir(client, [jogo])["items"][0]
    assert item["user"]["accuracy"] == precisao_esperada(LONGA, "black")
    assert item["opponent"]["accuracy"] == precisao_esperada(LONGA, "white")
    assert item["user"]["accuracy"] != item["opponent"]["accuracy"]
    assert (item["user"]["anchor_rating"], item["opponent"]["anchor_rating"]) == (900, 1300)


@pytest.mark.parametrize("versao", [1, 2])
def test_analise_rapida_e_completa_valem(tmp_path, versao):
    app, client = app_com(tmp_path)
    [jogo] = semear(app, [(partida(uuid="a"), LONGA, lambda g: analise(g, version=versao))])
    assert pedir(client, [jogo])["items"][0]["status"] == "ok"


def test_motivos_do_item(tmp_path):
    app, client = app_com(tmp_path)
    falhou, sem_analise, incompleta, alheia = semear(app, [
        (partida(uuid="f"), None, lambda g: analise(g, status="failed")),
        (partida(uuid="s"), None, None),
        (partida(uuid="i"), LONGA[:10] + [None] + LONGA[11:], analise),
        (partida("carol", uuid="x"), LONGA, analise),
    ])
    corpo = pedir(client, [falhou, sem_analise, incompleta, alheia, 10**9])
    assert [(i["status"], i["reason"]) for i in corpo["items"]] == [
        ("unavailable", "analysis_failed"), ("unavailable", "not_analyzed"), ("unavailable", "incomplete_evaluations"),
        ("unavailable", "not_found"), ("unavailable", "not_found"),
    ]


def test_partida_de_outro_usuario_responde_igual_a_inexistente(tmp_path):
    app, client = app_com(tmp_path)
    [alheia] = semear(app, [(partida("carol", uuid="x"), LONGA, analise)])
    a, b = pedir(client, [alheia, alheia + 1000])["items"]
    assert {k: v for k, v in a.items() if k != "game_id"} == {k: v for k, v in b.items() if k != "game_id"}


def test_motivos_do_lado(tmp_path):
    app, client = app_com(tmp_path)
    nulo, diaria, curta, fora = semear(app, [
        (partida(uuid="n", opponent_rating=None), LONGA, analise),
        (partida(uuid="d", time_class="daily"), LONGA, analise),
        (partida(uuid="c"), CURTA, analise),
        (partida(uuid="o", user_rating=150), LONGA, analise),
    ])
    itens = pedir(client, [nulo, diaria, curta, fora])["items"]
    lados = [((i["user"]["status"], i["user"]["reason"]), (i["opponent"]["status"], i["opponent"]["reason"])) for i in itens]
    assert lados == [
        (("ok", None), ("unavailable", "no_rating")),
        (("unavailable", "daily_not_in_sample"), ("unavailable", "daily_not_in_sample")),
        (("unavailable", "short_game"), ("unavailable", "short_game")),
        (("unavailable", "rating_out_of_grid"), ("ok", None)),
    ]
    assert itens[2]["user"]["accuracy"] == precisao_esperada(CURTA, "white")
    assert itens[0]["opponent"]["expected_accuracy"] is None


def test_profundidade_da_curva_sem_aviso(tmp_path):
    app, client = app_com(tmp_path)
    [jogo] = semear(app, [(partida(uuid="a"), LONGA, lambda g: analise(g, depth=14))])
    assert pedir(client, [jogo])["items"][0]["user"]["warnings"] == []


def test_ordem_e_repeticao_preservadas(tmp_path):
    app, client = app_com(tmp_path)
    a, b = semear(app, [(partida(uuid="a"), LONGA, analise), (partida(uuid="b"), OUTRA, analise)])
    corpo = pedir(client, [b, 777, a, b])
    assert [i["game_id"] for i in corpo["items"]] == [b, 777, a, b]
    assert corpo["items"][0] == corpo["items"][3]


def test_mesma_resposta_em_duas_chamadas(tmp_path):
    app, client = app_com(tmp_path)
    ids = semear(app, [(partida(uuid="a"), LONGA, analise), (partida(uuid="b"), OUTRA, analise)])
    assert pedir(client, ids) == pedir(client, ids)


@pytest.mark.parametrize("parametros", [[], [("ids", 0)], [("ids", -1)], [("ids", "x")], [("ids", i) for i in range(1, 102)]])
def test_ids_invalidos_dao_422(tmp_path, parametros):
    _, client = app_com(tmp_path)
    assert client.get("/api/game-ratings", params=parametros).status_code == 422


def test_cem_ids_sao_aceitos(tmp_path):
    _, client = app_com(tmp_path)
    assert len(pedir(client, list(range(1, 101)))["items"]) == 100


def test_curva_invalida_vira_curve_invalid_e_nunca_500(tmp_path, monkeypatch):
    def quebrada():
        raise CurvaInvalida("chesscom: inclinação abaixo do piso")

    monkeypatch.setattr(rating_partida, "carregar_curva", quebrada)
    app, client = app_com(tmp_path)
    [jogo] = semear(app, [(partida(uuid="a"), LONGA, analise)])
    corpo = pedir(client, [jogo])
    assert corpo["version"] == "rp1.invalid.p1"
    assert [(i["status"], i["reason"]) for i in corpo["items"]] == [("unavailable", "curve_invalid")]


def contar_consultas(app, client, ids):
    engine = app.state.session_factory.kw["bind"]
    consultas = []

    def guardar(_conn, _cursor, statement, parameters, *_):
        consultas.append((statement, parameters))

    event.listen(engine, "before_cursor_execute", guardar)
    try:
        client.get("/api/game-ratings", params=[("ids", i) for i in ids])
    finally:
        event.remove(engine, "before_cursor_execute", guardar)
    return consultas


def test_duas_consultas_e_so_lances_das_partidas_pedidas(tmp_path):
    app, client = app_com(tmp_path)
    pedidas = semear(app, [(partida(uuid=f"p{n}"), LONGA, analise) for n in range(3)])
    [outra] = semear(app, [(partida(uuid="fora"), OUTRA, analise)])
    falhou, sem_analise = semear(app, [
        (partida(uuid="f"), LONGA, lambda g: analise(g, status="failed")),
        (partida(uuid="s"), None, None),
    ])
    consultas = contar_consultas(app, client, [*pedidas, falhou, sem_analise])
    assert len(consultas) == 2
    [(sql, parametros)] = [c for c in consultas if "FROM moves" in c[0]]
    valores = list(parametros.values()) if isinstance(parametros, dict) else list(parametros)
    assert sorted(valores) == sorted(pedidas)
    assert outra not in valores and falhou not in valores and sem_analise not in valores


def test_ancora_antes_reconstruida(tmp_path):
    app, client = app_com(tmp_path, rating_anchor="antes_reconstruido")
    primeira, segunda, blitz = semear(app, [
        (partida(uuid="1", minutos=0, user_rating=980, opponent_rating=1100), LONGA, analise),
        (partida(uuid="2", minutos=10, user_rating=1000, opponent_rating=1200), LONGA, analise),
        (partida(uuid="3", minutos=20, user_rating=700, opponent_rating=700, time_class="blitz"), LONGA, analise),
    ])
    corpo = pedir(client, [primeira, segunda, blitz])
    assert corpo["anchor"] == "before_reconstructed"
    um, dois, tres = corpo["items"]
    assert (um["user"]["reason"], um["opponent"]["reason"]) == ("no_rating", "no_rating")
    assert (dois["user"]["anchor_rating"], dois["user"]["recorded_rating"]) == (980, 1000)
    assert (dois["opponent"]["anchor_rating"], dois["opponent"]["recorded_rating"]) == (1180, 1200)
    assert tres["user"]["reason"] == "no_rating"


def test_ancora_antes_reconstruida_ignora_outra_conta(tmp_path):
    app, client = app_com(tmp_path, rating_anchor="antes_reconstruido")
    _, _, segunda = semear(app, [
        (partida(uuid="1", minutos=0, user_rating=980), LONGA, analise),
        (partida("carol", uuid="2", minutos=5, user_rating=1500), LONGA, analise),
        (partida(uuid="3", minutos=10, user_rating=1000, opponent_rating=1200), LONGA, analise),
    ])
    usuario = pedir(client, [segunda])["items"][0]["user"]
    assert usuario["anchor_rating"] == 980


def test_ancora_gravada_e_o_padrao(tmp_path):
    app, client = app_com(tmp_path)
    _, segunda = semear(app, [
        (partida(uuid="1", minutos=0, user_rating=980), LONGA, analise),
        (partida(uuid="2", minutos=10, user_rating=1000, opponent_rating=1200), LONGA, analise),
    ])
    item = pedir(client, [segunda])["items"][0]
    assert (item["user"]["anchor_rating"], item["opponent"]["anchor_rating"]) == (1000, 1200)


def test_constantes_nomeadas():
    assert rating_partida_leitura.RATING_ANCORA == "gravado"
    assert rating_partida_leitura.PUBLICACAO_PADRAO == "label"
    assert rating_partida_leitura.VERSAO_MINIMA_PARA_FULL == (1, 1)
    assert rating_partida.VERSOES_ACEITAS == ("1.0", "1.1")


def test_ajuste_da_mediana_fica_em_zero_ate_a_curva_1_1(tmp_path, monkeypatch):
    monkeypatch.delenv("RATING_MEDIAN_ADJUST", raising=False)
    assert load_settings(tmp_path / ".env").rating_median_adjust == 0.0
    app, client = app_com(tmp_path / "app")
    assert pedir(client, [1])["median_adjust"] == 0.0


@pytest.mark.parametrize(
    "variaveis, campo, esperado",
    [
        ({}, "rating_publication", "label"),
        ({"RATING_PUBLICATION": "OFF"}, "rating_publication", "off"),
        ({}, "rating_median_adjust", 0.0),
        ({"RATING_MEDIAN_ADJUST": "-121"}, "rating_median_adjust", -121.0),
        ({"RATING_MEDIAN_ADJUST": "-52,5"}, "rating_median_adjust", -52.5),
        ({}, "rating_anchor", "gravado"),
        ({"RATING_ANCHOR": "antes_reconstruido"}, "rating_anchor", "antes_reconstruido"),
    ],
)
def test_configuracao_do_rating(tmp_path, monkeypatch, variaveis, campo, esperado):
    for nome in ("RATING_PUBLICATION", "RATING_MEDIAN_ADJUST", "RATING_ANCHOR"):
        monkeypatch.delenv(nome, raising=False)
    for nome, valor in variaveis.items():
        monkeypatch.setenv(nome, valor)
    assert getattr(load_settings(tmp_path / ".env"), campo) == esperado


@pytest.mark.parametrize(
    "nome, valor",
    [("RATING_PUBLICATION", "sim"), ("RATING_MEDIAN_ADJUST", "abc"), ("RATING_MEDIAN_ADJUST", "-301"),
     ("RATING_MEDIAN_ADJUST", "nan"), ("RATING_ANCHOR", "depois")],
)
def test_configuracao_invalida_falha_com_o_nome(tmp_path, monkeypatch, nome, valor):
    monkeypatch.setenv(nome, valor)
    with pytest.raises(ValueError, match=nome):
        load_settings(tmp_path / ".env")
