"""Geração dos puzzles de UMA partida: candidatos, reanálise, regra do lance único e gravação.

As regras estão em docs/API.md, "Etapa 5". O motor só é usado em `build_game_puzzles`; o resto
(`judge`, `generation_version`, `select_candidates`) é puro ou só lê o banco, para testar fácil.

Três etapas por partida, para nunca segurar o banco enquanto o motor trabalha:
1. `load_game`: lê os lances e o instante da análise, e fecha a conexão;
2. `build_game_puzzles`: reanalisa com o motor, sem transação aberta (a parte demorada);
3. `save_game_puzzles`: grava tudo numa transação curta, junto com `puzzle_version`. Se a partida foi
   reanalisada enquanto o motor trabalhava (o instante da análise mudou), não grava nada.

Cada candidato passa por dois passos: o filtro rápido (MultiPV 2, `judge`) e a confirmação do lance
único em profundidade maior (`confirm`), porque o MultiPV subavalia a segunda linha.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import chess
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from app.db.models import Game, GameAnalysis, Move, Puzzle, TrainingProgress
from app.services.classificador import THRESHOLDS, Evaluation, win_chance
from app.services.indice import MAX_PLY
from app.services.stockfish import LineEngine, LineResult
from app.services.temas import detect_theme

logger = logging.getLogger(__name__)

# Sobe quando a regra de tema ou de descarte muda: todas as partidas são refeitas.
PUZZLE_GEN_VERSION = 1
KIND_OWN_MISTAKE = "own_mistake"
MAX_LINE_PLIES = 12


def number_text(number: float) -> str:
    """Número sem perda e sem ruído: 10.0 vira "10", 10.000001 continua "10.000001"."""
    text = repr(float(number))
    return text[:-2] if text.endswith(".0") else text


@dataclass(frozen=True)
class PuzzleParams:
    """Critérios de geração (vêm do .env). Mudar qualquer um refaz os puzzles."""

    min_class: str = "mistake"
    max_per_game: int = 3
    margin: float = 10.0
    depth: int = 14
    verify_depth: int = 18

    @property
    def min_loss(self) -> float:
        return THRESHOLDS[self.min_class]

    @property
    def version(self) -> str:
        """Ex.: `1:mistake=10:3:10:14:18` (código : classe=perda mínima : teto : margem : prof. : confirmação)."""
        return (
            f"{PUZZLE_GEN_VERSION}:{self.min_class}={number_text(self.min_loss)}:"
            f"{self.max_per_game}:{number_text(self.margin)}:{self.depth}:{self.verify_depth}"
        )


@dataclass(frozen=True)
class Verdict:
    status: str  # ready | discarded
    reason: str | None
    best: LineResult
    second: LineResult | None
    depth: int  # profundidade das avaliações guardadas


def judge(
    lines: list[LineResult],
    played: chess.Move,
    mover: str,
    margin: float,
    depth: int = 14,
    legal_moves: int | None = None,
) -> Verdict | None:
    """Passo 1 (filtro rápido). `None`: o motor não devolveu o que era preciso para julgar.

    `legal_moves` é quantos lances a posição tem. Só com UM é "lance único forçado"; uma resposta
    com menos linhas que o esperado (linha sem variação, por exemplo) não é julgada.
    """
    if not lines:
        return None
    best = lines[0]
    second = lines[1] if len(lines) > 1 else None
    if second is None:
        if legal_moves is not None and legal_moves > 1:
            return None  # o motor devolveu menos do que devia: não é um lance forçado
        return Verdict("discarded", "single_legal_move", best, None, depth)
    if best.pv[0] == played:
        return Verdict("discarded", "played_is_best", best, second, depth)
    gap = win_chance(best.evaluation, mover) - win_chance(second.evaluation, mover)
    if gap < margin:
        return Verdict("discarded", "not_unique", best, second, depth)
    return Verdict("ready", None, best, second, depth)


def confirm(
    board: chess.Board, fast: Verdict, mover: str, margin: float, depth: int, engine: LineEngine
) -> Verdict | None:
    """Passo 2: reavalia o melhor lance e a melhor ALTERNATIVA em profundidade maior.

    São duas buscas de uma linha só, cada uma com o esforço inteiro: o melhor sozinho, e todos
    os outros lances juntos. `None`: o motor não devolveu linha.
    """
    best_move = fast.best.pv[0]
    others = [move for move in board.legal_moves if move != best_move]
    best = engine.evaluate_moves(board, [best_move], depth)
    alternative = engine.evaluate_moves(board, others, depth)
    if best is None or alternative is None:
        return None
    gap = win_chance(best.evaluation, mover) - win_chance(alternative.evaluation, mover)
    if gap < margin:
        return Verdict("discarded", "not_unique_deep", best, alternative, depth)
    return Verdict("ready", None, best, alternative, depth)


@dataclass(frozen=True)
class GameData:
    game_id: int
    color: str  # cor do usuário
    moves: list[Move]  # todos os lances da partida, por ply
    analyzed_at: datetime  # instante da análise lida: protege contra reanálise no meio


def load_game(session: Session, game_id: int) -> GameData | None:
    color = session.scalar(select(Game.color).where(Game.id == game_id))
    analyzed_at = session.scalar(select(GameAnalysis.analyzed_at).where(GameAnalysis.game_id == game_id))
    if color is None or analyzed_at is None:
        return None
    moves = list(session.scalars(select(Move).where(Move.game_id == game_id).order_by(Move.ply)))
    for move in moves:
        session.expunge(move)  # a sessão fecha antes do motor trabalhar
    return GameData(game_id, color, moves, analyzed_at)


def select_candidates(data: GameData, params: PuzzleParams) -> list[Move]:
    """Lances do usuário na classe mínima ou pior, os de maior perda primeiro, até o teto."""
    mine = [
        move
        for move in data.moves
        if move.color == data.color
        and move.win_chance_loss >= params.min_loss
        and move.best_uci is not None
        and move.best_uci != move.uci
    ]
    mine.sort(key=lambda move: (-move.win_chance_loss, move.ply))
    return mine[: params.max_per_game]


@dataclass(frozen=True)
class BuiltGame:
    rows: list[dict]
    unjudged: set[int]  # plies de candidatos que o motor não deixou julgar: nada muda para eles


def build_game_puzzles(
    data: GameData,
    params: PuzzleParams,
    engine: LineEngine,
    now: datetime,
    should_stop: Callable[[], bool] = lambda: False,
) -> BuiltGame | None:
    """Linhas de `puzzles` da partida. `None` se mandaram parar no meio (nada é gravado)."""
    by_ply = {move.ply: move for move in data.moves}
    rows: list[dict] = []
    unjudged: set[int] = set()
    engine.new_game()
    for move in select_candidates(data, params):
        if should_stop():
            return None
        board = chess.Board(move.fen_before)
        played = chess.Move.from_uci(move.uci)
        verdict = judge(
            engine.evaluate_lines(board, 2), played, move.color, params.margin, params.depth,
            legal_moves=board.legal_moves.count(),
        )
        if verdict is not None and verdict.status == "ready":
            verdict = confirm(board, verdict, move.color, params.margin, params.verify_depth, engine)
        if verdict is None:
            unjudged.add(move.ply)
            continue
        rows.append(puzzle_row(data, move, by_ply.get(move.ply - 1), board, verdict, params, engine.name, now))
    return BuiltGame(rows, unjudged)


def puzzle_row(
    data: GameData,
    move: Move,
    previous: Move | None,
    board: chess.Board,
    verdict: Verdict,
    params: PuzzleParams,
    engine_name: str,
    now: datetime,
) -> dict:
    best_move = verdict.best.pv[0]
    ready = verdict.status == "ready"
    second = verdict.second.evaluation if verdict.second else Evaluation()
    return {
        "kind": KIND_OWN_MISTAKE,
        "game_id": data.game_id,
        "ply": move.ply,
        "status": verdict.status,
        "discard_reason": verdict.reason,
        "fen": move.fen_before,
        "epd": board.epd(),
        "color": move.color,
        "phase": move.phase,
        "theme": detect_theme(board, best_move, verdict.best.evaluation) if ready else "other",
        "loss": move.win_chance_loss,
        "mistake_uci": move.uci,
        "mistake_san": move.san,
        "last_move_uci": previous.uci if previous else None,
        "last_move_san": previous.san if previous else None,
        "solution_uci": best_move.uci(),
        "line_uci": " ".join(line_move.uci() for line_move in verdict.best.pv[:MAX_LINE_PLIES]),
        "eval_best_cp": verdict.best.evaluation.cp,
        "eval_best_mate": verdict.best.evaluation.mate,
        "eval_second_cp": second.cp,
        "eval_second_mate": second.mate,
        # Só os lances até a posição do puzzle, e só se ela está no índice (até o meio-lance 40).
        "opening_line": (
            ",".join(m.uci for m in data.moves if m.ply < move.ply) if move.ply <= MAX_PLY else None
        ),
        "engine_version": engine_name,
        "depth": verdict.depth,
        "generation": params.version,
        "generated_at": now,
    }


class StaleAnalysis(Exception):
    """A partida foi reanalisada enquanto os puzzles eram gerados: o que foi calculado não vale."""


# O que um puzzle JÁ existente guarda quando a nova geração o descarta: o tema e a solução de antes
# ficam (as estatísticas e o histórico de tentativas continuam falando do mesmo puzzle).
DISCARD_COLUMNS = (
    "status", "discard_reason", "eval_best_cp", "eval_best_mate", "eval_second_cp",
    "eval_second_mate", "engine_version", "depth", "generation",
)


def save_game_puzzles(
    session: Session, game_id: int, built: BuiltGame, version: str, analyzed_at: datetime
) -> None:
    """Grava os puzzles da partida e marca a versão, na MESMA transação (quem chama faz o commit).

    Idempotente: refazer a partida atualiza os puzzles no lugar (o `id` não muda). Levanta
    `StaleAnalysis` (e a transação é desfeita) se a análise da partida não é mais a que foi lida.
    """
    # Primeiro a marca, condicionada ao instante lido: é também a instrução que pega a vez de escrever.
    marked = session.execute(
        update(GameAnalysis)
        .where(GameAnalysis.game_id == game_id, GameAnalysis.analyzed_at == analyzed_at)
        .values(puzzle_version=version)
    )
    if marked.rowcount == 0:
        raise StaleAnalysis(game_id)

    existing = {
        puzzle.ply: puzzle
        for puzzle in session.scalars(
            select(Puzzle).where(Puzzle.kind == KIND_OWN_MISTAKE, Puzzle.game_id == game_id)
        )
    }
    new_plies = {row["ply"] for row in built.rows} | built.unjudged

    # Quem não é mais candidato (teto, classe ou margem mudaram) fica descartado, sem apagar nada.
    # Candidato que o motor não deixou julgar não entra aqui: fica como estava.
    for ply, puzzle in existing.items():
        if ply not in new_plies and puzzle.status == "ready":
            puzzle.status, puzzle.discard_reason = "discarded", "no_longer_candidate"

    for row in built.rows:
        old = existing.get(row["ply"])
        if old is not None and row["status"] == "discarded":
            columns = {name: row[name] for name in DISCARD_COLUMNS}
        else:
            if old is not None and old.solution_uci != row["solution_uci"]:
                # O que o usuário aprendeu era sobre outro lance: o progresso recomeça.
                session.execute(delete(TrainingProgress).where(TrainingProgress.puzzle_id == old.id))
            columns = {name: value for name, value in row.items() if name not in ("kind", "game_id", "ply", "generated_at")}
        statement = insert(Puzzle).values(row)
        session.execute(
            statement.on_conflict_do_update(index_elements=["kind", "game_id", "ply"], set_=columns)
        )
