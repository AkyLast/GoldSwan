"""Mede o custo de GET /api/games?limit=100 com a contagem de classes guardada (etapa 10), contra a main.

Banco SINTÉTICO em /tmp (nunca o do usuário): 200 partidas analisadas (uma em cada quatro na versão 1), cerca de 80 lances cada, lances
aleatórios (semente fixa). Faz 3 chamadas de aquecimento e 30 medidas; imprime a mediana e o p95 em ms de TEMPO DE CPU
da thread que chama (não de relógio: com outros programas rodando, o relógio de parede varia 5 vezes). Mede as
consultas e a serialização da resposta (list_games + model_dump_json), sem o HTTP.

Rode uma vez para cada código, ALTERNANDO (main, ramo, main, ramo...) para o ruído da máquina cair nos dois:

    PYTHONPATH=<pasta backend da main> .venv/bin/python scripts/medir_lista_partidas.py --backend <pasta backend da main>
    .venv/bin/python scripts/medir_lista_partidas.py            # o ramo (esta pasta)

No ramo, o "controle na consulta" refaz a contagem de classes das 100 partidas A CADA chamada (o que a lista faria
sem guardar): precisa dar mais de 2 vezes a mediana guardada, senão guardar não se justifica.
"""

import argparse
import json
import logging
import random
import statistics
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

import chess
from fastapi.testclient import TestClient

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--backend", default=str(Path(__file__).resolve().parents[1]), help="pasta backend com o código a medir")
parser.add_argument("--games", type=int, default=200)
parser.add_argument("--plies", type=int, default=80)
parser.add_argument("--rounds", type=int, default=30)
parser.add_argument("--sem-controles", action="store_true")
args = parser.parse_args()
sys.path.insert(0, args.backend)

from app.config import Settings  # noqa: E402
from app.db.models import Game, GameAnalysis, Move  # noqa: E402
from app.services.consulta_partidas import GameFilters, list_games  # noqa: E402
from app.services.estatisticas import Filters  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.classes import ClassRules as _ClassRules  # noqa: E402,F401  (só no ramo; a main também tem)
from app.services.classificador import game_phase  # noqa: E402
from app.services.indice import INDEX_VERSION  # noqa: E402


def make_games(count: int, plies: int):
    rng = random.Random(11)
    base = datetime(2026, 1, 1, 12, 0)
    for number in range(count):
        board, moves, ucis = chess.Board(), [], []
        while len(ucis) < plies and not board.is_game_over():
            move = rng.choice(list(board.legal_moves))
            mover = "white" if board.turn == chess.WHITE else "black"
            loss = rng.choice([0.0, 0.0, 0.3, 1.0, 3.0, 6.0, 12.0, 25.0])
            cp = rng.randint(-150, 150)
            moves.append(Move(
                ply=len(ucis) + 1, move_number=board.fullmove_number, color=mover, san=board.san(move), uci=move.uci(),
                fen_before=board.fen(), phase=game_phase(board), eval_before_cp=cp, eval_after_cp=cp - int(loss * 5),
                best_uci=move.uci() if loss < 1 else next(iter(board.legal_moves)).uci(),
                best_san=board.san(move if loss < 1 else next(iter(board.legal_moves))), win_chance_loss=loss,
                eval_second_cp=cp - 30, sacrifice_value=rng.choice([0, 0, 0, 1, 3]),
            ))
            if number % 4 == 3:
                moves[-1].eval_second_cp = moves[-1].sacrifice_value = None
            ucis.append(move.uci())
            board.push(move)
        pgn = '[Event "x"]\n\n' + chess.Board().variation_san([chess.Move.from_uci(u) for u in ucis]) + " *"
        yield number, base + timedelta(hours=number), pgn, moves


def seed(app, games: int, plies: int) -> None:
    with app.state.session_factory.begin() as session:
        for number, when, pgn, moves in make_games(games, plies):
            game = Game(
                username="alice", uuid=f"m{number}", url=f"https://www.chess.com/game/live/m{number}", end_time=when,
                color="white" if number % 2 else "black", opponent="bob", user_rating=1500, opponent_rating=1500,
                result="win", result_detail="x", rated=True, time_class="rapid", time_control="600", eco="C20",
                opening_name="Kings Pawn Opening", opening_family="Kings Pawn Opening", pgn=pgn, raw_json="{}",
                index_version=INDEX_VERSION,
            )
            session.add(game)
            session.flush()
            session.add(GameAnalysis(
                game_id=game.id, status="done", engine_version="Fake", depth=12, analyzed_at=when, puzzle_version="",
                analysis_version=1 if number % 4 == 3 else 2,
            ))
            for move in moves:
                move.game_id = game.id
            session.add_all(moves)


def timed(call, rounds: int, warmups: int = 5) -> list[float]:
    """Tempo de CPU da THREAD que chama (`thread_time`): outros programas e as threads de fundo do app não entram."""
    for _ in range(warmups):
        call()
    values = []
    for _ in range(rounds):
        started = time.thread_time()
        call()
        values.append((time.thread_time() - started) * 1000)
    return values


def summary(label: str, values: list[float]) -> str:
    ordered = sorted(values)
    return f"{label}: mediana {statistics.median(values):.2f} ms  p95 {ordered[round(0.95 * (len(ordered) - 1))]:.2f} ms"


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    with tempfile.TemporaryDirectory(prefix="goldfish-medir-") as folder:
        app = create_app(Settings(username="alice", database_url=f"sqlite:///{Path(folder) / 'medida.db'}"))
        seed(app, args.games, args.plies)
        counted = getattr(app.state, "class_count_manager", None)
        with TestClient(app, base_url="http://127.0.0.1:8000"):  # sobe e desce o app (threads de fundo)
            if counted:  # o ramo: espera a recontagem em segundo plano (a primeira subida depois da migração)
                started = time.perf_counter()
                counted.wait(600)
                print(f"recontagem de {args.games} partidas na subida: {time.perf_counter() - started:.1f} s")
            app.state.index_manager.wait(120)

            filters = GameFilters(base=Filters("alice"))

            def list_page():
                """O que a rota faz: consultas e serialização da resposta (sem HTTP: a medida é do código do app)."""
                with app.state.session_factory() as session:
                    if counted:
                        index = counted.status(session, "alice")
                        result = list_games(session, filters, {}, 100, 0, {}, _ClassRules(), index)
                    else:
                        result = list_games(session, filters, {}, 100, 0, {})
                    return result.model_dump_json()

            body = json.loads(list_page())
            print(
                f"código: {args.backend}  (a lista traz classes: {'classes' in body['games'][0]}; "
                f"precisão: {'accuracy' in body['games'][0]}; {len(body['games'])} partidas, "
                f"{sum(game['analysis_version'] == 1 for game in body['games'])} em v1)"
            )
            values = timed(list_page, args.rounds)
            print(summary("lista, limit=100", values), f" mínimo {min(values):.2f} ms")
            if counted and not args.sem_controles:
                from sqlalchemy import select

                from app.services.contagem_classes import count_game

                def on_query():  # o que a lista faria sem guardar: contar as 100 partidas da página a cada chamada
                    list_page()
                    with app.state.session_factory() as session:
                        for game in session.scalars(select(Game).order_by(Game.end_time.desc()).limit(100)):
                            rows = {m.ply: m for m in session.scalars(select(Move).where(Move.game_id == game.id))}
                            count_game(game, rows, _ClassRules())

                print(summary("controle: contando na consulta", timed(on_query, max(5, args.rounds // 6))))

                from app.services.consulta_partidas import accuracy_of

                def on_query_accuracy():
                    list_page()
                    with app.state.session_factory() as session:
                        for game in session.scalars(select(Game).order_by(Game.end_time.desc()).limit(100)):
                            rows = {m.ply: m for m in session.scalars(select(Move).where(Move.game_id == game.id))}
                            accuracy_of(game, rows)

                print(summary("controle: precisão na consulta", timed(on_query_accuracy, max(5, args.rounds // 6))))
