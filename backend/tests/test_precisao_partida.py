import json
import math
import os
from dataclasses import dataclass
from pathlib import Path

import pytest

from app.services.precisao_partida import (
    MINIMO_LANCES_DO_JOGADOR,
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
]


@pytest.mark.parametrize("nome, sequencia, cor, precisao, lances", VETORES, ids=[vetor[0] for vetor in VETORES])
def test_vetores_inventados_conferidos_com_a_funcao_do_colab(nome, sequencia, cor, precisao, lances):
    resultado = precisao_da_partida("done", lances_de(sequencia), cor)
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
    "cp, mate_em, esperado",
    [(35, None, 35.0), (15000, None, 10000.0), (-15000, None, -10000.0), (None, 2, 10000.0), (None, -2, -10000.0), (None, 0, -10000.0)],
)
def test_cp_no_metodo_do_colab(cp, mate_em, esperado):
    assert cp_no_metodo(cp, mate_em) == esperado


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


def partida_com_lances_por_jogador(quantidade):
    return lances_de([20] + [20 + (i % 3) for i in range(1, 2 * quantidade + 1)])


def test_abaixo_de_vinte_lances_do_jogador_nao_estima():
    curta = precisao_da_partida("done", partida_com_lances_por_jogador(MINIMO_LANCES_DO_JOGADOR - 1), "black")
    assert (curta.status, curta.motivo, curta.lances) == ("unavailable", "short_game", 19)
    assert curta.precisao is not None
    suficiente = precisao_da_partida("done", partida_com_lances_por_jogador(MINIMO_LANCES_DO_JOGADOR), "black")
    assert (suficiente.status, suficiente.motivo, suficiente.lances) == ("ok", None, 20)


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
    ("depois de um lance diferente do antes do seguinte", "done", com(lances_de(LONGA), 20, eval_after_cp=999), "incomplete_evaluations"),
]


@pytest.mark.parametrize("nome, status, lances, motivo", RECUSAS, ids=[recusa[0] for recusa in RECUSAS])
def test_condicoes_de_recusa(nome, status, lances, motivo):
    resultado = precisao_da_partida(status, lances, "white")
    assert (resultado.status, resultado.motivo, resultado.precisao) == ("unavailable", motivo, None)


def test_cor_invalida():
    with pytest.raises(ValueError, match="cor"):
        precisao_da_partida("done", lances_de(LONGA), "w")


def localizar_vetores_reais():
    pasta = os.environ.get("GOLDFISH_RATING_VETORES_DIR")
    arquivo = Path(pasta) / "vetores_teste_rp1.json" if pasta else None
    return arquivo if arquivo and arquivo.is_file() else None


VETORES_REAIS = localizar_vetores_reais()


@pytest.mark.skipif(VETORES_REAIS is None, reason="GOLDFISH_RATING_VETORES_DIR sem vetores_teste_rp1.json")
def test_vetores_reais_do_colab_locais():
    vetores = json.loads(VETORES_REAIS.read_text(encoding="utf-8"))["vetores_teste"]
    assert len(vetores) >= 10
    for vetor in vetores:
        cps = vetor["cps_brancas_com_inicial"]
        cps = json.loads(cps) if isinstance(cps, str) else cps
        resultado = precisao_da_partida("done", lances_de(cps), vetor["cor"])
        assert resultado.lances == int(vetor["num_lances_jogador"])
        assert resultado.precisao == pytest.approx(float(vetor["precisao_gravada"]), abs=0.005)
