import logging

import chess
import pytest
from fastapi.testclient import TestClient

import app.main as main_module
from app.config import Settings, load_settings
from app.main import create_app
from app.services.stockfish import CPU_MESSAGE, EngineCrashed, EngineNotFound, StockfishEngine
from tests import uci_falso
from tests.motor_support import MIDDLE_FEN, make_settings

PRINCIPAL = "Stockfish 19"
RESERVA = "Stockfish 16"


def principal_e_reserva(tmp_path, principal_mode=uci_falso.BOM):
    principal, principal_file = uci_falso.install(tmp_path / "principal", principal_mode, engine=PRINCIPAL)
    reserva, reserva_file = uci_falso.install(tmp_path / "reserva", engine=RESERVA)
    return principal, principal_file, reserva, reserva_file


def test_a_reserva_vem_do_env_e_vazia_vale_nada(tmp_path, monkeypatch):
    monkeypatch.delenv("STOCKFISH_PATH", raising=False)
    monkeypatch.delenv("STOCKFISH_FALLBACK_PATH", raising=False)
    env = tmp_path / ".env"
    env.write_text("STOCKFISH_PATH=/opt/sf19/stockfish\nSTOCKFISH_FALLBACK_PATH=  /usr/games/stockfish  \n")
    settings = load_settings(env)
    assert (settings.stockfish_path, settings.stockfish_fallback_path) == ("/opt/sf19/stockfish", "/usr/games/stockfish")
    env.write_text("STOCKFISH_FALLBACK_PATH=\n")
    assert load_settings(env).stockfish_fallback_path is None
    env.write_text("")
    assert load_settings(env).stockfish_fallback_path is None


def test_as_cinco_fabricas_abrem_o_mesmo_binario_com_a_mesma_reserva(tmp_path, monkeypatch):
    opened = []

    class Gravador:
        def __init__(self, path, depth, **options):
            opened.append((path, options.get("fallback_path")))

    monkeypatch.setattr(main_module, "StockfishEngine", Gravador)
    app = create_app(
        make_settings(tmp_path, stockfish_path="/opt/principal", stockfish_fallback_path="/opt/reserva")
    )
    state = app.state
    factories = [
        state.analysis_manager._engine_factory,
        state.puzzle_manager._engine_factory,
        state.engine_service._engine_factory,
        state.deep_service._engine_factory,
        state.bot_service._engine_factory,
    ]
    for factory in factories:
        factory()
    assert opened == [("/opt/principal", "/opt/reserva")] * 5


def test_principal_ausente_abre_a_reserva_e_avisa_sem_caminho_nem_posicao(tmp_path, caplog):
    _, _, reserva, reserva_file = principal_e_reserva(tmp_path)
    missing = str(tmp_path / "nao_existe" / "stockfish")
    with caplog.at_level(logging.WARNING):
        engine = StockfishEngine(missing, 8, fallback_path=reserva)
    try:
        assert engine.name == RESERVA
        assert engine.evaluate(chess.Board()).best_move == chess.Move.from_uci("e2e4")
    finally:
        engine.close()
    assert uci_falso.starts(reserva_file) == 1
    warnings = [record.getMessage() for record in caplog.records if record.levelno == logging.WARNING]
    assert any("usando a reserva" in message for message in warnings)
    assert not any(str(tmp_path) in message or "nao_existe" in message for message in warnings)


def test_principal_sem_permissao_de_execucao_abre_a_reserva(tmp_path):
    _, _, reserva, _ = principal_e_reserva(tmp_path)
    plain = tmp_path / "sem_permissao"
    plain.write_text("nada")
    engine = StockfishEngine(str(plain), 8, fallback_path=reserva)
    try:
        assert engine.name == RESERVA
    finally:
        engine.close()


def test_principal_que_a_cpu_nao_roda_abre_a_reserva(tmp_path):
    principal, principal_file, reserva, reserva_file = principal_e_reserva(tmp_path, uci_falso.SIGILL)
    engine = StockfishEngine(principal, 8, fallback_path=reserva)
    try:
        assert engine.name == RESERVA
    finally:
        engine.close()
    assert (uci_falso.starts(principal_file), uci_falso.starts(reserva_file)) == (1, 1)


def test_principal_que_abre_nunca_chama_a_reserva(tmp_path):
    principal, principal_file, reserva, reserva_file = principal_e_reserva(tmp_path)
    engine = StockfishEngine(principal, 8, fallback_path=reserva)
    try:
        assert engine.name == PRINCIPAL
    finally:
        engine.close()
    assert (uci_falso.starts(principal_file), uci_falso.starts(reserva_file)) == (1, 0)


def test_sem_reserva_a_falha_do_principal_sobe_como_antes(tmp_path):
    with pytest.raises(EngineNotFound):
        StockfishEngine(str(tmp_path / "nao_existe"), 8)


def test_reserva_igual_ao_principal_nao_tenta_duas_vezes(tmp_path):
    principal, principal_file, _, _ = principal_e_reserva(tmp_path, uci_falso.SIGILL)
    with pytest.raises(EngineNotFound):
        StockfishEngine(principal, 8, fallback_path=principal)
    assert uci_falso.starts(principal_file) == 1


def test_principal_e_reserva_falhando_levanta_o_erro_do_principal_nas_duas_ordens(tmp_path, caplog):
    cpu, _ = uci_falso.install(tmp_path / "cpu", uci_falso.SIGILL)
    missing = str(tmp_path / "ausente")
    with caplog.at_level(logging.WARNING):
        with pytest.raises(EngineNotFound) as principal_cpu:
            StockfishEngine(cpu, 8, fallback_path=missing)
        with pytest.raises(EngineNotFound) as principal_ausente:
            StockfishEngine(missing, 8, fallback_path=cpu)
    assert str(principal_cpu.value) == CPU_MESSAGE
    assert str(principal_ausente.value) != CPU_MESSAGE and "FileNotFoundError" in str(principal_ausente.value)
    assert str(tmp_path) not in caplog.text


def test_motor_do_principal_que_morre_numa_busca_nao_troca_para_a_reserva(tmp_path):
    principal, principal_file, reserva, reserva_file = principal_e_reserva(tmp_path, uci_falso.MORRE_NO_POSITION)
    engine = StockfishEngine(principal, 8, fallback_path=reserva)
    try:
        with pytest.raises(EngineCrashed):
            engine.evaluate(chess.Board(MIDDLE_FEN))
        assert engine.name == PRINCIPAL
    finally:
        engine.close()
    assert (uci_falso.starts(principal_file), uci_falso.starts(reserva_file)) == (1, 0)


def test_cpu_incompativel_vira_mensagem_clara_sem_caminho(tmp_path):
    principal, _, _, _ = principal_e_reserva(tmp_path, uci_falso.SIGILL)
    with pytest.raises(EngineNotFound) as caught:
        StockfishEngine(principal, 8)
    assert str(caught.value) == CPU_MESSAGE
    assert "CPU" in CPU_MESSAGE and "universal" in CPU_MESSAGE
    assert str(tmp_path) not in str(caught.value)


def test_binario_ausente_continua_com_o_texto_de_antes(tmp_path):
    with pytest.raises(EngineNotFound) as caught:
        StockfishEngine(str(tmp_path / "nao_existe"), 8)
    assert CPU_MESSAGE not in str(caught.value)


def test_app_com_cpu_incompativel_responde_503_engine_not_found_e_loga_a_mensagem(tmp_path, caplog):
    principal, _, _, _ = principal_e_reserva(tmp_path, uci_falso.SIGILL)
    app = create_app(make_settings(tmp_path, stockfish_path=principal))
    with caplog.at_level(logging.WARNING), TestClient(app) as client:
        response = client.get("/api/engine/eval", params={"fen": MIDDLE_FEN})
        client.get("/api/engine/status")
    assert response.status_code == 503 and response.json()["error"]["code"] == "engine_not_found"
    assert CPU_MESSAGE in caplog.text
    assert str(tmp_path) not in response.text


def test_app_com_a_reserva_em_uso_mostra_a_versao_dela_e_nenhum_caminho(tmp_path):
    principal, _, reserva, _ = principal_e_reserva(tmp_path, uci_falso.SIGILL)
    app = create_app(make_settings(tmp_path, stockfish_path=principal, stockfish_fallback_path=reserva))
    with TestClient(app) as client:
        body = client.get("/api/settings").json()
        status = client.get("/api/engine/status").json()
    assert body["engine"]["version"] == RESERVA == status["interactive"]["version"]
    assert str(tmp_path) not in str(body)


@pytest.mark.parametrize("nice", [0, 10])
def test_nenhuma_mensagem_nem_log_de_abertura_traz_o_caminho_do_binario(tmp_path, caplog, nice):
    missing = str(tmp_path / "pasta_pessoal" / "stockfish")
    plain = tmp_path / "sem_permissao"
    plain.write_text("nada")
    cpu, _ = uci_falso.install(tmp_path / "cpu", uci_falso.SIGILL)
    texts = []
    with caplog.at_level(logging.DEBUG):
        for path in (missing, str(plain), cpu, str(tmp_path)):
            with pytest.raises(EngineNotFound) as caught:
                StockfishEngine(path, 8, nice=nice, fallback_path=missing)
            texts.append(str(caught.value))
    assert str(tmp_path) not in " ".join(texts) + caplog.text
    assert "PermissionError" in texts[1]


def test_app_com_binario_ausente_loga_o_motivo_sem_caminho_na_analise_e_no_interativo(tmp_path, caplog):
    missing = str(tmp_path / "pasta_pessoal" / "stockfish")
    app = create_app(Settings(username="alice", database_url=f"sqlite:///{tmp_path / 'app.db'}", stockfish_path=missing))
    with caplog.at_level(logging.DEBUG), TestClient(app) as client:
        assert client.post("/api/analysis").status_code == 503
        assert client.get("/api/engine/eval", params={"fen": MIDDLE_FEN}).status_code == 503
    assert "Stockfish não encontrado" in caplog.text
    assert str(tmp_path) not in caplog.text
