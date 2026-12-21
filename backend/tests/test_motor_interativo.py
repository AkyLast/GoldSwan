"""Etapa 8: o serviço do motor interativo (fila, prioridade, dedupe, queda, ociosidade, desligamento)."""

import threading
import time

import chess
import pytest

from app.services.avaliacoes import NewLine
from app.services.classificador import Evaluation
from app.services.motor_interativo import (
    EngineFailed, InvalidPosition, Pending, Priority, QueueFull,
)
from app.services.stockfish import EngineNotFound
from tests.motor_support import (
    E4_EPD, E4_FEN, MATE_FEN, STALEMATE_FEN, START_EPD, FakeClock, FakeEngines, make_service, wait_until,
)

START = chess.STARTING_FEN
WAIT = 5.0  # espera de verdade nos testes (o motor falso responde na hora)


@pytest.fixture
def make(tmp_path):
    created = []

    def build(engines=None, **options):
        built = make_service(tmp_path, engines, **options)
        created.append(built[0])
        return built

    yield build
    for service in created:
        service.shutdown(timeout=2)


def _fen(i: int) -> str:
    """Posições diferentes e legais (i < 40): rei branco em casas diferentes, rei preto em h8."""
    file, rank = i % 7, i // 7  # rei branco de a1 até g6
    row = (str(file) if file else "") + "K" + str(7 - file)
    ranks = ["7k"] + ["8"] * 6 + ["8"]
    ranks[7 - rank] = row
    return "/".join(ranks) + " w - - 0 1"


# --- caminho feliz e cache ---


def test_primeira_vez_roda_o_motor_e_devolve_ready(make):
    service, engines, _ = make()
    result = service.evaluate(START, 12, 3, wait=WAIT)
    assert result.source == "engine" and result.depth == 12 and result.truncated is False
    assert [line.rank for line in result.lines] == [1, 2, 3]
    assert result.epd == START_EPD and result.engine_version == "FakeSF 1.0"
    assert len(engines.calls) == 1 and engines.calls[0]["multipv"] == 3
    # o motor recebe a posição canônica, sem histórico nem relógios
    assert chess.Board(engines.calls[0]["epd"] + " 0 1").fen() == START


def test_a_mesma_posicao_duas_vezes_nao_roda_o_motor_de_novo(make):
    service, engines, cache = make()
    service.evaluate(START, 12, 1, wait=WAIT)
    again = service.evaluate(START, 12, 1, wait=0)  # nem precisa esperar
    assert again.source == "cache" and len(engines.calls) == 1
    assert (cache.counters.hits, cache.counters.misses) == (1, 1)
    assert service.status().searches_run == 1


def test_profundidade_maior_no_cache_serve_o_pedido_menor(make):
    service, engines, _ = make()
    service.evaluate(START, 16, 2, wait=WAIT)
    result = service.evaluate(START, 10, 1, wait=0)
    assert result.source == "cache" and result.depth == 16 and len(engines.calls) == 1
    assert len(result.lines) == 1


def test_profundidade_ou_multipv_maior_que_o_cache_roda_de_novo(make):
    service, engines, _ = make()
    service.evaluate(START, 10, 1, wait=WAIT)
    assert service.evaluate(START, 12, 1, wait=WAIT).source == "engine"
    assert service.evaluate(START, 12, 3, wait=WAIT).source == "engine"
    assert len(engines.calls) == 3


def test_transposicao_e_relogios_diferentes_dao_o_mesmo_cache(make):
    service, engines, _ = make()
    service.evaluate(E4_FEN, 12, 1, wait=WAIT)
    again = service.evaluate("rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 17 40", 12, 1, wait=0)
    assert again.source == "cache" and again.epd == E4_EPD and len(engines.calls) == 1  # ep ilegal e relógios não contam


def test_o_cache_sobrevive_a_um_servico_novo(make, tmp_path):
    first, _, _ = make()
    first.evaluate(START, 12, 1, wait=WAIT)
    first.shutdown(timeout=2)
    engines = FakeEngines()
    second = make_service(tmp_path, engines, probe=False)[0]  # mesmo arquivo de banco
    try:
        assert second.evaluate(START, 12, 1, wait=WAIT).source == "cache" and engines.calls == []
    finally:
        second.shutdown(timeout=2)


def test_outra_versao_do_motor_nao_usa_o_cache_da_anterior(make, tmp_path):
    first, _, _ = make()
    first.evaluate(START, 12, 1, wait=WAIT)
    first.shutdown(timeout=2)
    second, engines, _ = make_service(tmp_path, FakeEngines(name="FakeSF 2.0"), probe=False)
    try:
        assert second.evaluate(START, 12, 1, wait=WAIT).source == "engine"
    finally:
        second.shutdown(timeout=2)


def test_busca_parada_pelo_tempo_vale_na_profundidade_alcancada_e_roda_de_novo(make):
    engines = FakeEngines()
    engines.reached = 9
    clock = FakeClock()
    service, _, cache = make(engines, clock=clock)
    result = service.evaluate(START, 14, 1, wait=WAIT)
    assert result.truncated is True and result.depth == 9 and result.requested_depth == 14
    assert cache.lookup(START_EPD, "FakeSF 1.0", 9, 1, 20) is not None  # gravou onde chegou
    clock.advance(11)  # passou o tempo em que o resultado concluído fica guardado para o polling
    again = service.evaluate(START, 14, 1, wait=WAIT)  # 9 < 14: não serve como acerto de cache
    assert again.source == "engine" and len(engines.calls) == 2


def test_posicao_terminal_nao_chama_o_motor_nem_grava(make):
    service, engines, cache = make()
    for fen, terminal in ((STALEMATE_FEN, "stalemate"), (MATE_FEN, "checkmate")):
        result = service.evaluate(fen, 14, 1, wait=0)
        assert (result.terminal, result.lines, result.source, result.depth) == (terminal, [], "rules", 0)
    assert engines.calls == [] and engines.engines == [] and cache.count() == 0


@pytest.mark.parametrize("fen", ["", "isto não é uma fen", "8/8/8/8/8/8/8/8 w - - 0 1", "k7/8/8/8/8/8/8/8 w - - 0 1",
                                 "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1 extra x" * 3])
def test_fen_invalida_ou_posicao_ilegal(make, fen):
    service, engines, _ = make()
    with pytest.raises(InvalidPosition):
        service.evaluate(fen, 12, 1)
    assert engines.engines == []


def test_posicao_ilegal_explica_o_motivo(make):
    service, _, _ = make()
    with pytest.raises(InvalidPosition, match="falta um rei"):
        service.evaluate("k7/8/8/8/8/8/8/8 w - - 0 1", 12)
    with pytest.raises(InvalidPosition, match="não joga está em xeque"):  # brancas jogam, preto em xeque
        service.evaluate("4k3/8/8/8/8/8/4R3/4K3 w - - 0 1", 12)


def test_aceita_tabuleiro_pronto(make):
    service, _, _ = make()
    assert service.evaluate(chess.Board(), 12, 1, wait=WAIT).epd == START_EPD


@pytest.mark.parametrize(("depth", "multipv"), [(0, 1), (31, 1), (12, 0), (12, 9)])
def test_limites_do_servico(make, depth, multipv):
    service, _, _ = make()
    with pytest.raises(ValueError):
        service.evaluate(START, depth, multipv)


# --- fila, dedupe e prioridade ---


def test_pedidos_iguais_ao_mesmo_tempo_fazem_uma_busca_so(make):
    service, engines, cache = make()
    engines.block()
    outcomes, gate = [], threading.Barrier(10)

    def ask():
        gate.wait()
        outcomes.append(service.evaluate(START, 12, 1, wait=WAIT))

    threads = [threading.Thread(target=ask) for _ in range(10)]
    for thread in threads:
        thread.start()
    engines.wait_calls(1)
    time.sleep(0.2)  # dá tempo de todos entrarem
    engines.release()
    for thread in threads:
        thread.join(WAIT)
    assert len(outcomes) == 10 and all(o.depth == 12 for o in outcomes)
    assert len(engines.calls) == 1 and cache.counters.misses == 1


def test_wait_zero_devolve_pending_na_hora_e_repetir_termina(make):
    service, engines, _ = make()
    engines.block()
    first = service.evaluate(START, 12, 1, wait=0)
    assert isinstance(first, Pending) and first.state in ("queued", "running")
    engines.wait_calls(1)
    second = service.evaluate(START, 12, 1, wait=0)  # a mesma chamada: reconhece o trabalho
    assert isinstance(second, Pending) and second.state == "running" and second.queue_position is None
    engines.release()
    wait_until(lambda: not isinstance(service.evaluate(START, 12, 1, wait=0), Pending))
    assert len(engines.calls) == 1


def test_pending_mostra_a_posicao_na_fila(make):
    service, engines, _ = make()
    engines.block()
    service.evaluate(_fen(0), 12, 1, wait=0)
    engines.wait_calls(1)  # o 1º está no motor
    second = service.evaluate(_fen(1), 12, 1, wait=0)
    third = service.evaluate(_fen(2), 12, 1, wait=0)
    assert (second.state, third.state) == ("queued", "queued")
    # cada pedido é o mais recente na hora em que chega: roda antes dos anteriores (posição 1)
    assert (second.queue_position, third.queue_position) == (1, 1) and service.status().queued == 2
    again = service.evaluate(_fen(1), 12, 1, wait=0)  # repetir renova: agora o 1 é o mais recente
    assert again.queue_position == 1
    engines.release()


def test_ordem_prioridade_e_depois_o_pedido_mais_recente(make):
    service, engines, _ = make()
    engines.block()
    service.evaluate(_fen(0), 12, 1, wait=0)
    engines.wait_calls(1)
    service.evaluate(_fen(1), 12, 1, wait=0, priority=Priority.LOW)
    service.evaluate(_fen(2), 12, 1, wait=0, priority=Priority.NORMAL)
    service.evaluate(_fen(3), 12, 1, wait=0, priority=Priority.HIGH)
    service.evaluate(_fen(4), 12, 1, wait=0, priority=Priority.NORMAL)  # mais recente que a 2
    engines.release()
    engines.wait_calls(5)
    assert engines.epds() == [_fen(i).rsplit(" ", 2)[0] for i in (0, 3, 4, 2, 1)]


def test_repetir_o_pedido_renova_a_vez_do_trabalho(make):
    service, engines, _ = make(clock=(clock := FakeClock()))
    engines.block()
    service.evaluate(_fen(0), 12, 1, wait=0)
    engines.wait_calls(1)
    service.evaluate(_fen(1), 12, 1, wait=0)
    clock.advance(1)
    service.evaluate(_fen(2), 12, 1, wait=0)
    clock.advance(1)
    service.evaluate(_fen(1), 12, 1, wait=0)  # o polling do 1 o torna o mais recente
    engines.release()
    engines.wait_calls(3)
    assert engines.epds()[1] == _fen(1).rsplit(" ", 2)[0]


def test_pedido_de_prioridade_melhor_promove_o_trabalho_ja_na_fila(make):
    service, engines, _ = make()
    engines.block()
    service.evaluate(_fen(0), 12, 1, wait=0)
    engines.wait_calls(1)
    service.evaluate(_fen(1), 12, 1, wait=0, priority=Priority.LOW)
    service.evaluate(_fen(2), 12, 1, wait=0, priority=Priority.NORMAL)
    service.evaluate(_fen(1), 12, 1, wait=0, priority=Priority.HIGH)  # o mesmo trabalho, agora urgente
    engines.release()
    engines.wait_calls(3)
    assert engines.epds()[1] == _fen(1).rsplit(" ", 2)[0]


def test_trabalho_que_ninguem_repete_expira_antes_de_rodar(make):
    clock = FakeClock()
    service, engines, _ = make(clock=clock)
    engines.block()
    service.evaluate(_fen(0), 12, 1, wait=0)
    engines.wait_calls(1)
    abandoned = service.evaluate(_fen(1), 12, 1, wait=0)  # o usuário foi embora
    kept = service.evaluate(_fen(2), 12, 1, wait=0)
    clock.advance(11)  # > 10 s sem repetir
    service.evaluate(_fen(2), 12, 1, wait=0)  # só este continua sendo pedido
    engines.release()
    wait_until(lambda: kept.job.state == "done")
    assert abandoned.job.state == "cancelled" and _fen(1).rsplit(" ", 2)[0] not in engines.epds()
    assert service.status().queued == 0


def test_ttl_none_nunca_expira(make):
    clock = FakeClock()
    service, engines, _ = make(clock=clock)
    engines.block()
    service.evaluate(_fen(0), 12, 1, wait=0)
    engines.wait_calls(1)
    patient = service.evaluate(_fen(1), 12, 1, wait=0, ttl=None)
    clock.advance(3600)
    engines.release()
    wait_until(lambda: patient.job.state == "done")


def test_fila_cheia_expulsa_o_de_pior_prioridade_e_mais_antigo(make):
    clock = FakeClock()
    service, engines, _ = make(clock=clock, queue_limit=2)
    engines.block()
    service.evaluate(_fen(0), 12, 1, wait=0, ttl=None)
    engines.wait_calls(1)
    low = service.evaluate(_fen(1), 12, 1, wait=0, priority=Priority.LOW)
    clock.advance(1)
    normal = service.evaluate(_fen(2), 12, 1, wait=0, priority=Priority.NORMAL)
    clock.advance(1)
    newest = service.evaluate(_fen(3), 12, 1, wait=0, priority=Priority.NORMAL)  # fila cheia: expulsa o LOW
    assert low.job.state == "cancelled" and normal.job.state == "queued" and newest.job.state == "queued"
    clock.advance(1)
    service.evaluate(_fen(4), 12, 1, wait=0, priority=Priority.NORMAL)  # expulsa o NORMAL mais antigo
    assert normal.job.state == "cancelled" and newest.job.state == "queued"
    assert service.status().queued == 2
    engines.release()


def test_pedido_expulso_que_repete_volta_ao_fim_da_fila(make):
    service, engines, _ = make(queue_limit=1)
    engines.block()
    service.evaluate(_fen(0), 12, 1, wait=0)
    engines.wait_calls(1)
    service.evaluate(_fen(1), 12, 1, wait=0)
    service.evaluate(_fen(2), 12, 1, wait=0)  # expulsa o 1
    again = service.evaluate(_fen(1), 12, 1, wait=0)  # o polling do 1 o recria (e expulsa o 2)
    assert again.job.state == "queued"
    engines.release()
    wait_until(lambda: again.job.state == "done")


def test_fila_cheia_so_de_trabalhos_que_nao_expiram_levanta_queue_full(make):
    service, engines, _ = make(queue_limit=1)
    engines.block()
    service.evaluate(_fen(0), 12, 1, wait=0)
    engines.wait_calls(1)
    service.evaluate(_fen(1), 12, 1, wait=0, ttl=None)
    with pytest.raises(QueueFull):
        service.evaluate(_fen(2), 12, 1, wait=0, ttl=None)
    engines.release()


def test_ate_workers_buscas_ao_mesmo_tempo_e_nunca_mais(make):
    service, engines, _ = make(workers=2)
    engines.block()
    for i in range(4):
        service.evaluate(_fen(i), 12, 1, wait=0)
    wait_until(lambda: engines.running == 2)
    time.sleep(0.1)
    assert engines.running == 2 and service.status().busy == 2 and service.status().queued == 2
    engines.release()
    wait_until(lambda: service.status().queued == 0 and service.status().busy == 0)
    assert engines.max_running == 2 and len(engines.engines) == 2  # um processo por thread


def test_o_trabalho_confere_o_cache_antes_de_buscar(make):
    """Corrida: o cache ganhou a linha entre a consulta da rota e a vez do trabalho."""
    service, engines, cache = make()
    engines.block()
    service.evaluate(_fen(0), 12, 1, wait=0)  # ocupa o motor
    engines.wait_calls(1)
    pending = service.evaluate(START, 12, 1, wait=0)  # entra na fila (cache vazio na hora)
    cache.store(START_EPD, "FakeSF 1.0", 12, [NewLine(Evaluation(cp=5), [chess.Move.from_uci("e2e4")])])
    engines.release()
    wait_until(lambda: pending.job.state == "done")
    assert pending.job.result.source == "cache" and START_EPD not in engines.epds()


# --- cancelamento ---


def test_cancelar_trabalho_na_fila_o_remove(make):
    service, engines, _ = make()
    engines.block()
    service.evaluate(_fen(0), 12, 1, wait=0)
    engines.wait_calls(1)
    pending = service.evaluate(START, 12, 1, wait=0)
    assert service.cancel(pending.key) is True and pending.job.state == "cancelled"
    assert service.status().queued == 0 and service.cancel(pending.key) is False
    engines.release()


def test_cancelar_busca_em_andamento_manda_stop_e_nada_vai_ao_cache(make):
    service, engines, cache = make()
    engines.block()
    pending = service.evaluate(START, 12, 1, wait=0)
    engines.wait_calls(1)
    assert service.cancel(pending.key) is True
    wait_until(lambda: pending.job.state == "cancelled")
    assert cache.count() == 0 and service.status().busy == 0 and service.status().searches_run == 0
    # quem repete depois recria a busca e consegue
    engines.release()
    assert service.evaluate(START, 12, 1, wait=WAIT).source == "engine"


def test_cancelar_chave_desconhecida(make):
    service, _, _ = make()
    assert service.cancel(("eval", "x", 1, 1)) is False


# --- queda e motor ausente ---


def test_motor_que_cai_uma_vez_e_refeito_com_processo_novo(make):
    engines = FakeEngines()
    engines.crash_first = 1
    service, _, _ = make(engines)
    result = service.evaluate(START, 12, 1, wait=WAIT)
    assert result.source == "engine"
    status = service.status()
    assert status.restarts == 1 and status.last_error["code"] == "engine_failed"
    assert len(engines.engines) == 2 and engines.engines[0].closed  # o que caiu foi fechado


def test_motor_que_cai_duas_vezes_falha_e_a_falha_fica_lembrada(make):
    clock = FakeClock()
    engines = FakeEngines()
    engines.crash_first = 2
    service, _, _ = make(engines, clock=clock)
    with pytest.raises(EngineFailed):
        service.evaluate(START, 12, 1, wait=WAIT)
    searches = len(engines.calls)
    with pytest.raises(EngineFailed):  # o polling logo depois: a mesma falha, sem martelar o motor
        service.evaluate(START, 12, 1, wait=WAIT)
    assert len(engines.calls) == searches
    clock.advance(11)  # depois de 10 s tenta de novo (e o motor agora funciona)
    assert service.evaluate(START, 12, 1, wait=WAIT).source == "engine"
    assert service.status().restarts == 2


def test_a_thread_sobrevive_a_queda_e_atende_o_proximo(make):
    engines = FakeEngines()
    engines.crash_first = 2
    service, _, _ = make(engines)
    with pytest.raises(EngineFailed):
        service.evaluate(START, 12, 1, wait=WAIT)
    assert service.evaluate(E4_FEN, 12, 1, wait=WAIT).source == "engine"  # outra posição: sem memória de falha


def test_falha_de_uma_busca_nao_atrapalha_outras_chaves(make):
    engines = FakeEngines()
    engines.crash_first = 2
    service, _, _ = make(engines)
    with pytest.raises(EngineFailed):
        service.evaluate(START, 12, 1, wait=WAIT)
    assert service.evaluate(START, 13, 1, wait=WAIT).source == "engine"  # outra profundidade = outra chave


def test_motor_ausente_levanta_engine_not_found_e_o_servico_continua(make):
    clock = FakeClock()
    engines = FakeEngines()
    engines.missing = True
    service, _, _ = make(engines, clock=clock)
    with pytest.raises(EngineNotFound):
        service.evaluate(START, 12, 1, wait=WAIT)
    status = service.status()
    assert (status.available, status.state, status.version) == (False, "unavailable", None)
    assert status.last_error["code"] == "engine_not_found"
    engines.missing = False  # instalou o Stockfish
    with pytest.raises(EngineNotFound):  # lembrado por 10 s
        service.evaluate(START, 12, 1, wait=WAIT)
    clock.advance(11)
    assert service.evaluate(START, 12, 1, wait=WAIT).source == "engine"
    assert service.status().available is True


def test_vigia_mata_motor_mudo_alem_do_limite_e_refaz(make):
    engines = FakeEngines()
    engines.deaf = True
    service, _, _ = make(engines, time_limit=0.05, kill_grace=0.05)
    started = time.monotonic()
    with pytest.raises(EngineFailed):  # surdo nas duas tentativas
        service.evaluate(START, 12, 1, wait=WAIT)
    assert time.monotonic() - started < 3
    assert all(engine.killed for engine in engines.engines) and len(engines.engines) == 2
    assert service.status().restarts == 1  # reabriu UMA vez (o processo da 2ª queda só reabre no próximo trabalho)


# --- ociosidade, desligamento, status ---


def test_motor_fecha_quando_fica_parado_e_reabre_no_pedido_seguinte(make):
    service, engines, _ = make(idle_seconds=0.15)
    service.evaluate(START, 12, 1, wait=WAIT)
    assert service.status().engines_running == 1
    wait_until(lambda: service.status().engines_running == 0, message="o processo não fechou por ociosidade")
    assert engines.engines[0].closed
    assert service.evaluate(E4_FEN, 12, 1, wait=WAIT).source == "engine"
    assert len(engines.engines) == 2  # reabriu


def test_nao_abre_motor_enquanto_ninguem_pede(make):
    service, engines, _ = make()
    assert engines.engines == [] and service.status(probe=False).engines_running == 0


def test_desligar_para_a_busca_em_andamento_cancela_a_fila_e_fecha_o_motor(make):
    service, engines, cache = make()
    engines.block()
    running = service.evaluate(START, 12, 1, wait=0)
    engines.wait_calls(1)
    queued = service.evaluate(E4_FEN, 12, 1, wait=0)
    started = time.monotonic()
    service.shutdown(timeout=3)
    assert time.monotonic() - started < 2
    assert running.job.state == "cancelled" and queued.job.state == "cancelled"
    assert engines.alive == 0 and cache.count() == 0
    with pytest.raises(EngineFailed):
        service.evaluate(START, 12, 1)
    service.shutdown()  # idempotente


def test_desligar_mata_motor_travado_que_ignora_o_stop(make):
    engines = FakeEngines()
    engines.deaf = True
    service, _, _ = make(engines)
    service.evaluate(START, 12, 1, wait=0)
    engines.wait_calls(1)
    service.shutdown(timeout=0.3)
    assert engines.engines[0].killed and engines.alive == 0


def test_status_resume_o_que_acontece(make):
    service, engines, _ = make(workers=1, queue_limit=7, time_limit=9)
    idle = service.status()
    assert (idle.available, idle.version, idle.state, idle.busy, idle.queued) == (True, "FakeSF 1.0", "idle", 0, 0)
    assert (idle.workers, idle.queue_limit, idle.time_limit) == (1, 7, 9)
    engines.block()
    service.evaluate(START, 12, 1, wait=0)
    engines.wait_calls(1)
    service.evaluate(E4_FEN, 12, 1, wait=0)
    busy = service.status()
    assert (busy.state, busy.busy, busy.queued, busy.engines_running) == ("busy", 1, 1, 1)
    engines.release()
    wait_until(lambda: service.status().state == "idle")
    assert service.status().searches_run == 2


def test_status_nao_abre_motor_de_busca_so_sonda_a_versao_uma_vez(make):
    service, engines, _ = make(probe=False)
    service.status()
    service.status()
    assert len(engines.engines) == 1 and engines.engines[0].closed and engines.calls == []


def test_batch_com_versao_desconhecida_nao_trava_contra_a_sondagem(tmp_path):
    class SlowProbe(FakeEngines):
        gate = threading.Event()

        def __call__(self):
            self.gate.wait(WAIT)  # a sondagem fica segurando o cadeado dela até o teste soltar
            return super().__call__()

    service, engines, _ = make_service(tmp_path, SlowProbe(), probe=False)
    probing = threading.Thread(target=lambda: service.evaluate(START, 12, 1, wait=0), daemon=True)
    probing.start()
    wait_until(service._probe_lock.locked, message="a sondagem não começou")
    entered = threading.Event()

    def batched():
        entered.set()
        with service.batch():
            service.evaluate(E4_FEN, 12, 1, wait=0)

    batching = threading.Thread(target=batched, daemon=True)
    batching.start()
    entered.wait(WAIT)
    time.sleep(0.2)  # o batch já bateu no cadeado da sondagem
    SlowProbe.gate.set()
    probing.join(WAIT)
    batching.join(WAIT)
    stuck = probing.is_alive() or batching.is_alive()
    if not stuck:  # presas, o `shutdown` também esperaria pelo mesmo cadeado: deixa as threads (daemon) para trás
        engines.wait_calls(2)
        service.shutdown(timeout=2)
    assert not stuck, "sondagem e batch ficaram presos um no outro"


# --- peek, evaluate_moves, submit ---


def test_peek_so_le_o_cache_e_nunca_liga_o_motor(make):
    service, engines, _ = make()
    assert service.peek(START, 12) is None and engines.engines == []
    service.evaluate(START, 12, 2, wait=WAIT)
    peeked = service.peek(START, 10, 2)
    assert peeked.source == "cache" and peeked.depth == 12 and len(engines.calls) == 1
    assert service.peek(START, 14) is None  # mais fundo que o guardado
    assert service.peek(STALEMATE_FEN, 12) is None


def test_peek_sem_versao_conhecida_devolve_none(make, tmp_path):
    first, _, _ = make()
    first.evaluate(START, 12, 1, wait=WAIT)
    first.shutdown(timeout=2)
    second, engines, _ = make_service(tmp_path, probe=False)  # servidor novo: nenhum motor abriu ainda
    try:
        assert second.peek(START, 12) is None and engines.engines == []
    finally:
        second.shutdown(timeout=2)


def test_evaluate_moves_busca_so_entre_os_lances_dados_e_nao_usa_o_cache(make):
    clock = FakeClock()
    service, engines, cache = make(clock=clock)
    moves = [chess.Move.from_uci("a2a3"), chess.Move.from_uci("h2h3")]
    first = service.evaluate_moves(START, moves, 12, wait=WAIT)
    assert first.pv[0] == moves[0] and first.depth == 12 and cache.count() == 0
    clock.advance(11)  # (dentro dos 10 s o resultado concluído é só entregue de novo ao polling, sem buscar)
    service.evaluate_moves(START, moves, 12, wait=WAIT)
    assert len(engines.calls) == 2  # sem cache: roda de novo
    assert engines.calls[0]["root_moves"] == moves


def test_evaluate_moves_com_lance_ilegal(make):
    service, engines, _ = make()
    with pytest.raises(InvalidPosition):
        service.evaluate_moves(START, [chess.Move.from_uci("e2e5")], 12)
    with pytest.raises(InvalidPosition):
        service.evaluate_moves(START, [], 12)
    assert engines.engines == []


def test_evaluate_moves_tem_prioridade_alta_por_padrao(make):
    service, engines, _ = make()
    engines.block()
    service.evaluate(_fen(0), 12, 1, wait=0)
    engines.wait_calls(1)
    service.evaluate(_fen(1), 12, 1, wait=0, priority=Priority.NORMAL)
    pending = service.evaluate_moves(START, [chess.Move.from_uci("e2e4")], 12, wait=0)
    engines.release()
    wait_until(lambda: pending.job.state == "done")
    assert engines.calls[1]["root_moves"] is not None  # passou na frente do NORMAL


def test_submit_roda_uma_tarefa_no_motor_dedicado_com_a_mesma_fila(make):
    service, engines, _ = make()
    seen = {}

    def task(engine, stop):
        seen["engine"], seen["stop"] = engine, stop
        return "jogada"

    assert service.submit("bot-1", task, priority=Priority.HIGH, wait=WAIT) == "jogada"
    assert seen["engine"] is engines.engines[0] and service.status().busy == 0


def test_submit_pode_ser_cancelado_pela_chave_do_pending(make):
    service, engines, _ = make()
    gate = threading.Event()

    def task(engine, stop):
        gate.wait(5)
        return None

    pending = service.submit("longa", task, priority=Priority.NORMAL, wait=0)
    assert isinstance(pending, Pending)
    wait_until(lambda: pending.job.state == "running")
    assert service.cancel(pending.key) is True
    gate.set()
    wait_until(lambda: pending.job.state == "cancelled")


def test_erro_inesperado_na_tarefa_falha_o_trabalho_sem_pendurar(make):
    service, _, _ = make()

    def task(engine, stop):
        raise RuntimeError("bug")

    with pytest.raises(EngineFailed):
        service.submit("quebrada", task, priority=Priority.NORMAL, wait=WAIT)
    assert service.submit("ok", lambda e, s: 7, priority=Priority.NORMAL, wait=WAIT) == 7  # a thread segue viva


# --- revisão da Lupa: resultado concluído guardado, fila, banco, contadores ---

from sqlalchemy.exc import OperationalError  # noqa: E402

from app.services.motor_interativo import CRASH_MESSAGE, NOT_FOUND_MESSAGE  # noqa: E402


def test_polling_depois_de_a_busca_terminar_recebe_o_resultado_truncado_sem_recomecar(make):
    """Item 3: resultado truncado não vale como acerto de cache; sem isto, um polling curto recomeçaria a busca de 30 s."""
    engines = FakeEngines()
    engines.reached = 9
    service, _, _ = make(engines)
    pending = service.evaluate(START, 14, 1, wait=0)
    assert isinstance(pending, Pending)
    wait_until(lambda: pending.job.state == "done")
    again = service.evaluate(START, 14, 1, wait=0)  # o front repete a mesma URL, com wait curto
    assert not isinstance(again, Pending) and again.truncated and again.depth == 9
    assert len(engines.calls) == 1  # não recomeçou
    assert service.status().searches_run == 1


def test_evaluate_moves_tambem_entrega_o_resultado_ao_polling_sem_buscar_de_novo(make):
    service, engines, _ = make()
    moves = [chess.Move.from_uci("a2a3"), chess.Move.from_uci("h2h3")]
    pending = service.evaluate_moves(START, moves, 12, wait=0)
    wait_until(lambda: pending.job.state == "done")
    assert service.evaluate_moves(START, moves, 12, wait=0).depth == 12
    assert len(engines.calls) == 1


def test_resultado_guardado_expira_com_o_ttl_e_cancel_o_esquece(make):
    engines = FakeEngines()
    engines.reached = 9
    clock = FakeClock()
    service, _, _ = make(engines, clock=clock)
    pending = service.evaluate(START, 14, 1, wait=0)
    wait_until(lambda: pending.job.state == "done")
    assert service.cancel(pending.key) is False  # não há trabalho ativo, mas o resultado guardado é esquecido
    service.evaluate(START, 14, 1, wait=WAIT)
    assert len(engines.calls) == 2
    clock.advance(10.5)
    service.evaluate(START, 14, 1, wait=WAIT)
    assert len(engines.calls) == 3


def test_trabalho_sem_ttl_nao_guarda_resultado(make):
    engines = FakeEngines()
    engines.reached = 9
    service, _, _ = make(engines)
    service.evaluate(START, 14, 1, wait=WAIT, ttl=None)
    service.evaluate(START, 14, 1, wait=WAIT, ttl=None)
    assert len(engines.calls) == 2


def test_resultado_completo_nao_e_retido_porque_o_cache_ja_o_serve(make):
    service, engines, _ = make()
    service.evaluate(START, 12, 1, wait=WAIT)
    assert service._finished == {}
    assert service.evaluate(START, 12, 1, wait=0).source == "cache" and len(engines.calls) == 1


def test_so_o_que_o_cache_nao_serve_e_retido(make):
    engines = FakeEngines()
    engines.reached = 9
    service, _, _ = make(engines)
    service.evaluate(START, 14, 1, wait=WAIT)
    service.evaluate_moves(START, [chess.Move.from_uci("a2a3")], 12, wait=WAIT)
    assert len(service._finished) == 2


def test_evaluate_moves_com_outro_time_limit_e_outra_busca(make):
    service, engines, _ = make()
    moves = [chess.Move.from_uci("a2a3")]
    pending = service.evaluate_moves(START, moves, 12, wait=0, time_limit=5)
    wait_until(lambda: pending.job.state == "done")
    service.evaluate_moves(START, moves, 12, wait=WAIT, time_limit=60)
    assert [call["time_limit"] for call in engines.calls] == [5, 60]
    service.evaluate_moves(START, moves, 12, wait=0, time_limit=60)
    assert len(engines.calls) == 2


def test_resultado_truncado_com_outro_time_limit_tambem_e_outra_busca(make):
    engines = FakeEngines()
    engines.reached = 9
    service, _, _ = make(engines)
    service.evaluate(START, 14, 1, wait=WAIT, time_limit=5)
    service.evaluate(START, 14, 1, wait=WAIT, time_limit=60)
    assert [call["time_limit"] for call in engines.calls] == [5, 60]


def test_finished_limit_descarta_os_mais_antigos(make, monkeypatch):
    from app.services import motor_interativo

    monkeypatch.setattr(motor_interativo, "FINISHED_LIMIT", 3)
    engines = FakeEngines()
    engines.reached = 9
    service, _, _ = make(engines)
    for i in range(6):
        service.evaluate(_fen(i), 14, 1, wait=WAIT)
    assert len(service._finished) == 3
    assert len(engines.calls) == 6
    service.evaluate(_fen(5), 14, 1, wait=0)
    assert len(engines.calls) == 6
    service.evaluate(_fen(0), 14, 1, wait=WAIT)
    assert len(engines.calls) == 7


def test_finished_limit_tira_os_expirados_antes_do_mais_antigo(make, monkeypatch):
    from app.services import motor_interativo

    monkeypatch.setattr(motor_interativo, "FINISHED_LIMIT", 3)
    engines = FakeEngines()
    engines.reached = 9
    clock = FakeClock()
    service, _, _ = make(engines, clock=clock)
    service.evaluate(_fen(0), 14, 1, wait=WAIT, ttl=1000)
    service.evaluate(_fen(1), 14, 1, wait=WAIT, ttl=10)
    clock.advance(11)
    service.evaluate(_fen(2), 14, 1, wait=WAIT, ttl=1000)
    service.evaluate(_fen(3), 14, 1, wait=WAIT, ttl=1000)
    kept = {key[1] for key in service._finished}
    assert kept == {chess.Board(_fen(i)).epd() for i in (0, 2, 3)}


def test_pedido_low_nao_expulsa_um_normal_que_ja_espera(make):
    clock = FakeClock()
    service, engines, _ = make(clock=clock, queue_limit=1)
    engines.block()
    service.evaluate(_fen(0), 12, 1, wait=0)
    engines.wait_calls(1)
    normal = service.evaluate(_fen(1), 12, 1, wait=0, priority=Priority.NORMAL)
    clock.advance(1)
    low = service.evaluate(_fen(2), 12, 1, wait=0, priority=Priority.LOW)  # fila cheia: o pior é ele mesmo
    assert normal.job.state == "queued" and isinstance(low, Pending) and low.state == "queued"
    assert low.queue_position == 2 and service.status().queued == 1  # não entrou na fila
    high = service.evaluate(_fen(3), 12, 1, wait=0, priority=Priority.HIGH)  # um HIGH entra e expulsa o NORMAL
    assert normal.job.state == "cancelled" and high.job.state == "queued"
    engines.release()
    wait_until(lambda: high.job.state == "done")


def test_pedido_novo_de_mesma_prioridade_entra_e_expulsa_o_mais_antigo(make):
    clock = FakeClock()
    service, engines, _ = make(clock=clock, queue_limit=1)
    engines.block()
    service.evaluate(_fen(0), 12, 1, wait=0)
    engines.wait_calls(1)
    old = service.evaluate(_fen(1), 12, 1, wait=0)
    clock.advance(1)
    new = service.evaluate(_fen(2), 12, 1, wait=0)
    assert old.job.state == "cancelled" and new.job.state == "queued"
    engines.release()


class FakeDbError(OperationalError):
    """Um erro de banco como o do SQLAlchemy, com parâmetros que contêm a posição (não podem vazar)."""

    def __init__(self):
        super().__init__("INSERT INTO position_evals ...", {"epd": "rnbqkbnr/SEGREDO/8/8"}, Exception("database is locked"))


def test_erro_do_banco_ao_gravar_o_cache_devolve_o_resultado_e_mantem_o_motor(make, caplog):
    clock = FakeClock()
    service, engines, cache = make(clock=clock)

    def broken(*_args, **_kwargs):
        raise FakeDbError()

    cache.store = broken
    result = service.evaluate(START, 12, 2, wait=WAIT)
    assert result.source == "engine" and len(result.lines) == 2  # a avaliação já foi paga: entrega
    assert engines.engines[0].closed is False and service.status().engines_running == 1  # motor intacto
    status = service.status()
    assert status.last_error is None and status.restarts == 0 and status.searches_run == 1
    clock.advance(11)
    again = service.evaluate(START, 12, 2, wait=WAIT)  # nada foi lembrado como falha: roda de novo
    assert again.source == "engine" and len(engines.calls) == 2
    text = " ".join(record.getMessage() for record in caplog.records)
    assert "FakeDbError" in text and "SEGREDO" not in text and "rnbqkbnr" not in text and "INSERT" not in text


def test_gravacao_falha_o_resultado_fica_guardado_para_o_polling(make):
    service, engines, cache = make()

    def broken(*_args, **_kwargs):
        raise FakeDbError()

    cache.store = broken
    pending = service.evaluate(START, 12, 1, wait=0)
    wait_until(lambda: pending.job.state == "done")
    again = service.evaluate(START, 12, 1, wait=0)
    assert not isinstance(again, Pending) and again.source == "engine" and again.stored is False
    assert len(engines.calls) == 1


def test_erro_do_banco_na_leitura_do_cache_vale_como_miss(make):
    service, engines, cache = make()

    def broken(*_args, **_kwargs):
        raise FakeDbError()

    cache.lookup = broken
    assert service.evaluate(START, 12, 1, wait=WAIT).source == "engine"
    assert service.peek(START, 12, 1) is None  # peek também não levanta


def test_gravacao_lenta_do_cache_nao_mata_um_motor_saudavel(make):
    """A vigia vigia só a busca: uma escrita lenta (disco ocupado) além do limite não pode matar o motor."""
    service, engines, cache = make(time_limit=0.05, kill_grace=0.05)
    real_store = cache.store

    def slow_store(*args, **kwargs):
        time.sleep(0.4)  # bem acima de time_limit + kill_grace (0,1 s)
        return real_store(*args, **kwargs)

    cache.store = slow_store
    result = service.evaluate(START, 12, 1, wait=WAIT)
    assert result.source == "engine" and engines.engines[0].killed is False
    assert service.status().restarts == 0 and len(engines.engines) == 1


def test_status_nao_espera_uma_escrita_lenta_do_cache(make):
    service, _, cache = make()
    service.evaluate(START, 12, 1, wait=WAIT)  # o contador de linhas já existe
    holding, release, answered = threading.Event(), threading.Event(), []

    def slow_writer():
        with cache._rows_lock:  # como uma gravação/poda lenta
            holding.set()
            release.wait(5)

    thread = threading.Thread(target=slow_writer)
    thread.start()
    holding.wait(2)
    try:
        worker = threading.Thread(target=lambda: answered.append(service.status(probe=False)))
        started = time.monotonic()
        worker.start()
        worker.join(1.5)
        assert not worker.is_alive() and time.monotonic() - started < 1.0, "o status travou atrás da escrita"
        assert answered[0].cache_rows == 1
    finally:
        release.set()
        thread.join()


def test_restarts_conta_processos_reabertos_depois_de_uma_queda(make):
    engines = FakeEngines()
    engines.crash_first = 2  # as duas primeiras buscas caem
    clock = FakeClock()
    service, _, _ = make(engines, clock=clock)
    with pytest.raises(EngineFailed):
        service.evaluate(START, 12, 1, wait=WAIT)
    assert service.status().restarts == 1  # 1ª queda -> reabriu; a 2ª não reabriu nada ainda
    clock.advance(11)
    assert service.evaluate(START, 12, 1, wait=WAIT).source == "engine"
    assert service.status().restarts == 2  # agora reabriu depois da 2ª queda


def test_acerto_de_cache_dentro_da_tarefa_conta_hit_e_nao_miss(make):
    service, engines, cache = make()
    engines.block()
    service.evaluate(_fen(0), 12, 1, wait=0)  # ocupa o motor
    engines.wait_calls(1)
    queued = service.evaluate(START, 12, 1, wait=0)  # vai para a fila
    cache.store(START_EPD, "FakeSF 1.0", 12, [NewLine(Evaluation(cp=5), [chess.Move.from_uci("e2e4")])])  # alguém grava antes
    engines.release()
    wait_until(lambda: queued.job.state == "done")
    assert queued.job.result.source == "cache" and len(engines.calls) == 1  # só a busca da _fen(0)
    status = service.status()
    assert (status.cache_hits, status.cache_misses) == (1, 1)  # a busca de _fen(0) é o único miss


def test_miss_e_contado_uma_vez_por_busca_mesmo_com_varios_pedidos_iguais(make):
    service, engines, _ = make()
    engines.block()
    first = service.evaluate(START, 12, 1, wait=0)
    engines.wait_calls(1)
    for _ in range(5):
        service.evaluate(START, 12, 1, wait=0)
    engines.release()
    wait_until(lambda: first.job.state == "done")
    assert service.status().cache_misses == 1


def test_last_error_tem_texto_fixo_sem_caminho_nem_mensagem_de_biblioteca(make):
    engines = FakeEngines()
    engines.missing = True
    service, _, _ = make(engines, probe=False)
    with pytest.raises(EngineNotFound):
        service.evaluate(START, 12, 1, wait=WAIT)
    error = service.status(probe=False).last_error
    assert error["code"] == "engine_not_found" and error["message"] == NOT_FOUND_MESSAGE

    crashing = FakeEngines()
    crashing.crash_always = True
    service2, _, _ = make(crashing)
    with pytest.raises(EngineFailed):
        service2.evaluate(START, 12, 1, wait=WAIT)
    error = service2.status(probe=False).last_error
    assert error["code"] == "engine_failed" and error["message"] == CRASH_MESSAGE and "morreu" not in error["message"]


def test_pending_so_tem_queue_position_nula_quando_esta_rodando(make):
    service, engines, _ = make()
    engines.block()
    service.evaluate(_fen(0), 12, 1, wait=0)
    engines.wait_calls(1)
    running = service.evaluate(_fen(0), 12, 1, wait=0)  # o mesmo pedido de novo: agora já está no motor
    queued = service.evaluate(_fen(1), 12, 1, wait=0)
    assert running.state == "running" and running.queue_position is None
    assert queued.state == "queued" and queued.queue_position == 1
    engines.release()
