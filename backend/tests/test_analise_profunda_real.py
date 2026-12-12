import os
import signal
import threading
import time
from datetime import UTC, datetime

import chess
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.analise_profunda import DeepAnalysisService
from app.services.avaliacoes import EvalCache, NewLine
from app.services.classificador import Evaluation
from app.services.stockfish import StockfishEngine, StopFlag
from tests.motor_support import child_pids, make_session_factory, make_settings, nices_of, wait_until
from tests.test_stockfish_real import STOCKFISH_BIN

pytestmark = pytest.mark.skipif(STOCKFISH_BIN is None, reason="Stockfish não encontrado no ambiente")

KIWIPETE = "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"
ROOK_ENDING = "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1"
PAWN_ENDING = "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"


@pytest.fixture(autouse=True)
def no_leaked_processes():
    before = set(child_pids())
    yield
    wait_until(lambda: set(child_pids()) <= before, 10, f"sobrou processo Stockfish: {set(child_pids()) - before}")


@pytest.fixture
def real(tmp_path):
    services = []

    def build(**options):
        cache = EvalCache(make_session_factory(tmp_path), 1000, lambda: datetime(2026, 12, 12, tzinfo=UTC))
        opened = []

        def factory():
            engine = StockfishEngine(STOCKFISH_BIN, 12, hash_mb=16, nice=5)
            opened.append(engine)
            return engine

        options.setdefault("abandon_seconds", 1000)
        service = DeepAnalysisService(factory, cache, lambda: opened[0].name if opened else "Stockfish", **options)
        services.append(service)
        return service, cache, opened

    yield build
    for service in services:
        service.shutdown()


def test_real_nasce_com_nice_em_todas_as_threads(tmp_path):
    settings = make_settings(tmp_path, stockfish_path=STOCKFISH_BIN, engine_deep_nice=5, engine_deep_threads=2)
    before = set(child_pids())
    with TestClient(create_app(settings)) as client:
        job_id = client.post("/api/analysis/deep", json={"fen": KIWIPETE, "depth": 24}).json()["id"]
        wait_until(lambda: client.get(f"/api/analysis/deep/{job_id}").json()["depth"] >= 8, 30)
        processes = set(child_pids()) - before
        assert len(processes) == 1
        (pid,) = processes
        assert nices_of(pid) == {os.nice(0) + 5} and len(os.listdir(f"/proc/{pid}/task")) >= 2
        assert client.delete(f"/api/analysis/deep/{job_id}").status_code == 204


def test_real_iteracao_completa():
    engine = StockfishEngine(STOCKFISH_BIN, 12, hash_mb=64)
    published = []
    try:
        engine.deep_search(chess.Board(KIWIPETE), 40, 3, 7, StopFlag(), published.append)
    finally:
        engine.close()
    depths = [lines[0].depth for lines in published]
    assert depths and depths == sorted(set(depths)) and depths[-1] >= 10
    for lines in published:
        assert len(lines) == 3 and len({line.depth for line in lines}) == 1
        assert len({line.pv[0] for line in lines}) == 3


def test_real_menos_lances_que_multipv_tambem_publica():
    engine = StockfishEngine(STOCKFISH_BIN, 12, hash_mb=16)
    published = []
    try:
        engine.deep_search(chess.Board("7k/6Q1/8/8/8/8/8/K7 b - - 0 1"), 20, 5, 10, StopFlag(), published.append)
    finally:
        engine.close()
    assert published and published[-1][0].depth == 20 and len(published[-1]) == 1


def test_real_motor_mudo_e_morto(real):
    service, _, opened = real(kill_grace=1, reap_seconds=0.1)
    before = set(child_pids())
    view = service.request(KIWIPETE, 24)
    wait_until(lambda: service.get(view.id).depth >= 8, 30)
    (pid,) = set(child_pids()) - before
    os.kill(pid, signal.SIGSTOP)
    try:
        service.cancel(view.id)
        wait_until(lambda: pid not in child_pids(), 10, "o processo congelado não foi morto")
    finally:
        if pid in child_pids():
            os.kill(pid, signal.SIGKILL)
    after = service.request(PAWN_ENDING)
    wait_until(lambda: service.get(after.id).status == "done", 60)
    assert service.get(view.id).status == "cancelled" and len(opened) == 2


def test_real_cancelada_grava_e_nao_encolhe(real):
    service, cache, opened = real()
    view = service.request(ROOK_ENDING, 24)
    wait_until(lambda: service.get(view.id).depth >= 20, 90, "não chegou à profundidade 20")
    service.cancel(view.id)
    epd = chess.Board(ROOK_ENDING).epd()
    version = opened[0].name
    legal = chess.Board(ROOK_ENDING).legal_moves.count()
    wait_until(lambda: cache.lookup(epd, version, 20, 3, legal) is not None, 10, "a cancelada não gravou")
    stored = cache.lookup(epd, version, 20, 3, legal)
    assert stored.depth == service.get(view.id).depth and service.get(view.id).status == "cancelled"
    move = next(iter(chess.Board(ROOK_ENDING).legal_moves))
    assert cache.store(epd, version, stored.depth, [NewLine(Evaluation(cp=0), [move])]) is False
    again = service.request(ROOK_ENDING, 20)
    assert (again.status, again.source, len(again.lines)) == ("done", "cache", 3)


def test_real_desligar_nao_deixa_processo(real):
    service, _, _ = real()
    before = set(child_pids())
    view = service.request(KIWIPETE, 24)
    wait_until(lambda: service.get(view.id).depth >= 8, 30)
    started = time.monotonic()
    service.shutdown()
    assert time.monotonic() - started < 5 and set(child_pids()) <= before
    assert not [t for t in threading.enumerate() if t.name.startswith("analise-profunda") and t.is_alive()]
