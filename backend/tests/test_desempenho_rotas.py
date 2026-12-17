import pytest
from fastapi.testclient import TestClient

from app import security
from tests.orcamento_support import dentro_do_orcamento, semear_em_massa
from tests.puzzle_support import MutableClock, build_app
from tests.test_treino import CURRENT

PARTIDAS = 250

ORCAMENTOS_MS = {
    "lista": ("/api/games", 300),
    "lista-com-busca": ("/api/games?q=italian", 300),
    "resumo": ("/api/stats/summary", 300),
    "serie-semanal": ("/api/stats/timeline", 300),
    "diagnostico": ("/api/stats/diagnosis", 300),
    "aberturas": ("/api/stats/openings", 300),
    "ranking-de-aberturas": ("/api/openings/ranking?color=white", 450),
    "jornada": ("/api/training/journey", 600),
    "treino": ("/api/training/stats", 700),
    "temas": ("/api/training/themes", 700),
    "mapa-de-treino": ("/api/training/map", 700),
    "lista-de-puzzles": ("/api/puzzles", 400),
}


@pytest.fixture(scope="module")
def ambiente(tmp_path_factory):
    suporte = pytest.MonkeyPatch()
    suporte.setattr(security, "LOCAL_HOSTS", (*security.LOCAL_HOSTS, "testserver"))
    pasta = tmp_path_factory.mktemp("desempenho")
    app = build_app(pasta, clock=MutableClock())
    semear_em_massa(app, PARTIDAS, puzzles_por_partida=2, tentativas=400, versao_puzzles=CURRENT)
    with TestClient(app) as client:
        app.state.class_count_manager.start()
        app.state.class_count_manager.wait(timeout=300)
        app.state.index_manager.wait(timeout=120)
        app.state.puzzle_manager.wait(timeout=120)
        yield app, client
    suporte.undo()


@pytest.mark.desempenho
@pytest.mark.parametrize("nome", ORCAMENTOS_MS)
def test_rota_dentro_do_orcamento(ambiente, nome):
    _, client = ambiente
    caminho, limite = ORCAMENTOS_MS[nome]
    resposta = client.get(caminho)
    assert resposta.status_code == 200, resposta.text
    dentro_do_orcamento(nome, lambda: client.get(caminho), limite)


@pytest.mark.desempenho
def test_detalhe_da_partida_quente_e_frio_dentro_do_orcamento(ambiente):
    app, client = ambiente
    partida = PARTIDAS // 2
    assert client.get(f"/api/games/{partida}").status_code == 200
    dentro_do_orcamento("detalhe-quente", lambda: client.get(f"/api/games/{partida}"), 600)

    def frio():
        app.state.standing_cache._entries.clear()
        resposta = client.get(f"/api/games/{partida}")
        assert resposta.status_code == 200

    dentro_do_orcamento("detalhe-frio", frio, 2500, repeticoes=3)


@pytest.mark.desempenho
def test_comparacao_standing_vem_com_as_outras_partidas_e_dentro_do_orcamento(ambiente):
    _, client = ambiente
    corpo = client.get(f"/api/games/{PARTIDAS // 3}").json()
    assert corpo["insights"]["standing"]["games"] > 0
    dentro_do_orcamento("standing", lambda: client.get(f"/api/games/{PARTIDAS // 3}"), 600)


@pytest.mark.desempenho
def test_diagnostico_frio_dentro_do_orcamento(ambiente):
    app, client = ambiente

    def frio():
        app.state.diagnosis_cache._entries.clear()
        assert client.get("/api/stats/diagnosis").status_code == 200

    dentro_do_orcamento("diagnostico-frio", frio, 2500, repeticoes=3)


@pytest.mark.desempenho
def test_a_lista_nao_fica_mais_lenta_por_pedir_pagina_funda(ambiente):
    _, client = ambiente
    primeira = dentro_do_orcamento("lista-pagina-1", lambda: client.get("/api/games?limit=20&offset=0"), 300)
    funda = dentro_do_orcamento("lista-pagina-funda", lambda: client.get("/api/games?limit=20&offset=200"), 300)
    assert funda < max(primeira * 6, 200)
