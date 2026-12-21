"""Etapa 8 com o Stockfish de verdade: busca, parada, nice, queda por `kill -9`, processos e convivência.

Pulados se o Stockfish não está instalado (como test_stockfish_real.py).
"""

import os
import re
import shutil
import signal
import subprocess
import threading
import time
from datetime import UTC, datetime

import chess
import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.chesscom import ChessComClient
from app.services.motor_interativo import EngineFailed, Pending
from app.services.robo import ENGINE_ELO_FROM, MAX_LEVEL, choose_move
from app.services.stockfish import EngineCrashed, StockfishEngine, StopFlag
from tests.conftest import make_pgn, make_raw_game
from tests.motor_support import E4_FEN, MIDDLE_FEN, child_pids, make_service, nices_of, wait_until
from tests.test_stockfish_real import STOCKFISH_BIN

pytestmark = pytest.mark.skipif(STOCKFISH_BIN is None, reason="Stockfish não encontrado no ambiente")

STOCKFISH_PATH = STOCKFISH_BIN
QUIET_FEN = MIDDLE_FEN.replace("w KQkq - 4 4", "b KQkq - 0 1")  # mate das brancas já não está à vista


@pytest.fixture(autouse=True)
def no_leaked_processes():
    before = set(child_pids())
    yield
    wait_until(lambda: set(child_pids()) <= before, 10, f"sobrou processo Stockfish: {set(child_pids()) - before}")


def engine(**options) -> StockfishEngine:
    return StockfishEngine(STOCKFISH_PATH, 12, **options)


def test_search_acha_o_mate_em_um_e_devolve_linhas_ordenadas():
    sf = engine()
    try:
        lines = sf.search(chess.Board(MIDDLE_FEN), 10, 3, 20, StopFlag())
        assert [line.pv[0].uci() for line in lines][0] == "h5f7"  # Qxf7#
        assert lines[0].evaluation.mate == 1 and all(line.depth >= 10 for line in lines)
        assert len(lines) == 3 and len({line.pv[0] for line in lines}) == 3  # variantes distintas
    finally:
        sf.close()


def test_search_restrita_a_alguns_lances_so_olha_para_eles():
    sf = engine()
    try:
        moves = [chess.Move.from_uci("a2a3"), chess.Move.from_uci("h2h3")]
        lines = sf.search(chess.Board(), 10, 1, 20, StopFlag(), root_moves=moves)
        assert len(lines) == 1 and lines[0].pv[0] in moves
    finally:
        sf.close()


def test_stop_interrompe_a_busca_em_menos_de_um_segundo_e_nao_devolve_nada():
    sf = engine()
    try:
        stop = StopFlag()
        threading.Timer(0.5, stop.set).start()
        started = time.monotonic()
        assert sf.search(chess.Board(QUIET_FEN), 40, 3, 60, stop) is None  # profundidade 40: levaria horas
        assert time.monotonic() - started < 2
        assert sf.search(chess.Board(), 8, 1, 20, StopFlag())  # o motor continua utilizável
    finally:
        sf.close()


def test_trava_de_tempo_devolve_o_que_deu_para_calcular():
    sf = engine()
    try:
        lines = sf.search(chess.Board(QUIET_FEN), 40, 1, 0.5, StopFlag())
        assert lines and 1 <= lines[0].depth < 40
    finally:
        sf.close()


def test_nice_vale_para_as_threads_de_busca_tambem_com_varias_threads():
    background = engine(nice=10, threads=2)
    try:
        background.search(chess.Board(QUIET_FEN), 12, 1, 5, StopFlag())  # a busca roda nas threads de trabalho
        assert len(nices_of(background._pid())) == 1 and nices_of(background._pid()) == {10}
    finally:
        background.close()


def test_nice_sem_o_programa_nice_baixa_cada_thread_pelo_proc(monkeypatch):
    real_which = shutil.which
    monkeypatch.setattr("app.services.stockfish.shutil.which", lambda name: None if name == "nice" else real_which(name))
    background = engine(nice=10, threads=2)
    try:
        assert nices_of(background._pid()) == {10}  # as threads que já existem ao abrir
        background.search(chess.Board(QUIET_FEN), 12, 1, 5, StopFlag())
        assert nices_of(background._pid()) == {10}  # e as que aparecem na busca
    finally:
        background.close()


def test_plano_b_do_nice_alcanca_as_threads_que_ja_existem_antes_dele():
    sf = engine(threads=2)  # nice 0: abre normal
    try:
        sf.search(chess.Board(QUIET_FEN), 12, 1, 5, StopFlag())  # a busca cria as threads de trabalho
        assert len(os.listdir(f"/proc/{sf._pid()}/task")) > 1 and nices_of(sf._pid()) == {0}
        sf._nice_every_thread(10)  # setpriority só no pid deixaria {0, 10}
        assert nices_of(sf._pid()) == {10}
    finally:
        sf.close()


def test_nice_e_aplicado_so_quando_pedido():
    background, interactive = engine(nice=10), engine()
    try:
        assert nices_of(background._pid()) == {10}  # TODAS as threads, inclusive a de busca
        assert nices_of(interactive._pid()) == {0}
    finally:
        background.close()
        interactive.close()


def test_kill_derruba_a_busca_com_engine_crashed():
    sf = engine()
    try:
        threading.Timer(0.3, sf.kill).start()
        with pytest.raises(EngineCrashed):  # (posição sem mate à vista: a busca profunda ainda roda aos 0,3 s)
            sf.search(chess.Board(QUIET_FEN), 40, 1, 60, StopFlag())
    finally:
        sf.close()


def build_real_service(tmp_path, **options):
    from app.services.avaliacoes import EvalCache
    from app.services.motor_interativo import EngineService
    from tests.motor_support import FIXED_NOW, make_session_factory

    cache = EvalCache(make_session_factory(tmp_path), 1000, lambda: FIXED_NOW)
    return EngineService(lambda: engine(), cache, **options), cache


def test_motor_morto_por_kill_9_no_meio_da_busca_e_refeito_sozinho(tmp_path):
    service, cache = build_real_service(tmp_path)
    try:
        pending = service.evaluate(QUIET_FEN, 30, 1, wait=0, ttl=None)
        assert isinstance(pending, Pending)
        wait_until(lambda: service.status(probe=False).engines_running == 1, 10)  # aberto e configurado
        time.sleep(0.3)  # a busca profunda já começou
        os.kill(child_pids()[0], signal.SIGKILL)  # o processo some no meio da busca
        wait_until(lambda: service.status(probe=False).restarts >= 1, 10, "a queda não foi notada")
        service.cancel(pending.key)  # a busca refeita (profundidade 30) não interessa
        wait_until(lambda: service.status(probe=False).busy == 0, 10)
        assert service.evaluate(E4_FEN, 10, 1, wait=20).source == "engine"  # e o serviço segue funcionando
        assert service.status(probe=False).restarts == 1
    finally:
        service.shutdown()
    assert child_pids() == []


def test_idle_e_shutdown_nao_deixam_processo_vivo(tmp_path):
    service, _ = build_real_service(tmp_path, idle_seconds=0.3)
    try:
        service.evaluate(E4_FEN, 10, 1, wait=20)
        assert len(child_pids()) == 1
        wait_until(lambda: child_pids() == [], 10, "o motor não fechou por ociosidade")
        service.evaluate(E4_FEN, 11, 1, wait=20)  # reabre
        assert len(child_pids()) == 1
    finally:
        service.shutdown()
    assert child_pids() == []


def test_shutdown_com_busca_profunda_em_andamento_fecha_tudo_depressa(tmp_path):
    service, _ = build_real_service(tmp_path)
    service.evaluate(QUIET_FEN, 30, 3, wait=0, ttl=None)
    wait_until(lambda: service.status(probe=False).busy == 1, 10)
    started = time.monotonic()
    service.shutdown()
    assert time.monotonic() - started < 5 and child_pids() == []
    with pytest.raises(EngineFailed):
        service.evaluate(E4_FEN, 10)


def test_pelo_app_primeira_vez_roda_o_motor_e_a_segunda_vem_do_cache(tmp_path):
    app = create_app(Settings(username=None, database_url=f"sqlite:///{tmp_path / 'real.db'}"))
    with TestClient(app) as client:
        first = client.get("/api/engine/eval", params={"fen": E4_FEN, "depth": 12, "multipv": 3, "wait_ms": 5000}).json()
        assert first["status"] == "ready" and first["source"] == "engine" and first["engine"].startswith("Stockfish")
        assert len(first["lines"]) == 3 and first["lines"][0]["pv"][0]["san"] == first["lines"][0]["move"]["san"]
        started = time.monotonic()
        second = client.get("/api/engine/eval", params={"fen": E4_FEN, "depth": 12, "multipv": 3}).json()
        assert second["source"] == "cache" and second["lines"] == first["lines"] and time.monotonic() - started < 0.5
        status = client.get("/api/engine/status").json()
        assert status["interactive"]["searches_run"] == 1 and status["cache"]["hits"] == 1
        assert len(child_pids()) == 1
    assert child_pids() == []  # o lifespan fechou o motor interativo


# --- convivência dos três consumidores de motor, com Stockfish de verdade ---


def games_app(tmp_path, count: int, **settings):
    base = int(datetime(2026, 12, 1, 12, 0, tzinfo=UTC).timestamp())
    games = [
        make_raw_game(uuid=f"real-{i}", end_time=base + i, pgn=make_pgn(moves="1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7# 1-0"))
        for i in range(count)
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/archives"):
            return httpx.Response(200, json={"archives": ["https://api.chess.com/pub/player/alice/games/2026/12"]})
        if request.url.path.endswith("/2026/12"):
            return httpx.Response(200, json={"games": games})
        return httpx.Response(404)

    return create_app(
        Settings(
            username="alice", database_url=f"sqlite:///{tmp_path / 'conv.db'}", analysis_depth=8, analysis_workers=2,
            puzzle_depth=8, puzzle_verify_depth=10, **settings,
        ),
        client_factory=lambda: ChessComClient(transport=httpx.MockTransport(handler), sleep=lambda _: None),
        clock=lambda: datetime(2026, 12, 8, 12, 0, tzinfo=UTC),
    )


def test_fila_puzzles_e_interativo_juntos_sem_travar_sem_vazar_e_com_nice(tmp_path):
    app = games_app(tmp_path, 24)
    errors, ready, seen_children, nices = [], [], set(), {}
    with TestClient(app) as client:
        client.post("/api/sync")
        assert app.state.sync_manager.wait(timeout=120), "a sincronização não terminou"
        assert client.post("/api/analysis?limit=24").status_code == 202

        def ask(i: int) -> None:
            board = chess.Board()
            for _ in range(i % 12):  # posições diferentes: jogadas legais determinísticas
                board.push(sorted(board.legal_moves, key=lambda m: m.uci())[i % 3])
                if board.is_game_over():
                    break
            give_up = time.monotonic() + 90
            while True:  # como o front: repete a mesma chamada enquanto vier `pending` (a máquina pode estar carregada)
                response = client.get("/api/engine/eval", params={"fen": board.fen(), "depth": 10, "multipv": 2, "wait_ms": 2000})
                if response.status_code != 200 or response.json()["status"] == "ready" or time.monotonic() > give_up:
                    break
            if response.status_code != 200:
                errors.append(response.text)
            else:
                ready.append(response.json()["status"])

        threads = [threading.Thread(target=ask, args=(i,)) for i in range(16)]
        for thread in threads:
            thread.start()
        deadline = time.monotonic() + 150
        while any(thread.is_alive() for thread in threads) or app.state.analysis_manager.state() == "running":
            for pid in child_pids():
                seen_children.add(pid)
                try:
                    nices[pid] = nices_of(pid)
                except OSError:
                    pass
            assert len(child_pids()) <= 4, "mais motores que 2 (fila) + 1 (puzzles) + 1 (interativo)"
            assert time.monotonic() < deadline, "convivência travou"
            time.sleep(0.05)
        for thread in threads:
            thread.join()
        assert app.state.analysis_manager.wait(timeout=120), "a análise não terminou"
        assert app.state.puzzle_manager.wait(timeout=120), "a geração de puzzles não terminou"
        analysis = client.get("/api/analysis").json()
        assert analysis["progress"] == {"games_total": 24, "games_done": 24, "games_failed": 0}, analysis
        assert errors == [] and ready.count("ready") == 16
        assert all(found in ({10}, {0}) for found in nices.values()), nices  # nunca um motor com threads em prioridades mistas
        assert {10} in nices.values()  # os de fundo a 10; o interativo a 0
        status = client.get("/api/engine/status").json()
        assert status["interactive"]["last_error"] is None and status["interactive"]["restarts"] == 0
    assert child_pids() == []  # nenhum processo vazou


def test_nome_do_motor_tem_forma_de_versao_e_o_servico_mostra_o_mesmo(tmp_path):
    sf = engine()
    try:
        name = sf.name
        assert re.fullmatch(r"Stockfish (\d+(\.\d+)?|dev-.+)", name)
        major = os.environ.get("GOLDFISH_STOCKFISH_MAJOR")
        if major:
            assert name == f"Stockfish {major}"
        lines = sf.search(chess.Board(), 8, 1, 20, StopFlag())
        assert lines[0].pv[0] in chess.Board().legal_moves
    finally:
        sf.close()
    service, _, _ = make_service(tmp_path, engine, probe=False)
    try:
        assert service.version() == service.status().version == name
    finally:
        service.shutdown(timeout=5)


def test_faixa_do_elo_do_motor_cobre_a_do_robo_e_os_dois_extremos_jogam():
    sf = engine()
    try:
        option = sf._engine.options["UCI_Elo"]
        assert option.min <= ENGINE_ELO_FROM and option.max >= MAX_LEVEL
        board = chess.Board()
        for level in (ENGINE_ELO_FROM, MAX_LEVEL):
            assert choose_move(sf, board, level, 1) in board.legal_moves
    finally:
        sf.close()


def test_bench_do_stockfish_19_confere_com_o_numero_de_nos_de_referencia():
    sf = engine()
    name = sf.name
    sf.close()
    if name != "Stockfish 19":
        pytest.skip("o número de referência é do Stockfish 19")
    result = subprocess.run(
        [STOCKFISH_PATH, "bench", "128", "1", "13"], capture_output=True, text=True, timeout=600, check=True
    )
    assert re.search(r"Nodes searched\s*:\s*2769412\b", result.stdout + result.stderr)


def test_reserva_real_abre_quando_o_principal_nao_existe_e_busca_normalmente(tmp_path):
    direct = engine()
    expected = direct.name
    direct.close()
    sf = StockfishEngine(str(tmp_path / "nao_existe"), 12, fallback_path=STOCKFISH_PATH)
    try:
        assert sf.name == expected
        lines = sf.search(chess.Board(), 8, 1, 20, StopFlag())
        assert lines[0].pv[0] in chess.Board().legal_moves
    finally:
        sf.close()
