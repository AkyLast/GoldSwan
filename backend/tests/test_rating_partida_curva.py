import copy
import json

import pytest

from app.services import rating_partida
from app.services.rating_partida import (
    ARQUIVOS_CURVA,
    CurvaInvalida,
    carregar_curva,
    estimar,
    ler_curva,
    validar_curva,
)

DADOS_REAIS = json.loads(ARQUIVOS_CURVA["1.0"].read_text(encoding="utf-8"))
DADOS_V1_1 = json.loads(ARQUIVOS_CURVA["1.1"].read_text(encoding="utf-8"))
CURVA_V1 = ler_curva(ARQUIVOS_CURVA["1.0"])
CURVA_V1_1 = ler_curva(ARQUIVOS_CURVA["1.1"])


@pytest.fixture(autouse=True)
def estimar_com_a_curva_1_0(monkeypatch):
    monkeypatch.setattr(rating_partida, "carregar_curva", lambda: CURVA_V1)


def plataforma_inventada(nome, ratings, esperada, inclinacao, encolhimento=0.5):
    return {
        "platform": nome,
        "depth": 14,
        "lambda": encolhimento,
        "grid_ratings": ratings,
        "grid_expected_acc": esperada,
        "grid_slope_per_point": inclinacao,
    }


def curva_inventada(ratings=(1000, 1050), esperada=(60.0, 60.0), inclinacao=(0.01, 0.01), encolhimento=0.5):
    dados = {"version": "1.0"}
    for nome in ("lichess", "chesscom"):
        dados[nome] = plataforma_inventada(nome, list(ratings), list(esperada), list(inclinacao), encolhimento)
    return validar_curva(dados)


PLANA = curva_inventada()
INCLINADA = curva_inventada(esperada=(60.0, 61.0), inclinacao=(0.01, 0.03))
EXATA = curva_inventada(inclinacao=(0.0625, 0.0625))
LIMITE_EXATO = curva_inventada(inclinacao=(0.03125, 0.03125))


@pytest.mark.parametrize("curva, versao, encolhimentos", [(CURVA_V1, "1.0", (0.273, 0.272)), (CURVA_V1_1, "1.1", (0.285, 0.284))])
def test_curvas_reais_com_as_duas_plataformas(curva, versao, encolhimentos):
    assert curva.versao == versao
    assert set(curva.plataformas) == {"lichess", "chesscom"}
    chesscom, lichess = curva.plataformas["chesscom"], curva.plataformas["lichess"]
    assert (chesscom.ratings[0], chesscom.ratings[-1], len(chesscom.ratings)) == (200, 2900, 55)
    assert (lichess.ratings[0], lichess.ratings[-1], len(lichess.ratings)) == (400, 2900, 51)
    assert (chesscom.encolhimento, lichess.encolhimento) == encolhimentos
    assert chesscom.profundidade == lichess.profundidade == 14


def test_o_app_carrega_a_maior_versao():
    carregar_curva.cache_clear()
    try:
        assert carregar_curva() == CURVA_V1_1
    finally:
        carregar_curva.cache_clear()


def test_sem_o_arquivo_da_1_1_carrega_a_1_0(tmp_path, monkeypatch):
    monkeypatch.setattr(rating_partida, "ARQUIVOS_CURVA", {"1.0": ARQUIVOS_CURVA["1.0"], "1.1": tmp_path / "nao_existe.json"})
    carregar_curva.cache_clear()
    try:
        assert carregar_curva() == CURVA_V1
    finally:
        carregar_curva.cache_clear()


def test_versao_do_arquivo_diferente_da_esperada_e_invalida(tmp_path, monkeypatch):
    arquivo = tmp_path / "curva.json"
    arquivo.write_text(json.dumps(DADOS_REAIS), encoding="utf-8")
    monkeypatch.setattr(rating_partida, "ARQUIVOS_CURVA", {"1.0": ARQUIVOS_CURVA["1.0"], "1.1": arquivo})
    carregar_curva.cache_clear()
    try:
        with pytest.raises(CurvaInvalida, match="esperada '1.1'"):
            carregar_curva()
    finally:
        carregar_curva.cache_clear()


def test_sem_arquivo_nenhum_e_invalida(tmp_path, monkeypatch):
    monkeypatch.setattr(rating_partida, "ARQUIVOS_CURVA", {"1.0": tmp_path / "a.json", "1.1": tmp_path / "b.json"})
    carregar_curva.cache_clear()
    try:
        with pytest.raises(CurvaInvalida, match="nenhum"):
            carregar_curva()
    finally:
        carregar_curva.cache_clear()


@pytest.mark.parametrize("precisao, estimativa, limite", [(100.0, 1300, "lower"), (0.0, 700, "upper")])
def test_curva_1_1_satura_com_o_lambda_dela(precisao, estimativa, limite):
    resultado = estimar("chesscom", 1000, precisao, curva=CURVA_V1_1)
    assert (resultado.estimativa, resultado.limite) == (estimativa, limite)


def test_modo_do_mate_por_versao():
    assert rating_partida.MATE_ZERO_COMPAT_POR_VERSAO == {"1.0": True, "1.1": False}
    assert set(rating_partida.MATE_ZERO_COMPAT_POR_VERSAO) == set(rating_partida.VERSOES_ACEITAS)


@pytest.mark.parametrize("dados, curva", [(DADOS_REAIS, CURVA_V1), (DADOS_V1_1, CURVA_V1_1)], ids=["1.0", "1.1"])
@pytest.mark.parametrize("nome", ["chesscom", "lichess"])
def test_cada_ponto_da_grade_devolve_o_valor_do_json(nome, dados, curva):
    dados = dados[nome]
    for rating, esperada in zip(dados["grid_ratings"], dados["grid_expected_acc"], strict=True):
        resultado = estimar(nome, rating, esperada, curva=curva)
        assert resultado.status == "ok"
        assert resultado.precisao_esperada == round(esperada, 1)
        assert resultado.diferenca_pp == 0.0
        assert resultado.estimativa == rating
        assert resultado.limite is None


VETORES_REAIS = [
    ("chesscom 1000, +2 pp, inclinação no piso", "chesscom", 1000, 70.562, 68.6, 2.0, 1100, None),
    ("chesscom 1000, -2 pp", "chesscom", 1000, 66.562, 68.6, -2.0, 900, None),
    ("chesscom 600, +3 pp", "chesscom", 600, 67.518, 64.5, 3.0, 650, None),
    ("chesscom 1500, -10 pp", "chesscom", 1500, 63.14, 73.1, -10.0, 1400, None),
    ("chesscom 1000 satura por cima", "chesscom", 1000, 75.0, 68.6, 6.4, 1250, "lower"),
    ("chesscom 1000 satura por baixo", "chesscom", 1000, 62.0, 68.6, -6.6, 750, "upper"),
    ("lichess 1500, +2 pp", "lichess", 1500, 72.818, 70.8, 2.0, 1600, None),
    ("chesscom na ponta de baixo", "chesscom", 200, 52.418, 52.4, 0.0, 200, None),
    ("chesscom na ponta de cima", "chesscom", 2900, 80.947, 80.9, 0.0, 2900, None),
]


@pytest.mark.parametrize(
    "nome, plataforma, rating, precisao, esperada, diferenca, estimativa, limite",
    VETORES_REAIS,
    ids=[vetor[0] for vetor in VETORES_REAIS],
)
def test_vetores_calculados_a_mao_na_curva_real(nome, plataforma, rating, precisao, esperada, diferenca, estimativa, limite):
    resultado = estimar(plataforma, rating, precisao)
    assert resultado.plataforma == plataforma
    assert resultado.rating_referencia == rating
    assert resultado.precisao_esperada == esperada
    assert resultado.diferenca_pp == diferenca
    assert resultado.estimativa == estimativa
    assert resultado.limite == limite


@pytest.mark.parametrize(
    "plataforma, rating, status, motivo",
    [
        ("chesscom", 199, "unavailable", "rating_out_of_grid"),
        ("chesscom", 200, "ok", None),
        ("chesscom", 2900, "ok", None),
        ("chesscom", 2901, "unavailable", "rating_out_of_grid"),
        ("lichess", 399, "unavailable", "rating_out_of_grid"),
        ("lichess", 400, "ok", None),
        ("chesscom", None, "unavailable", "no_rating"),
    ],
)
def test_bordas_da_grade_sem_clamp(plataforma, rating, status, motivo):
    resultado = estimar(plataforma, rating, 60.0)
    assert (resultado.status, resultado.motivo) == (status, motivo)
    assert resultado.rating_referencia == rating
    if status == "unavailable":
        assert resultado.estimativa is None
        assert resultado.precisao_esperada is None
        assert resultado.diferenca_pp is None
        assert resultado.limite is None


def test_interpolacao_linear_entre_dois_pontos():
    resultado = estimar("chesscom", 1025, 63.5, curva=INCLINADA)
    assert resultado.precisao_esperada == 60.5
    assert resultado.diferenca_pp == 3.0
    assert resultado.estimativa == 1100


def test_interpolacao_na_curva_real_usa_o_ponto_medio():
    resultado = estimar("chesscom", 1225, 70.0)
    assert resultado.precisao_esperada == 69.9


@pytest.mark.parametrize(
    "precisao, estimativa, limite",
    [
        (60 + 9.99, 1500, None),
        (60 + 10.01, 1500, "lower"),
        (60 + 20.0, 1500, "lower"),
        (60 - 9.99, 500, None),
        (60 - 10.01, 500, "upper"),
        (60 - 20.0, 500, "upper"),
    ],
)
def test_clip_de_mil_antes_do_lambda_nos_dois_lados(precisao, estimativa, limite):
    resultado = estimar("chesscom", 1000, precisao, curva=PLANA)
    assert resultado.estimativa == estimativa
    assert resultado.limite == limite


@pytest.mark.parametrize(
    "precisao, estimativa",
    [
        (60.0 + 3.125, 1050),
        (60.0 - 3.125, 1000),
        (60.0 + 9.375, 1100),
        (60.0, 1000),
    ],
)
def test_arredondamento_de_cinquenta_com_o_meio_para_cima(precisao, estimativa):
    assert estimar("chesscom", 1000, precisao, curva=EXATA).estimativa == estimativa


def test_rating_fora_do_multiplo_de_cinquenta_tambem_arredonda():
    assert estimar("chesscom", 1010, 60.0, curva=PLANA).estimativa == 1000
    assert estimar("chesscom", 1030, 60.0, curva=PLANA).estimativa == 1050


def test_estimativa_nunca_desce_quando_a_precisao_sobe():
    estimativas = [estimar("chesscom", 1000, precisao / 2).estimativa for precisao in range(80, 200)]
    assert estimativas == sorted(estimativas)


def test_ajuste_da_mediana_tem_padrao_zero_e_e_somado():
    assert estimar("chesscom", 1000, 60.0, curva=PLANA).estimativa == 1000
    assert estimar("chesscom", 1000, 60.0, curva=PLANA, ajuste_mediana=-100).estimativa == 900
    assert estimar("chesscom", 1000, 60.0, curva=PLANA, ajuste_mediana=100).estimativa == 1100


def test_ajuste_de_menos_121_tira_121_pontos_antes_de_arredondar():
    sem_ajuste = estimar("chesscom", 1000, 70.562)
    com_ajuste = estimar("chesscom", 1000, 70.562, ajuste_mediana=-121)
    assert (sem_ajuste.estimativa, com_ajuste.estimativa) == (1100, 950)


def test_lambda_de_cada_plataforma():
    assert estimar("chesscom", 1002, 99.0).estimativa == 1300
    assert estimar("lichess", 1002, 99.0).estimativa == 1250


@pytest.mark.parametrize("precisao, limite", [(60.0 + 31.25, "lower"), (60.0 - 31.25, "upper")])
def test_desvio_exatamente_mil_ja_e_limite(precisao, limite):
    resultado = estimar("chesscom", 1000, precisao, curva=LIMITE_EXATO)
    assert resultado.limite == limite
    assert resultado.piso_aplicado is False


def test_piso_de_cem_marca_saturacao_por_baixo():
    resultado = estimar("chesscom", 200, 0.0, ajuste_mediana=-121)
    assert (resultado.status, resultado.estimativa, resultado.limite, resultado.piso_aplicado) == ("ok", 100, "upper", True)
    sem_ajuste = estimar("chesscom", 200, 0.0)
    assert (sem_ajuste.estimativa, sem_ajuste.limite, sem_ajuste.piso_aplicado) == (100, "upper", True)


def test_piso_nao_e_aplicado_quando_a_estimativa_ja_e_cem():
    resultado = estimar("chesscom", 1000, 60.0, curva=PLANA, ajuste_mediana=-900)
    assert (resultado.estimativa, resultado.limite, resultado.piso_aplicado) == (100, None, False)


@pytest.mark.parametrize("precisao", [float("nan"), float("inf"), float("-inf"), -0.1, 100.1, True, None, "70"])
def test_precisao_invalida_nao_tem_estimativa(precisao):
    resultado = estimar("chesscom", 1000, precisao)
    assert (resultado.status, resultado.motivo, resultado.rating_referencia) == ("unavailable", "invalid_accuracy", 1000)
    assert resultado.estimativa is None
    assert resultado.diferenca_pp is None


@pytest.mark.parametrize("precisao", [0.0, 100.0, 0, 100])
def test_precisao_nas_pontas_e_aceita(precisao):
    assert estimar("chesscom", 1000, precisao).status == "ok"


def test_plataforma_sem_curva_falha_com_mensagem():
    with pytest.raises(ValueError, match="sem curva"):
        estimar("fide", 1000, 60.0)


def dados_adulterados(alterar):
    dados = copy.deepcopy(DADOS_REAIS)
    alterar(dados)
    return dados


def trocar_dois_ratings(dados):
    ratings = dados["chesscom"]["grid_ratings"]
    ratings[3], ratings[4] = ratings[4], ratings[3]


def esperada_que_cai(dados):
    dados["chesscom"]["grid_expected_acc"][10] = 10.0


ADULTERACOES = [
    ("grade fora de ordem", trocar_dois_ratings, "passo"),
    ("passo diferente de 50", lambda d: d["lichess"]["grid_ratings"].__setitem__(-1, 2925), "passo"),
    ("esperada não monótona", esperada_que_cai, "cai"),
    ("tamanhos diferentes", lambda d: d["chesscom"]["grid_slope_per_point"].pop(), "tamanhos"),
    ("plataforma ausente", lambda d: d.pop("lichess"), "ausente"),
    ("inclinação abaixo do piso", lambda d: d["chesscom"]["grid_slope_per_point"].__setitem__(5, 0.005), "piso"),
    ("lambda zero", lambda d: d["chesscom"].__setitem__("lambda", 0), "lambda"),
    ("lambda acima de 1", lambda d: d["lichess"].__setitem__("lambda", 1.2), "lambda"),
    ("versão desconhecida", lambda d: d.__setitem__("version", "2.0"), "versão"),
    ("rating não numérico", lambda d: d["chesscom"]["grid_ratings"].__setitem__(0, "200"), "lista de números"),
    ("plataforma trocada", lambda d: d["chesscom"].__setitem__("platform", "lichess"), "platform"),
]


@pytest.mark.parametrize("nome, alterar, trecho", ADULTERACOES, ids=[item[0] for item in ADULTERACOES])
def test_json_invalido_falha_cedo_com_mensagem(nome, alterar, trecho):
    with pytest.raises(CurvaInvalida, match=trecho):
        validar_curva(dados_adulterados(alterar))


def test_json_ilegivel_vira_curva_invalida(tmp_path):
    arquivo = tmp_path / "curva.json"
    arquivo.write_text("{ isto não é json", encoding="utf-8")
    with pytest.raises(CurvaInvalida, match="ilegível"):
        ler_curva(arquivo)


def test_ler_curva_de_um_arquivo_valido(tmp_path):
    arquivo = tmp_path / "curva.json"
    arquivo.write_text(json.dumps(DADOS_REAIS), encoding="utf-8")
    assert ler_curva(arquivo) == CURVA_V1


def test_carga_unica(monkeypatch):
    leituras = []
    original = rating_partida.ler_curva

    def contar(caminho):
        leituras.append(caminho)
        return original(caminho)

    carregar_curva.cache_clear()
    monkeypatch.setattr(rating_partida, "ler_curva", contar)
    try:
        primeira = carregar_curva()
        for _ in range(3):
            assert carregar_curva() is primeira
            estimar("chesscom", 1000, 60.0)
        assert leituras == [ARQUIVOS_CURVA["1.1"]]
    finally:
        carregar_curva.cache_clear()
