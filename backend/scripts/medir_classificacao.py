"""Mede o custo da classificação completa (etapa 9) com o Stockfish de verdade, sem escrever em banco algum.

Para cada partida analisa o mesmo PGN em três trabalhos, cada um com um motor próprio:

- fast: a análise de uma busca por posição (versão 1);
- full: a análise completa (versão 2);
- complete: só o que falta para completar uma partida já analisada (a 2ª linha e o sacrifício).

Mede tempo de parede e de CPU (lido de /proc, que não sofre com a carga da máquina) e imprime a razão
de cada trabalho sobre o `fast`.

    PYTHONPATH=. uv run python scripts/medir_classificacao.py --db caminho/do/banco.db --games 20 --depth 12

O banco é aberto só para leitura. Use uma CÓPIA do banco do app (sqlite3 .backup), nunca o banco em uso.
"""

import argparse
import os
import sqlite3
import statistics
import time
from pathlib import Path

from app.db.models import Move
from app.services.analise import KnownMove, analyze_game, complete_game
from app.services.stockfish import StockfishEngine

TICK = os.sysconf("SC_CLK_TCK")


def cpu_seconds(engine: StockfishEngine) -> float:
    fields = Path(f"/proc/{engine._pid()}/stat").read_text().rsplit(")", 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / TICK


def load_pgns(database: Path, count: int) -> list[str]:
    connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    try:
        rows = connection.execute("SELECT pgn FROM games ORDER BY end_time DESC LIMIT ?", (count,)).fetchall()
    finally:
        connection.close()
    return [row[0] for row in rows]


def timed(depth: int, job) -> tuple[float, float, object]:
    engine = StockfishEngine(None, depth, threads=1)
    try:
        cpu_before, start = cpu_seconds(engine), time.perf_counter()
        result = job(engine)
        return time.perf_counter() - start, cpu_seconds(engine) - cpu_before, result
    finally:
        engine.close()


def known_moves(rows: list[Move]) -> list[KnownMove]:
    return [KnownMove(row.ply, row.uci, row.best_uci) for row in rows]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db", type=Path, required=True, help="cópia do banco (aberta só para leitura)")
    parser.add_argument("--games", type=int, default=20)
    parser.add_argument("--depth", type=int, default=12)
    args = parser.parse_args()

    never = lambda: False
    totals = {"fast": [0.0, 0.0], "full": [0.0, 0.0], "complete": [0.0, 0.0]}
    plies = []
    for number, pgn in enumerate(load_pgns(args.db, args.games), start=1):
        wall, cpu, fast_rows = timed(args.depth, lambda e: analyze_game(0, pgn, e, never, "fast", args.depth))
        totals["fast"][0] += wall
        totals["fast"][1] += cpu
        wall, cpu, _ = timed(args.depth, lambda e: analyze_game(0, pgn, e, never, "full", args.depth))
        totals["full"][0] += wall
        totals["full"][1] += cpu
        known = known_moves(fast_rows)
        wall, cpu, _ = timed(args.depth, lambda e: complete_game(pgn, known, e, args.depth, never))
        totals["complete"][0] += wall
        totals["complete"][1] += cpu
        plies.append(len(fast_rows))
        print(f"partida {number}: {len(fast_rows)} lances", flush=True)

    positions = sum(plies)
    print(f"\n{len(plies)} partidas, {positions} lances (média {statistics.mean(plies):.0f}), profundidade {args.depth}")
    print(f"{'trabalho':10} {'CPU s':>8} {'parede s':>9} {'CPU/lance':>10} {'razão CPU':>10} {'razão parede':>13}")
    base_wall, base_cpu = totals["fast"][0], totals["fast"][1]
    for name, (wall, cpu) in totals.items():
        print(f"{name:10} {cpu:8.1f} {wall:9.1f} {cpu / positions:10.4f} {cpu / base_cpu:10.2f} {wall / base_wall:13.2f}")
    mean_plies = statistics.mean(plies)
    print(f"\ncompletar 857 partidas de {mean_plies:.0f} lances: ≈ {totals['complete'][1] / positions * mean_plies * 857 / 60:.0f} min de CPU")


if __name__ == "__main__":
    main()
