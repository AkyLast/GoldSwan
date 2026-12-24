"""Apoio dos testes da etapa 5: app sem rede, partidas e lances semeados, motor de linhas falso."""

from datetime import UTC, date, datetime, timedelta

import chess
import httpx

from app.config import Settings
from app.db.models import Game, GameAnalysis, Move, Puzzle
from app.main import create_app
from app.services.chesscom import ChessComClient
from app.services.classificador import Evaluation, game_phase
from app.services.indice import INDEX_VERSION
from app.services.stockfish import LineResult
from tests.conftest import make_pgn, no_engine

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
TODAY = NOW.date()

# Posição real: pretas jogam depois de 1.e4 e5 2.Bc4 Nc6 3.Qh5; Nf6? perde para Qxf7#, g6! é a solução.
MATE_FEN = "r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3"
MATE_LINE = "g7g6 h5f3 g8f6"
SCHOLAR_PGN = make_pgn(moves="1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0", result="1-0")


class FakeLineEngine:
    """Motor falso: devolve linhas combinadas por FEN; chamadas ficam em `calls`."""

    name = "FakeLines 1.0"

    def __init__(self, lines_by_fen=None, default=None, delay: float = 0.0, deep_by_fen=None):
        self.lines_by_fen = lines_by_fen or {}
        self.default = default
        self.delay = delay
        # fen -> (linha do melhor lance, linha da melhor alternativa) na confirmação; padrão: as do passo 1
        self.deep_by_fen = deep_by_fen or {}
        self.calls: list[str] = []
        self.calls_at: list[tuple[str, int]] = []
        self.deep_calls: list[tuple[str, list[str], int]] = []
        self.closed = False
        self.on_close = None  # gancho de teste: chamado dentro de close()

    def new_game(self) -> None:
        pass

    def evaluate_lines(self, board: chess.Board, count: int) -> list[LineResult]:
        import time

        if self.delay:
            time.sleep(self.delay)
        self.calls.append(board.fen())
        lines = self.lines_by_fen.get(board.fen(), self.default)
        if lines is None:
            raise KeyError(board.fen())
        return lines[:count]

    def evaluate_lines_at(self, board: chess.Board, count: int, depth: int) -> list[LineResult]:
        self.calls_at.append((board.fen(), depth))
        return self.evaluate_lines(board, count)

    def evaluate_moves(self, board: chess.Board, moves: list[chess.Move], depth: int):
        import time

        if self.delay:
            time.sleep(self.delay)
        fen = board.fen()
        self.deep_calls.append((fen, [m.uci() for m in moves], depth))
        fast = self.lines_by_fen.get(fen, self.default)
        best, alternative = self.deep_by_fen.get(fen, (fast[0], fast[1] if len(fast) > 1 else None))
        return best if moves == [fast[0].pv[0]] else alternative

    def close(self) -> None:
        self.closed = True
        if self.on_close:
            self.on_close()


def line(uci: str, cp: int | None = None, mate: int | None = None, rest: str = "") -> LineResult:
    """Uma linha do motor. cp/mate sempre das brancas."""
    pv = [chess.Move.from_uci(u) for u in (uci + " " + rest).split()]
    return LineResult(Evaluation(cp=cp, mate=mate), pv)


class ForbiddenLLM:
    """LLM padrão dos testes: qualquer chamada é um erro (nenhum teste fala com provedor)."""

    provider, model = "forbidden", "forbidden"

    def complete(self, system: str, user: str) -> str:
        raise AssertionError("o teste chamou o LLM sem injetar um cliente falso")


def build_app(tmp_path, *, username="alice", puzzle_engine=None, clock=None, name="test.db", llm=None, bot_engine_factory=None, **settings):
    engine = puzzle_engine if puzzle_engine is not None else FakeLineEngine()
    return create_app(
        Settings(username=username, database_url=f"sqlite:///{tmp_path / name}", **settings),
        client_factory=lambda: ChessComClient(
            transport=httpx.MockTransport(lambda _: httpx.Response(404)), sleep=lambda _: None
        ),
        clock=clock or (lambda: NOW),
        puzzle_engine_factory=lambda: engine,
        llm_client_factory=lambda _config: llm or ForbiddenLLM(),
        interactive_engine_factory=no_engine,
        bot_engine_factory=bot_engine_factory or no_engine,
    )


def seed_game(
    app,
    ucis: list[str],
    *,
    uuid: str = "g1",
    color: str = "white",
    username: str = "alice",
    end_time: datetime | None = None,
    losses: dict[int, float] | None = None,
    best: dict[int, str] | None = None,
    analysis: str | None = "done",
    puzzle_version: str = "",
    analysis_version: int = 1,
    evals: dict[int, tuple[int, int]] | None = None,
    extras: dict[int, dict] | None = None,
    engine_version: str = "FakeStockfish",
) -> int:
    """Partida com lances reais. `losses[ply]` é a perda; `best[ply]` o melhor lance gravado
    (padrão: o próprio lance jogado, que nunca é candidato). `evals[ply]` é (cp antes, cp depois) das
    brancas e `extras[ply]`, colunas da etapa 9 (`eval_second_cp`, `sacrifice_value`...)."""
    losses, best, evals, extras = losses or {}, best or {}, evals or {}, extras or {}
    board = chess.Board()
    moves = []
    for ply, uci in enumerate(ucis, start=1):
        move = chess.Move.from_uci(uci)
        mover = "white" if board.turn == chess.WHITE else "black"
        best_uci = best.get(ply, uci)
        moves.append(
            Move(
                ply=ply, move_number=board.fullmove_number, color=mover, san=board.san(move), uci=uci,
                fen_before=board.fen(), phase=game_phase(board),
                eval_before_cp=evals.get(ply, (0, 0))[0], eval_after_cp=evals.get(ply, (0, 0))[1],
                best_uci=best_uci, best_san=board.san(chess.Move.from_uci(best_uci)),
                win_chance_loss=losses.get(ply, 0.0), **extras.get(ply, {}),
            )
        )
        board.push(move)
    with app.state.session_factory.begin() as session:
        game = Game(
            username=username, uuid=uuid, url=f"https://www.chess.com/game/live/{uuid}",
            end_time=(end_time or datetime(2026, 12, 1, 12, 0)), color=color, opponent="bob",
            user_rating=1500, opponent_rating=1500, result="loss", result_detail="resigned",
            rated=True, time_class="rapid", time_control="600", eco="C20", eco_url=None,
            opening_name="Kings Pawn Opening", opening_family="Kings Pawn Opening",
            pgn=make_pgn(moves=" ".join(ucis)), raw_json="{}", index_version=INDEX_VERSION,
        )
        session.add(game)
        session.flush()
        if analysis:
            session.add(
                GameAnalysis(
                    game_id=game.id, status=analysis, engine_version=engine_version, depth=12,
                    analyzed_at=datetime(2026, 12, 2), puzzle_version=puzzle_version,
                    analysis_version=analysis_version,
                )
            )
            for move in moves:
                move.game_id = game.id
            session.add_all(moves)
        return game.id


def make_puzzle(session, game_id: int, ply: int = 6, **overrides) -> Puzzle:
    """Puzzle pronto com a posição real MATE_FEN (solução g7g6)."""
    values = dict(
        kind="own_mistake", game_id=game_id, ply=ply, status="ready", discard_reason=None,
        fen=MATE_FEN, epd=" ".join(MATE_FEN.split()[:4]), color="black", phase="opening", theme="mate",
        loss=52.7, mistake_uci="g8f6", mistake_san="Nf6", last_move_uci="d1h5", last_move_san="Qh5",
        solution_uci="g7g6", line_uci=MATE_LINE, eval_best_cp=-20, eval_best_mate=None,
        eval_second_cp=400, eval_second_mate=None, opening_line="e2e4,e7e5,f1c4,b8c6,d1h5",
        engine_version="FakeLines 1.0", depth=18, generation="1:mistake=10:3:10:14:18",
        generated_at=datetime(2026, 12, 2),
    )
    values.update(overrides)
    puzzle = Puzzle(**values)
    session.add(puzzle)
    session.flush()
    return puzzle


class MutableClock:
    """Relógio que anda: serve para simular dias de treino."""

    def __init__(self, now: datetime = NOW):
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, days: int) -> None:
        self.now += timedelta(days=days)

    @property
    def today(self) -> date:
        return self.now.date()
