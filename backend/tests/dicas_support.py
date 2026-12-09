"""Apoio dos testes da etapa 6: LLM falso, app com LLM configurado e partidas analisadas semeadas."""

import json
from datetime import datetime

import chess
import chess.pgn
import io

from app.db.models import Game, GameAnalysis, Move
from app.services.classificador import game_phase
from app.services.indice import apply_index
from tests.puzzle_support import MutableClock, build_app

SECRET = "sk-teste-SEGREDO-123"


class FakeLLM:
    """Cliente falso: devolve as respostas combinadas (a última se repete) e guarda as chamadas.

    Uma resposta pode ser texto, uma exceção (é levantada) ou uma função `f(user) -> texto`.
    """

    provider = "anthropic"
    model = "claude-teste"

    def __init__(self, *responses, provider: str | None = None, model: str | None = None):
        self.responses = list(responses)
        self.calls: list[tuple[str, str]] = []  # (system, user)
        if provider:
            self.provider = provider
        if model:
            self.model = model

    def complete(self, system: str, user: str) -> str:
        self.calls.append((system, user))
        response = self.responses[min(len(self.calls) - 1, len(self.responses) - 1)]
        if isinstance(response, Exception):
            raise response
        return response(user) if callable(response) else response


def tip(**overrides) -> dict:
    values = {
        "title": "Atenção ao meio-jogo",
        "explanation": "A maior parte dos seus erros acontece nesta fase.",
        "priority": "high",
        "source_keys": ["overall"],
        "action": None,
    }
    values.update(overrides)
    return values


def reply(*tips) -> str:
    return json.dumps({"tips": list(tips)}, ensure_ascii=False)


def summary_of(user_message: str) -> dict:
    """O resumo que foi dentro da mensagem do usuário (depois da linha fixa)."""
    return json.loads(user_message.split("\n", 1)[1].split("\n\n")[0])


def build_tips_app(tmp_path, llm=None, clock=None, **settings):
    """App com LLM `anthropic` configurado (destino remoto). Passe `llm_provider=...` para mudar."""
    defaults = {"llm_provider": "anthropic", "llm_model": "claude-teste", "llm_api_key": SECRET}
    return build_app(tmp_path, llm=llm, clock=clock or MutableClock(), **{**defaults, **settings})


def add_game(
    app,
    moves: str,
    *,
    color: str = "white",
    result: str = "win",
    end_time: datetime = datetime(2026, 12, 1, 12, 0),
    time_class: str = "rapid",
    losses: dict[int, float] | None = None,
    analysis: str | None = "done",
    username: str = "alice",
    opponent: str = "bob",
) -> int:
    """Partida com nome e posições indexados e, se `analysis`, lances com as perdas dadas (por ply)."""
    losses = losses or {}
    pgn = f'[Event "x"]\n\n{moves} *'
    with app.state.session_factory.begin() as session:
        game = Game(
            username=username, uuid=f"g{session.query(Game).count()}", url="https://www.chess.com/game/live/1",
            end_time=end_time, color=color, opponent=opponent, result=result, result_detail="x", rated=True,
            time_class=time_class, time_control="600", pgn=pgn, raw_json="{}",
        )
        apply_index(game)
        session.add(game)
        session.flush()
        if analysis:
            session.add(GameAnalysis(
                game_id=game.id, status=analysis, engine_version="FakeStockfish", depth=12,
                analyzed_at=datetime(2026, 12, 2), puzzle_version="x",  # versão qualquer: sem geração de puzzles
            ))
            board = chess.pgn.read_game(io.StringIO(pgn)).board()
            for ply, move in enumerate(chess.pgn.read_game(io.StringIO(pgn)).mainline_moves(), start=1):
                mover = "white" if board.turn == chess.WHITE else "black"
                loss = losses.get(ply, 0.0)
                best = move if not loss else next(m for m in board.legal_moves if m != move)
                bad = -300 if mover == "white" else 300  # ruim para quem jogou
                session.add(Move(
                    game_id=game.id, ply=ply, move_number=board.fullmove_number, color=mover,
                    san=board.san(move), uci=move.uci(), fen_before=board.fen(), eval_before_cp=0,
                    eval_after_cp=bad if loss else 0, best_uci=best.uci(), best_san=board.san(best),
                    phase=game_phase(board), win_chance_loss=loss,
                ))
                board.push(move)
        return game.id


def seed_basic(app) -> dict[str, int]:
    """Quatro partidas fáceis de conferir à mão (todas só com lances de abertura):

    g1 brancas V, erro (12) no ply 3 | g2 brancas D, capivarada (25) no ply 1 e imprecisão (6) no ply 3
    g3 pretas E, capivarada (30) no ply 4 | g4 brancas V, sem análise.
    Dos 3 analisados: 6 lances do usuário, 3 erros, 1 imprecisão, perda total 73.
    """
    return {
        "g1": add_game(app, "1. d4 d5 2. Bf4 Nf6", color="white", result="win",
                       end_time=datetime(2026, 12, 1, 12), losses={3: 12.0}),
        "g2": add_game(app, "1. e4 e5 2. Nf3 Nc6", color="white", result="loss",
                       end_time=datetime(2026, 12, 2, 12), losses={1: 25.0, 3: 6.0}),
        "g3": add_game(app, "1. e4 c5 2. Nf3 d6", color="black", result="draw",
                       end_time=datetime(2026, 12, 3, 12), losses={4: 30.0}),
        "g4": add_game(app, "1. d4 d5 2. c4 e6", color="white", result="win",
                       end_time=datetime(2026, 12, 4, 12), analysis=None),
    }
