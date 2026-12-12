import logging
import threading
from contextlib import contextmanager

import chess
import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.main import create_app
from app.security import MAX_BODY_BYTES
from app.services.analise_profunda import DeepClosed, DeepNotFound, DeepQueueFull, DeepRateLimited
from app.services.classificador import Evaluation, win_chance
from app.services.motor_interativo import EngineFailed
from app.services.stockfish import IterationBuilder
from tests.motor_support import (
    E4_EPD, E4_FEN, MATE_FEN, MIDDLE_FEN, STALEMATE_FEN, FakeClock, FakeEngines, make_service, make_settings, wait_until,
)
from tests.profunda_support import (
    MATE_IN_ONE_FEN, ONE_MOVE_FEN, FakeDeepEngines, finish, make_deep, stockfish_infos, stored_lines,
)

START_FEN = chess.STARTING_FEN
ROUTE = "/api/analysis/deep"
FIELDS = {
    "id", "status", "partial", "fen", "epd", "turn", "requested_depth", "requested_multipv", "depth", "source",
    "engine", "terminal", "queue_position", "elapsed_ms", "time_limit_ms", "lines", "error",
}


@pytest.fixture
def deep(tmp_path):
    services = []

    def build(engines=None, **options):
        service, engines, cache = make_deep(tmp_path, engines, **options)
        services.append((service, engines))
        return service, engines, cache

    yield build
    for service, engines in services:
        engines.release()
        service.shutdown()


@contextmanager
def application(tmp_path, deep_engines=None, engines=None, **settings):
    deep_engines = deep_engines or FakeDeepEngines()
    engines = engines or FakeEngines()
    app = create_app(
        make_settings(tmp_path, **settings), interactive_engine_factory=engines, deep_engine_factory=deep_engines
    )
    with TestClient(app) as client:
        try:
            yield client, deep_engines, engines
        finally:
            deep_engines.release()


def post(client, fen=E4_FEN, **body):
    return client.post(ROUTE, json={"fen": fen, **body})


def wait_done(client, job_id):
    wait_until(lambda: client.get(f"{ROUTE}/{job_id}").json()["status"] not in ("queued", "running"))
    return client.get(f"{ROUTE}/{job_id}").json()


def test_post_devolve_id_e_termina_com_tres_variantes(tmp_path):
    with application(tmp_path) as (client, engines, _):
        engines.block()
        response = post(client)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        first = response.json()
        assert set(first) == FIELDS | {"retry_after_ms"} and first["retry_after_ms"] == 1000
        assert first["status"] in ("queued", "running") and first["lines"] == [] and first["depth"] == 0
        assert len(first["id"]) <= 32 and first["requested_depth"] == 20 and first["requested_multipv"] == 3
        engines.release()
        body = wait_done(client, first["id"])
        assert set(body) == FIELDS and body["status"] == "done" and not body["partial"]
        assert (body["depth"], body["source"], body["engine"]) == (20, "engine", "FakeSF 1.0")
        assert body["epd"] == E4_EPD and body["turn"] == "black" and body["time_limit_ms"] == 120000
        assert [line["rank"] for line in body["lines"]] == [1, 2, 3]
        assert set(body["lines"][0]) == {"rank", "eval", "white_win_chance", "move", "pv", "loss"}
        assert len({line["move"]["uci"] for line in body["lines"]}) == 3
        assert engines.calls[0]["depth"] == 20 and engines.calls[0]["time_limit"] == 120


@pytest.mark.parametrize(
    "body",
    [
        {"fen": E4_FEN, "depth": 19}, {"fen": E4_FEN, "depth": 25}, {"fen": E4_FEN, "multipv": 2},
        {"fen": E4_FEN, "multipv": 6}, {"fen": E4_FEN, "depth": "22"}, {"fen": "8/" * 60}, {"depth": 22}, {},
    ],
)
def test_parametros_fora_da_faixa_dao_422_sem_fen_na_mensagem(tmp_path, body):
    with application(tmp_path) as (client, engines, _):
        response = client.post(ROUTE, json=body)
        assert response.status_code == 422 and response.json()["error"]["code"] == "invalid_parameter"
        assert "/" not in response.json()["error"]["message"] and engines.calls == []


@pytest.mark.parametrize("fen", ["nao é uma fen", "8/8/8/8/8/8/8/8 w - - 0 1"])
def test_fen_ruim_ou_ilegal_da_422_invalid_fen(tmp_path, fen):
    with application(tmp_path) as (client, engines, _):
        response = post(client, fen)
        assert response.status_code == 422 and response.json()["error"]["code"] == "invalid_fen"
        assert fen not in response.text and engines.calls == []
        assert client.post(ROUTE).json()["error"]["code"] == "invalid_parameter"


def test_pedido_repetido_nao_roda_o_motor(deep):
    service, engines, _ = deep()
    engines.block()
    running = service.request(E4_FEN)
    engines.wait_calls(1)
    queued = service.request(MIDDLE_FEN)
    assert service.request(E4_FEN).id == running.id and service.request(MIDDLE_FEN).id == queued.id
    engines.release()
    finish(service, queued.id)
    assert service.request(E4_FEN).id == running.id and len(engines.calls) == 2
    engines.stop_at = 18
    partial = finish(service, service.request(START_FEN, 24).id)
    assert partial.depth == 18 and service.request(START_FEN, 24).id == partial.id and len(engines.calls) == 3
    assert service.request(E4_FEN, 22).id != running.id


def test_dez_pedidos_iguais_ao_mesmo_tempo_viram_uma_busca(deep):
    service, engines, _ = deep()
    engines.block()
    barrier = threading.Barrier(10)
    ids = []

    def ask():
        barrier.wait(5)
        ids.append(service.request(E4_FEN).id)

    threads = [threading.Thread(target=ask) for _ in range(10)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    engines.release()
    assert len(ids) == 10 and len(set(ids)) == 1
    finish(service, ids[0])
    assert len(engines.calls) == 1


def test_cache_mais_fundo_responde_sem_motor(deep):
    service, engines, cache = deep()
    board = chess.Board(E4_FEN)
    cache.store(board.epd(), engines.name, 22, stored_lines(board, 5))
    view = service.request(E4_FEN, 20, 3)
    assert (view.status, view.source, view.depth, len(view.lines)) == ("done", "cache", 22, 3)
    assert view.elapsed == 0 and engines.calls == [] and cache.counters.hits == 1
    deeper = finish(service, service.request(E4_FEN, 24, 3).id)
    assert deeper.source == "engine" and len(engines.calls) == 1


def test_multipv_3_nao_encolhe_o_conjunto_de_5(deep):
    service, engines, cache = deep()
    board = chess.Board(E4_FEN)
    engines.block(after=19)
    view = service.request(E4_FEN, 22, 3)
    engines.wait_calls(1)
    cache.store(board.epd(), engines.name, 22, stored_lines(board, 5))
    engines.release()
    done = finish(service, view.id)
    assert (done.depth, done.source, len(done.lines)) == (22, "engine", 3)
    assert cache.count() == 5


def test_so_publica_iteracao_completa():
    board = chess.Board()
    builder = IterationBuilder(3)
    published = []
    for depth in range(18, 21):
        for info in stockfish_infos(board, depth, 3):
            lines = builder.add(info)
            if lines:
                published.append(lines)
    assert [{line.depth for line in lines} for lines in published] == [{18}, {19}, {20}]
    infos = list(stockfish_infos(board, 21, 3))
    last_batch = [info for info in infos if not info.get("lowerbound")][-3:]
    assert builder.add(last_batch[0]) is None and builder.add(last_batch[2]) is None
    assert builder.add({**last_batch[1], "upperbound": True}) is None and builder.add(last_batch[2]) is None
    assert builder.add(last_batch[1]) is None and builder.add(last_batch[2]) is not None
    reopened = IterationBuilder(3)
    one, two, three = last_batch
    assert reopened.add(one) is None and reopened.add(two) is None
    assert reopened.add({**two, "lowerbound": True}) is None and reopened.add(three) is None
    assert reopened.add(two) is None and reopened.add(three) is not None
    repeated = IterationBuilder(2)
    first = last_batch[0]
    assert repeated.add(first) is None and repeated.add({**first, "multipv": 2}) is None
    assert builder.add({"depth": 30, "currmove": next(iter(board.legal_moves))}) is None


def test_perda_usa_as_linhas_da_mesma_busca_e_quem_joga(tmp_path):
    with application(tmp_path) as (client, _, _engines):
        body = wait_done(client, post(client).json()["id"])
    chances = [win_chance(Evaluation(cp=line["eval"]["cp"]), "black") for line in body["lines"]]
    assert [line["eval"]["cp"] for line in body["lines"]] == [-30, -20, -10]
    assert [line["loss"] for line in body["lines"]] == [round(chances[0] - value, 1) for value in chances]
    assert body["lines"][0]["loss"] == 0 and body["lines"][2]["loss"] > body["lines"][1]["loss"] > 0
    assert body["lines"][0]["white_win_chance"] == round(win_chance(Evaluation(cp=-30), "white"), 1)


def test_mate_terminal_e_menos_lances_que_multipv(tmp_path):
    with application(tmp_path) as (client, engines, _):
        engines.mate_first = True
        mate = wait_done(client, post(client, MATE_IN_ONE_FEN).json()["id"])
        assert mate["lines"][0]["eval"] == {"cp": None, "mate": 1} and mate["lines"][0]["white_win_chance"] == 100
        assert mate["lines"][0]["loss"] == 0 and mate["lines"][1]["loss"] > 0
        single = wait_done(client, post(client, ONE_MOVE_FEN, multipv=5).json()["id"])
        assert len(single["lines"]) == 1 and not single["partial"] and single["status"] == "done"
        searches, accepted = len(engines.calls), len(client.app.state.deep_service._accepted)
        for fen, terminal in ((STALEMATE_FEN, "stalemate"), (MATE_FEN, "checkmate")):
            body = post(client, fen).json()
            assert (body["status"], body["source"], body["terminal"]) == ("done", "rules", terminal)
            assert body["lines"] == [] and body["engine"] is None and body["depth"] == 0 and not body["partial"]
        assert len(engines.calls) == searches
        assert len(client.app.state.deep_service._accepted) == accepted


def test_variante_cortada_em_12_e_em_san(tmp_path):
    with application(tmp_path) as (client, engines, _):
        engines.pv_length = 20
        body = wait_done(client, post(client).json()["id"])
        cache = client.app.state.deep_service.cache
        stored = cache.lookup(E4_EPD, engines.name, 20, 3, 20)
    assert {len(line.pv) for line in stored.lines} == {16}
    for line in body["lines"]:
        assert len(line["pv"]) == 12 and line["move"] == line["pv"][0]
        board = chess.Board(E4_FEN)
        for move in line["pv"]:
            parsed = chess.Move.from_uci(move["uci"])
            assert move["san"] == board.san(parsed)
            board.push(parsed)


def test_tempo_estourado_marca_partial_e_grava_o_que_completou(deep):
    service, engines, cache = deep()
    engines.stop_at = 21
    view = finish(service, service.request(E4_FEN, 24).id)
    assert (view.status, view.depth, view.requested_depth) == ("done", 21, 24) and len(view.lines) == 3
    assert cache.lookup(E4_EPD, engines.name, 21, 3, 20).depth == 21
    engines.stop_at = 19
    shallow = finish(service, service.request(MIDDLE_FEN, 24).id)
    assert shallow.status == "done" and shallow.depth == 19
    assert cache.lookup(chess.Board(MIDDLE_FEN).epd(), engines.name, 1, 3, 40) is None
    engines.stop_at = 0
    nothing = finish(service, service.request(START_FEN).id)
    assert (nothing.status, nothing.error, nothing.lines) == ("failed", "engine_failed", [])


@pytest.mark.parametrize("reached,stored", [(19, True), (20, False), (21, False), (22, True)])
def test_interativo_nao_grava_truncada_de_20_ou_mais(tmp_path, reached, stored):
    service, engines, cache = make_service(tmp_path)
    try:
        engines.reached = reached
        result = service.evaluate(E4_FEN, 22, 3, wait=5)
        assert result.depth == reached and result.truncated == (reached < 22) and len(result.lines) == 3
        assert (cache.count() == 3) is stored
    finally:
        service.shutdown()


def test_cancelar_rodando_manda_stop_e_grava(deep):
    service, engines, cache = deep()
    engines.block(after=22)
    view = service.request(E4_FEN, 24)
    wait_until(lambda: service.get(view.id).depth == 22)
    service.cancel(view.id)
    cancelled = service.get(view.id)
    assert (cancelled.status, cancelled.depth, len(cancelled.lines)) == ("cancelled", 22, 3)
    wait_until(lambda: engines.running == 0 and cache.count() == 3)
    assert cache.lookup(E4_EPD, engines.name, 22, 3, 20).depth == 22 and len(engines.calls) == 1
    service.cancel(view.id)
    assert service.get(view.id).status == "cancelled"


def test_cancelar_na_fila_nao_abre_motor(deep):
    service, engines, _ = deep()
    engines.block()
    first = service.request(E4_FEN)
    engines.wait_calls(1)
    second = service.request(MIDDLE_FEN)
    service.cancel(second.id)
    assert service.get(second.id).status == "cancelled"
    engines.release()
    finish(service, first.id)
    assert engines.epds() == [E4_EPD]


def test_delete_libera_a_vaga_para_o_post_seguinte(deep):
    service, engines, _ = deep(queue_limit=1)
    engines.block()
    running = service.request(E4_FEN)
    engines.wait_calls(1)
    queued = service.request(MIDDLE_FEN)
    with pytest.raises(DeepQueueFull):
        service.request(START_FEN)
    service.cancel(queued.id)
    replacement = service.request(START_FEN)
    service.cancel(running.id)
    late = service.request(MIDDLE_FEN)
    assert replacement.status in ("queued", "running") and late.status in ("queued", "running")
    engines.release()
    assert finish(service, late.id).status == "done"


def test_abandono_sem_consulta_para_o_motor(deep):
    clock = FakeClock()
    service, engines, _ = deep(clock=clock)
    engines.block()
    view = service.request(E4_FEN)
    engines.wait_calls(1)
    clock.advance(10)
    assert service.get(view.id).status == "running"
    clock.advance(10)
    assert service.get(view.id).status == "running"
    clock.advance(16)
    wait_until(lambda: engines.running == 0, 5, "o motor não parou sozinho")
    assert service.get(view.id).status == "cancelled"


def test_motor_mudo_e_morto_pela_vigia(deep):
    clock = FakeClock()
    service, engines, cache = deep(clock=clock, time_limit=30, abandon_seconds=10_000)
    engines.deaf = True
    view = service.request(E4_FEN)
    engines.wait_calls(1)
    clock.advance(36)
    engines.wait_calls(2)
    assert engines.engines[0].killed
    wait_until(lambda: service._searching is not None)
    clock.advance(36)
    assert finish(service, view.id).status == "failed" and engines.engines[1].killed and cache.count() == 0
    cancelled = service.request(MIDDLE_FEN)
    engines.wait_calls(3)
    service.cancel(cancelled.id)
    clock.advance(6)
    wait_until(lambda: engines.running == 0, 5, "o motor surdo não foi morto")
    assert engines.engines[2].killed and len(engines.calls) == 3


def test_segundo_pedido_espera_e_o_quarto_leva_429(deep):
    service, engines, _ = deep()
    engines.block()
    first = service.request(E4_FEN)
    engines.wait_calls(1)
    second = service.request(MIDDLE_FEN)
    third = service.request(START_FEN)
    assert (second.status, second.queue_position, third.queue_position) == ("queued", 1, 2)
    assert service.get(first.id).status == "running"
    with pytest.raises(DeepQueueFull):
        service.request(MATE_IN_ONE_FEN)
    engines.release()
    finish(service, third.id)
    assert engines.epds() == [chess.Board(fen).epd() for fen in (E4_FEN, MIDDLE_FEN, START_FEN)]


def test_limite_de_buscas_por_minuto(deep):
    clock = FakeClock()
    service, engines, _ = deep(clock=clock, rate_limit=2)
    first = finish(service, service.request(E4_FEN).id)
    finish(service, service.request(MIDDLE_FEN).id)
    with pytest.raises(DeepRateLimited) as refused:
        service.request(START_FEN)
    assert refused.value.retry_after == 60
    assert service.request(E4_FEN).id == first.id and service.request(STALEMATE_FEN).status == "done"
    clock.advance(59.5)
    with pytest.raises(DeepRateLimited) as again:
        service.request(START_FEN)
    assert again.value.retry_after == 1
    clock.advance(1)
    assert finish(service, service.request(START_FEN).id).status == "done" and len(engines.calls) == 3


def test_rotas_devolvem_429_com_retry_after(tmp_path):
    with application(tmp_path) as (client, engines, _):
        service = client.app.state.deep_service
        service._rate_limit, service._queue_limit = 2, 1
        engines.block()
        post(client)
        post(client, MIDDLE_FEN)
        full = post(client, START_FEN)
        assert full.status_code == 429 and full.json()["error"]["code"] == "deep_queue_full"
        service._queue_limit = 5
        limited = post(client, START_FEN)
        assert limited.status_code == 429 and limited.json()["error"]["code"] == "deep_rate_limited"
        assert 1 <= int(limited.headers["retry-after"]) <= 60


def test_analise_profunda_presa_nao_trava_a_barra(tmp_path):
    with application(tmp_path) as (client, engines, interactive):
        engines.block()
        post(client)
        engines.wait_calls(1)
        response = client.get("/api/engine/eval", params={"fen": MIDDLE_FEN, "depth": 14, "multipv": 3})
        assert response.json()["status"] == "ready" and len(interactive.calls) == 1 and engines.running == 1


def test_cache_e_o_mesmo_do_motor_interativo(tmp_path):
    with application(tmp_path, engine_cache_max_rows=1000) as (client, engines, _):
        state = client.app.state
        assert state.deep_service.cache is state.engine_service._cache
        wait_done(client, post(client).json()["id"])
        shared = client.get("/api/engine/eval", params={"fen": E4_FEN, "depth": 20, "multipv": 3}).json()
        status = client.get("/api/engine/status").json()
    assert shared["source"] == "cache" and shared["depth"] == 20
    assert status["cache"]["rows"] == 3 and status["cache"]["hits"] == 1 and status["cache"]["misses"] == 1


def test_queda_refaz_uma_vez_e_duas_falham(deep):
    service, engines, cache = deep()
    engines.crashes, engines.crash_after, engines.retry_first_depth = 1, 19, 1
    engines.block()
    job_id = service.request(E4_FEN).id
    seen = []
    engines.after_publish = lambda published: seen.append((published, service.get(job_id).depth))
    engines.release()
    once = finish(service, job_id)
    assert (once.status, once.depth, len(engines.calls), engines.engines[0].closed) == ("done", 20, 2, True)
    assert [published for published, _ in seen] == [18, 19, *range(1, 21)]
    assert [shown for _, shown in seen] == [18, *[19] * 20, 20]
    engines.after_publish = None
    engines.calls.clear()
    engines.crashes, engines.crash_after = 2, 21
    twice = finish(service, service.request(MIDDLE_FEN, 24).id)
    assert (twice.status, twice.error, twice.depth, len(twice.lines)) == ("failed", "engine_failed", 21, 3)
    assert cache.lookup(chess.Board(MIDDLE_FEN).epd(), engines.name, 1, 3, 40) is None
    engines.crashes = 0
    again = service.request(MIDDLE_FEN, 24)
    assert again.id != twice.id and finish(service, again.id).status == "done"


def test_motor_ausente_503_e_o_resto_funciona(tmp_path):
    engines, deep_engines = FakeEngines(), FakeDeepEngines()
    engines.missing = deep_engines.missing = True
    with application(tmp_path, deep_engines, engines) as (client, _, _interactive):
        response = post(client)
        assert response.status_code == 503 and response.json()["error"]["code"] == "engine_not_found"
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/engine/status").json()["interactive"]["available"] is False


def test_motor_que_some_depois_do_post_vira_failed(tmp_path):
    with application(tmp_path) as (client, engines, _):
        engines.missing = True
        body = wait_done(client, post(client).json()["id"])
    assert body["status"] == "failed" and body["error"]["code"] == "engine_not_found" and "retry_after_ms" not in body


def test_cancelar_pela_rota_responde_204_sem_corpo(tmp_path):
    with application(tmp_path) as (client, engines, _):
        engines.block()
        job_id = post(client).json()["id"]
        response = client.delete(f"{ROUTE}/{job_id}")
        assert response.status_code == 204 and response.content == b"" and response.headers["cache-control"] == "no-store"
        body = client.get(f"{ROUTE}/{job_id}").json()
        assert body["status"] == "cancelled" and "retry_after_ms" not in body and set(body) == FIELDS
        assert client.delete(f"{ROUTE}/{job_id}").status_code == 204


def test_id_desconhecido_ou_expirado_404(deep, tmp_path):
    clock = FakeClock()
    service, engines, _ = deep(clock=clock, keep_limit=2)
    old = finish(service, service.request(E4_FEN).id)
    clock.advance(599)
    assert service.get(old.id).status == "done"
    clock.advance(1)
    with pytest.raises(DeepNotFound):
        service.get(old.id)
    ids = []
    for fen in (STALEMATE_FEN, MATE_FEN, "7k/8/6QK/8/8/8/8/8 b - - 0 1"):
        ids.append(service.request(fen).id)
        clock.advance(1)
    with pytest.raises(DeepNotFound):
        service.get(ids[0])
    assert service.get(ids[2]).status == "done"
    with pytest.raises(DeepNotFound):
        service.cancel("nao-existe")


def test_rotas_devolvem_404_para_id_desconhecido(tmp_path):
    with application(tmp_path) as (client, _, _engines):
        for response in (client.get(f"{ROUTE}/nada"), client.delete(f"{ROUTE}/nada")):
            assert response.status_code == 404 and response.json()["error"]["code"] == "analysis_not_found"


def test_desligar_fecha_o_processo(deep):
    service, engines, _ = deep()
    engines.block()
    view = service.request(E4_FEN)
    engines.wait_calls(1)
    service.request(MIDDLE_FEN)
    service.shutdown()
    assert engines.alive == 0 and engines.running == 0 and len(engines.calls) == 1
    assert service.get(view.id).status == "cancelled"
    assert not [t for t in threading.enumerate() if t.name.startswith("analise-profunda") and t.is_alive()]
    with pytest.raises(DeepClosed):
        service.request(START_FEN)


def test_processo_parado_fecha_depois_do_tempo_ocioso(deep):
    service, engines, _ = deep(idle_seconds=0.05)
    finish(service, service.request(E4_FEN).id)
    wait_until(lambda: engines.alive == 0, 5, "o processo parado não fechou")
    assert finish(service, service.request(MIDDLE_FEN).id).status == "done" and len(engines.engines) == 2


def test_log_e_erros_sem_fen(tmp_path, caplog):
    caplog.set_level(logging.DEBUG, logger="app")
    board = chess.Board(E4_FEN)
    with application(tmp_path) as (client, engines, _):
        wait_done(client, post(client).json()["id"])
        engines.explode = True
        body = wait_done(client, post(client, MIDDLE_FEN).json()["id"])
    assert body["status"] == "failed" and body["error"]["code"] == "engine_failed"
    text = caplog.text + "".join(record.exc_text or "" for record in caplog.records)
    assert "ValueError" in text and "análise profunda: depth=20 multipv=3 resultado=done" in text
    assert board.board_fen() not in text and chess.Board(MIDDLE_FEN).board_fen() not in text
    assert not [record for record in caplog.records if record.exc_info]


def test_erro_inesperado_do_interativo_tambem_nao_leva_a_fen(tmp_path, caplog):
    service, engines, _ = make_service(tmp_path)

    def explode(board, depth, multipv):
        raise ValueError(f"illegal uci in {board.fen()}")

    try:
        engines.script = explode
        with pytest.raises(EngineFailed):
            service.evaluate(E4_FEN, 12, 1, wait=5)
    finally:
        service.shutdown()
    assert "ValueError" in caplog.text and chess.Board(E4_FEN).board_fen() not in caplog.text
    assert not [record for record in caplog.records if record.exc_info]


@pytest.mark.parametrize("headers", [{"sec-fetch-site": "cross-site"}, {"origin": "http://evil.example"}, {"host": "evil.example"}])
def test_outro_site_leva_403_nas_tres_rotas(tmp_path, headers):
    with application(tmp_path) as (client, engines, _):
        responses = (
            client.post(ROUTE, json={"fen": E4_FEN}, headers=headers),
            client.get(f"{ROUTE}/x", headers=headers),
            client.delete(f"{ROUTE}/x", headers=headers),
        )
        assert [response.status_code for response in responses] == [403, 403, 403] and engines.calls == []


def test_corpo_grande_leva_413(tmp_path):
    huge = b'{"fen": "' + b"a" * MAX_BODY_BYTES + b'"}'
    json_type = {"content-type": "application/json"}
    with application(tmp_path) as (client, engines, _):
        declared = client.post(ROUTE, content=huge, headers=json_type)
        streamed = client.post(ROUTE, content=iter([huge[:600_000], huge[600_000:]]), headers=json_type)
        for response in (declared, streamed):
            assert response.status_code == 413 and response.json()["error"]["code"] == "payload_too_large"
        at_limit = b'{"fen": "' + b"a" * (MAX_BODY_BYTES - 11) + b'"}'
        assert len(at_limit) == MAX_BODY_BYTES
        assert client.post(ROUTE, content=at_limit, headers=json_type).status_code == 422
        assert engines.calls == []


def test_config_da_analise_profunda(tmp_path, monkeypatch):
    names = ("DEPTH", "MULTIPV", "TIME_LIMIT", "HASH_MB", "THREADS", "NICE", "QUEUE")
    for name in names:
        monkeypatch.delenv(f"ENGINE_DEEP_{name}", raising=False)
    env = tmp_path / ".env"
    env.write_text("")
    settings = load_settings(env)
    assert tuple(getattr(settings, f"engine_deep_{name.lower()}") for name in names) == (20, 3, 120, 128, 1, 5, 2)
    env.write_text("ENGINE_DEEP_DEPTH=24\nENGINE_DEEP_NICE=0\nENGINE_DEEP_QUEUE=8\n")
    changed = load_settings(env)
    assert (changed.engine_deep_depth, changed.engine_deep_nice, changed.engine_deep_queue) == (24, 0, 8)
    for text in ("DEPTH=19", "DEPTH=25", "MULTIPV=2", "TIME_LIMIT=9", "HASH_MB=8", "THREADS=5", "NICE=20", "QUEUE=0"):
        env.write_text(f"ENGINE_DEEP_{text}\n")
        with pytest.raises(ValueError, match=f"ENGINE_DEEP_{text.split('=')[0]}"):
            load_settings(env)
