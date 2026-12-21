"""Etapa 8: GET /api/engine/status e GET /api/engine/eval (contrato: docs/API.md, "Etapa 8")."""

import time

import chess
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.motor_support import (
    E4_EPD, E4_FEN, MATE_FEN, STALEMATE_FEN, FakeEngines, make_settings, wait_until,
)


@pytest.fixture
def api(tmp_path):
    """(cliente, motores falsos). O usuário do Chess.com NÃO está configurado: as rotas não dependem dele."""
    engines = FakeEngines()
    app = create_app(make_settings(tmp_path), interactive_engine_factory=engines)
    with TestClient(app) as client:
        # Ao subir, a geração de puzzles roda um instante em segundo plano: espera acabar para o status ser estável.
        wait_until(lambda: app.state.puzzle_manager.state() == "idle" and app.state.analysis_manager.state() == "idle")
        yield client, engines


def get_eval(client, fen=E4_FEN, **params):
    return client.get("/api/engine/eval", params={"fen": fen, **params})


def test_status_com_o_motor_parado(api):
    client, engines = api
    response = client.get("/api/engine/status")
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["interactive"] == {
        "available": True, "version": "FakeSF 1.0", "state": "idle", "workers": 1, "engines_running": 0, "busy": 0,
        "queued": 0, "queue_limit": 32, "threads": 1, "hash_mb": 128, "time_limit": 30, "searches_run": 0,
        "restarts": 0, "last_error": None,
    }
    assert body["cache"] == {"rows": 0, "max_rows": 200000, "hits": 0, "misses": 0}
    assert body["batch"] == {"analysis": "idle", "analysis_workers": 2, "puzzle_generation": "idle", "nice": 10}
    assert isinstance(body["cpu_count"], int) and body["cpu_count"] >= 1
    assert engines.calls == []  # perguntar o estado nunca busca


def test_eval_pronto_traz_o_formato_do_contrato(api):
    client, engines = api
    response = get_eval(client, depth=14, multipv=3)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    body = response.json()
    assert {k: body[k] for k in (
        "status", "fen", "epd", "turn", "requested_depth", "requested_multipv", "depth", "truncated", "source",
        "engine", "terminal")} == {
        "status": "ready", "fen": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1", "epd": E4_EPD,
        "turn": "black", "requested_depth": 14, "requested_multipv": 3, "depth": 14, "truncated": False,
        "source": "engine", "engine": "FakeSF 1.0", "terminal": None,
    }
    assert [line["rank"] for line in body["lines"]] == [1, 2, 3]
    first = body["lines"][0]
    assert set(first) == {"rank", "depth", "eval", "white_win_chance", "move", "pv"}
    assert body["complete"] is True and first["depth"] == 14
    assert first["eval"] == {"cp": 30, "mate": None} and first["white_win_chance"] == 52.8
    board = chess.Board(E4_FEN)
    assert first["move"] == {"uci": first["pv"][0]["uci"], "san": board.san(chess.Move.from_uci(first["move"]["uci"]))}
    assert len(first["pv"]) == 2 and first["pv"][1]["san"]  # 2º lance é SAN da posição seguinte


def test_defaults_sao_profundidade_14_e_um_lance(api):
    client, engines = api
    body = get_eval(client).json()
    assert (body["requested_depth"], body["requested_multipv"], len(body["lines"])) == (14, 1, 1)
    assert engines.calls[0]["depth"] == 14 and engines.calls[0]["multipv"] == 1


def test_segunda_chamada_vem_do_cache_e_o_status_conta(api):
    client, engines = api
    get_eval(client, depth=14)
    again = get_eval(client, depth=12).json()  # mais fundo no cache serve o menor
    assert again["source"] == "cache" and again["depth"] == 14 and again["requested_depth"] == 12
    assert len(engines.calls) == 1
    status = client.get("/api/engine/status").json()
    assert status["cache"] == {"rows": 1, "max_rows": 200000, "hits": 1, "misses": 1}
    assert status["interactive"]["searches_run"] == 1 and status["interactive"]["engines_running"] == 1


def test_fen_sem_relogios_e_com_relogios_diferentes_dao_a_mesma_posicao(api):
    client, engines = api
    get_eval(client, fen=E4_EPD)
    other = get_eval(client, fen="rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 9 30").json()
    assert other["source"] == "cache" and other["fen"].endswith(" b KQkq - 0 1") and len(engines.calls) == 1


def test_mate_vem_em_mate_e_chance_100(api):
    client, engines = api
    engines.mate_first = True
    line = get_eval(client).json()["lines"][0]
    assert line["eval"] == {"cp": None, "mate": 3} and line["white_win_chance"] == 100.0


def test_posicao_terminal_nao_chama_o_motor(api):
    client, engines = api
    stalemate = get_eval(client, fen=STALEMATE_FEN).json()
    assert (stalemate["status"], stalemate["terminal"], stalemate["lines"], stalemate["source"]) == (
        "ready", "stalemate", [], "rules")
    assert (stalemate["depth"], stalemate["engine"]) == (0, None)
    assert get_eval(client, fen=MATE_FEN).json()["terminal"] == "checkmate"
    assert engines.calls == []


def test_busca_parada_pelo_tempo_vem_truncada(api):
    client, engines = api
    engines.reached = 9
    body = get_eval(client, depth=14).json()
    assert (body["truncated"], body["depth"], body["requested_depth"]) == (True, 9, 14)


# --- pending e polling ---


def test_pending_e_depois_ready_repetindo_a_mesma_chamada(api):
    client, engines = api
    engines.block()
    response = get_eval(client, wait_ms=0, depth=16, multipv=2)
    assert response.status_code == 200
    body = response.json()
    waited = body["job"]["waited_ms"]
    assert 0 <= waited < 1000  # o que a chamada de fato esperou (wait_ms=0: quase nada)
    assert body == {
        "status": "pending", "fen": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1", "epd": E4_EPD,
        "turn": "black", "requested_depth": 16, "requested_multipv": 2,
        "job": {"state": body["job"]["state"], "queue_position": body["job"]["queue_position"], "waited_ms": waited},
        "retry_after_ms": 500, "depth": None, "complete": False, "lines": [],
    }
    assert (body["job"]["state"], body["job"]["queue_position"]) in (("queued", 1), ("running", None))
    engines.wait_calls(1)
    running = get_eval(client, wait_ms=0, depth=16, multipv=2).json()
    assert running["status"] == "pending" and running["job"]["state"] == "running" and running["job"]["queue_position"] is None
    engines.release()
    ready = None
    for _ in range(100):
        ready = get_eval(client, wait_ms=0, depth=16, multipv=2).json()
        if ready["status"] == "ready":
            break
        time.sleep(0.02)
    assert ready["status"] == "ready" and ready["source"] in ("engine", "cache") and len(engines.calls) == 1


def test_wait_ms_limita_quanto_a_chamada_espera(api):
    client, engines = api
    engines.block()
    started = time.monotonic()
    body = get_eval(client, wait_ms=300).json()
    elapsed = time.monotonic() - started
    assert body["status"] == "pending" and 0.25 < elapsed < 2
    assert 280 <= body["job"]["waited_ms"] <= elapsed * 1000 + 5  # o tempo real da chamada, não o valor pedido
    engines.release()


def test_wait_ms_padrao_espera_a_busca_curta_na_propria_chamada(api):
    client, engines = api
    engines.delay = 0.3  # a busca demora um pouco, mas cabe nos 1500 ms padrão
    assert get_eval(client).json()["status"] == "ready"


def test_prioridade_low_e_aceita(api):
    client, _ = api
    assert get_eval(client, priority="low").json()["status"] == "ready"
    assert get_eval(client, priority="normal", depth=15).json()["status"] == "ready"


# --- erros ---


@pytest.mark.parametrize(
    "fen", ["", "lixo", "8/8/8/8/8/8/8/8 w - - 0 1", "k7/8/8/8/8/8/8/8 w - - 0 1", "4k3/8/8/8/8/8/4R3/4K3 w - - 0 1"]
)
def test_fen_invalida_ou_ilegal_da_422_invalid_fen(api, fen):
    client, engines = api
    response = get_eval(client, fen=fen)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "invalid_fen" and error["message"].endswith(".")
    assert "lixo" not in error["message"]  # o que o usuário mandou não é devolvido no texto
    assert engines.engines == []


def test_mensagens_de_fen_ilegal_explicam_o_motivo(api):
    client, _ = api
    assert get_eval(client, fen="lixo").json()["error"]["message"] == "FEN inválida: não foi possível ler a posição."
    assert get_eval(client, fen="k7/8/8/8/8/8/8/8 w - - 0 1").json()["error"]["message"] == "Posição ilegal: falta um rei."


@pytest.mark.parametrize(
    "params",
    [{}, {"fen": "x" * 101}, {"depth": 0}, {"depth": 23}, {"depth": "abc"}, {"depth": 1.5}, {"multipv": 0},
     {"multipv": 6}, {"wait_ms": -1}, {"wait_ms": 5001}, {"priority": "high"}, {"priority": ""}],
)
def test_parametros_fora_da_faixa_dao_422_invalid_parameter(api, params):
    client, engines = api
    query = {"fen": E4_FEN, **params} if "fen" not in params and params != {} else params
    response = client.get("/api/engine/eval", params=query)
    assert response.status_code == 422 and response.json()["error"]["code"] == "invalid_parameter"
    assert engines.engines == []


def test_limites_da_rota_sao_aceitos(api):
    client, _ = api
    assert get_eval(client, depth=1, multipv=1, wait_ms=0).status_code == 200
    assert get_eval(client, depth=22, multipv=5, wait_ms=5000).status_code == 200


def test_motor_ausente_503_e_o_resto_do_app_continua(tmp_path):
    engines = FakeEngines()
    engines.missing = True
    app = create_app(make_settings(tmp_path), interactive_engine_factory=engines)
    with TestClient(app) as client:
        response = get_eval(client)
        assert response.status_code == 503
        assert response.json() == {"error": {
            "code": "engine_not_found", "message": "Stockfish não encontrado. Instale-o ou defina STOCKFISH_PATH no .env."}}
        status = client.get("/api/engine/status").json()["interactive"]
        assert (status["available"], status["version"], status["state"]) == (False, None, "unavailable")
        assert status["last_error"]["code"] == "engine_not_found" and status["last_error"]["at"].endswith("Z")
        # nada mais depende do interativo
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/analysis").status_code == 200
        assert client.get("/api/stats/openings").status_code in (200, 409)  # 409: sem usuário; nunca 500


def test_motor_que_cai_duas_vezes_da_503_engine_failed_e_continua_caindo_por_10_s(api):
    client, engines = api
    engines.crash_first = 2
    first = get_eval(client)
    assert first.status_code == 503 and first.json()["error"]["code"] == "engine_failed"
    assert "caiu" in first.json()["error"]["message"]
    calls = len(engines.calls)
    assert get_eval(client).status_code == 503 and len(engines.calls) == calls  # lembrada: não martela o motor
    assert get_eval(client, fen="r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4").status_code == 200
    status = client.get("/api/engine/status").json()["interactive"]
    assert status["restarts"] == 2 and status["last_error"]["code"] == "engine_failed"


def test_sem_usuario_configurado_e_sem_partidas_funciona(api):
    client, _ = api
    assert client.get("/api/health").json()["username"] is None
    assert get_eval(client).status_code == 200


def test_rota_inexistente_e_metodo_errado_seguem_o_formato_de_erro(api):
    client, _ = api
    assert client.post("/api/engine/eval", params={"fen": E4_FEN}).json()["error"]["code"] == "method_not_allowed"
    assert client.get("/api/engine/outra").json()["error"]["code"] == "not_found"


def test_desligar_o_app_fecha_o_motor(tmp_path):
    engines = FakeEngines()
    app = create_app(make_settings(tmp_path), interactive_engine_factory=engines)
    with TestClient(app) as client:
        get_eval(client)
        assert engines.alive == 1
    assert engines.alive == 0  # o lifespan chamou shutdown()


def test_desligar_o_app_com_busca_em_andamento_nao_trava(tmp_path):
    engines = FakeEngines()
    app = create_app(make_settings(tmp_path), interactive_engine_factory=engines)
    started = time.monotonic()
    with TestClient(app) as client:
        engines.block()
        get_eval(client, wait_ms=0)
        engines.wait_calls(1)
    assert time.monotonic() - started < 5 and engines.alive == 0


def test_linha_adulterada_no_cache_nao_da_500_e_a_busca_conserta(api):
    """Item 7 (rota): o banco é do usuário; PV ilegal no cache vira miss, nunca 500."""
    client, engines = api
    assert get_eval(client, depth=12, multipv=2).json()["source"] == "engine"
    session_factory = client.app.state.session_factory
    from sqlalchemy import text

    with session_factory.begin() as session:
        session.execute(text("UPDATE position_evals SET pv_uci = 'e7e1 zzzz'"))
    client.app.state.engine_service._finished.clear()  # (passaram os 10 s em que o resultado recém-calculado é só reentregue)
    response = get_eval(client, depth=12, multipv=2)
    assert response.status_code == 200 and response.json()["source"] == "engine"  # miss: buscou de novo
    assert len(engines.calls) == 2
    assert get_eval(client, depth=12, multipv=2).json()["source"] == "cache"  # e regravou o conjunto são


def test_fila_cheia_devolve_pending_ao_pedido_low_sem_enfileirar(tmp_path):
    from app.config import Settings

    engines = FakeEngines()
    settings = Settings(username=None, database_url=f"sqlite:///{tmp_path / 'q.db'}", engine_interactive_queue=1)
    app = create_app(settings, interactive_engine_factory=engines)
    with TestClient(app) as client:
        wait_until(lambda: app.state.puzzle_manager.state() == "idle")
        engines.block()
        get_eval(client, fen=E4_FEN, wait_ms=0)
        engines.wait_calls(1)
        fen2 = "rnbqkbnr/pppppppp/8/8/3P4/8/PPP1PPPP/RNBQKBNR b KQkq - 0 1"
        fen3 = "rnbqkbnr/pppppppp/8/8/2P5/8/PP1PPPPP/RNBQKBNR b KQkq - 0 1"
        assert get_eval(client, fen=fen2, wait_ms=0).json()["job"]["queue_position"] == 1
        low = get_eval(client, fen=fen3, wait_ms=0, priority="low").json()
        assert low["status"] == "pending" and low["job"]["state"] == "queued" and low["job"]["queue_position"] == 2
        assert client.get("/api/engine/status").json()["interactive"]["queued"] == 1
        engines.release()
