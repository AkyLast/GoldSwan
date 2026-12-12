"""Mede o aceite da etapa 10 com Stockfish de verdade: quanto o usuário espera na árvore de aberturas.

Banco SINTÉTICO em /tmp (nunca o do usuário), partidas de lances aleatórios (com semente), sem rede.
Para cada configuração, 12 posições de abertura NOVAS (fora do cache), uma de cada vez, como o front:
  1. abre a posição (GET /position, que já enfileira a avaliação) e repete GET /position/evals com os filhos
     (os 8 primeiros lances legais em ordem de UCI, ou --children) até `complete`;
  (entre as repetições espera `retry_after_ms`, 500 ms, como o front; `--poll-ms 0` dá o tempo do motor sozinho)
  2. anota o tempo até a POSIÇÃO ficar pronta (barra e melhores lances) e até TUDO ficar pronto (todas as perdas).
Configurações: parada (sem análise), com a análise em 2 e em 4 motores (nice 10) e o controle com os filhos em
profundidade 14 (a conta que o contrato recusou: mais lenta).

Uso (na pasta backend/):  .venv/bin/python scripts/medir_arvore.py [--children 8] [--games 100] [--only RÓTULO]
"""

import argparse
import logging
import statistics
import tempfile
import time
from pathlib import Path

import chess
from fastapi.testclient import TestClient

from medir_motor_interativo import OPENINGS, build_app, pct  # noqa: E402  (mesma pasta; também põe backend/ no path)

from app.services.regras_avaliacao import TreeEvalRules  # noqa: E402


def line_of(san_line: str) -> tuple[str, str]:
    """(line em UCI separado por vírgula, cor de quem joga depois dela). O usuário joga de quem está na vez."""
    board, ucis = chess.Board(), []
    for san in san_line.split():
        move = board.parse_san(san)
        ucis.append(move.uci())
        board.push(move)
    return ",".join(ucis), "white" if board.turn == chess.WHITE else "black"


def children_of(line: str, count: int) -> str:
    board = chess.Board()
    for uci in filter(None, line.split(",")):
        board.push_uci(uci)
    return ",".join(sorted(move.uci() for move in board.legal_moves)[:count])


def open_position(
    client: TestClient, line: str, color: str, moves: str, poll_ms: int, limit: float = 180
) -> tuple[float, float, int]:
    """O que o front faz. Devolve (segundos até a posição pronta, segundos até complete, número de chamadas)."""
    started = time.monotonic()
    client.get("/api/openings/position", params={"color": color, "line": line})
    position_ready = None
    calls = 0
    while time.monotonic() - started < limit:
        calls += 1
        body = client.get(
            "/api/openings/position/evals",
            params={"color": color, "line": line, "moves": moves, "wait_ms": 1000},
        ).json()
        now = time.monotonic() - started
        if position_ready is None and body["position"]["status"] == "ready":
            position_ready = now
        if body["complete"]:
            return position_ready or now, now, calls
        time.sleep(poll_ms / 1000)  # os filhos nunca são esperados no servidor: o front repete a cada retry_after_ms
    return position_ready or limit, limit, calls


def run(
    label: str, games: int, workers: int, nice: int, children: int, child_depth: int, with_analysis: bool, poll_ms: int
) -> None:
    with tempfile.TemporaryDirectory(prefix="goldfish-medir-") as folder:
        app = build_app(
            Path(folder) / "medida.db", games, workers, nice, 12,
            tree_eval=TreeEvalRules(14, child_depth, 3, 0.5, 2.0),
        )
        with TestClient(app, base_url="http://127.0.0.1:8000") as client:  # Host local: app/security.py recusa o `testserver`
            client.post("/api/sync")
            app.state.sync_manager.wait(timeout=120)
            if with_analysis:
                assert client.post(f"/api/analysis?limit={games}").status_code == 202
                time.sleep(4)  # a fila e a geração de puzzles já estão com os motores ocupados
            rows = []
            for san_line in OPENINGS[:12]:
                line, color = line_of(san_line)
                rows.append(open_position(client, line, color, children_of(line, children), poll_ms))
            status = client.get("/api/engine/status").json()["interactive"]
            running = client.get("/api/analysis").json()["state"] == "running" if with_analysis else None
            position, everything, calls = ([r[i] for r in rows] for i in range(3))
            print(f"\n== {label} (filhos: {children}, profundidade dos filhos: {child_depth}) ==")
            for name, values in (("posição pronta", position), ("tudo pronto", everything)):
                print(f"{name}: mediana {statistics.median(values):.2f} s  p95 {pct(values, 0.95):.2f} s  máx {max(values):.2f} s")
            print(f"chamadas de polling por posição: mediana {statistics.median(calls):.0f}; buscas rodadas: {status['searches_run']}"
                  + (f"; fila de análise rodando durante a medida: {running}" if with_analysis else ""))
            if with_analysis:
                client.post("/api/analysis/stop")
                app.state.analysis_manager.wait(timeout=60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--children", type=int, default=8)
    parser.add_argument("--games", type=int, default=100)
    parser.add_argument("--poll-ms", type=int, default=500, help="pausa entre as repetições (o front usa retry_after_ms = 500; 0 = limite inferior, o tempo do motor)")
    parser.add_argument("--only", help="rótulo: parada, w2-nice10, w4-nice10 ou controle-d14")
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    configs = {
        "parada": (2, 10, args.children, 12, False),
        "w2-nice10": (2, 10, args.children, 12, True),
        "w4-nice10": (4, 10, args.children, 12, True),
        "controle-d14": (2, 10, args.children, 14, False),
    }
    for name, (workers, nice, children, child_depth, with_analysis) in configs.items():
        if args.only in (None, name):
            run(name, args.games, workers, nice, children, child_depth, with_analysis, args.poll_ms)
