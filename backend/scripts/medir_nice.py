"""Mede o efeito do `nice` dos motores de fundo na latência de um motor interativo (Stockfish de verdade, sem banco).

Cenário: BUSY motores de fundo fazem buscas profundas sem parar (como a fila de análise) e, ao mesmo tempo, um motor
interativo avalia POSITIONS posições distintas em profundidade DEPTH, uma de cada vez. Repete com nice 0 e nice N,
alternando, e imprime mediana/p95/máx. Os motores de fundo nascem com a prioridade (`StockfishEngine(nice=N)`), como
no app, e o script confere o `nice` de TODAS as threads de cada processo em /proc/PID/task.

Uso (em backend/):  .venv/bin/python scripts/medir_nice.py [--busy 4] [--depth 14] [--positions 12] [--rounds 3]
Confira o `uptime` antes: outros programas pesados no computador estragam a comparação.
"""

import argparse
import os
import random
import statistics
import sys
import threading
import time
from pathlib import Path

import chess

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.stockfish import StockfishEngine, StopFlag  # noqa: E402


def thread_nices(pid: int) -> set[int]:
    values = set()
    for task in Path(f"/proc/{pid}/task").iterdir():
        stat = (task / "stat").read_text()
        values.add(int(stat[stat.rindex(")") + 2:].split()[16]))
    return values


def positions(count: int) -> list[chess.Board]:
    rng, found = random.Random(11), []
    while len(found) < count:
        board = chess.Board()
        for _ in range(rng.randint(8, 24)):
            if board.is_game_over():
                break
            board.push(rng.choice(list(board.legal_moves)))
        if not board.is_game_over():
            found.append(board)
    return found


def percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1) + 0.4999))]


def measure(nice: int, busy: int, depth: int, boards: list[chess.Board]) -> tuple[list[float], list[set[int]]]:
    stop, workers, background = StopFlag(), [], []
    for _ in range(busy):
        engine = StockfishEngine(None, 30, nice=nice)
        background.append(engine)
        thread = threading.Thread(
            target=lambda e=engine: [e.search(chess.Board(), 40, 1, 600, stop) for _ in range(1)], daemon=True
        )
        thread.start()
        workers.append(thread)
    time.sleep(1.0)  # os motores de fundo já estão calculando
    nices = [thread_nices(engine._pid()) for engine in background]
    interactive = StockfishEngine(None, depth)
    try:
        interactive.search(chess.Board(), 6, 1, 5, StopFlag())  # aquece
        times = []
        for board in boards:
            started = time.monotonic()
            interactive.search(board, depth, 1, 30, StopFlag())
            times.append(time.monotonic() - started)
    finally:
        stop.set()
        for thread in workers:
            thread.join(10)
        interactive.close()
        for engine in background:
            engine.close()
    return times, nices


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--busy", type=int, default=4)
    parser.add_argument("--depth", type=int, default=14)
    parser.add_argument("--positions", type=int, default=12)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--nice", type=int, default=10)
    args = parser.parse_args()
    boards = positions(args.positions)
    print(f"computador: {os.cpu_count()} núcleos; carga antes: {os.getloadavg()}")
    idle = StockfishEngine(None, args.depth)
    base = []
    for board in boards:
        started = time.monotonic()
        idle.search(board, args.depth, 1, 30, StopFlag())
        base.append(time.monotonic() - started)
    idle.close()
    print(f"parado (ninguém mais calculando): mediana {statistics.median(base):.2f} s  p95 {percentile(base, .95):.2f} s")
    results: dict[int, list[float]] = {0: [], args.nice: []}
    for round_number in range(1, args.rounds + 1):
        for nice in ((0, args.nice) if round_number % 2 else (args.nice, 0)):  # alterna a ordem
            times, nices = measure(nice, args.busy, args.depth, boards)
            results[nice] += times
            print(f"rodada {round_number}, nice={nice:>2}: mediana {statistics.median(times):.2f} s  p95 {percentile(times, .95):.2f} s  "
                  f"máx {max(times):.2f} s | nice das threads dos {args.busy} de fundo: {[sorted(n) for n in nices]} | "
                  f"carga: {os.getloadavg()[0]:.1f}")
    for nice, values in results.items():
        print(f"TOTAL nice={nice:>2} ({len(values)} buscas): mediana {statistics.median(values):.2f} s  "
              f"p95 {percentile(values, .95):.2f} s  máx {max(values):.2f} s")


if __name__ == "__main__":
    main()
