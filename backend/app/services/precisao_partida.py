import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Protocol

FATOR_CHANCE = 0.00368208
ESCALA_PRECISAO = 103.1668
DECAIMENTO_PRECISAO = 0.04354
DESLOCAMENTO_PRECISAO = 3.1669
CP_DE_MATE = 10000.0
PISO_HARMONICA = 1.0
JANELA_MINIMA = 2
JANELA_MAXIMA = 8
DIVISOR_DA_JANELA = 10
PESO_MINIMO = 0.5
PESO_MAXIMO = 12.0
VOLATILIDADE_SEM_VIZINHOS = 0.5
CASAS_PRECISAO = 2
MINIMO_MEIOS_LANCES_DA_PARTIDA = 20
MATE_ZERO_COMPAT_COLAB = False
CORES = ("white", "black")


class LanceAvaliado(Protocol):
    ply: int
    color: str
    eval_before_cp: int | None
    eval_before_mate: int | None
    eval_after_cp: int | None
    eval_after_mate: int | None


@dataclass(frozen=True)
class PrecisaoDoLado:
    status: str
    motivo: str | None = None
    precisao: float | None = None
    lances: int = 0


def chance_de_vitoria(cp: float) -> float:
    return 50.0 + 50.0 * (2.0 / (1.0 + math.exp(-FATOR_CHANCE * cp)) - 1.0)


def precisao_do_lance(chance_antes: float, chance_depois: float) -> float:
    queda = max(0.0, chance_antes - chance_depois)
    valor = ESCALA_PRECISAO * math.exp(-DECAIMENTO_PRECISAO * queda) - DESLOCAMENTO_PRECISAO
    return max(0.0, min(100.0, valor))


def outra_cor(cor: str) -> str:
    return "black" if cor == "white" else "white"


def cp_no_metodo(cp: int | None, mate: int | None, vez: str, mate_zero_compat_colab: bool) -> float:
    if mate == 0 and not mate_zero_compat_colab:
        return -CP_DE_MATE if vez == "white" else CP_DE_MATE
    if mate is not None:
        return CP_DE_MATE if mate > 0 else -CP_DE_MATE
    return float(max(-CP_DE_MATE, min(CP_DE_MATE, cp)))


def desvio_padrao_populacional(valores: Sequence[float]) -> float:
    media = math.fsum(valores) / len(valores)
    return math.sqrt(math.fsum((valor - media) ** 2 for valor in valores) / len(valores))


def precisao_do_jogador(pares: Sequence[tuple[float, float]]) -> float:
    if not pares:
        return 0.0
    precisoes = [precisao_do_lance(antes, depois) for antes, depois in pares]
    media_harmonica = len(precisoes) / sum(1.0 / max(precisao, PISO_HARMONICA) for precisao in precisoes)

    serie = [antes for antes, _ in pares] + [pares[-1][1]]
    janela = max(JANELA_MINIMA, min(JANELA_MAXIMA, len(serie) // DIVISOR_DA_JANELA))
    pesos = []
    for i in range(len(precisoes)):
        trecho = serie[max(0, i - janela // 2) : min(len(serie), i + janela // 2 + 1)]
        volatilidade = desvio_padrao_populacional(trecho) if len(trecho) > 1 else VOLATILIDADE_SEM_VIZINHOS
        pesos.append(max(PESO_MINIMO, min(PESO_MAXIMO, volatilidade)))
    media_ponderada = sum(precisao * peso for precisao, peso in zip(precisoes, pesos, strict=True)) / sum(pesos)

    return round((media_harmonica + media_ponderada) / 2.0, CASAS_PRECISAO)


def avaliacao_completa(cp: int | None, mate: int | None) -> bool:
    return (cp is None) != (mate is None)


def serie_de_cp(lances: Sequence[LanceAvaliado], mate_zero_compat_colab: bool) -> list[float] | None:
    if not lances or [lance.ply for lance in lances] != list(range(1, len(lances) + 1)):
        return None
    for lance in lances:
        if not avaliacao_completa(lance.eval_before_cp, lance.eval_before_mate):
            return None
        if not avaliacao_completa(lance.eval_after_cp, lance.eval_after_mate):
            return None
    for anterior, seguinte in pairwise(lances):
        if (anterior.eval_after_cp, anterior.eval_after_mate) != (seguinte.eval_before_cp, seguinte.eval_before_mate):
            return None
    primeiro = lances[0]
    inicial = cp_no_metodo(primeiro.eval_before_cp, primeiro.eval_before_mate, primeiro.color, mate_zero_compat_colab)
    depois = [
        cp_no_metodo(lance.eval_after_cp, lance.eval_after_mate, outra_cor(lance.color), mate_zero_compat_colab)
        for lance in lances
    ]
    return [inicial] + depois


def pares_do_jogador(lances: Sequence[LanceAvaliado], serie: Sequence[float], cor: str) -> list[tuple[float, float]]:
    chances = [chance_de_vitoria(cp) for cp in serie]
    if cor == "black":
        chances = [100.0 - chance for chance in chances]
    return [(chances[i], chances[i + 1]) for i, lance in enumerate(lances) if lance.color == cor]


def precisao_da_partida(
    status_analise: str | None,
    lances: Iterable[LanceAvaliado],
    cor: str,
    mate_zero_compat_colab: bool = MATE_ZERO_COMPAT_COLAB,
) -> PrecisaoDoLado:
    if cor not in CORES:
        raise ValueError(f"cor {cor!r} inválida (use {' ou '.join(CORES)})")
    if status_analise == "failed":
        return PrecisaoDoLado("unavailable", "analysis_failed")
    if status_analise != "done":
        return PrecisaoDoLado("unavailable", "not_analyzed")

    ordenados = sorted(lances, key=lambda lance: lance.ply)
    serie = serie_de_cp(ordenados, mate_zero_compat_colab)
    if serie is None:
        return PrecisaoDoLado("unavailable", "incomplete_evaluations")

    pares = pares_do_jogador(ordenados, serie, cor)
    precisao = precisao_do_jogador(pares)
    if len(ordenados) < MINIMO_MEIOS_LANCES_DA_PARTIDA:
        return PrecisaoDoLado("unavailable", "short_game", precisao, len(pares))
    return PrecisaoDoLado("ok", None, precisao, len(pares))
