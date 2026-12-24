"""As nove classes de lance e a precisão da partida. Só funções puras (sem banco, sem motor).

A classe é calculada na CONSULTA, a partir de fatos guardados (perda, chances, margem do 2º lance,
valor do sacrifício): mudar um corte vale na hora, sem reanalisar. Regras em docs/API.md, "Etapa 9".
"""

import math
from dataclasses import dataclass

import chess

from app.services.classificador import THRESHOLDS, Evaluation, win_chance

CLASS_ORDER = (
    "brilliant", "great", "best", "excellent", "good", "inaccuracy", "missed_opportunity", "mistake", "blunder",
)
SACRIFICE_MIN_VALUE = 2  # `is_sacrifice` na API: material entregue a partir daqui E o motor ainda aprova o lance (perda < excellent_loss)
BIG_VICTIMS = (chess.QUEEN, chess.ROOK)
FORCED_MATE_LEAD = 2

ACCURACY_SCALE = 103.1668
ACCURACY_DECAY = 0.04354
ACCURACY_OFFSET = 3.1669
MOVE_ACCURACY_DIGITS = 2
GAME_ACCURACY_DIGITS = 1


@dataclass(frozen=True)
class ClassRules:
    """Cortes das classes novas (variáveis CLASS_* do .env). Os de erro (5, 10, 20) ficam em THRESHOLDS."""

    excellent_loss: float = 2.0
    great_margin: float = 10.0
    brilliant_band: float = 5.0
    brilliant_min_after: float = 50.0
    brilliant_min_sacrifice: int = 2
    missed_opponent_loss: float = 10.0
    missed_min_chance: float = 50.0
    brilliant_min_legal: int = 2
    brilliant_max_before: float = 90.0
    brilliant_max_loss: float = 3.0
    sacrifice_depth: int = 18


@dataclass(frozen=True)
class MoveFacts:
    """O que a classificação de um lance precisa saber. Chances e perda são de quem jogou o lance."""

    loss: float
    chance_before: float
    chance_after: float
    played_best: bool
    second_margin: float | None = None
    sacrifice_value: int | None = None
    obvious_capture: bool = False
    opponent_loss: float | None = None  # perda do lance anterior (do adversário)
    legal_moves: int | None = None
    king_move: bool = False
    sacrifice_loss: float | None = None
    sacrifice_depth: int | None = None
    forced_mate: bool = False


def classify_move(facts: MoveFacts, rules: ClassRules = ClassRules()) -> str:
    """A primeira regra que valer, na ordem: brilhante, chance perdida, capivarada, erro, imprecisão, excelente, melhor, ótimo, bom."""
    if is_brilliant(facts, rules):
        return "brilliant"
    loss = facts.loss
    if loss >= THRESHOLDS["inaccuracy"]:
        gave_chance = facts.opponent_loss is not None and facts.opponent_loss >= rules.missed_opponent_loss
        if gave_chance and facts.chance_before >= rules.missed_min_chance:
            return "missed_opportunity"
        if loss >= THRESHOLDS["blunder"]:
            return "blunder"
        return "mistake" if loss >= THRESHOLDS["mistake"] else "inaccuracy"
    if loss < rules.excellent_loss and is_great(facts, rules):
        return "great"
    if facts.played_best:
        return "best"
    return "excellent" if loss < rules.excellent_loss else "good"


def sacrifice_allowed(facts: MoveFacts, rules: ClassRules) -> bool:
    chosen = facts.legal_moves is None or facts.legal_moves >= rules.brilliant_min_legal
    return chosen and not facts.king_move and (facts.chance_before <= rules.brilliant_max_before or facts.forced_mate)


def is_measured(facts: MoveFacts, rules: ClassRules) -> bool:
    return facts.sacrifice_depth is not None and facts.sacrifice_depth >= rules.sacrifice_depth


def is_sacrifice_candidate(facts: MoveFacts, rules: ClassRules) -> bool:
    undecided = facts.forced_mate or rules.brilliant_band <= facts.chance_before <= 100 - rules.brilliant_band
    gave_enough = facts.sacrifice_value is not None and facts.sacrifice_value >= rules.brilliant_min_sacrifice
    return gave_enough and undecided and sacrifice_allowed(facts, rules) and facts.chance_after >= rules.brilliant_min_after


def is_sacrifice(facts: MoveFacts, rules: ClassRules) -> bool | None:
    if facts.sacrifice_value is None:
        return None
    if facts.sacrifice_value < rules.brilliant_min_sacrifice or not sacrifice_allowed(facts, rules):
        return False
    if not is_measured(facts, rules):
        return None
    return facts.sacrifice_loss is not None and facts.sacrifice_loss < rules.brilliant_max_loss


def is_brilliant(facts: MoveFacts, rules: ClassRules) -> bool:
    return (
        is_sacrifice_candidate(facts, rules)
        and is_measured(facts, rules)
        and facts.sacrifice_loss is not None
        and facts.sacrifice_loss < rules.brilliant_max_loss
    )


def is_great(facts: MoveFacts, rules: ClassRules) -> bool:
    return (
        facts.played_best
        and facts.second_margin is not None
        and facts.second_margin >= rules.great_margin
        and not facts.obvious_capture
    )


def second_margin(before: Evaluation, second: Evaluation, mover: str) -> float:
    """Quanto o 2º melhor lance perde para o melhor, em pontos de chance de quem joga (nunca negativo)."""
    return max(0.0, win_chance(before, mover) - win_chance(second, mover))


def has_unique_forced_mate(before: Evaluation, second: Evaluation | None, mover: str) -> bool:
    """Quem joga tem mate forçado e o 2º melhor lance não mantém um mate curto (sem mate, ou mate FORCED_MATE_LEAD lances mais longo)."""
    if second is None or before.mate is None:
        return False
    sign = 1 if mover == "white" else -1
    mine = sign * before.mate
    if mine < 1:
        return False
    theirs = None if second.mate is None else sign * second.mate
    return theirs is None or theirs < 1 or theirs >= mine + FORCED_MATE_LEAD


def is_obvious_capture(board: chess.Board, move: chess.Move, previous_capture_square: chess.Square | None) -> bool:
    """Recaptura (captura na casa da última captura do adversário) ou captura de dama ou torre."""
    if not board.is_capture(move):
        return False
    if previous_capture_square is not None and move.to_square == previous_capture_square:
        return True
    victim = None if board.is_en_passant(move) else board.piece_at(move.to_square)
    return victim is not None and victim.piece_type in BIG_VICTIMS


def move_accuracy(loss: float) -> float:
    """Precisão de um lance, de 0 a 100 (fórmula pública do Lichess sobre a perda de chance de vitória)."""
    value = ACCURACY_SCALE * math.exp(-ACCURACY_DECAY * loss) - ACCURACY_OFFSET
    return round(min(100.0, max(0.0, value)), MOVE_ACCURACY_DIGITS)


def game_accuracy(losses: list[float]) -> float | None:
    """Média simples da precisão dos lances de um jogador, com uma casa; None sem lances."""
    if not losses:
        return None
    return round(sum(move_accuracy(loss) for loss in losses) / len(losses), GAME_ACCURACY_DIGITS)


def count_classes(classes: list[str]) -> dict[str, int]:
    """Quantos lances de cada classe, sempre com as nove chaves."""
    counts = dict.fromkeys(CLASS_ORDER, 0)
    for name in classes:
        counts[name] += 1
    return counts
