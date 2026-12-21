import logging
import threading
import time

import chess
import chess.engine
import pytest
from fastapi.testclient import TestClient

import app.main as main_module
from app.config import Settings
from app.logging_setup import FEN_PATTERN, configure_logging
from app.main import create_app
from app.services.stockfish import EngineCrashed, EngineNotFound, StockfishEngine, StopFlag
from tests import uci_falso
from tests.motor_support import MIDDLE_FEN, nices_of, wait_until
from tests.test_completar import build, wait_idle
from tests.test_versao_do_motor_na_analise import NewEngine, RecordingEngine, seed_quick


@pytest.fixture(autouse=True)
def fresh_engine():
    RecordingEngine.reset()


def child_alive(pid):
    try:
        return open(f"/proc/{pid}/stat").read().split(")")[-1].split()[0] != "Z"
    except OSError:
        return False


def test_reserva_nasce_com_o_mesmo_nice_do_principal(tmp_path):
    reserva, _ = uci_falso.install(tmp_path / "reserva")
    engine = StockfishEngine(str(tmp_path / "ausente"), 8, nice=10, fallback_path=reserva)
    try:
        assert nices_of(engine._pid()) == {10}
    finally:
        engine.close()


def test_reserva_recebe_threads_e_hash_pedidos(tmp_path):
    reserva, reserva_file = uci_falso.install(tmp_path / "reserva")
    engine = StockfishEngine(str(tmp_path / "ausente"), 8, threads=3, hash_mb=32, fallback_path=reserva)
    try:
        engine.evaluate(chess.Board())
    finally:
        engine.close()
    received = uci_falso.options_received(reserva_file)
    assert "setoption name Threads value 3" in received and "setoption name Hash value 32" in received


@pytest.fixture
def short_handshake(monkeypatch):
    original = chess.engine.SimpleEngine.popen_uci
    monkeypatch.setattr(
        chess.engine.SimpleEngine, "popen_uci", lambda command, **options: original(command, timeout=0.5, **options)
    )


def test_motor_mudo_no_uci_estoura_o_tempo_e_a_reserva_assume(tmp_path, short_handshake):
    principal, _ = uci_falso.install(tmp_path / "principal", uci_falso.MUDO_NO_UCI)
    reserva, _ = uci_falso.install(tmp_path / "reserva", engine="Stockfish 16")
    started = time.monotonic()
    engine = StockfishEngine(principal, 8, fallback_path=reserva)
    try:
        assert engine.name == "Stockfish 16" and time.monotonic() - started < 8
    finally:
        engine.close()


def test_motor_mudo_no_uci_sem_reserva_vira_engine_not_found_sem_processo_vivo(tmp_path, short_handshake):
    principal, principal_file = uci_falso.install(tmp_path / "principal", uci_falso.MUDO_NO_UCI)
    with pytest.raises(EngineNotFound):
        StockfishEngine(principal, 8)
    assert uci_falso.starts(principal_file) == 1


def test_falha_no_configure_fecha_o_processo_e_vira_engine_not_found(tmp_path, monkeypatch):
    principal, _ = uci_falso.install(tmp_path / "principal")
    closed = []
    original_close = StockfishEngine.close
    monkeypatch.setattr(StockfishEngine, "close", lambda self: (closed.append(self._pid()), original_close(self)))

    def broken(self, options):
        raise chess.engine.EngineError("opção recusada")

    monkeypatch.setattr(chess.engine.SimpleEngine, "configure", broken)
    with pytest.raises(EngineNotFound):
        StockfishEngine(principal, 8)
    assert len(closed) == 1
    wait_until(lambda: not child_alive(closed[0]), 5, "o processo ficou vivo")


@pytest.fixture
def hide_fen():
    configure_logging()


def test_texto_de_erro_com_fen_passa_pelo_filtro_tambem_no_robo_e_na_busca_profunda(tmp_path, monkeypatch, hide_fen):
    binary, _ = uci_falso.install(tmp_path / "bin")
    engine = StockfishEngine(binary, 8)

    def refuses(*_args, **_kwargs):
        raise chess.engine.EngineError(f"engine says no to {MIDDLE_FEN}")

    monkeypatch.setattr(engine._engine, "play", refuses)
    monkeypatch.setattr(engine._engine, "analysis", refuses)
    try:
        for call in (
            lambda: engine.play_limited(chess.Board(), 1500, 0.1),
            lambda: engine.deep_search(chess.Board(), 8, 1, 1.0, StopFlag(), lambda lines: None),
            lambda: engine.search(chess.Board(), 8, 1, 1.0, StopFlag()),
        ):
            with pytest.raises(EngineCrashed) as caught:
                call()
            assert FEN_PATTERN.search(str(caught.value)) is None and "engine says no" in str(caught.value)
    finally:
        engine.close()


def test_fabricas_pedem_cada_uma_a_profundidade_e_as_threads_certas(tmp_path, monkeypatch):
    opened = []

    class Gravador:
        def __init__(self, path, depth, **options):
            opened.append((depth, options.get("threads", 1)))

    monkeypatch.setattr(main_module, "StockfishEngine", Gravador)
    settings = Settings(
        username=None, database_url=f"sqlite:///{tmp_path / 'f.db'}", analysis_depth=11, puzzle_depth=13,
        puzzle_verify_depth=15, engine_interactive_threads=2, engine_deep_threads=3,
    )
    state = create_app(settings).state
    for factory in (
        state.analysis_manager._engine_factory, state.puzzle_manager._engine_factory,
        state.engine_service._engine_factory, state.deep_service._engine_factory, state.bot_service._engine_factory,
    ):
        factory()
    assert opened == [(11, 1), (13, 1), (11, 2), (11, 3), (11, 1)]


def test_a_partida_refeita_por_outra_versao_deixa_de_aparecer_como_complemento_enquanto_roda(tmp_path):
    app = build(tmp_path, engine_factory=NewEngine)
    game_id = seed_quick(app, "velha", "Stockfish 16", 3)
    RecordingEngine.eval_gate = threading.Event()
    with TestClient(app) as client:
        client.post("/api/analysis/complete")
        assert RecordingEngine.eval_entered.wait(30)
        work = app.state.analysis_manager.work_of(game_id)
        RecordingEngine.eval_gate.set()
        wait_idle(app)
    assert work is not None and work.completing is False


def missing_app(tmp_path):
    missing = str(tmp_path / "pasta_pessoal" / "stockfish")
    return create_app(Settings(username="alice", database_url=f"sqlite:///{tmp_path / 'ausente.db'}", stockfish_path=missing))


def test_leitura_do_status_com_binario_ausente_loga_o_motivo_sem_caminho(tmp_path, caplog):
    with caplog.at_level(logging.WARNING), TestClient(missing_app(tmp_path)) as client:
        client.get("/api/engine/status")
    assert "Stockfish não encontrado" in caplog.text and str(tmp_path) not in caplog.text


def test_busca_com_binario_ausente_loga_o_motivo_sem_caminho(tmp_path, caplog):
    app = missing_app(tmp_path)
    app.state.engine_service._version = "Stockfish 19"
    with caplog.at_level(logging.WARNING), TestClient(app) as client:
        assert client.get("/api/engine/eval", params={"fen": MIDDLE_FEN}).status_code == 503
    assert "Stockfish não encontrado" in caplog.text and str(tmp_path) not in caplog.text
