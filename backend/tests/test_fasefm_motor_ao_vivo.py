import inspect
import logging
import os
import re
import statistics
import threading
import time
from pathlib import Path

import chess
import chess.engine
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.avaliacoes import EvalCache
from app.services.motor_interativo import EngineService, Pending, Priority
from app.services.robo import searched
from app.services.stockfish import IterationBuilder, SearchLine, StockfishEngine, StopFlag
from tests.contrato_support import diferencas_de, exemplo_de
from tests.motor_support import (
    E4_EPD, E4_FEN, FIXED_NOW, MIDDLE_FEN, START_EPD, STALEMATE_FEN, FakeClock, make_service, make_session_factory,
    make_settings, wait_until,
)
from tests.motor_vivo_support import FabricaEmPassos, MotorAntigo
from tests.test_stockfish_real import STOCKFISH_BIN

COM_STOCKFISH = pytest.mark.skipif(STOCKFISH_BIN is None, reason="Stockfish não encontrado no ambiente")

ANTIGOS_PENDING = {"status", "fen", "epd", "turn", "requested_depth", "requested_multipv", "job", "retry_after_ms"}
ANTIGOS_READY = {
    "status", "fen", "epd", "turn", "requested_depth", "requested_multipv", "depth", "truncated", "source", "engine",
    "terminal", "lines",
}
CHAVES_DA_LINHA = {"rank", "depth", "eval", "white_win_chance", "move", "pv"}
FEN_RE = re.compile(r"[prnbqkPRNBQK1-8]{1,8}(/[prnbqkPRNBQK1-8]{1,8}){7} [wb] ")
FEN_FICTICIA = "8/8/3k4/8/8/3K4/8/8 w - - 0 1"
LIMIAR = 1.5
PEDIDA = 14
OUTRA_FEN = "rnbqkbnr/pppppppp/8/8/3P4/8/PPP1PPPP/RNBQKBNR b KQkq - 0 1"
DOIS_LANCES_FEN = "7k/5q2/8/8/8/8/8/K7 w - - 0 1"


def posicao(numero):
    tabuleiro = chess.Board()
    tabuleiro.push_uci(["d2d4", "c2c4", "g1f3", "g2g3", "b2b3", "e2e3", "a2a3", "f2f4"][numero])
    return tabuleiro.fen()


@pytest.fixture
def api(tmp_path, request):
    fabrica = FabricaEmPassos(profundidades=request.param) if hasattr(request, "param") else FabricaEmPassos()
    app = create_app(make_settings(tmp_path), interactive_engine_factory=fabrica)
    with TestClient(app) as client:
        wait_until(lambda: app.state.puzzle_manager.state() == "idle" and app.state.analysis_manager.state() == "idle")
        try:
            yield client, fabrica
        finally:
            fabrica.soltar()


@pytest.fixture
def servico(tmp_path):
    relogio = FakeClock()
    fabrica = FabricaEmPassos()
    service, _, cache = make_service(tmp_path, fabrica, clock=relogio)
    try:
        yield service, fabrica, relogio, cache
    finally:
        fabrica.soltar()
        service.shutdown()


def consultar(client, fen=E4_FEN, **parametros):
    parametros.setdefault("depth", PEDIDA)
    parametros.setdefault("wait_ms", 0)
    resposta = client.get("/api/engine/eval", params={"fen": fen, **parametros})
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def esperar_lista(client, minima=1, **parametros):
    limite = time.monotonic() + 10
    while time.monotonic() < limite:
        corpo = consultar(client, **parametros)
        if corpo["status"] == "ready" or (corpo["lines"] and corpo["depth"] >= minima):
            return corpo
        time.sleep(0.01)
    raise AssertionError("a lista do motor não veio")


def iniciar(client, fabrica, **parametros):
    corpo = consultar(client, **parametros)
    fabrica.wait_calls(1)
    return corpo


def test_antes_da_primeira_iteracao_o_pending_traz_lines_vazio_depth_nulo_e_complete_falso(api):
    client, fabrica = api
    corpo = iniciar(client, fabrica)
    assert corpo["status"] == "pending" and corpo["lines"] == [] and corpo["depth"] is None
    assert corpo["complete"] is False and corpo["retry_after_ms"] == 500
    assert ANTIGOS_PENDING <= set(corpo) and "partial" not in corpo
    assert set(corpo["job"]) == {"state", "queue_position", "waited_ms"}


def test_iteracao_rasa_abaixo_de_dez_nao_aparece(api):
    client, fabrica = api
    iniciar(client, fabrica)
    fabrica.liberar(1)
    time.sleep(0.15)
    corpo = consultar(client)
    assert corpo["status"] == "pending" and corpo["lines"] == [] and corpo["depth"] is None
    assert corpo["retry_after_ms"] == 500


@pytest.mark.parametrize("api", [(8, 9, 12)], indirect=True)
def test_iteracao_de_profundidade_nove_nao_aparece_e_a_de_doze_sim(api):
    client, fabrica = api
    iniciar(client, fabrica)
    fabrica.liberar(2)
    time.sleep(0.15)
    corpo = consultar(client)
    assert corpo["status"] == "pending" and corpo["lines"] == [] and corpo["depth"] is None
    fabrica.liberar(1)
    assert esperar_lista(client)["depth"] == 12


def test_primeira_lista_de_profundidade_dez_traz_as_linhas_no_formato_do_ready_mais_a_profundidade(api):
    client, fabrica = api
    iniciar(client, fabrica, multipv=3)
    fabrica.liberar(2)
    corpo = esperar_lista(client, multipv=3)
    assert corpo["status"] == "pending" and corpo["complete"] is False and corpo["depth"] == 10
    assert corpo["retry_after_ms"] == 250 and ANTIGOS_PENDING <= set(corpo) and corpo["job"]["state"] == "running"
    linhas = corpo["lines"]
    assert [linha["rank"] for linha in linhas] == [1, 2, 3]
    for linha in linhas:
        assert set(linha) == CHAVES_DA_LINHA and linha["depth"] == 10
        assert set(linha["eval"]) == {"cp", "mate"} and set(linha["move"]) == {"uci", "san"}
        assert linha["move"] == linha["pv"][0] and isinstance(linha["white_win_chance"], float)
    assert len({linha["move"]["uci"] for linha in linhas}) == 3


def test_as_listas_crescem_em_profundidade_na_ordem_e_duas_leituras_sem_novidade_sao_iguais(api):
    client, fabrica = api
    fabrica.profundidades = [8, 10, 12, 13]
    iniciar(client, fabrica, multipv=2)
    fabrica.liberar(2)
    primeira = esperar_lista(client, multipv=2)
    repetida = consultar(client, multipv=2)
    vistas = [primeira["depth"]]
    for esperada in (12, 13):
        fabrica.liberar(1)
        corpo = esperar_lista(client, minima=esperada, multipv=2)
        vistas.append(corpo["depth"])
    assert vistas == [10, 12, 13]
    assert repetida["depth"] == 10 and repetida["lines"] == primeira["lines"]
    assert all(linha["depth"] == 13 for linha in corpo["lines"]) and corpo["complete"] is False


def test_a_iteracao_final_sai_como_ready_e_nunca_como_pending(api):
    client, fabrica = api
    fabrica.segurar_final = True
    iniciar(client, fabrica)
    fabrica.liberar(4)
    wait_until(lambda: fabrica.permissoes == 0)
    time.sleep(0.2)
    segurado = consultar(client)
    assert segurado["status"] == "pending" and segurado["depth"] == 12 and segurado["complete"] is False
    assert all(linha["depth"] == 12 for linha in segurado["lines"])
    fabrica.liberou_final.set()
    pronto = None
    for _ in range(300):
        pronto = consultar(client)
        if pronto["status"] == "ready":
            break
        time.sleep(0.01)
    assert pronto["status"] == "ready" and pronto["depth"] == PEDIDA and pronto["complete"] is True


def test_ready_traz_complete_verdadeiro_e_a_profundidade_em_cada_linha_e_mantem_os_campos_antigos(api):
    client, fabrica = api
    fabrica.soltar()
    pronto = consultar(client, wait_ms=3000, multipv=2)
    assert pronto["status"] == "ready" and pronto["complete"] is True and ANTIGOS_READY <= set(pronto)
    assert len(pronto["lines"]) == 2
    for linha in pronto["lines"]:
        assert set(linha) == CHAVES_DA_LINHA and linha["depth"] == pronto["depth"]
    assert "retry_after_ms" not in pronto and "partial" not in pronto


def test_acerto_no_cache_vem_como_ready_direto_com_complete_e_sem_busca_nova(api):
    client, fabrica = api
    fabrica.soltar()
    primeiro = consultar(client, wait_ms=3000)
    segundo = consultar(client)
    assert segundo["status"] == "ready" and segundo["source"] == "cache" and segundo["complete"] is True
    assert all(linha["depth"] == segundo["depth"] for linha in segundo["lines"])
    assert primeiro["status"] == "ready" and len(fabrica.calls) == 1


def test_posicao_terminal_vem_ready_com_lines_vazio_e_complete_verdadeiro(api):
    client, fabrica = api
    corpo = consultar(client, fen=STALEMATE_FEN)
    assert corpo["status"] == "ready" and corpo["terminal"] == "stalemate"
    assert corpo["lines"] == [] and corpo["complete"] is True and fabrica.calls == []


def test_trabalho_ainda_na_fila_nao_tem_linhas(api):
    client, fabrica = api
    iniciar(client, fabrica)
    fila = consultar(client, fen=OUTRA_FEN)
    assert fila["status"] == "pending" and fila["job"]["state"] == "queued"
    assert fila["lines"] == [] and fila["depth"] is None and fila["complete"] is False and fila["retry_after_ms"] == 500


def test_posicao_com_dois_lances_legais_e_multipv_quatro_traz_duas_linhas_completas(api):
    client, fabrica = api
    iniciar(client, fabrica, fen=DOIS_LANCES_FEN, multipv=4)
    fabrica.liberar(2)
    corpo = esperar_lista(client, fen=DOIS_LANCES_FEN, multipv=4)
    assert len(corpo["lines"]) == 2 and {linha["depth"] for linha in corpo["lines"]} == {corpo["depth"]}
    assert corpo["requested_multipv"] == 4


def test_motor_que_cai_no_meio_zera_as_linhas_e_a_busca_recomeca_da_profundidade_dez(api):
    client, fabrica = api
    fabrica.cai_na_tentativa = 1
    iniciar(client, fabrica)
    fabrica.liberar(2)
    antes = esperar_lista(client)
    assert antes["depth"] == 10
    fabrica.queda.set()
    wait_until(lambda: len(fabrica.calls) == 2, message="a busca não recomeçou")
    depois = consultar(client)
    assert depois["status"] == "pending" and depois["lines"] == [] and depois["depth"] is None
    fabrica.liberar(2)
    recomecou = esperar_lista(client)
    assert recomecou["depth"] == 10


def test_leitura_concorrente_da_rota_nunca_ve_lista_pela_metade(tmp_path):
    fabrica = FabricaEmPassos(profundidades=tuple(range(10, 22)), livre=True)
    fabrica.pausa = 0.01
    app = create_app(make_settings(tmp_path), interactive_engine_factory=fabrica)
    vistas = []
    with TestClient(app) as client:
        wait_until(lambda: app.state.puzzle_manager.state() == "idle" and app.state.analysis_manager.state() == "idle")
        fim = time.monotonic() + 15
        while time.monotonic() < fim:
            corpo = consultar(client, depth=22, multipv=3)
            if corpo["status"] == "ready":
                break
            if corpo["lines"]:
                vistas.append((corpo["depth"], [linha["depth"] for linha in corpo["lines"]]))
    assert vistas and all(len(profundidades) == 3 and set(profundidades) == {depth} for depth, profundidades in vistas)
    assert [depth for depth, _ in vistas] == sorted(depth for depth, _ in vistas)


def test_pending_antigo_continua_valido_para_quem_ignora_os_campos_novos(api):
    client, fabrica = api
    corpo = iniciar(client, fabrica)
    antigo = {chave: corpo[chave] for chave in ANTIGOS_PENDING}
    assert antigo["status"] == "pending" and antigo["job"]["state"] in ("queued", "running")
    assert antigo["retry_after_ms"] in (250, 500) and antigo["epd"] == E4_EPD


def test_log_da_avaliacao_com_linhas_ao_vivo_nao_traz_fen(api, caplog):
    client, fabrica = api
    with caplog.at_level(logging.DEBUG):
        iniciar(client, fabrica, fen=MIDDLE_FEN)
        fabrica.liberar(2)
        consultar(client, fen=MIDDLE_FEN)
        fabrica.soltar()
        consultar(client, fen=MIDDLE_FEN, wait_ms=3000)
    texto = "\n".join(registro.getMessage() for registro in caplog.records if registro.name.startswith("app"))
    assert "avaliação" in texto and not FEN_RE.search(texto) and "r1bqkb1r" not in texto


def test_queda_do_motor_com_fen_na_mensagem_nao_vaza_na_resposta_nem_no_log(tmp_path, caplog):
    fabrica = FabricaEmPassos(livre=True)
    fabrica.crash_always = True
    fabrica.mensagem_queda = f"illegal uci e2e5 in {FEN_FICTICIA}"
    app = create_app(make_settings(tmp_path), interactive_engine_factory=fabrica)
    with TestClient(app) as client:
        wait_until(lambda: app.state.puzzle_manager.state() == "idle" and app.state.analysis_manager.state() == "idle")
        with caplog.at_level(logging.DEBUG):
            resposta = client.get("/api/engine/eval", params={"fen": E4_FEN, "depth": 12, "wait_ms": 3000})
    assert resposta.status_code == 503 and resposta.json()["error"]["code"] == "engine_failed"
    registros = "\n".join(registro.getMessage() for registro in caplog.records if registro.name.startswith("app"))
    assert FEN_FICTICIA not in resposta.text + registros and "illegal uci" not in resposta.text + registros


@pytest.fixture
def openapi(tmp_path):
    return create_app(Settings(username="alice", database_url=f"sqlite:///{tmp_path / 'c.db'}")).openapi()


def propriedades(openapi, nome):
    return openapi["components"]["schemas"][nome]["properties"]


def test_contrato_pending_e_ready_declaram_lines_depth_e_complete(openapi):
    pending, ready = propriedades(openapi, "EngineEvalPending"), propriedades(openapi, "EngineEvalReady")
    assert {"lines", "depth", "complete"} <= set(pending) and "complete" in ready
    assert pending["complete"].get("const") is False or pending["complete"].get("enum") == [False]
    assert ready["complete"].get("const") is True or ready["complete"].get("enum") == [True]
    assert "partial" not in pending and "partial" not in ready
    assert "null" in str(pending["depth"]) and "EngineEvalLine" in str(pending["lines"]) + str(ready["lines"])
    assert "depth" in propriedades(openapi, "EngineEvalLine")


def test_engine_line_e_deep_line_ficam_como_estao_sem_o_campo_depth(openapi):
    componentes = openapi["components"]["schemas"]
    assert "depth" not in componentes.get("EngineLine", {}).get("properties", {})
    assert "depth" not in propriedades(openapi, "DeepLine")
    assert set(propriedades(openapi, "DeepLine")) == {"rank", "eval", "white_win_chance", "move", "pv", "loss"}


def test_exemplos_pending_e_ready_da_documentacao_batem_com_os_esquemas_nos_dois_sentidos(openapi):
    pending = exemplo_de(("### GET /api/engine/eval", 1, None))
    ready = exemplo_de(("### GET /api/engine/eval", 0, None))
    assert pending["status"] == "pending" and pending["complete"] is False and pending["lines"] and "depth" in pending
    assert ready["status"] == "ready" and ready["complete"] is True
    assert all("depth" in linha for linha in pending["lines"] + ready["lines"])
    assert not diferencas_de(openapi, {"$ref": "#/components/schemas/EngineEvalPending"}, pending)
    assert not diferencas_de(openapi, {"$ref": "#/components/schemas/EngineEvalReady"}, ready)


def test_o_parcial_do_trabalho_e_uma_tupla_depth_e_linhas_trocada_e_nunca_alterada_no_lugar(servico):
    service, fabrica, relogio, _ = servico
    pendente = service.evaluate(E4_FEN, PEDIDA, 3)
    assert isinstance(pendente, Pending)
    fabrica.wait_calls(1)
    assert pendente.job.partial is None and pendente.partial is None
    fabrica.liberar(2)
    wait_until(lambda: pendente.job.partial is not None)
    lida = pendente.job.partial
    assert isinstance(lida, tuple) and len(lida) == 2 and lida[0] == 10 and not isinstance(lida[1], list)
    copia = (lida[0], tuple(lida[1]))
    assert all(isinstance(linha, SearchLine) and linha.depth == 10 for linha in lida[1]) and len(lida[1]) == 3
    fabrica.liberar(1)
    wait_until(lambda: pendente.job.partial is not lida)
    assert (lida[0], tuple(lida[1])) == copia and pendente.job.partial[0] == 12


def test_o_pending_devolvido_carrega_o_parcial_lido_junto_com_o_estado(servico):
    service, fabrica, relogio, _ = servico
    service.evaluate(E4_FEN, PEDIDA, 2)
    fabrica.wait_calls(1)
    fabrica.liberar(2)

    def parcial_pronto():
        resposta = service.evaluate(E4_FEN, PEDIDA, 2)
        return isinstance(resposta, Pending) and resposta.partial is not None

    wait_until(parcial_pronto)
    pendente = service.evaluate(E4_FEN, PEDIDA, 2)
    assert pendente.state == "running" and pendente.partial[0] == 10 and len(pendente.partial[1]) == 2


def test_leitura_concorrente_do_servico_sempre_ve_uma_lista_da_mesma_profundidade(tmp_path):
    relogio = FakeClock()
    fabrica = FabricaEmPassos(profundidades=tuple(range(10, 30)), livre=True)
    fabrica.pausa = 0.01
    service, _, _ = make_service(tmp_path, fabrica, clock=relogio)
    try:
        lidas = []
        fim = time.monotonic() + 15
        while time.monotonic() < fim:
            resposta = service.evaluate(E4_FEN, 30, 3)
            if not isinstance(resposta, Pending):
                break
            if resposta.partial:
                profundidade, linhas = resposta.partial
                lidas.append((profundidade, [linha.depth for linha in linhas]))
    finally:
        service.shutdown()
    assert lidas and all(len(depths) == 3 and set(depths) == {depth} for depth, depths in lidas)


def pedir(service, fen, **opcoes):
    return service.evaluate(fen, PEDIDA, **opcoes)


def iniciar_x(servico):
    service, fabrica, relogio, cache = servico
    pendente = pedir(service, E4_FEN)
    assert isinstance(pendente, Pending)
    fabrica.wait_calls(1)
    return pendente


def esperar_sem_parada(fabrica):
    assert fabrica.aguardar_nada_parado() == []


def liberar_e_ver_terminar(servico, esperados):
    _, fabrica, _, _ = servico
    fabrica.soltar()
    wait_until(lambda: len(fabrica.concluidas) == esperados, timeout=10)
    assert fabrica.paradas == []


def test_busca_abandonada_ha_mais_de_tres_vezes_o_intervalo_e_parada_quando_chega_outra_posicao(servico):
    service, fabrica, relogio, cache = servico
    iniciar_x(servico)
    relogio.advance(LIMIAR + 0.1)
    pedir(service, OUTRA_FEN)
    wait_until(lambda: E4_EPD in fabrica.paradas, message="a busca abandonada não foi parada")
    assert E4_EPD not in fabrica.concluidas
    fabrica.soltar()
    wait_until(lambda: cache.rows_snapshot() == 1, timeout=20)
    assert len(fabrica.concluidas) == 1 and fabrica.paradas == [E4_EPD]


def test_busca_parada_por_abandono_recomeca_do_zero_quando_pedida_de_novo(servico):
    service, fabrica, relogio, _ = servico
    iniciar_x(servico)
    relogio.advance(LIMIAR + 0.1)
    pedir(service, OUTRA_FEN)
    wait_until(lambda: E4_EPD in fabrica.paradas)
    fabrica.soltar()
    wait_until(lambda: len(fabrica.concluidas) == 1)
    volta = pedir(service, E4_FEN, wait=3.0)
    assert not isinstance(volta, Pending) and volta.source == "engine" and volta.depth >= PEDIDA
    assert fabrica.epds().count(E4_EPD) == 2


@pytest.mark.parametrize("folga", [0.0, 0.45, 1.0, LIMIAR - 0.1, LIMIAR])
def test_busca_consultada_ha_menos_do_limite_nunca_e_parada(servico, folga):
    service, fabrica, relogio, _ = servico
    iniciar_x(servico)
    relogio.advance(folga)
    pedir(service, OUTRA_FEN)
    esperar_sem_parada(fabrica)
    liberar_e_ver_terminar(servico, 2)


def test_o_limite_e_tres_vezes_o_intervalo_de_consulta_e_nao_um_valor_menor(servico):
    service, fabrica, relogio, _ = servico
    iniciar_x(servico)
    relogio.advance(LIMIAR + 0.01)
    pedir(service, OUTRA_FEN)
    wait_until(lambda: E4_EPD in fabrica.paradas)


def test_sem_pedido_de_outra_chave_a_busca_antiga_segue_mesmo_muito_depois(servico):
    service, fabrica, relogio, _ = servico
    iniciar_x(servico)
    relogio.advance(600.0)
    esperar_sem_parada(fabrica)
    liberar_e_ver_terminar(servico, 1)


def test_pedido_da_mesma_chave_renova_e_nao_conta_como_pedido_novo(servico):
    service, fabrica, relogio, _ = servico
    iniciar_x(servico)
    relogio.advance(10.0)
    repetido = pedir(service, E4_FEN)
    assert isinstance(repetido, Pending)
    esperar_sem_parada(fabrica)
    liberar_e_ver_terminar(servico, 1)


def test_pedido_novo_de_prioridade_pior_nao_derruba_e_de_prioridade_igual_ou_melhor_derruba(servico):
    service, fabrica, relogio, _ = servico
    iniciar_x(servico)
    relogio.advance(LIMIAR + 1.0)
    pedir(service, OUTRA_FEN, priority=Priority.LOW)
    esperar_sem_parada(fabrica)
    pedir(service, posicao(1), priority=Priority.NORMAL)
    wait_until(lambda: E4_EPD in fabrica.paradas, message="um pedido normal deveria derrubar a busca abandonada")


def test_chamada_ainda_dentro_de_wait_nunca_tem_a_busca_parada(servico):
    service, fabrica, relogio, _ = servico
    resultado = {}

    def esperar_longo():
        resultado["valor"] = pedir(service, E4_FEN, wait=5.0)

    thread = threading.Thread(target=esperar_longo, daemon=True)
    thread.start()
    fabrica.wait_calls(1)
    time.sleep(0.1)
    relogio.advance(60.0)
    pedir(service, OUTRA_FEN)
    esperar_sem_parada(fabrica)
    fabrica.soltar()
    thread.join(10)
    assert not thread.is_alive() and not isinstance(resultado["valor"], Pending)
    assert fabrica.paradas == []


def test_o_fim_da_espera_renova_o_ultimo_pedido_mesmo_com_o_relogio_andando_dentro_do_wait(servico):
    service, fabrica, relogio, _ = servico
    ritmo = threading.Thread(target=lambda: (time.sleep(0.1), relogio.advance(2.0)), daemon=True)
    ritmo.start()
    devolvido = pedir(service, E4_FEN, wait=0.4)
    ritmo.join()
    assert isinstance(devolvido, Pending)
    pedir(service, OUTRA_FEN)
    esperar_sem_parada(fabrica)
    liberar_e_ver_terminar(servico, 2)


def consulta_como_o_front(service, fen, relogio, espera, dentro, fora):
    voltou, seguir, fim = threading.Event(), threading.Event(), threading.Event()
    registros = []

    def laco():
        while not fim.is_set():
            registros.append(pedir(service, fen, wait=espera))
            voltou.set()
            seguir.wait(10)
            seguir.clear()

    thread = threading.Thread(target=laco, daemon=True)
    thread.start()

    def rodada():
        time.sleep(espera / 2)
        relogio.advance(dentro)
        assert voltou.wait(10)
        voltou.clear()
        relogio.advance(fora)

    return thread, rodada, seguir, fim, registros


def polling_do_front(servico, rodadas, espera, dentro, fora):
    service, fabrica, relogio, _ = servico
    thread, rodada, seguir, fim, registros = consulta_como_o_front(service, E4_FEN, relogio, espera, dentro, fora)
    fabrica.wait_calls(1)
    for numero in range(rodadas):
        rodada()
        pedir(service, posicao(numero))
        assert fabrica.paradas == []
        seguir.set()
    return thread, seguir, fim, registros


RITMOS = [(0.2, 0.2, 0.25), (0.3, 1.5, 0.5)]
IDS_RITMOS = ["wait_ms 200 e cerca de 450 ms por ciclo", "wait_ms 1500 e 500 ms entre chamadas"]


@pytest.mark.parametrize("espera,dentro,fora", RITMOS, ids=IDS_RITMOS)
def test_polling_real_nao_perde_a_busca_consultada_e_ela_termina(servico, espera, dentro, fora):
    service, fabrica, relogio, _ = servico
    thread, seguir, fim, registros = polling_do_front(servico, 4, espera, dentro, fora)
    assert fabrica.paradas == []
    fim.set()
    fabrica.soltar()
    seguir.set()
    thread.join(10)
    wait_until(lambda: E4_EPD in fabrica.concluidas, timeout=10)
    assert fabrica.paradas == []
    final = pedir(service, E4_FEN, wait=3.0)
    assert not isinstance(final, Pending) and final.depth >= PEDIDA
    assert all(isinstance(item, Pending) for item in registros[:4])


@pytest.mark.parametrize("espera,dentro,fora", RITMOS, ids=IDS_RITMOS)
def test_quando_o_cliente_deixa_de_consultar_por_mais_de_1_5_s_um_pedido_novo_para_a_busca(servico, espera, dentro, fora):
    service, fabrica, relogio, _ = servico
    thread, seguir, fim, registros = polling_do_front(servico, 3, espera, dentro, fora)
    fim.set()
    seguir.set()
    thread.join(10)
    assert not thread.is_alive() and fabrica.paradas == []
    relogio.advance(LIMIAR + 0.1)
    pedir(service, posicao(6))
    wait_until(lambda: E4_EPD in fabrica.paradas, message="a busca sem ninguém consultando deveria parar")


def test_duas_posicoes_que_se_alternam_no_ritmo_do_front_terminam_as_duas(servico):
    service, fabrica, relogio, cache = servico
    for _ in range(8):
        for fen in (E4_FEN, OUTRA_FEN):
            pedir(service, fen)
            relogio.advance(0.225)
    assert fabrica.paradas == []
    fabrica.soltar()
    for fen in (E4_FEN, OUTRA_FEN):
        final = pedir(service, fen, wait=5.0)
        assert not isinstance(final, Pending) and final.depth >= PEDIDA
    assert fabrica.paradas == [] and cache.rows_snapshot() == 2


def test_pular_varias_posicoes_e_pedir_a_ultima_nao_espera_as_abandonadas(servico):
    service, fabrica, relogio, _ = servico
    pedir(service, E4_FEN)
    fabrica.wait_calls(1)
    for numero in range(2):
        relogio.advance(0.3)
        pedir(service, posicao(numero))
    relogio.advance(LIMIAR + 0.5)
    pedir(service, posicao(5))
    wait_until(lambda: E4_EPD in fabrica.paradas)
    fabrica.soltar()
    final = pedir(service, posicao(5), wait=5.0)
    assert not isinstance(final, Pending) and final.depth >= PEDIDA


def test_busca_de_lances_escolhidos_nunca_e_parada_por_abandono(servico):
    service, fabrica, relogio, _ = servico
    lances = [chess.Move.from_uci("e7e5"), chess.Move.from_uci("c7c5")]
    pendente = service.evaluate_moves(chess.Board(E4_FEN), lances, PEDIDA)
    assert isinstance(pendente, Pending)
    fabrica.wait_calls(1)
    relogio.advance(LIMIAR + 5.0)
    pedir(service, OUTRA_FEN)
    pedir(service, posicao(1), priority=Priority.HIGH)
    esperar_sem_parada(fabrica)
    liberar_e_ver_terminar(servico, 3)


@pytest.mark.parametrize("prazo", [10.0, None])
def test_tarefa_de_submit_nunca_e_parada_por_abandono(servico, prazo):
    service, fabrica, relogio, _ = servico
    parada = []
    entrou, soltar = threading.Event(), threading.Event()

    def tarefa(engine, stop):
        entrou.set()
        soltar.wait(10)
        parada.append(stop.is_set())
        return "feito"

    pendente = service.submit("analise", tarefa, priority=Priority.NORMAL, ttl=prazo)
    assert isinstance(pendente, Pending) and entrou.wait(5)
    relogio.advance(LIMIAR + 50.0)
    pedir(service, OUTRA_FEN)
    pedir(service, posicao(1), priority=Priority.HIGH)
    time.sleep(0.15)
    soltar.set()
    wait_until(lambda: parada)
    assert parada == [False]


def iniciar_baixa(servico):
    service, fabrica, relogio, cache = servico
    pendente = pedir(service, E4_FEN, priority=Priority.LOW, prefetch=True)
    assert isinstance(pendente, Pending)
    fabrica.wait_calls(1)
    return pendente


def iniciar_dois(servico2, prefetch):
    service, fabrica, relogio, _ = servico2
    normal = pedir(service, E4_FEN)
    especulativo = pedir(service, OUTRA_FEN, priority=Priority.LOW, prefetch=prefetch)
    fabrica.wait_calls(2)
    return normal, especulativo


@pytest.fixture
def servico2(tmp_path):
    relogio = FakeClock()
    fabrica = FabricaEmPassos()
    service, _, cache = make_service(tmp_path, fabrica, clock=relogio, workers=2)
    try:
        yield service, fabrica, relogio, cache
    finally:
        fabrica.soltar()
        service.shutdown()


def test_pedido_prefetch_marca_o_trabalho_como_especulativo_e_o_normal_comum_nao(servico):
    service, fabrica, relogio, _ = servico
    marcado = pedir(service, E4_FEN, priority=Priority.LOW, prefetch=True)
    comum = pedir(service, OUTRA_FEN, priority=Priority.LOW)
    normal = pedir(service, posicao(1))
    assert marcado.job.speculative is True and comum.job.speculative is False and normal.job.speculative is False


@pytest.mark.parametrize("prioridade", [Priority.NORMAL, Priority.HIGH], ids=["normal", "alta"])
def test_pre_calculo_sem_consulta_e_parado_na_hora_quando_um_normal_ou_alto_de_outra_chave_e_criado(servico, prioridade):
    service, fabrica, relogio, _ = servico
    iniciar_baixa(servico)
    pedir(service, OUTRA_FEN, priority=prioridade)
    wait_until(lambda: E4_EPD in fabrica.paradas, message="o pré-cálculo deveria parar sem esperar 1,5 s")
    assert relogio.now == 1000.0


@pytest.mark.parametrize("prefetch", [True, False], ids=["prefetch", "baixo comum"])
def test_pre_calculo_nao_e_parado_por_um_baixo_criado_depois_nem_com_o_relogio_andando(servico2, prefetch):
    service, fabrica, relogio, _ = servico2
    normal, especulativo = iniciar_dois(servico2, True)
    relogio.advance(10.0)
    pedir(service, posicao(1), priority=Priority.LOW, prefetch=prefetch)
    esperar_sem_parada(fabrica)
    assert especulativo.job.speculative is True and normal.job.state == "running"


def test_pre_calculo_nao_e_parado_por_normal_de_outra_chave_que_apenas_se_junta_a_um_trabalho_existente(servico2):
    service, fabrica, relogio, _ = servico2
    normal, especulativo = iniciar_dois(servico2, True)
    juntou = pedir(service, E4_FEN)
    assert isinstance(juntou, Pending) and juntou.job is normal.job
    esperar_sem_parada(fabrica)
    assert especulativo.job.speculative is True
    pedir(service, posicao(1))
    wait_until(lambda: chess.Board(OUTRA_FEN).epd() in fabrica.paradas)
    assert E4_EPD not in fabrica.paradas


def test_normal_da_mesma_chave_junta_se_ao_pre_calculo_limpa_a_marca_e_a_busca_termina(servico):
    service, fabrica, relogio, cache = servico
    pendente = iniciar_baixa(servico)
    assert pendente.job.priority == Priority.LOW and pendente.job.speculative is True
    juntou = pedir(service, E4_FEN, priority=Priority.NORMAL)
    assert isinstance(juntou, Pending) and juntou.job is pendente.job
    assert pendente.job.priority == Priority.NORMAL and pendente.job.speculative is False
    pedir(service, OUTRA_FEN, priority=Priority.NORMAL)
    esperar_sem_parada(fabrica)
    liberar_e_ver_terminar(servico, 2)
    wait_until(lambda: cache.rows_snapshot() == 2, timeout=20)


def test_baixo_comum_da_mesma_chave_tambem_limpa_a_marca_e_prefetch_nao_marca_trabalho_existente(servico2):
    service, fabrica, relogio, _ = servico2
    normal, especulativo = iniciar_dois(servico2, True)
    pedir(service, OUTRA_FEN, priority=Priority.LOW)
    assert especulativo.job.speculative is False
    pedir(service, E4_FEN, priority=Priority.LOW, prefetch=True)
    assert normal.job.speculative is False
    pedir(service, posicao(1))
    esperar_sem_parada(fabrica)
    liberar_e_ver_terminar(servico2, 3)


def test_baixo_sem_marca_nunca_e_parado_nem_por_normal_novo_nem_por_abandono(servico):
    service, fabrica, relogio, _ = servico
    pendente = pedir(service, E4_FEN, priority=Priority.LOW)
    fabrica.wait_calls(1)
    relogio.advance(LIMIAR + 5.0)
    pedir(service, OUTRA_FEN, priority=Priority.NORMAL)
    pedir(service, posicao(1), priority=Priority.HIGH)
    esperar_sem_parada(fabrica)
    assert pendente.job.speculative is False
    liberar_e_ver_terminar(servico, 3)


def test_abandono_so_e_decidido_na_criacao_de_trabalho_novo_nunca_ao_juntar_se_a_um_existente(servico2):
    service, fabrica, relogio, _ = servico2
    abandonado = pedir(service, E4_FEN)
    outro = pedir(service, OUTRA_FEN)
    fabrica.wait_calls(2)
    relogio.advance(LIMIAR + 0.5)
    pedir(service, OUTRA_FEN)
    pedir(service, OUTRA_FEN, priority=Priority.HIGH)
    esperar_sem_parada(fabrica)
    assert abandonado.job.state == "running" and outro.job.state == "running"
    pedir(service, posicao(1))
    wait_until(lambda: E4_EPD in fabrica.paradas)
    assert chess.Board(OUTRA_FEN).epd() not in fabrica.paradas


def test_arvore_de_aberturas_dois_filhos_baixos_alternados_terminam_os_dois_sem_recriar(servico):
    service, fabrica, relogio, cache = servico
    filhos = [E4_FEN, OUTRA_FEN]
    for _ in range(6):
        with service.batch():
            for fen in filhos:
                service.evaluate(fen, PEDIDA, 1, wait=0, priority=Priority.LOW)
        relogio.advance(0.6)
    assert fabrica.paradas == []
    fabrica.soltar()
    for fen in filhos:
        final = service.evaluate(fen, PEDIDA, 1, wait=5.0, priority=Priority.LOW)
        assert not isinstance(final, Pending) and final.depth >= PEDIDA
    assert fabrica.paradas == [] and sorted(fabrica.epds()) == sorted(chess.Board(fen).epd() for fen in filhos)
    wait_until(lambda: cache.rows_snapshot() == 2, timeout=20)


def test_arvore_de_aberturas_um_normal_novo_no_meio_nao_para_o_filho_baixo(servico):
    service, fabrica, relogio, _ = servico
    with service.batch():
        service.evaluate(E4_FEN, PEDIDA, 1, wait=0, priority=Priority.LOW)
        service.evaluate(OUTRA_FEN, PEDIDA, 1, wait=0, priority=Priority.LOW)
    fabrica.wait_calls(1)
    relogio.advance(LIMIAR + 3.0)
    pedir(service, posicao(1))
    esperar_sem_parada(fabrica)
    fabrica.soltar()
    wait_until(lambda: len(fabrica.concluidas) == 3, timeout=10)
    assert fabrica.paradas == []


def test_pre_calculo_com_alguem_esperando_dentro_do_wait_nao_e_parado(servico):
    service, fabrica, relogio, _ = servico
    resultado = {}
    thread = threading.Thread(
        target=lambda: resultado.setdefault("valor", pedir(service, E4_FEN, priority=Priority.LOW, prefetch=True, wait=5.0)),
        daemon=True,
    )
    thread.start()
    fabrica.wait_calls(1)
    time.sleep(0.1)
    pedir(service, OUTRA_FEN, priority=Priority.NORMAL)
    esperar_sem_parada(fabrica)
    fabrica.soltar()
    thread.join(10)
    assert not thread.is_alive() and not isinstance(resultado["valor"], Pending) and fabrica.paradas == []


def test_pre_calculo_parado_nao_grava_nada_no_cache_e_a_posicao_pedida_completa(servico):
    service, fabrica, relogio, cache = servico
    iniciar_baixa(servico)
    pedir(service, OUTRA_FEN)
    wait_until(lambda: E4_EPD in fabrica.paradas)
    fabrica.soltar()
    final = pedir(service, OUTRA_FEN, wait=5.0)
    assert not isinstance(final, Pending) and cache.rows_snapshot() == 1 and fabrica.paradas == [E4_EPD]


@pytest.mark.parametrize(
    "parametros", [{"prefetch": "true"}, {"prefetch": "true", "priority": "normal"}, {"prefetch": "talvez"}],
    ids=["padrão normal", "normal explícito", "valor inválido"],
)
def test_prefetch_sem_prioridade_baixa_ou_invalido_da_422_invalid_parameter_sem_tocar_o_motor(api, parametros):
    client, fabrica = api
    resposta = client.get("/api/engine/eval", params={"fen": E4_FEN, "depth": PEDIDA, "wait_ms": 0, **parametros})
    assert resposta.status_code == 422 and resposta.json()["error"]["code"] == "invalid_parameter"
    assert fabrica.calls == []


@pytest.mark.parametrize(
    "parametros",
    [{"prefetch": "true", "priority": "low"}, {"prefetch": "false"}, {"prefetch": "false", "priority": "low"}, {"priority": "low"}],
)
def test_prefetch_com_prioridade_baixa_ou_desligado_continua_respondendo_pending(api, parametros):
    client, fabrica = api
    resposta = client.get("/api/engine/eval", params={"fen": E4_FEN, "depth": PEDIDA, "wait_ms": 0, **parametros})
    assert resposta.status_code == 200 and resposta.json()["status"] == "pending"


def test_rota_com_prefetch_marca_e_o_pedido_normal_seguinte_para_a_busca_na_hora(api):
    client, fabrica = api
    consultar(client, priority="low", prefetch="true")
    fabrica.wait_calls(1)
    consultar(client, fen=OUTRA_FEN)
    wait_until(lambda: E4_EPD in fabrica.paradas, message="o pré-cálculo deveria parar na hora")


def test_rota_baixo_publico_sem_prefetch_nao_e_parado_por_pedido_normal(api):
    client, fabrica = api
    consultar(client, priority="low")
    fabrica.wait_calls(1)
    consultar(client, fen=OUTRA_FEN)
    assert fabrica.aguardar_nada_parado() == []


def test_ready_truncado_traz_a_profundidade_minima_das_linhas_em_cada_linha(api):
    client, fabrica = api
    fabrica.soltar()
    fabrica.finais = [13, 11, 12]
    pronto = consultar(client, wait_ms=3000, multipv=3)
    assert pronto["status"] == "ready" and pronto["truncated"] is True and pronto["depth"] == 11
    assert [linha["depth"] for linha in pronto["lines"]] == [11, 11, 11]
    assert pronto["complete"] is True


def test_motor_antigo_sem_publish_serve_lances_escolhidos_e_tarefas_de_submit(tmp_path):
    antigo = MotorAntigo()
    service, _, _ = make_service(tmp_path, FabricaEmPassos(), clock=FakeClock())
    service._engine_factory = lambda: antigo
    try:
        lance = service.evaluate_moves(chess.Board(E4_FEN), [chess.Move.from_uci("e7e5")], 8, wait=5.0)
        saida = service.submit("tarefa", lambda engine, stop: engine.search(chess.Board(), 6, 1, 5.0, stop), priority=Priority.NORMAL, wait=5.0)
    finally:
        service.shutdown()
    assert not isinstance(lance, Pending) and lance.pv[0].uci() == "e7e5"
    assert not isinstance(saida, Pending) and saida[0].pv and antigo.chamadas == [E4_EPD, START_EPD]


def test_o_robo_chama_search_sem_publish_e_continua_funcionando():
    fabrica = FabricaEmPassos(livre=True)
    linhas = searched(fabrica(), chess.Board(), 6, 2)
    assert len(linhas) == 2 and fabrica.publicadores == [False]
    assert fabrica.calls[0]["epd"] == START_EPD


def test_o_search_real_aceita_publish_opcional_e_o_robo_nao_o_usa():
    parametros = inspect.signature(StockfishEngine.search).parameters
    assert "publish" in parametros and parametros["publish"].default is None
    assert list(parametros)[:6] == ["self", "board", "depth", "multipv", "time_limit", "stop"]
    robo = (Path(__file__).parents[1] / "app" / "services" / "robo.py").read_text(encoding="utf-8")
    assert "publish" not in robo


def test_o_servico_pede_publicacao_so_nas_buscas_de_posicao_e_nunca_nas_de_lances_escolhidos(servico):
    service, fabrica, relogio, _ = servico
    fabrica.soltar()
    service.evaluate(E4_FEN, 6, wait=3.0)
    service.evaluate_moves(chess.Board(E4_FEN), [chess.Move.from_uci("e7e5")], 6, wait=3.0)
    assert fabrica.publicadores == [True, False]


def test_fila_e_prazo_dos_pedidos_seguem_como_antes(servico):
    service, fabrica, relogio, _ = servico
    iniciar_x(servico)
    pedir(service, OUTRA_FEN)
    relogio.advance(10.5)
    fabrica.soltar()
    wait_until(lambda: E4_EPD in fabrica.concluidas)
    esperar_sem_parada(fabrica)
    assert fabrica.epds() == [E4_EPD]
    segundo = pedir(service, OUTRA_FEN, wait=3.0)
    assert not isinstance(segundo, Pending)
    assert fabrica.epds() == [E4_EPD, chess.Board(OUTRA_FEN).epd()]


def motor_real():
    return StockfishEngine(STOCKFISH_BIN, 12)


@COM_STOCKFISH
@pytest.mark.parametrize("fen,multipv,esperadas", [(chess.STARTING_FEN, 3, 3), (DOIS_LANCES_FEN, 4, 2)], ids=["3 linhas", "2 lances legais"])
def test_motor_real_publica_so_iteracoes_completas_com_profundidade_crescente(fen, multipv, esperadas):
    motor = motor_real()
    publicadas = []
    try:
        linhas = motor.search(chess.Board(fen), 12, multipv, 30, StopFlag(), publish=lambda lista: publicadas.append(list(lista)))
    finally:
        motor.close()
    assert linhas and publicadas
    assert all(len(lista) == esperadas and len({linha.depth for linha in lista}) == 1 for lista in publicadas)
    profundidades = [lista[0].depth for lista in publicadas]
    assert profundidades == sorted(set(profundidades))
    assert all(len({linha.pv[0] for linha in lista}) == esperadas for lista in publicadas)


@COM_STOCKFISH
def test_motor_real_sem_publish_continua_devolvendo_as_linhas_como_o_robo_pede():
    motor = motor_real()
    try:
        linhas = searched(motor, chess.Board(), 8, 2)
    finally:
        motor.close()
    assert len(linhas) == 2 and all(isinstance(linha, SearchLine) for linha in linhas)


@COM_STOCKFISH
def test_motor_real_pending_traz_linhas_antes_do_ready_e_a_profundidade_nunca_desce(tmp_path):
    app = create_app(make_settings(tmp_path), interactive_engine_factory=motor_real)
    vistas = []
    with TestClient(app) as client:
        wait_until(lambda: app.state.puzzle_manager.state() == "idle" and app.state.analysis_manager.state() == "idle")
        limite = time.monotonic() + 90
        while time.monotonic() < limite:
            corpo = consultar(client, fen=chess.STARTING_FEN, depth=16, multipv=3, wait_ms=200)
            vistas.append(corpo)
            if corpo["status"] == "ready":
                break
    comlinhas = [corpo for corpo in vistas if corpo["status"] == "pending" and corpo["lines"]]
    assert vistas[-1]["status"] == "ready" and vistas[-1]["complete"] is True and vistas[-1]["depth"] >= 16
    assert comlinhas, "nenhuma lista parcial antes do ready"
    profundidades = [corpo["depth"] for corpo in comlinhas]
    assert profundidades == sorted(profundidades) and min(profundidades) >= 10
    assert all(len(corpo["lines"]) == 3 and {linha["depth"] for linha in corpo["lines"]} == {corpo["depth"]} for corpo in comlinhas)
    assert all(corpo["retry_after_ms"] == 250 for corpo in comlinhas)


@COM_STOCKFISH
def test_meta_de_aceite_primeira_lista_do_motor_em_ate_400_ms_na_mediana(tmp_path):
    carga = os.getloadavg()[0]
    nucleos = os.cpu_count() or 1
    meta = 0.4 if carga <= nucleos else 0.8
    cache = EvalCache(make_session_factory(tmp_path), 1000, lambda: FIXED_NOW)
    service = EngineService(motor_real, cache)
    tempos = []
    try:
        service.evaluate(E4_FEN, 8, 1, wait=20.0)
        for numero in range(5):
            fen = posicao(numero)
            inicio = time.monotonic()
            while True:
                resposta = service.evaluate(fen, 14, 4, wait=0.05)
                if not isinstance(resposta, Pending) or resposta.partial:
                    break
            tempos.append(time.monotonic() - inicio)
            service.evaluate(fen, 14, 4, wait=30.0)
    finally:
        service.shutdown()
    mediana = statistics.median(tempos)
    assert mediana <= meta, f"mediana {mediana * 1000:.0f} ms (meta {meta * 1000:.0f} ms; carga {carga:.1f} em {nucleos} núcleos; {sorted(round(t * 1000) for t in tempos)})"


def info_da_linha(rank, depth, uci):
    return {
        "pv": [chess.Move.from_uci(uci)], "score": chess.engine.PovScore(chess.engine.Cp(20), chess.WHITE),
        "depth": depth, "multipv": rank,
    }


def test_iteracao_com_dois_multipv_de_mesmo_primeiro_lance_nao_e_publicada():
    builder = IterationBuilder(2)
    assert builder.add(info_da_linha(1, 12, "e2e4")) is None
    assert builder.add(info_da_linha(2, 12, "e2e4")) is None
    assert builder.add(info_da_linha(1, 13, "e2e4")) is None
    publicada = builder.add(info_da_linha(2, 13, "d2d4"))
    assert publicada is not None and [linha.pv[0].uci() for linha in publicada] == ["e2e4", "d2d4"]
    assert {linha.depth for linha in publicada} == {13}


class AnaliseFalsa:
    def __init__(self, infos):
        self.infos = infos
        self.multipv = infos

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def __iter__(self):
        return iter(self.infos)

    def stop(self):
        pass

    def wait(self):
        pass


class MotorFalso:
    def __init__(self, infos):
        self.infos = infos

    def analysis(self, *_, **__):
        return AnaliseFalsa(self.infos)


def buscar_com_infos(time_limit, stop):
    engine = StockfishEngine.__new__(StockfishEngine)
    engine._engine = MotorFalso([info_da_linha(1, 10, "e2e4"), info_da_linha(1, 11, "d2d4")])
    publicadas = []
    resultado = engine.search(chess.Board(), 14, 1, time_limit, stop, publish=publicadas.append)
    return resultado, publicadas


def test_busca_publica_cada_iteracao_enquanto_ha_tempo_e_nao_ha_parada():
    resultado, publicadas = buscar_com_infos(60.0, StopFlag())
    assert [linhas[0].depth for linhas in publicadas] == [10, 11] and resultado is not None


def test_busca_nao_publica_depois_do_limite_de_tempo():
    resultado, publicadas = buscar_com_infos(0.0, StopFlag())
    assert publicadas == [] and [linha.depth for linha in resultado] == [10, 11]


def test_busca_nao_publica_com_a_parada_pedida_e_devolve_none():
    parada = StopFlag()
    parada.set()
    resultado, publicadas = buscar_com_infos(60.0, parada)
    assert publicadas == [] and resultado is None
