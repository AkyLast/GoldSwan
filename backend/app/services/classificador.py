"""Regras de avaliação: chance de vitória, perda, classificação e fase.

Só funções puras (sem banco, sem motor). As regras estão em docs/API.md.
Mudou a fórmula ou a fase? Rode `uv run python -m app.reclassificar`.
"""

import math
from dataclasses import dataclass

import chess

# Constante da curva "centipeões -> chance de vitória" (a mesma usada pelo Lichess).
WIN_CHANCE_FACTOR = 0.00368208

# Perda mínima, em pontos percentuais. Mudar aqui vale na hora, sem reanalisar.
THRESHOLDS = {"inaccuracy": 5, "mistake": 10, "blunder": 20}

PHASES = ("opening", "middlegame", "endgame")
OFFICERS = (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
ENDGAME_MAX_OFFICERS = 6
OPENING_MIN_OFFICERS = 11
OPENING_LAST_MOVE = 12


@dataclass(frozen=True)
class Evaluation:
    """Avaliação de uma posição, SEMPRE do ponto de vista das brancas.

    Só um dos campos é preenchido:
    - cp: vantagem em centipeões (positivo: brancas melhores);
    - mate: lances até o mate (positivo: as brancas dão mate; negativo: as pretas);
      zero significa que o mate já está no tabuleiro.
    """

    cp: int | None = None
    mate: int | None = None


def win_chance(evaluation: Evaluation, mover: str) -> float:
    """Chance de vitória, de 0 a 100, de quem fez o lance (`mover`: "white" ou "black")."""
    if evaluation.mate is not None:
        # "Mate em 0" não tem sinal. Mas só quem acabou de jogar pode ter dado o mate.
        if evaluation.mate == 0:
            return 100.0
        white_mates = evaluation.mate > 0
        return 100.0 if white_mates == (mover == "white") else 0.0

    cp = evaluation.cp if mover == "white" else -evaluation.cp
    return 100 / (1 + math.exp(-WIN_CHANCE_FACTOR * cp))


def win_chance_loss(before: Evaluation, after: Evaluation, mover: str, played_best: bool) -> float:
    """Quanto o lance custou, em pontos percentuais (nunca negativo)."""
    if played_best:  # duas buscas podem divergir um pouco: o melhor lance não é erro
        return 0.0
    return max(0.0, win_chance(before, mover) - win_chance(after, mover))


def classify(loss: float) -> str | None:
    """"blunder", "mistake", "inaccuracy" ou None."""
    for name in ("blunder", "mistake", "inaccuracy"):
        if loss >= THRESHOLDS[name]:
            return name
    return None


def loss_range(classification: str) -> tuple[float, float | None]:
    """Intervalo [mínimo, máximo) de perda de uma classificação."""
    upper = {
        "inaccuracy": THRESHOLDS["mistake"],
        "mistake": THRESHOLDS["blunder"],
        "blunder": None,
    }
    return THRESHOLDS[classification], upper[classification]


def game_phase(board: chess.Board) -> str:
    """Fase da posição antes do lance, pelo número do lance e pelas peças restantes."""
    officers = sum(len(board.pieces(piece, color)) for piece in OFFICERS for color in chess.COLORS)
    if officers <= ENDGAME_MAX_OFFICERS:
        return "endgame"
    if board.fullmove_number <= OPENING_LAST_MOVE and officers >= OPENING_MIN_OFFICERS:
        return "opening"
    return "middlegame"
