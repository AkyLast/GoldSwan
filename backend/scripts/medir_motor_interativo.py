"""Mede o aceite da etapa 8 com Stockfish de verdade: avaliação interativa com a fila de análise rodando.

Banco SINTÉTICO em /tmp (nunca o do usuário), 100 partidas de lances aleatórios (com semente), sem rede
(o Chess.com é simulado). Para cada configuração mede, com a fila de análise (e a geração de puzzles)
ocupando os motores:
  A) 20 posições de abertura pedidas UMA DE CADA VEZ (como a barra de avaliação),
  B) outras 20 pedidas TODAS AO MESMO TEMPO (como os lances filhos da árvore),
  C) a mesma posição de A pedida de novo (tem de vir do cache, sem rodar o motor).

Uso (na pasta backend/):  .venv/bin/python scripts/medir_motor_interativo.py [--depth 14] [--games 100]
"""

import argparse
import logging
import os
import random
import statistics
import sys
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import chess
import httpx
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.chesscom import ChessComClient  # noqa: E402

OPENINGS = [
    "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6", "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6", "d4 d5 c4 e6 Nc3 Nf6 Bg5 Be7",
    "d4 Nf6 c4 g6 Nc3 Bg7 e4 d6", "e4 e6 d4 d5 Nc3 Bb4 e5 c5", "e4 c6 d4 d5 Nc3 dxe4 Nxe4 Bf5",
    "c4 e5 Nc3 Nf6 Nf3 Nc6 g3 d5", "Nf3 d5 g3 Nf6 Bg2 c6 O-O Bg4", "e4 e5 Nf3 Nf6 Nxe5 d6 Nf3 Nxe4",
    "d4 d5 Nf3 Nf6 Bf4 e6 e3 c5", "e4 d6 d4 Nf6 Nc3 g6 f4 Bg7", "e4 e5 Bc4 Nf6 d3 c6 Nf3 d5",
    "d4 Nf6 Nf3 e6 Bg5 h6 Bh4 d5", "e4 c5 Nc3 Nc6 g3 g6 Bg2 Bg7", "d4 f5 g3 Nf6 Bg2 e6 Nf3 Be7",
    "e4 e5 Nf3 Nc6 d4 exd4 Nxd4 Bc5", "c4 c5 Nf3 Nf6 Nc3 e6 g3 b6", "e4 g6 d4 Bg7 Nc3 d6 Be3 a6",
    "d4 d5 c4 c6 Nf3 Nf6 Nc3 dxc4", "Nf3 Nf6 c4 e6 Nc3 d5 d4 Be7",
]


def opening_position(line: str, extra: int = 0) -> str:
    board = chess.Board()
    for san in line.split():
        board.push_san(san)
    for _ in range(extra):  # o conjunto B: um lance a mais (primeiro em ordem alfabética), ainda sem cache
        board.push(sorted(board.legal_moves, key=lambda m: m.uci())[0])
    return board.fen()


def random_game_pgn(rng: random.Random, plies: int = 60) -> str:
    board, moves = chess.Board(), []
    while len(moves) < plies and not board.is_game_over():
        move = rng.choice(list(board.legal_moves))
        moves.append(move)
        board.push(move)
    return '[Event "x"]\n\n' + chess.Board().variation_san(moves) + " 1-0"


def build_app(db: Path, games: int, workers: int, nice: int, depth: int, **settings):
    rng = random.Random(7)
    base = int(datetime(2026, 12, 1, 12, 0, tzinfo=UTC).timestamp())
    raw = [
        {
            "uuid": f"m{i}", "url": f"https://www.chess.com/game/live/m{i}", "end_time": base + i,
            "white": {"username": "alice", "rating": 1500, "result": "win"},
            "black": {"username": "bob", "rating": 1480, "result": "checkmated"},
            "rules": "chess", "time_class": "rapid", "time_control": "600", "rated": True, "pgn": random_game_pgn(rng),
        }
        for i in range(games)
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/archives"):
            return httpx.Response(200, json={"archives": ["https://api.chess.com/pub/player/alice/games/2026/12"]})
        if request.url.path.endswith("/2026/12"):
            return httpx.Response(200, json={"games": raw})
        return httpx.Response(404)

    return create_app(
        Settings(
            username="alice", database_url=f"sqlite:///{db}", analysis_depth=12, analysis_workers=workers,
            engine_batch_nice=nice, puzzle_depth=12, puzzle_verify_depth=14, **settings,
        ),
        client_factory=lambda: ChessComClient(transport=httpx.MockTransport(handler), sleep=lambda _: None),
        clock=lambda: datetime(2026, 12, 8, 12, 0, tzinfo=UTC),
    )


def ask(client: TestClient, fen: str, depth: int) -> tuple[float, dict]:
    """O que o front faz: repete a mesma chamada até vir `ready`. Devolve (segundos até o ready, resposta)."""
    started = time.monotonic()
    while True:
        response = client.get("/api/engine/eval", params={"fen": fen, "depth": depth, "wait_ms": 1500})
        body = response.json()
        if response.status_code != 200 or body["status"] == "ready":
            return time.monotonic() - started, body
        if time.monotonic() - started > 120:
            return time.monotonic() - started, body


def pct(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1) + 0.4999))]


def summary(label: str, values: list[float]) -> str:
    return (f"{label}: mediana {statistics.median(values):.2f} s  p95 {pct(values, 0.95):.2f} s  "
            f"máx {max(values):.2f} s")


def child_nice() -> dict[int, tuple[int, ...]]:
    """pid -> nice de CADA thread do processo (/proc/PID/task/*/stat), dos Stockfish filhos deste processo.

    A prioridade é por thread no Linux: olhar só o pid (ou `ps -o ni` sem `-L`) mostra a thread principal, e a
    thread que de fato calcula pode estar em outro valor. Um motor "ok" tem UM valor só em todas as threads.
    """
    found, me = {}, os.getpid()
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            stat = Path(f"/proc/{entry}/stat").read_text()
            fields = stat[stat.rindex(")") + 2:].split()
            if int(fields[1]) != me or "stockfish" not in stat[:stat.index(")")]:
                continue
            values = set()
            for task in Path(f"/proc/{entry}/task").iterdir():
                task_stat = (task / "stat").read_text()
                values.add(int(task_stat[task_stat.rindex(")") + 2:].split()[16]))
            found[int(entry)] = tuple(sorted(values))
        except OSError:
            continue
    return found


def run(label: str, games: int, workers: int, nice: int, depth: int, with_analysis: bool) -> None:
    with tempfile.TemporaryDirectory(prefix="goldfish-medir-") as folder:
        app = build_app(Path(folder) / "medida.db", games, workers, nice, depth)
        with TestClient(app, base_url="http://127.0.0.1:8000") as client:  # Host local: app/security.py recusa o `testserver`
            client.post("/api/sync")
            app.state.sync_manager.wait(timeout=120)
            done_before = 0
            if with_analysis:
                assert client.post(f"/api/analysis?limit={games}").status_code == 202
                time.sleep(4)  # a fila e a geração de puzzles já estão com os motores ocupados
                done_before = client.get("/api/analysis").json()["progress"]["games_done"]
            seq = [ask(client, opening_position(line), depth) for line in OPENINGS]
            odd = [(round(t, 1), body.get("status"), body.get("source"), body.get("code"), body.get("truncated")) for t, body in seq
                   if body.get("status") != "ready" or body.get("source") != "engine"]
            if odd:
                print(f"AVISO: {len(odd)} resposta(s) da parte A fora do esperado (tempo, status, origem, código, truncada): {odd}")
            nices = child_nice()
            burst_times: list[float] = []
            burst_start = time.monotonic()
            threads = [threading.Thread(target=lambda f=opening_position(line, 1): burst_times.append(ask(client, f, depth)[0]))
                       for line in OPENINGS]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            burst_total = time.monotonic() - burst_start
            before = client.get("/api/engine/status").json()
            again = [ask(client, opening_position(line), depth) for line in OPENINGS]
            after = client.get("/api/engine/status").json()
            analysis = client.get("/api/analysis").json()
            running_during = analysis["state"] == "running" if with_analysis else None
            done_after = analysis["progress"]["games_done"] if analysis["progress"] else 0
            print(f"\n== {label} ==")
            print(summary("A) 20 posições, uma de cada vez", [t for t, _ in seq]))
            print(f"B) 20 ao mesmo tempo: tudo pronto em {burst_total:.2f} s; " + summary("por pedido", burst_times))
            print(summary("C) as mesmas 20 de novo (cache)", [t for t, _ in again]) +
                  f"  | fontes: {sorted({b['source'] for _, b in again})}; "
                  f"buscas rodadas na repetição: {after['interactive']['searches_run'] - before['interactive']['searches_run']}")
            if with_analysis:
                print(f"fila de análise rodando durante a medida: {running_during}; "
                      f"partidas analisadas nesse tempo: {done_after - done_before}; nice dos motores: "
                      f"{sorted(nices.values())} (um item por processo Stockfish; cada item = nice de todas as threads dele)")
            if with_analysis:
                client.post("/api/analysis/stop")
                app.state.analysis_manager.wait(timeout=60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--depth", type=int, default=14)
    parser.add_argument("--games", type=int, default=100)
    parser.add_argument("--only", help="rótulo de uma configuração (parada, w1-nice10, w2-nice10, w2-nice0, w4-nice10, w4-nice0)")
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    configs = {
        "parada": (2, 10, False), "w1-nice10": (1, 10, True), "w2-nice10": (2, 10, True), "w2-nice0": (2, 0, True),
        "w4-nice10": (4, 10, True), "w4-nice0": (4, 0, True),
    }
    for name, (workers, nice, with_analysis) in configs.items():
        if args.only in (None, name):
            run(f"{name}: ANALYSIS_WORKERS={workers}, ENGINE_BATCH_NICE={nice}"
                + ("" if with_analysis else ", sem análise rodando"), args.games, workers, nice, args.depth, with_analysis)
