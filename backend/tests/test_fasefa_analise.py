import logging
import re
import threading
import time
from contextlib import contextmanager
from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.config import Settings
from app.db.models import Game, GameAnalysis
from app.main import create_app
from app.services.chesscom import ChessComClient
from app.services.stockfish import EngineNotFound
from tests.conftest import make_pgn
from tests.contrato_support import anulaveis_de, diferencas_de, esquema_da_resposta, exemplo_de, propriedades_de
from tests.progresso_support import UCIS, Controle, MotorPassoAPasso
from tests.puzzle_support import build_app, seed_game
from tests.test_completar import PUZZLE_VERSION, build, wait_idle

FA = pytest.mark.xfail(strict=True, reason="FA: GET /api/games/{id}/analysis ainda não existe")

CAMPOS = {"game_id", "analysis_status", "reanalysis", "review_available", "queue_position", "progress", "eta_ms", "error"}
FEN_FICTICIA = "8/8/3k4/8/8/3K4/8/8 w - - 0 1"
FEN_RE = re.compile(r"[prnbqkPRNBQK1-8]{1,8}(/[prnbqkPRNBQK1-8]{1,8}){7} [wb] ")
MENSAGENS = {
    "invalid_game": "A partida não pôde ser lida para análise.",
    "engine_failed": "O motor falhou durante a análise.",
    "analysis_failed": "A análise não terminou.",
}


@pytest.fixture
def passo():
    controle = Controle(livre=False)
    yield controle
    controle.soltar()


@contextmanager
def cliente(app, controle):
    with TestClient(app) as client:
        try:
            yield client
        finally:
            controle.soltar()


def montar(tmp_path, controle, workers=1, **settings):
    return build(tmp_path, engine_factory=lambda: MotorPassoAPasso(controle), workers=workers, **settings)


def semear(app, quantas=1, **opcoes):
    return [
        seed_game(app, UCIS, uuid=f"g{n}", end_time=datetime(2026, 12, n + 1, 12, 0), **opcoes) for n in range(quantas)
    ]


def semear_v1(app, quantas=1):
    return semear(app, quantas, losses={2: 7.5, 3: 12.25}, puzzle_version=PUZZLE_VERSION)


def rota(game_id):
    return f"/api/games/{game_id}/analysis"


def consultar(client, game_id):
    resposta = client.get(rota(game_id))
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def esperar_motores(app, quantos):
    manager = app.state.analysis_manager
    limite = time.monotonic() + 15
    while sum(1 for estado in manager.queue_states().values() if estado == "analyzing") < quantos:
        assert time.monotonic() < limite
        time.sleep(0.01)


def andar(client, app, controle, game_id):
    manager = app.state.analysis_manager
    amostras = []
    while True:
        controle.esperar_parada(lambda: manager.wait(0))
        amostras.append((consultar(client, game_id), controle.avaliacoes_liberadas, controle.chamadas))
        if manager.wait(0):
            return amostras
        controle.liberar(1)


@FA
def test_partida_sem_analise_e_fora_da_fila_vem_pendente_e_sem_nada(tmp_path):
    app = montar(tmp_path, Controle())
    [game_id] = semear(app, analysis=None)
    with TestClient(app) as client:
        resposta = client.get(rota(game_id))
    assert resposta.status_code == 200 and resposta.headers["cache-control"] == "no-store"
    assert resposta.json() == {
        "game_id": game_id, "analysis_status": "pending", "reanalysis": None, "review_available": False,
        "queue_position": None, "progress": None, "eta_ms": None, "error": None,
    }


@FA
def test_pedir_e_consultar_ate_terminar_deixa_a_revisao_disponivel(tmp_path):
    app = montar(tmp_path, Controle())
    [game_id] = semear(app, analysis=None)
    with TestClient(app) as client:
        assert client.post(f"{rota(game_id)}?mode=full").status_code == 202
        wait_idle(app)
        corpo = consultar(client, game_id)
        detalhe = client.get(f"/api/games/{game_id}").json()
    assert corpo == {
        "game_id": game_id, "analysis_status": "done", "reanalysis": None, "review_available": True,
        "queue_position": None, "progress": None, "eta_ms": None, "error": None,
    }
    assert detalhe["review"]["available"] is True and detalhe["game"]["analysis_status"] == "done"


@FA
def test_progresso_cresce_sem_regredir_e_bate_com_os_lances_ja_avaliados(tmp_path, passo):
    controle = passo
    app = montar(tmp_path, controle)
    [game_id] = semear(app, analysis=None)
    with cliente(app, controle) as client:
        assert client.post(f"{rota(game_id)}?mode=full").status_code == 202
        amostras = andar(client, app, controle, game_id)
    em_andamento = [corpo for corpo, _, _ in amostras if corpo["analysis_status"] == "analyzing"]
    assert len(em_andamento) >= 4
    for corpo, avaliacoes, _chamadas in amostras[:-1]:
        assert corpo["analysis_status"] == "analyzing" and corpo["review_available"] is False
        assert corpo["progress"] == {"plies_done": max(0, avaliacoes - 1), "plies_total": 4}
        assert corpo["queue_position"] is None and corpo["error"] is None and corpo["reanalysis"] is None
    feitos = [corpo["progress"]["plies_done"] for corpo in em_andamento]
    assert feitos == sorted(feitos) and feitos[0] == 0 and max(feitos) == 3
    assert all(0 <= valor <= 4 for valor in feitos)
    ultimo = amostras[-1][0]
    assert ultimo["analysis_status"] == "done" and ultimo["progress"] is None and ultimo["review_available"] is True


@FA
def test_estimativa_so_aparece_depois_de_tres_lances_feitos(tmp_path, passo):
    controle = passo
    app = montar(tmp_path, controle)
    [game_id] = semear(app, analysis=None)
    with cliente(app, controle) as client:
        client.post(f"{rota(game_id)}?mode=full")
        amostras = andar(client, app, controle, game_id)
    vistas = [corpo for corpo, _, _ in amostras if corpo["progress"] is not None]
    for corpo in vistas:
        if corpo["progress"]["plies_done"] < 3:
            assert corpo["eta_ms"] is None, corpo
        else:
            assert isinstance(corpo["eta_ms"], int) and corpo["eta_ms"] >= 0, corpo
    assert any(corpo["progress"]["plies_done"] >= 3 for corpo in vistas)
    assert any(corpo["progress"]["plies_done"] < 3 for corpo in vistas)


@FA
def test_parada_global_no_meio_volta_a_pendente_sem_falha_e_pode_ser_pedida_de_novo(tmp_path, passo):
    controle = passo
    app = montar(tmp_path, controle)
    [game_id] = semear(app, analysis=None)
    with cliente(app, controle) as client:
        client.post(f"{rota(game_id)}?mode=full")
        controle.esperar_parada()
        assert consultar(client, game_id)["progress"] == {"plies_done": 0, "plies_total": 4}
        assert client.post("/api/analysis/stop").status_code == 200
        controle.soltar()
        wait_idle(app)
        parada = consultar(client, game_id)
        assert parada["analysis_status"] == "pending" and parada["error"] is None and parada["progress"] is None
        with app.state.session_factory() as session:
            assert session.get(GameAnalysis, game_id) is None
        assert client.post(f"{rota(game_id)}?mode=full").status_code == 202
        wait_idle(app)
        assert consultar(client, game_id)["analysis_status"] == "done"


@FA
def test_posicao_na_fila_conta_a_partir_de_um_e_a_partida_pedida_vai_para_a_frente(tmp_path, passo):
    controle = passo
    app = montar(tmp_path, controle)
    ids = semear(app, 3, analysis=None)
    with cliente(app, controle) as client:
        assert client.post("/api/analysis?limit=10").status_code == 202
        controle.esperar_parada()
        esperar_motores(app, 1)
        em_motor, meio, ultimo = ids[2], ids[1], ids[0]
        assert consultar(client, em_motor)["queue_position"] is None
        assert consultar(client, em_motor)["analysis_status"] == "analyzing"
        assert (consultar(client, meio)["analysis_status"], consultar(client, meio)["queue_position"]) == ("queued", 1)
        assert (consultar(client, ultimo)["analysis_status"], consultar(client, ultimo)["queue_position"]) == ("queued", 2)
        assert consultar(client, ultimo)["progress"] is None and consultar(client, ultimo)["eta_ms"] is None
        assert client.post(f"{rota(ultimo)}?mode=full").status_code == 202
        assert consultar(client, ultimo)["queue_position"] == 1
        assert consultar(client, meio)["queue_position"] == 2
        controle.soltar()
        wait_idle(app)
        assert [consultar(client, game_id)["queue_position"] for game_id in ids] == [None, None, None]
        assert {consultar(client, game_id)["analysis_status"] for game_id in ids} == {"done"}


def test_pedido_repetido_nao_cria_segunda_execucao_nem_segunda_linha(tmp_path, passo):
    controle = passo
    app = montar(tmp_path, controle)
    [game_id] = semear(app, analysis=None)
    with cliente(app, controle) as client:
        primeiro = client.post(f"{rota(game_id)}?mode=full")
        controle.esperar_parada()
        segundo = client.post(f"{rota(game_id)}?mode=full")
        terceiro = client.post(f"{rota(game_id)}?mode=full")
        assert (primeiro.status_code, segundo.status_code, terceiro.status_code) == (202, 202, 202)
        assert client.get("/api/analysis").json()["progress"]["games_total"] == 1
        controle.soltar()
        wait_idle(app)
        chamadas_da_primeira = controle.chamadas
        assert client.get("/api/analysis").json()["progress"] == {"games_total": 1, "games_done": 1, "games_failed": 0}
        pronto = client.post(f"{rota(game_id)}?mode=full")
        assert pronto.status_code == 200 and pronto.json()["analysis_status"] == "done"
        wait_idle(app)
    assert controle.chamadas == chamadas_da_primeira
    with app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(GameAnalysis).where(GameAnalysis.game_id == game_id)) == 1


@FA
def test_partida_v1_pedida_com_mode_full_continua_done_e_quem_informa_e_o_reanalysis(tmp_path, passo):
    controle = passo
    app = montar(tmp_path, controle)
    [game_id] = semear_v1(app)
    with cliente(app, controle) as client:
        antes = consultar(client, game_id)
        assert (antes["analysis_status"], antes["reanalysis"], antes["review_available"]) == ("done", None, False)
        assert client.post(f"{rota(game_id)}?mode=full").status_code == 202
        amostras = andar(client, app, controle, game_id)
    durante = [corpo for corpo, _, _ in amostras[:-1]]
    assert durante and all(corpo["analysis_status"] == "done" for corpo in durante)
    assert all(corpo["reanalysis"] == "analyzing" and corpo["review_available"] is False for corpo in durante)
    assert all(corpo["progress"]["plies_total"] == 4 for corpo in durante)
    feitos = [corpo["progress"]["plies_done"] for corpo in durante]
    assert feitos == sorted(feitos) and max(feitos) >= 1 and all(0 <= valor <= 4 for valor in feitos)
    final = amostras[-1][0]
    assert (final["analysis_status"], final["reanalysis"], final["review_available"]) == ("done", None, True)
    assert final["progress"] is None and final["queue_position"] is None and final["error"] is None


@FA
def test_complemento_na_fila_mostra_reanalysis_queued_e_posicao(tmp_path, passo):
    controle = passo
    app = montar(tmp_path, controle)
    ids = semear_v1(app, 2)
    with cliente(app, controle) as client:
        client.post("/api/analysis/complete")
        controle.esperar_parada()
        esperando = next(game_id for game_id in ids if consultar(client, game_id)["reanalysis"] == "queued")
        corpo = consultar(client, esperando)
        assert (corpo["analysis_status"], corpo["queue_position"], corpo["progress"]) == ("done", 1, None)
        rodando = next(game_id for game_id in ids if game_id != esperando)
        assert consultar(client, rodando)["reanalysis"] == "analyzing"
        assert consultar(client, rodando)["queue_position"] is None
        controle.soltar()
        wait_idle(app)
        assert {consultar(client, game_id)["review_available"] for game_id in ids} == {True}


def fluxo_do_front(client, game_id):
    posts = 0
    detalhe = client.get(f"/api/games/{game_id}").json()
    estado, reanalise = detalhe["game"]["analysis_status"], detalhe["game"]["reanalysis"]
    if estado == "pending" or (estado == "done" and not detalhe["review"]["available"] and reanalise is None):
        assert client.post(f"{rota(game_id)}?mode=full").status_code in (200, 202)
        posts += 1
    for _ in range(800):
        corpo = consultar(client, game_id)
        em_andamento = corpo["analysis_status"] in ("queued", "analyzing") or corpo["reanalysis"] is not None
        if not em_andamento:
            return posts, corpo
        time.sleep(0.01)
    raise AssertionError("a caixa nunca fechou")


@FA
def test_fluxo_do_front_com_partida_v1_faz_um_so_post_e_termina_com_a_revisao(tmp_path):
    app = montar(tmp_path, Controle())
    [game_id] = semear_v1(app)
    with TestClient(app) as client:
        posts, corpo = fluxo_do_front(client, game_id)
    assert posts == 1 and corpo["review_available"] is True and corpo["analysis_status"] == "done"


@FA
def test_fluxo_do_front_com_partida_pendente_faz_um_so_post(tmp_path):
    app = montar(tmp_path, Controle())
    [game_id] = semear(app, analysis=None)
    with TestClient(app) as client:
        posts, corpo = fluxo_do_front(client, game_id)
    assert posts == 1 and corpo["review_available"] is True


@FA
def test_complemento_que_falha_deixa_done_v1_sem_error_e_sem_laco_de_posts(tmp_path):
    app = montar(tmp_path, Controle())
    [game_id] = semear_v1(app)
    with app.state.session_factory.begin() as session:
        session.get(Game, game_id).pgn = make_pgn(moves="1. d4 d5 2. c4 e6 1-0")
    with TestClient(app) as client:
        posts, corpo = fluxo_do_front(client, game_id)
        wait_idle(app)
        depois = consultar(client, game_id)
    assert posts == 1
    assert corpo == depois
    assert (depois["analysis_status"], depois["reanalysis"], depois["review_available"]) == ("done", None, False)
    assert depois["error"] is None and depois["progress"] is None and depois["queue_position"] is None
    with app.state.session_factory() as session:
        assert session.get(GameAnalysis, game_id).analysis_version == 1


@FA
def test_pgn_ilegivel_vira_failed_com_codigo_e_mensagem_fixos_e_o_get_nao_repete_o_trabalho(tmp_path):
    controle = Controle()
    app = montar(tmp_path, controle)
    [game_id] = semear(app, analysis=None)
    with app.state.session_factory.begin() as session:
        session.get(Game, game_id).pgn = make_pgn(moves="1. e5 e5 1-0")
    with TestClient(app) as client:
        client.post(f"{rota(game_id)}?mode=full")
        wait_idle(app)
        chamadas = controle.chamadas
        primeiro = consultar(client, game_id)
        segundo = consultar(client, game_id)
        detalhe = client.get(f"/api/games/{game_id}").json()
        wait_idle(app)
    assert primeiro == segundo
    assert primeiro["analysis_status"] == "failed" and primeiro["review_available"] is False
    assert primeiro["error"] == {"code": "invalid_game", "message": MENSAGENS["invalid_game"]}
    assert primeiro["progress"] is None and primeiro["queue_position"] is None and primeiro["eta_ms"] is None
    assert controle.chamadas == chamadas
    assert detalhe["game"]["analysis_status"] == "failed"


def gravar_falha(app, game_id, texto):
    with app.state.session_factory.begin() as session:
        session.add(
            GameAnalysis(
                game_id=game_id, status="failed", error=texto, engine_version="FakeStockfish", depth=12,
                analyzed_at=datetime(2026, 12, 2), puzzle_version="", analysis_version=1,
            )
        )


@FA
@pytest.mark.parametrize(
    "gravado,codigo",
    [
        (f"o motor falhou: illegal uci e2e5 in {FEN_FICTICIA}", "engine_failed"),
        ("o motor falhou: ", "engine_failed"),
        ("PGN ilegível ou com lance ilegal", "invalid_game"),
        ("PGN diferente dos lances gravados", "invalid_game"),
        (f"erro qualquer com {FEN_FICTICIA} e o usuario alice", "analysis_failed"),
        ("", "analysis_failed"),
        ("Motor falhou em maiúscula", "analysis_failed"),
    ],
    ids=["motor com FEN", "motor vazio", "pgn ilegivel", "pgn diferente", "outro com FEN", "vazio", "prefixo de outra caixa"],
)
def test_codigo_vem_so_do_prefixo_e_a_mensagem_e_sempre_da_tabela_fixa(tmp_path, caplog, gravado, codigo):
    app = montar(tmp_path, Controle())
    [game_id] = semear(app, analysis=None)
    gravar_falha(app, game_id, gravado)
    with TestClient(app) as client:
        with caplog.at_level(logging.DEBUG):
            resposta = client.get(rota(game_id))
    corpo = resposta.json()
    assert resposta.status_code == 200
    assert corpo["analysis_status"] == "failed" and corpo["review_available"] is False
    assert corpo["error"] == {"code": codigo, "message": MENSAGENS[codigo]}
    texto = resposta.text + "\n".join(caplog.messages)
    assert FEN_FICTICIA not in texto and not FEN_RE.search(texto) and "alice" not in texto.lower()
    assert "illegal uci" not in texto


def falha_do_motor_de_ponta_a_ponta(tmp_path):
    controle = Controle()
    app = build(
        tmp_path, engine_factory=lambda: MotorPassoAPasso(controle, cai_com=f"illegal uci e2e5 in {FEN_FICTICIA}"),
    )
    [game_id] = semear(app, analysis=None)
    return app, game_id


@FA
def test_falha_do_motor_de_ponta_a_ponta_nao_vaza_a_fen_da_mensagem_do_motor_na_resposta(tmp_path):
    app, game_id = falha_do_motor_de_ponta_a_ponta(tmp_path)
    with TestClient(app) as client:
        client.post(f"{rota(game_id)}?mode=full")
        wait_idle(app)
        resposta = client.get(rota(game_id))
    corpo = resposta.json()
    assert corpo["analysis_status"] == "failed"
    assert corpo["error"] == {"code": "engine_failed", "message": MENSAGENS["engine_failed"]}
    assert FEN_FICTICIA not in resposta.text and not FEN_RE.search(resposta.text)


DEFEITO_LOG = pytest.mark.xfail(
    strict=True, reason="DEFEITO atual: fila_analise registra a mensagem do motor (que pode trazer FEN) no logger app, sem filtro"
)


@DEFEITO_LOG
def test_log_da_falha_do_motor_na_analise_nao_traz_a_fen_da_mensagem(tmp_path, caplog):
    app, game_id = falha_do_motor_de_ponta_a_ponta(tmp_path)
    with TestClient(app) as client:
        with caplog.at_level(logging.DEBUG):
            client.post(f"/api/games/{game_id}/analysis?mode=full")
            wait_idle(app)
    assert FEN_FICTICIA not in "\n".join(caplog.messages)


@FA
def test_falha_gravada_nao_e_repetida_pelo_get_e_so_o_post_reenfileira(tmp_path):
    controle = Controle()
    app = montar(tmp_path, controle)
    [game_id] = semear(app, analysis=None)
    gravar_falha(app, game_id, "o motor falhou: x")
    with TestClient(app) as client:
        assert consultar(client, game_id)["analysis_status"] == "failed"
        assert consultar(client, game_id)["analysis_status"] == "failed"
        assert controle.chamadas == 0
        assert client.post(f"{rota(game_id)}?mode=full").status_code == 202
        wait_idle(app)
        assert consultar(client, game_id)["analysis_status"] == "done" and consultar(client, game_id)["error"] is None


@FA
def test_partida_ja_analisada_na_versao_2_responde_pronta_e_o_post_nao_refaz(tmp_path):
    controle = Controle()
    app = montar(tmp_path, controle)
    [game_id] = semear(app, analysis_version=2, losses={2: 7.5})
    with TestClient(app) as client:
        corpo = consultar(client, game_id)
        pedido = client.post(f"{rota(game_id)}?mode=full")
    assert (corpo["analysis_status"], corpo["review_available"], corpo["reanalysis"]) == ("done", True, None)
    assert corpo["progress"] is None and corpo["queue_position"] is None and corpo["error"] is None
    assert pedido.status_code == 200 and controle.chamadas == 0


@FA
def test_partida_de_outro_usuario_e_inexistente_respondem_igual_e_id_invalido_da_422(tmp_path):
    app = montar(tmp_path, Controle())
    [alheia] = semear(app, username="carol", analysis=None)
    with TestClient(app) as client:
        inexistente = client.get(rota(987654))
        alheia_resposta = client.get(rota(alheia))
        texto = client.get("/api/games/abc/analysis")
        enorme = client.get(f"/api/games/{2**63}/analysis")
    assert inexistente.status_code == alheia_resposta.status_code == 404
    assert inexistente.json() == alheia_resposta.json()
    assert inexistente.json()["error"]["code"] == "game_not_found"
    assert texto.status_code == 422 and enorme.status_code == 422


@FA
def test_sem_usuario_configurado_da_409(tmp_path):
    app = build_app(tmp_path, username=None)
    with TestClient(app) as client:
        resposta = client.get(rota(1))
    assert resposta.status_code == 409 and resposta.json()["error"]["code"] == "user_not_configured"


def sem_motor():
    raise EngineNotFound("sem Stockfish")


@FA
def test_sem_motor_o_post_da_503_e_o_get_continua_respondendo_pendente(tmp_path):
    app = build(tmp_path, engine_factory=sem_motor)
    [game_id] = semear(app, analysis=None)
    with TestClient(app) as client:
        pedido = client.post(f"{rota(game_id)}?mode=full")
        corpo = consultar(client, game_id)
    assert pedido.status_code == 503 and pedido.json()["error"]["code"] == "engine_not_found"
    assert corpo["analysis_status"] == "pending" and corpo["error"] is None


def test_nao_ha_rota_de_cancelamento_por_partida(tmp_path):
    app = montar(tmp_path, Controle())
    [game_id] = semear(app, analysis=None)
    with TestClient(app) as client:
        assert client.delete(rota(game_id)).status_code == 405
        assert client.post(f"{rota(game_id)}/cancel").status_code == 404
        assert client.post(f"{rota(game_id)}/stop").status_code == 404
        assert client.put(rota(game_id)).status_code == 405


@FA
def test_enquanto_uma_partida_avulsa_roda_o_lote_global_da_409_e_o_get_responde(tmp_path, passo):
    controle = passo
    app = montar(tmp_path, controle)
    [game_id, outra] = semear(app, 2, analysis=None)
    with cliente(app, controle) as client:
        client.post(f"{rota(game_id)}?mode=full")
        controle.esperar_parada()
        lote = client.post("/api/analysis")
        assert lote.status_code == 409 and lote.json()["error"]["code"] == "analysis_in_progress"
        assert consultar(client, game_id)["analysis_status"] == "analyzing"
        assert consultar(client, outra)["analysis_status"] == "pending"
        controle.soltar()
        wait_idle(app)


@FA
def test_com_um_lote_rodando_a_partida_pedida_passa_na_frente_e_o_lote_continua_contando(tmp_path, passo):
    controle = passo
    app = montar(tmp_path, controle, workers=2)
    ids = semear(app, 5, analysis=None)
    with cliente(app, controle) as client:
        client.post("/api/analysis?limit=10")
        controle.esperar_parada()
        esperar_motores(app, 2)
        ultimo = ids[0]
        assert consultar(client, ultimo)["queue_position"] == 3
        client.post(f"{rota(ultimo)}?mode=full")
        assert consultar(client, ultimo)["queue_position"] == 1
        assert client.get("/api/analysis").json()["progress"]["games_total"] == 5
        controle.soltar()
        wait_idle(app)
        assert client.get("/api/analysis").json()["progress"] == {"games_total": 5, "games_done": 5, "games_failed": 0}


@FA
def test_com_a_sincronizacao_rodando_o_get_e_o_post_da_partida_funcionam(tmp_path):
    liberar = threading.Event()
    entrou = threading.Event()

    def respostas(request: httpx.Request) -> httpx.Response:
        entrou.set()
        liberar.wait(30)
        return httpx.Response(200, json={"archives": []})

    controle = Controle()
    app = create_app(
        Settings(username="alice", database_url=f"sqlite:///{tmp_path / 's.db'}", analysis_workers=1),
        client_factory=lambda: ChessComClient(transport=httpx.MockTransport(respostas), sleep=lambda _: None),
        clock=lambda: datetime(2026, 12, 9, 12, 0),
        engine_factory=lambda: MotorPassoAPasso(controle),
    )
    [game_id] = semear(app, analysis=None)
    try:
        with TestClient(app) as client:
            assert client.post("/api/sync").status_code == 202
            assert entrou.wait(10)
            assert consultar(client, game_id)["analysis_status"] == "pending"
            assert client.post(f"{rota(game_id)}?mode=full").status_code == 202
            wait_idle(app)
            assert consultar(client, game_id)["review_available"] is True
            liberar.set()
            app.state.sync_manager.wait(timeout=10)
    finally:
        liberar.set()


@FA
def test_resposta_so_traz_os_oito_campos_e_nenhuma_fen_usuario_ou_pgn(tmp_path, passo):
    controle = passo
    app = montar(tmp_path, controle)
    [game_id] = semear(app, analysis=None)
    with cliente(app, controle) as client:
        client.post(f"{rota(game_id)}?mode=full")
        controle.esperar_parada()
        resposta = client.get(rota(game_id))
        controle.soltar()
        wait_idle(app)
    assert set(resposta.json()) == CAMPOS
    assert not FEN_RE.search(resposta.text)
    assert "alice" not in resposta.text.lower() and "bob" not in resposta.text.lower() and "[Event" not in resposta.text


@pytest.fixture
def openapi(tmp_path):
    return create_app(Settings(username="alice", database_url=f"sqlite:///{tmp_path / 'c.db'}")).openapi()


@FA
def test_contrato_da_rota_nova_tem_os_oito_campos_os_anulaveis_e_os_enums(openapi):
    esquema = esquema_da_resposta(openapi, "/api/games/{game_id}/analysis")
    assert set(propriedades_de(openapi, esquema)) == CAMPOS
    assert anulaveis_de(openapi, esquema) == {"reanalysis", "queue_position", "progress", "eta_ms", "error"}
    componentes = openapi["components"]["schemas"]
    achados = str(componentes)
    assert "plies_done" in achados and "plies_total" in achados
    assert {"invalid_game", "engine_failed", "analysis_failed"} <= set(re.findall(r"'(invalid_game|engine_failed|analysis_failed)'", achados))


@FA
def test_exemplo_documentado_da_rota_nova_bate_com_o_esquema_nos_dois_sentidos(openapi):
    exemplo = exemplo_de(("## GET /api/games/{id}/analysis", 0, None))
    assert set(exemplo) == CAMPOS
    assert not diferencas_de(openapi, esquema_da_resposta(openapi, "/api/games/{game_id}/analysis"), exemplo)
