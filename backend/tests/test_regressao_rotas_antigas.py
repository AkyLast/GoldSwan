import json

import pytest
from fastapi.testclient import TestClient

from app import security
from tests.orcamento_support import semear_em_massa
from tests.puzzle_support import MutableClock, build_app
from tests.roteiro_regressao import PARTIDAS, ausencias, carregar, executar, sem_versao_do_motor
from tests.test_treino import CURRENT

ANTES = carregar()


@pytest.fixture(scope="module")
def depois(tmp_path_factory):
    suporte = pytest.MonkeyPatch()
    suporte.setattr(security, "LOCAL_HOSTS", (*security.LOCAL_HOSTS, "testserver"))
    app = build_app(tmp_path_factory.mktemp("regressao"), clock=MutableClock())
    semear_em_massa(app, PARTIDAS, puzzles_por_partida=2, tentativas=60, versao_puzzles=CURRENT)
    with TestClient(app) as client:
        app.state.class_count_manager.start()
        app.state.class_count_manager.wait(timeout=300)
        app.state.index_manager.wait(timeout=120)
        app.state.puzzle_manager.wait(timeout=120)
        yield executar(client)
    suporte.undo()


def test_o_roteiro_cobre_as_mesmas_chamadas_da_main(depois):
    assert set(depois) == set(ANTES)


def test_golden_da_main_tem_dados_de_verdade_e_so_status_200_nas_leituras():
    leituras = {nome: item for nome, item in ANTES.items() if not nome.startswith("tentativa-")}
    assert {item["status"] for item in leituras.values()} == {200}
    assert len(ANTES["partidas"]["corpo"]["games"]) == 20 and ANTES["partidas"]["corpo"]["total"] == PARTIDAS
    assert ANTES["puzzles"]["corpo"]["total"] == 2 * PARTIDAS
    assert ANTES["treino"]["corpo"]["reviewed"] > 0 and len(json.dumps(ANTES)) > 50_000


@pytest.mark.parametrize("nome", list(ANTES))
def test_rota_antiga_devolve_os_mesmos_valores_e_so_acrescenta_campos(depois, nome):
    achados = ausencias(sem_versao_do_motor(ANTES[nome]["corpo"]), sem_versao_do_motor(depois[nome]["corpo"]))
    assert depois[nome]["status"] == ANTES[nome]["status"]
    assert not achados, "\n".join(achados[:20])


def test_a_versao_do_motor_e_ambiente_mas_o_resto_do_motor_ainda_e_comparado():
    gravado = {"engine": {"available": True, "depth": 12, "version": "Stockfish 16"}, "total": 3}

    def achados(**troca):
        atual = {"engine": {**gravado["engine"], **troca.pop("motor", {})}, **troca}
        return ausencias(sem_versao_do_motor(gravado), sem_versao_do_motor(atual))

    assert achados(total=3, motor={"version": "Stockfish 19"}) == []
    assert achados(total=4, motor={"version": "Stockfish 19"})
    assert achados(total=3, motor={"depth": 14})
    assert achados(total=3, motor={"available": False})
    assert achados(total=3, motor={"version": None})
    assert achados(total=3, motor={"version": "Outro motor 1"})
