"""Avaliação do motor na árvore de aberturas (etapa 10). Contrato: docs/API.md, "Etapa 10".

Duas perguntas, uma rota para cada uma, as duas sobre o pool interativo e o cache da etapa 8:

- `TreeEvaluator.position`: a posição mostrada (a barra e os `best_moves`);
- `TreeEvaluator.tree`: a posição mais os lances filhos visíveis (a tabela), de forma preguiçosa.

TUDO sai do ponto de vista do usuário (a `color` da árvore), diferente de `moves` e do cache, que são das brancas.
O servidor e o cache guardam das brancas; a troca de lado é feita aqui, uma vez.

Como o `loss` de um lance é medido (nunca se misturam os dois jeitos num mesmo número):

- lance entre os `best_moves` da posição: os dois termos vêm das linhas do MESMO MultiPV da posição;
- lance fora deles: os dois termos vêm de buscas de FILHO, na mesma profundidade EXATA (`child_depth`): a do
  filho do lance e a do filho do 1º lance (a "referência").
"""

import logging
from dataclasses import dataclass

import chess

from app.schemas import (
    ChildEval, ChildEvalPending, ChildEvalReady, EvalBestMove, EvalJob, EvalMove, EvalPending, EvalReady, EvalRules,
    EvalUnavailable, PositionEval, PositionEvals,
)
from app.services.avaliacoes import EvalResult
from app.services.classificador import Evaluation, win_chance
from app.services.linha import color_name
from app.services.motor_interativo import EngineFailed, EngineService, Pending, Priority, QueueFull
from app.services.regras_avaliacao import TreeEvalRules
from app.services.stockfish import EngineNotFound

logger = logging.getLogger(__name__)

RETRY_AFTER_MS = 500
MESSAGES = {  # fixos por motivo: nunca caminho do Stockfish nem texto de biblioteca
    "engine_not_found": "Stockfish não encontrado. A árvore continua funcionando, sem a avaliação do motor.",
    "engine_failed": "O motor não respondeu. A árvore continua funcionando, sem a avaliação do motor.",
}


# --- conversões para o ponto de vista do usuário (funções puras) ---


def user_cp(cp: int | None, color: str) -> int | None:
    """Centipeões das brancas -> do usuário."""
    if cp is None:
        return None
    return cp if color == "white" else -cp


def terminal_chance(terminal: str, board: chess.Board, color: str) -> float:
    """Chance de vitória do usuário numa posição sem lance legal.

    Nunca passa por `win_chance(mate=0)`, que devolve sempre 100: quem está na vez foi mateado.
    """
    if terminal == "stalemate":
        return 50.0
    return 0.0 if color_name(board.turn) == color else 100.0


def terminal_of(board: chess.Board) -> str | None:
    if any(board.legal_moves):
        return None
    return "checkmate" if board.is_check() else "stalemate"


def line_chance(evaluation: Evaluation, color: str) -> float:
    """Chance do usuário de uma linha do motor. `evaluation` é das BRANCAS e `win_chance` troca a cor sozinha."""
    return win_chance(evaluation, color)


def mover_chance(user_chance: float, mover_is_user: bool) -> float:
    """Chance de quem faz o lance, a partir da do usuário."""
    return user_chance if mover_is_user else 100.0 - user_chance


def mate_after_move(white_mate: int, mover: str, color: str) -> int:
    """`mate` de uma linha do pai, contado a partir da posição DEPOIS do lance e com o sinal do usuário.

    `s` é o mate do ponto de vista de quem faz o lance: se ele dá mate em `s`, depois do lance faltam `s - 1`
    (0: já é xeque-mate); se ele leva mate em `|s|`, o adversário continua precisando dos mesmos `|s|`.
    """
    s = white_mate if mover == "white" else -white_mate
    count = s - 1 if s > 0 else -s
    return count if (s > 0) == (mover == color) else -count


def loss_between(best: float, this: float) -> float:
    """Perda de quem faz o lance, em pontos, SEM arredondar (arredonda-se só no fim)."""
    return max(0.0, best - this)


# --- saídas intermediárias ---


@dataclass(frozen=True)
class Unavailable:
    reason: str  # engine_not_found | engine_failed


Outcome = EvalResult | Pending | Unavailable


@dataclass(frozen=True)
class PositionState:
    """A posição mostrada: o que vai para o JSON e o que os filhos precisam saber dela."""

    shown: PositionEval
    result: EvalResult | None  # só quando `ready` e não terminal
    best: list[EvalBestMove]


class TreeEvaluator:
    def __init__(self, service: EngineService, rules: TreeEvalRules):
        self._service = service
        self._rules = rules
        self._rules_out = EvalRules(best_loss=rules.best_loss, notable_loss=rules.notable_loss)

    # ------------------------------------------------------------------ a posição

    def position(self, board: chess.Board, color: str, wait: float = 0.0) -> PositionState:
        """Cache ou busca da posição (prioridade normal). Espera no máximo `wait` s; senão `pending`."""
        outcome = self._call(board, self._rules.depth, self._rules.multipv, Priority.NORMAL, wait, exact=False)
        if isinstance(outcome, Unavailable):
            return PositionState(self._unavailable(outcome, color), None, [])
        if isinstance(outcome, Pending):
            return PositionState(
                EvalPending(pov=color, job=_job(outcome), retry_after_ms=RETRY_AFTER_MS, rules=self._rules_out), None, []
            )
        return self._ready_position(board, color, outcome)

    def _ready_position(self, board: chess.Board, color: str, result: EvalResult) -> PositionState:
        if result.terminal:
            chance = terminal_chance(result.terminal, board, color)
            is_mate = result.terminal == "checkmate"
            shown = EvalReady(
                pov=color, cp=None if is_mate else 0, mate=0 if is_mate else None, win_pct=chance, depth=0,
                truncated=False, source="rules", terminal=result.terminal, best_moves=[], rules=self._rules_out,
            )
            return PositionState(shown, None, [])

        best = self._best_moves(board, color, result)
        first = result.lines[0].evaluation
        shown = EvalReady(
            pov=color, cp=user_cp(first.cp, color), mate=_user_mate(first.mate, color),
            win_pct=round(line_chance(first, color), 1), depth=result.depth, truncated=result.truncated,
            source=result.source, terminal=None, best_moves=best, rules=self._rules_out,
        )
        return PositionState(shown, result, best)

    def _best_moves(self, board: chess.Board, color: str, result: EvalResult) -> list[EvalBestMove]:
        mover = color_name(board.turn)
        mover_is_user = mover == color
        chances = [mover_chance(line_chance(line.evaluation, color), mover_is_user) for line in result.lines]
        best_chance = chances[0]
        moves = []
        for line, chance in zip(result.lines, chances, strict=True):
            move = line.pv[0]
            after = board.copy(stack=False)
            san = after.san(move)
            after.push(move)
            ev = line.evaluation
            terminal = terminal_of(after)
            if terminal:  # o lance dá mate ou afoga: o valor vem das regras, não da linha
                is_mate = terminal == "checkmate"
                cp, mate = (None, 0) if is_mate else (0, None)
                win_pct = terminal_chance(terminal, after, color)
            else:
                cp = user_cp(ev.cp, color)
                mate = None if ev.mate is None else mate_after_move(ev.mate, mover, color)
                win_pct = round(line_chance(ev, color), 1)
            loss = round(loss_between(best_chance, chance), 1)
            moves.append(
                EvalBestMove(
                    rank=line.rank, uci=move.uci(), san=san, cp=cp, mate=mate, win_pct=win_pct, loss=loss,
                    best=loss <= self._rules.best_loss,
                )
            )
        return moves

    # ------------------------------------------------------------------ a posição e os filhos

    def tree(self, board: chess.Board, color: str, moves: list[chess.Move], wait: float) -> PositionEvals:
        """A posição e os filhos pedidos, na ordem pedida. `line` fica vazia: quem tem a linha é a rota."""
        state = self.position(board, color, wait)
        by_user = color_name(board.turn) == color
        shown = state.shown
        line_moves: list[tuple[chess.Move, str]] = [(move, board.san(move)) for move in moves]

        if isinstance(shown, EvalUnavailable):
            children = [self._pack(move, san, by_user, shown.model_copy()) for move, san in line_moves]
            return PositionEvals(color=color, line=[], position=shown, moves=children, complete=True)
        if isinstance(shown, EvalPending):
            waiting = ChildEvalPending(pov=color, job=None, retry_after_ms=RETRY_AFTER_MS)
            children = [self._pack(move, san, by_user, waiting.model_copy()) for move, san in line_moves]
            return PositionEvals(color=color, line=[], position=shown, moves=children, complete=False,
                                 retry_after_ms=RETRY_AFTER_MS)

        children, complete = self._children(board, color, state, line_moves)
        return PositionEvals(
            color=color, line=[], position=shown, moves=children, complete=complete,
            retry_after_ms=None if complete else RETRY_AFTER_MS,
        )

    def _children(
        self, board: chess.Board, color: str, state: PositionState, line_moves: list[tuple[chess.Move, str]]
    ) -> tuple[list[EvalMove], bool]:
        mover_is_user = color_name(board.turn) == color
        members = {entry.uci: entry for entry in state.best}
        plan = []
        for move, san in line_moves:
            after = board.copy(stack=False)
            after.push(move)
            plan.append((move, san, after, terminal_of(after), members.get(move.uci())))

        searches: dict[str, Outcome] = {}
        reference: Outcome | None = None
        reference_board: chess.Board | None = None
        need_reference = any(member is None for *_rest, member in plan)
        # Enfileira de baixo para cima e a referência por ÚLTIMO: a fila serve o pedido mais recente primeiro, então
        # a referência roda antes de todos (todo `loss` depende dela) e depois a linha de cima da tabela. O `batch`
        # garante que nenhum worker pegue um pedido no meio do enfileiramento (motor ocioso começaria pelo de baixo).
        with self._service.batch():
            for move, _san, after, terminal, member in reversed(plan):
                if terminal is None and member is None:
                    searches[move.uci()] = self._call(after, self._rules.child_depth, 1, Priority.LOW, 0.0, exact=True)
            if need_reference and state.best:
                reference_board = board.copy(stack=False)
                reference_board.push(state.result.lines[0].pv[0])
                if terminal_of(reference_board) is None:
                    reference = self._call(
                        reference_board, self._rules.child_depth, 1, Priority.LOW, 0.0, exact=True
                    )

        reference_chance, reference_state = self._reference_chance(reference_board, reference, color)
        children, complete = [], True
        for move, san, after, terminal, member in plan:
            if member is not None:
                child = self._from_lines(member, terminal, after, color, state.result)
            else:
                child, waiting = self._from_search(
                    searches.get(move.uci()), terminal, after, color, mover_is_user, reference_chance, reference_state
                )
                complete = complete and not waiting
            if isinstance(child, ChildEvalPending):
                complete = False
            children.append(self._pack(move, san, color_name(board.turn) == color, child))
        return children, complete

    def _reference_chance(
        self, board: chess.Board | None, outcome: Outcome | None, color: str
    ) -> tuple[float | None, str]:
        """Chance do usuário depois do 1º lance, pelo método do filho. Estado: ok | pending | none."""
        if board is None:
            return None, "none"
        terminal = terminal_of(board)
        if terminal:
            return terminal_chance(terminal, board, color), "ok"
        if isinstance(outcome, Pending):
            return None, "pending"
        if isinstance(outcome, Unavailable) or outcome is None:
            return None, "none"
        if not self._same_depth(outcome):
            return None, "none"
        return line_chance(outcome.lines[0].evaluation, color), "ok"

    def _same_depth(self, result: EvalResult) -> bool:
        return not result.truncated and result.depth == self._rules.child_depth

    def _from_lines(
        self, entry: EvalBestMove, terminal: str | None, after: chess.Board, color: str, result: EvalResult
    ) -> ChildEval:
        """O lance está nos `best_moves`: tudo dele (valor e `loss`) vem das linhas da posição."""
        if terminal:
            return ChildEvalReady(
                pov=color, cp=entry.cp, mate=entry.mate, win_pct=entry.win_pct, depth=0, truncated=False,
                source="rules", terminal=terminal, loss=entry.loss, best=entry.best,
            )
        return ChildEvalReady(
            pov=color, cp=entry.cp, mate=entry.mate, win_pct=entry.win_pct, depth=result.depth,
            truncated=result.truncated, source="parent_lines", terminal=None, loss=entry.loss, best=entry.best,
        )

    def _from_search(
        self, outcome: Outcome | None, terminal: str | None, after: chess.Board, color: str, mover_is_user: bool,
        reference_chance: float | None, reference_state: str,
    ) -> tuple[ChildEval, bool]:
        """Lance fora dos `best_moves`: valor da busca do filho; `loss` contra a busca do filho do 1º lance.

        Devolve também se o `loss` ainda espera a referência (o front deve continuar repetindo).
        """
        if terminal:
            chance = terminal_chance(terminal, after, color)
            is_mate = terminal == "checkmate"
            value = dict(cp=None if is_mate else 0, mate=0 if is_mate else None, win_pct=chance, depth=0,
                         truncated=False, source="rules", terminal=terminal)
            depth_ok = True
        else:
            if isinstance(outcome, Pending):
                return ChildEvalPending(pov=color, job=_job(outcome), retry_after_ms=RETRY_AFTER_MS), False
            if isinstance(outcome, Unavailable) or outcome is None:
                return self._unavailable(outcome or Unavailable("engine_failed"), color), False
            evaluation = outcome.lines[0].evaluation
            chance = line_chance(evaluation, color)
            value = dict(cp=user_cp(evaluation.cp, color), mate=_user_mate(evaluation.mate, color),
                         win_pct=round(chance, 1), depth=outcome.depth, truncated=outcome.truncated,
                         source=outcome.source, terminal=None)
            depth_ok = self._same_depth(outcome)

        loss = best = None
        waiting = reference_state == "pending" and depth_ok
        if reference_state == "ok" and depth_ok and reference_chance is not None:
            loss = round(loss_between(mover_chance(reference_chance, mover_is_user),
                                      mover_chance(chance, mover_is_user)), 1)
            best = loss <= self._rules.best_loss
        return ChildEvalReady(pov=color, loss=loss, best=best, **value), waiting

    # ------------------------------------------------------------------ apoio

    def _call(
        self, board: chess.Board, depth: int, multipv: int, priority: Priority, wait: float, exact: bool
    ) -> Outcome:
        try:
            return self._service.evaluate(
                board, depth, multipv, wait=wait, priority=priority, time_limit=None, exact_depth=exact
            )
        except EngineNotFound:
            return Unavailable("engine_not_found")
        except (EngineFailed, QueueFull):
            return Unavailable("engine_failed")

    @staticmethod
    def _unavailable(outcome: Unavailable, color: str) -> EvalUnavailable:
        return EvalUnavailable(pov=color, reason=outcome.reason, message=MESSAGES[outcome.reason])

    @staticmethod
    def _pack(move: chess.Move, san: str, by_user: bool, child: ChildEval) -> EvalMove:
        return EvalMove(uci=move.uci(), san=san, by_user=by_user, eval=child)


def _job(pending: Pending) -> EvalJob:
    return EvalJob(state=pending.state, queue_position=pending.queue_position)


def _user_mate(mate: int | None, color: str) -> int | None:
    """`mate` das brancas -> do usuário (sem mudar de onde se conta: o do Stockfish para a posição avaliada)."""
    if mate is None:
        return None
    return mate if color == "white" else -mate

