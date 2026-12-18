import os
import re
import threading
import time
from pathlib import Path

import chess
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.avaliacoes import EvalCache
from app.services.motor_interativo import EngineFailed, EngineService, Pending, Priority
from app.services.stockfish import StockfishEngine
from tests.motor_support import (
    E4_EPD, E4_FEN, FIXED_NOW, MATE_FEN, STALEMATE_FEN, FakeClock, make_service, make_session_factory, make_settings,
    wait_until,
)
from tests.motor_vivo_support import FabricaEmPassos
from tests.test_stockfish_real import STOCKFISH_BIN

FM2 = pytest.mark.xfail(strict=True, reason="FM2: parâmetro panel em GET /engine/eval ainda não existe")
COM_STOCKFISH = pytest.mark.skipif(STOCKFISH_BIN is None, reason="Stockfish não encontrado no ambiente")

PEDIDA = 14
PASSOS = 4
P, Q = "painel-p", "painel-q"
DOCS = Path(__file__).resolve().parents[2] / "docs" / "API.md"


def apos(lance):
    tabuleiro = chess.Board()
    tabuleiro.push_uci(lance)
    return tabuleiro.fen()


A, A_EPD = E4_FEN, E4_EPD
B = apos("d2d4")
C = apos("c2c4")
X = apos("g1f3")


def epd(fen):
    return chess.Board(fen).epd()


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


@pytest.fixture
def api(tmp_path):
    fabrica = FabricaEmPassos()
    app = create_app(make_settings(tmp_path), interactive_engine_factory=fabrica)
    with TestClient(app) as client:
        wait_until(lambda: app.state.puzzle_manager.state() == "idle" and app.state.analysis_manager.state() == "idle")
        try:
            yield client, fabrica
        finally:
            fabrica.soltar()


def pedir(service, fen, painel=None, profundidade=PEDIDA, **opcoes):
    if painel is not None:
        opcoes["panel"] = painel
    return service.evaluate(fen, profundidade, **opcoes)


def rodando_a(servico, painel=P, **opcoes):
    service, fabrica, _, _ = servico
    pendente = pedir(service, A, painel, **opcoes)
    fabrica.wait_calls(1)
    return pendente


def parou(fabrica, fen=A):
    wait_until(lambda: epd(fen) in fabrica.paradas, message="a busca solta pelo painel não foi parada")


def segue(fabrica):
    assert fabrica.aguardar_nada_parado() == []


def terminar(fabrica, *fens):
    fabrica.soltar()
    esperados = sorted(epd(fen) for fen in fens)
    wait_until(lambda: sorted(fabrica.concluidas) == esperados, timeout=10)


@FM2
def test_pedido_do_mesmo_painel_para_outra_posicao_para_a_anterior_na_hora_e_a_nova_comeca(servico):
    service, fabrica, relogio, cache = servico
    rodando_a(servico)
    pedir(service, B, P)
    parou(fabrica)
    assert relogio.now == 1000.0
    fabrica.wait_calls(2)
    assert fabrica.epds() == [A_EPD, epd(B)] and cache.rows_snapshot() == 0
    terminar(fabrica, B)
    wait_until(lambda: cache.rows_snapshot() == 1, timeout=20)
    assert A_EPD not in fabrica.concluidas


def test_sem_panel_a_busca_anterior_nao_e_parada(servico):
    service, fabrica, relogio, _ = servico
    rodando_a(servico, painel=None)
    pedir(service, B)
    segue(fabrica)
    terminar(fabrica, A, B)


@FM2
def test_painel_que_sai_nao_para_a_busca_que_outro_painel_ainda_olha_e_o_ultimo_a_sair_para(servico):
    service, fabrica, relogio, _ = servico
    rodando_a(servico, P)
    pedir(service, A, Q)
    pedir(service, B, P)
    segue(fabrica)
    pedir(service, C, Q)
    parou(fabrica)
    assert relogio.now == 1000.0


@FM2
@pytest.mark.parametrize(
    "primeiro,segundo",
    [(None, P), (P, None)], ids=["sem panel cria e o painel junta", "o painel cria e sem panel junta"],
)
def test_busca_pedida_tambem_sem_panel_nao_e_parada_quando_o_painel_sai(servico, primeiro, segundo):
    service, fabrica, _, _ = servico
    rodando_a(servico, painel=primeiro)
    pedir(service, A, segundo)
    pedir(service, B, P)
    segue(fabrica)
    terminar(fabrica, A, B)


@FM2
def test_pedido_baixo_sem_panel_e_sem_prefetch_como_o_da_arvore_tambem_ancora_a_busca(servico):
    service, fabrica, _, _ = servico
    rodando_a(servico, painel=None, priority=Priority.LOW)
    pedir(service, A, P)
    pedir(service, B, P)
    segue(fabrica)
    terminar(fabrica, A, B)


@FM2
@pytest.mark.parametrize("ordem", ["pre-calculo cria", "pre-calculo junta"])
def test_pre_calculo_nao_ancora_e_a_busca_para_quando_o_painel_sai(servico, ordem):
    service, fabrica, relogio, _ = servico
    if ordem == "pre-calculo cria":
        rodando_a(servico, painel=None, priority=Priority.LOW, prefetch=True)
        pedir(service, A, P)
    else:
        rodando_a(servico, P)
        pedir(service, A, priority=Priority.LOW, prefetch=True)
    segue(fabrica)
    pedir(service, B, P)
    parou(fabrica)
    assert relogio.now == 1000.0


@FM2
def test_busca_ainda_na_fila_sai_sem_rodar_quando_o_painel_muda_de_posicao(servico):
    service, fabrica, _, _ = servico
    pedir(service, X)
    fabrica.wait_calls(1)
    pendente = pedir(service, A, P)
    assert pendente.state == "queued"
    pedir(service, B, P)
    assert pendente.job.state == "cancelled" and pendente.job.done.is_set()
    terminar(fabrica, X, B)
    assert A_EPD not in fabrica.epds()


@FM2
@pytest.mark.parametrize("quem", ["outro painel", "sem panel"])
def test_busca_na_fila_segurada_por_outro_painel_ou_pedida_sem_panel_continua_na_fila(servico, quem):
    service, fabrica, _, _ = servico
    pedir(service, X)
    fabrica.wait_calls(1)
    pendente = pedir(service, A, P)
    pedir(service, A, Q if quem == "outro painel" else None)
    pedir(service, B, P)
    assert pendente.job.state == "queued"
    terminar(fabrica, X, A, B)


@FM2
@pytest.mark.parametrize("destino", ["cache", "mate", "afogamento"])
def test_a_anterior_e_solta_mesmo_quando_a_nova_vem_do_cache_ou_e_mate(servico, destino):
    service, fabrica, _, cache = servico
    nova = {"cache": B, "mate": MATE_FEN, "afogamento": STALEMATE_FEN}[destino]
    if destino == "cache":
        fabrica.liberar(PASSOS)
        assert not isinstance(pedir(service, B, wait=10.0), Pending)
        wait_until(lambda: cache.rows_snapshot() == 1, timeout=20)
    antes = len(fabrica.calls)
    pedir(service, A, P)
    fabrica.wait_calls(antes + 1)
    resposta = pedir(service, nova, P)
    assert resposta.source == ("cache" if destino == "cache" else "rules")
    parou(fabrica)
    assert len(fabrica.calls) == antes + 1


@FM2
def test_repetir_a_mesma_posicao_no_mesmo_painel_nunca_solta_a_busca(servico):
    service, fabrica, relogio, _ = servico
    primeiro = rodando_a(servico)
    for _ in range(6):
        relogio.advance(0.5)
        assert pedir(service, A, P).job is primeiro.job
    segue(fabrica)
    terminar(fabrica, A)


@FM2
@pytest.mark.parametrize("muda", [{"multipv": 3}, {"profundidade": 16}], ids=["só multipv", "só profundidade"])
def test_trocar_so_o_multipv_ou_a_profundidade_solta_a_busca_anterior(servico, muda):
    service, fabrica, _, _ = servico
    primeiro = rodando_a(servico)
    segundo = pedir(service, A, P, **muda)
    assert segundo.job is not primeiro.job
    parou(fabrica)
    fabrica.wait_calls(2)
    assert fabrica.calls[1]["multipv"] == muda.get("multipv", 1)
    assert fabrica.calls[1]["depth"] == muda.get("profundidade", PEDIDA)


@FM2
@pytest.mark.parametrize("idade,para", [(1.25, False), (1.5, False), (1.75, True), (5.0, True)])
def test_outro_painel_so_segura_a_busca_por_um_segundo_e_meio_desde_que_foi_visto(servico, idade, para):
    service, fabrica, relogio, _ = servico
    rodando_a(servico, P)
    pedir(service, A, Q)
    relogio.advance(idade - 0.5)
    pedir(service, A, P)
    relogio.advance(0.5)
    pedir(service, B, P)
    if para:
        parou(fabrica)
    else:
        segue(fabrica)


@FM2
def test_voltar_a_posicao_antes_de_o_motor_largar_cria_busca_nova_que_termina(servico):
    service, fabrica, _, cache = servico
    fabrica.segurar_parada = True
    primeiro = rodando_a(servico)
    segundo = pedir(service, B, P)
    parou(fabrica)
    terceiro = pedir(service, A, P)
    assert isinstance(terceiro, Pending) and terceiro.job is not primeiro.job and terceiro.state == "queued"
    assert segundo.job.state == "cancelled"
    terminar(fabrica, A)
    assert fabrica.epds() == [A_EPD, A_EPD] and terceiro.job.done.wait(5) and terceiro.job.state == "done"
    wait_until(lambda: cache.rows_snapshot() == 1, timeout=20)


@FM2
def test_chamada_do_mesmo_painel_ainda_esperando_nao_protege_a_busca_e_volta_pending_sem_erro(servico):
    service, fabrica, _, _ = servico
    saida = {}

    def esperar():
        try:
            saida["valor"] = pedir(service, A, P, wait=30.0)
        except Exception as erro:
            saida["erro"] = erro

    espera = threading.Thread(target=esperar, daemon=True)
    espera.start()
    fabrica.wait_calls(1)
    time.sleep(0.1)
    pedir(service, B, P)
    parou(fabrica)
    espera.join(8)
    assert not espera.is_alive() and "erro" not in saida and isinstance(saida["valor"], Pending)


def encher(servico, quantos):
    service, _, relogio, _ = servico
    for numero in range(quantos):
        relogio.advance(0.01)
        pedir(service, X, f"outro-{numero}")


@FM2
@pytest.mark.parametrize("outros,para", [(63, True), (64, False)], ids=["64 painéis", "65 painéis"])
def test_o_servico_guarda_no_maximo_64_paineis_e_o_mais_antigo_sai(servico, outros, para):
    service, fabrica, _, _ = servico
    rodando_a(servico)
    pedir(service, X)
    encher(servico, outros)
    pedir(service, B, P)
    if para:
        parou(fabrica)
    else:
        segue(fabrica)


@FM2
def test_painel_visto_de_novo_deixa_de_ser_o_mais_antigo(servico):
    service, fabrica, relogio, _ = servico
    rodando_a(servico)
    pedir(service, X)
    encher(servico, 63)
    relogio.advance(0.01)
    pedir(service, A, P)
    relogio.advance(0.01)
    pedir(service, X, "outro-novo")
    pedir(service, B, P)
    parou(fabrica)


@FM2
def test_o_motor_nao_pega_um_pedido_baixo_da_fila_no_intervalo_entre_soltar_e_enfileirar(servico):
    service, fabrica, _, cache = servico
    rodando_a(servico)
    pedir(service, C, priority=Priority.LOW)
    original = cache.lookup

    def lento(posicao, *resto, **mais):
        if posicao == epd(B):
            time.sleep(0.3)
        return original(posicao, *resto, **mais)

    cache.lookup = lento
    pedir(service, B, P)
    parou(fabrica)
    fabrica.wait_calls(2)
    assert fabrica.calls[1]["epd"] == epd(B)


@FM2
def test_a_anterior_e_parada_mesmo_que_o_pedido_novo_falhe(servico):
    service, fabrica, _, _ = servico
    fabrica.cair_em = {epd(B)}
    with pytest.raises(EngineFailed):
        pedir(service, B, wait=10.0)
    antes = len(fabrica.calls)
    pedir(service, A, P)
    fabrica.wait_calls(antes + 1)
    with pytest.raises(EngineFailed):
        pedir(service, B, P)
    parou(fabrica)


def consultar(client, fen=A, **parametros):
    return client.get("/api/engine/eval", params={"fen": fen, "depth": PEDIDA, "wait_ms": 0, **parametros})


@FM2
@pytest.mark.parametrize(
    "painel", ["", "a" * 33, "com espaço", "a.b", "a/b", "painél"],
    ids=["vazio", "33 caracteres", "espaço", "ponto", "barra", "acento"],
)
def test_panel_em_formato_ruim_da_422_invalid_parameter_sem_tocar_o_motor(api, painel):
    client, fabrica = api
    resposta = consultar(client, panel=painel)
    assert resposta.status_code == 422 and resposta.json()["error"]["code"] == "invalid_parameter"
    assert fabrica.calls == []


@FM2
def test_panel_junto_de_prefetch_da_422_invalid_parameter(api):
    client, fabrica = api
    resposta = consultar(client, panel=P, prefetch="true", priority="low")
    assert resposta.status_code == 422 and resposta.json()["error"]["code"] == "invalid_parameter"
    assert fabrica.calls == []


@pytest.mark.parametrize(
    "parametros",
    [{"panel": "a"}, {"panel": "A1_-z9"}, {"panel": "x" * 32}, {"panel": P, "priority": "low"}, {"panel": P, "prefetch": "false"}],
    ids=["1 caractere", "todos os tipos", "32 caracteres", "com priority low", "com prefetch falso"],
)
def test_panel_valido_nao_muda_o_formato_da_resposta(api, parametros):
    client, _ = api
    sem = consultar(client, fen=B)
    com = consultar(client, **parametros)
    assert sem.status_code == com.status_code == 200
    assert set(com.json()) == set(sem.json()) and com.json()["status"] == "pending"


@FM2
def test_rota_o_mesmo_panel_troca_de_posicao_e_a_anterior_para(api):
    client, fabrica = api
    assert consultar(client, panel=P).status_code == 200
    fabrica.wait_calls(1)
    assert consultar(client, fen=B, panel=P).status_code == 200
    parou(fabrica)


def test_rota_paineis_diferentes_nao_soltam_a_busca_um_do_outro(api):
    client, fabrica = api
    consultar(client, panel=P)
    fabrica.wait_calls(1)
    consultar(client, fen=B, panel=Q)
    consultar(client, panel=P)
    segue(fabrica)


@FM2
def test_com_panel_o_pending_sem_linhas_pede_nova_consulta_em_250_ms(api):
    client, _ = api
    corpo = consultar(client, panel=P).json()
    assert corpo["status"] == "pending" and corpo["lines"] == [] and corpo["retry_after_ms"] == 250
    assert consultar(client, fen=B).json()["retry_after_ms"] == 500


@FM2
def test_panel_e_parametro_opcional_no_openapi_e_esta_na_tabela_do_contrato(api):
    client, _ = api
    parametros = {item["name"]: item for item in client.get("/openapi.json").json()["paths"]["/api/engine/eval"]["get"]["parameters"]}
    assert "panel" in parametros and not parametros["panel"].get("required", False)
    assert re.search(r"^\| `panel` \|", DOCS.read_text(encoding="utf-8"), re.MULTILINE)


def motor_real():
    return StockfishEngine(STOCKFISH_BIN, 12)


@FM2
@COM_STOCKFISH
def test_aceite_cinco_posicoes_a_300_ms_no_mesmo_painel_a_primeira_linha_da_ultima_em_ate_1500_ms(tmp_path):
    carga = os.getloadavg()[0]
    nucleos = os.cpu_count() or 1
    meta = 1.5 if carga <= nucleos else 3.0
    tabuleiro = chess.Board()
    posicoes = []
    for lance in ("e4", "e5", "Nf3", "Nc6", "Bb5"):
        tabuleiro.push_san(lance)
        posicoes.append(tabuleiro.fen())
    service = EngineService(motor_real, EvalCache(make_session_factory(tmp_path), 1000, lambda: FIXED_NOW))
    try:
        service.evaluate(chess.STARTING_FEN, 8, 1, wait=30.0)
        for fen in posicoes[:-1]:
            pedir(service, fen, "aceite", 18, multipv=3)
            time.sleep(0.3)
        inicio = time.monotonic()
        while time.monotonic() - inicio < 30:
            resposta = pedir(service, posicoes[-1], "aceite", 18, multipv=3, wait=0.05)
            if not isinstance(resposta, Pending) or resposta.partial:
                break
        tempo = time.monotonic() - inicio
    finally:
        service.shutdown()
    assert tempo <= meta, f"1ª linha em {tempo * 1000:.0f} ms (meta {meta * 1000:.0f} ms; carga {carga:.1f} em {nucleos} núcleos)"
