import json
import math
import os
from dataclasses import dataclass
from pathlib import Path

import pytest

from app.services.precisao_partida import (
    MINIMO_MEIOS_LANCES_DA_PARTIDA,
    chance_de_vitoria,
    cp_no_metodo,
    precisao_da_partida,
    precisao_do_jogador,
    precisao_do_lance,
)


@dataclass
class Lance:
    ply: int
    color: str
    eval_before_cp: int | None
    eval_before_mate: int | None
    eval_after_cp: int | None
    eval_after_mate: int | None


def separar(valor):
    if isinstance(valor, tuple):
        return None, valor[1]
    return valor, None


def lances_de(sequencia):
    lances = []
    for ply in range(1, len(sequencia)):
        antes_cp, antes_mate = separar(sequencia[ply - 1])
        depois_cp, depois_mate = separar(sequencia[ply])
        cor = "white" if ply % 2 == 1 else "black"
        lances.append(Lance(ply, cor, antes_cp, antes_mate, depois_cp, depois_mate))
    return lances


def mate(lances_ate_o_mate):
    return ("mate", lances_ate_o_mate)


LONGA = [25] + [int(30 + 60 * math.sin(i / 4)) + (-400 if i == 37 else 0) for i in range(1, 81)]
MUITO_LONGA = [20] + [int(50 * math.sin(i / 7)) + (300 if i % 23 == 0 else 0) for i in range(1, 201)]
JANELA_MINIMA = [15] + [int(40 * math.sin(i / 3)) + (-250 if i == 11 else 0) for i in range(1, 31)]
MATE_DAS_BRANCAS = [30, 40, 35, 120, 300, 900, mate(3), mate(2), mate(1), mate(0)]
MATE_DAS_PRETAS = [30, -50, -200, -600, mate(-2), mate(-1), mate(0)]
UM_LANCE = [20, 35]
CP_ACIMA_DO_TETO = [10, 15000, 12000, 20]
TRINTA_E_NOVE_LANCES = [20] + [int(40 * math.sin(i / 3)) + (-300 if i in (11, 50) else 0) for i in range(1, 79)]

VETORES = [
    ("longa, brancas", LONGA, "white", 92.6, 40),
    ("longa, pretas", LONGA, "black", 91.2, 40),
    ("muito longa: janela no máximo 8, brancas", MUITO_LONGA, "white", 93.01, 100),
    ("muito longa, pretas", MUITO_LONGA, "black", 94.7, 100),
    ("curta: janela no mínimo 2, brancas", JANELA_MINIMA, "white", 89.71, 15),
    ("curta, pretas", JANELA_MINIMA, "black", 87.51, 15),
    ("mate no tabuleiro dado pelas brancas vale -10000 como no Colab", MATE_DAS_BRANCAS, "white", 39.55, 5),
    ("quem levou o mate das brancas", MATE_DAS_BRANCAS, "black", 76.57, 4),
    ("mate dado pelas pretas", MATE_DAS_PRETAS, "black", 100.0, 3),
    ("quem levou o mate das pretas", MATE_DAS_PRETAS, "white", 63.31, 3),
    ("partida de um lance, brancas", UM_LANCE, "white", 100.0, 1),
    ("partida de um lance: as pretas não jogaram", UM_LANCE, "black", 0.0, 0),
    ("cp acima de 10000 é limitado", CP_ACIMA_DO_TETO, "white", 36.06, 2),
    ("39 lances: a janela sai do tamanho da série, não do número de lances", TRINTA_E_NOVE_LANCES, "black", 93.13, 39),
    ("39 lances, brancas", TRINTA_E_NOVE_LANCES, "white", 94.83, 39),
]


@pytest.mark.parametrize("nome, sequencia, cor, precisao, lances", VETORES, ids=[vetor[0] for vetor in VETORES])
def test_vetores_inventados_conferidos_com_a_funcao_do_colab(nome, sequencia, cor, precisao, lances):
    resultado = precisao_da_partida("done", lances_de(sequencia), cor, mate_zero_compat_colab=True)
    assert resultado.precisao == precisao
    assert resultado.lances == lances


def test_formulas_de_chance_e_de_lance():
    assert chance_de_vitoria(0) == 50.0
    assert chance_de_vitoria(300) == pytest.approx(75.11255009383484, abs=1e-12)
    assert precisao_do_lance(50.0, 50.0) == pytest.approx(99.9999, abs=1e-9)
    assert precisao_do_lance(80.0, 60.0) == pytest.approx(40.020427005686074, abs=1e-12)
    assert precisao_do_lance(40.0, 70.0) == precisao_do_lance(50.0, 50.0)
    assert precisao_do_lance(100.0, 0.0) == 0.0


@pytest.mark.parametrize(
    "cp, mate_em, vez, compat, esperado",
    [
        (35, None, "white", True, 35.0),
        (15000, None, "white", True, 10000.0),
        (-15000, None, "black", False, -10000.0),
        (None, 2, "black", True, 10000.0),
        (None, -2, "white", False, -10000.0),
        (None, 0, "black", True, -10000.0),
        (None, 0, "white", True, -10000.0),
        (None, 0, "black", False, 10000.0),
        (None, 0, "white", False, -10000.0),
    ],
)
def test_cp_no_metodo_com_e_sem_a_compatibilidade_do_mate(cp, mate_em, vez, compat, esperado):
    assert cp_no_metodo(cp, mate_em, vez, compat) == esperado


SEM_MATE = [25, 40, 10, 60, -30, 20, 300, 280, 900, 850]

MODOS_DO_MATE = [
    ("mate das brancas, quem deu", MATE_DAS_BRANCAS, "white", 39.55, 100.0),
    ("mate das brancas, quem levou", MATE_DAS_BRANCAS, "black", 76.57, 76.57),
    ("mate das pretas, quem deu", MATE_DAS_PRETAS, "black", 100.0, 100.0),
    ("mate das pretas, quem levou", MATE_DAS_PRETAS, "white", 63.31, 63.31),
    ("sem mate, brancas", SEM_MATE, "white", 97.65, 97.65),
    ("sem mate, pretas", SEM_MATE, "black", 46.4, 46.4),
]


@pytest.mark.parametrize("nome, sequencia, cor, compat, corrigido", MODOS_DO_MATE, ids=[modo[0] for modo in MODOS_DO_MATE])
def test_os_dois_modos_do_mate_no_tabuleiro(nome, sequencia, cor, compat, corrigido):
    lances = lances_de(sequencia)
    assert precisao_da_partida("done", lances, cor).precisao == corrigido
    assert precisao_da_partida("done", lances, cor, mate_zero_compat_colab=True).precisao == compat
    assert precisao_da_partida("done", lances, cor, mate_zero_compat_colab=False).precisao == corrigido


def test_piso_da_media_harmonica():
    assert precisao_do_jogador([(99.0, 1.0), (50.0, 50.0), (60.0, 55.0)]) == 28.63


def test_pesos_limitados_entre_meio_e_doze():
    pares = [(50.0, 50.0)] * 6 + [(90.0, 10.0), (10.0, 90.0), (90.0, 10.0), (10.0, 90.0)] + [(50.0, 48.0)] * 6
    assert precisao_do_jogador(pares) == 37.4


def test_sem_lances_vale_zero_como_no_colab():
    assert precisao_do_jogador([]) == 0.0


def test_ordem_das_linhas_nao_importa():
    lances = lances_de(LONGA)
    assert precisao_da_partida("done", list(reversed(lances)), "white").precisao == 92.6


def partida_com_meios_lances(quantidade):
    return lances_de([20] + [20 + (i % 3) for i in range(1, quantidade + 1)])


@pytest.mark.parametrize(
    "meios_lances, cor, status, motivo, lances",
    [
        (MINIMO_MEIOS_LANCES_DA_PARTIDA - 1, "white", "unavailable", "short_game", 10),
        (MINIMO_MEIOS_LANCES_DA_PARTIDA - 1, "black", "unavailable", "short_game", 9),
        (MINIMO_MEIOS_LANCES_DA_PARTIDA, "white", "ok", None, 10),
        (MINIMO_MEIOS_LANCES_DA_PARTIDA, "black", "ok", None, 10),
        (27, "black", "ok", None, 13),
    ],
)
def test_minimo_de_vinte_meios_lances_na_partida(meios_lances, cor, status, motivo, lances):
    resultado = precisao_da_partida("done", partida_com_meios_lances(meios_lances), cor)
    assert (resultado.status, resultado.motivo, resultado.lances) == (status, motivo, lances)
    assert resultado.precisao is not None


def sem(lances, ply):
    return [lance for lance in lances if lance.ply != ply]


def com(lances, ply, **campos):
    return [Lance(**{**vars(lance), **campos}) if lance.ply == ply else lance for lance in lances]


RECUSAS = [
    ("análise falhou", "failed", lances_de(LONGA), "analysis_failed"),
    ("sem análise", None, lances_de(LONGA), "not_analyzed"),
    ("status desconhecido", "running", lances_de(LONGA), "not_analyzed"),
    ("sem lances", "done", [], "incomplete_evaluations"),
    ("buraco na sequência", "done", sem(lances_de(LONGA), 30), "incomplete_evaluations"),
    ("sem o primeiro lance", "done", sem(lances_de(LONGA), 1), "incomplete_evaluations"),
    ("sem avaliação inicial", "done", com(lances_de(LONGA), 1, eval_before_cp=None), "incomplete_evaluations"),
    ("avaliação depois vazia", "done", com(lances_de(LONGA), 40, eval_after_cp=None), "incomplete_evaluations"),
    ("cp e mate juntos", "done", com(lances_de(LONGA), 10, eval_before_mate=3), "incomplete_evaluations"),
    ("cp e mate juntos no último depois", "done", com(lances_de(LONGA), 80, eval_after_cp=25, eval_after_mate=3), "incomplete_evaluations"),
    ("depois de um lance diferente do antes do seguinte", "done", com(lances_de(LONGA), 20, eval_after_cp=999), "incomplete_evaluations"),
]


@pytest.mark.parametrize("nome, status, lances, motivo", RECUSAS, ids=[recusa[0] for recusa in RECUSAS])
def test_condicoes_de_recusa(nome, status, lances, motivo):
    resultado = precisao_da_partida(status, lances, "white")
    assert (resultado.status, resultado.motivo, resultado.precisao) == ("unavailable", motivo, None)


def test_cor_invalida():
    with pytest.raises(ValueError, match="cor"):
        precisao_da_partida("done", lances_de(LONGA), "w")


def localizar_vetores_reais(nome="vetores_teste_rp1.json"):
    pasta = os.environ.get("GOLDFISH_RATING_VETORES_DIR")
    arquivo = Path(pasta) / nome if pasta else None
    return arquivo if arquivo and arquivo.is_file() else None


VETORES_REAIS = localizar_vetores_reais()
VETORES_REAIS_V1_1 = localizar_vetores_reais("vetores_teste_rp1_v1_1.json")


def com_mate_no_fim(cps):
    return list(cps[:-1]) + [mate(0)] if abs(cps[-1]) == 10000 else list(cps)


@pytest.mark.skipif(VETORES_REAIS is None, reason="GOLDFISH_RATING_VETORES_DIR sem vetores_teste_rp1.json")
def test_vetores_reais_do_colab_locais():
    vetores = json.loads(VETORES_REAIS.read_text(encoding="utf-8"))["vetores_teste"]
    assert len(vetores) >= 10
    mudaram = 0
    for vetor in vetores:
        cps = vetor["cps_brancas_com_inicial"]
        cps = json.loads(cps) if isinstance(cps, str) else cps
        gravada = float(vetor["precisao_gravada"])
        for sequencia in (cps, com_mate_no_fim(cps)):
            resultado = precisao_da_partida("done", lances_de(sequencia), vetor["cor"], mate_zero_compat_colab=True)
            assert resultado.lances == int(vetor["num_lances_jogador"])
            assert resultado.precisao == pytest.approx(gravada, abs=0.005)
        corrigido = precisao_da_partida("done", lances_de(com_mate_no_fim(cps)), vetor["cor"], mate_zero_compat_colab=False)
        assert corrigido.precisao >= gravada - 0.005
        mudaram += corrigido.precisao > gravada + 0.005
    assert mudaram >= 1


@pytest.mark.skipif(VETORES_REAIS_V1_1 is None, reason="GOLDFISH_RATING_VETORES_DIR sem vetores_teste_rp1_v1_1.json")
def test_vetores_reais_da_curva_1_1_locais():
    dados = json.loads(VETORES_REAIS_V1_1.read_text(encoding="utf-8"))
    assert dados["version"] == "1.1"
    vetores = dados["vetores_teste"]
    assert len(vetores) >= 10
    for vetor in vetores:
        cps = vetor["cps_brancas_com_inicial"]
        cps = json.loads(cps) if isinstance(cps, str) else cps
        gravada = float(vetor["precisao_gravada"])
        for sequencia in (cps, com_mate_no_fim(cps)):
            resultado = precisao_da_partida("done", lances_de(sequencia), vetor["cor"])
            assert resultado.lances == int(vetor["num_lances_jogador"])
            assert resultado.precisao == pytest.approx(gravada, abs=0.005)
