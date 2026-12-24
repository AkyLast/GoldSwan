import json

import pytest
from fastapi.testclient import TestClient

from app import security
from tests.orcamento_support import semear_em_massa
from tests.puzzle_support import MutableClock, build_app
from tests.roteiro_regressao import (
    MUDANCAS_DECLARADAS, PARTIDAS, ausencias, carregar, executar, nao_declaradas, sem_versao_do_motor,
)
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
    achados = nao_declaradas(
        ausencias(sem_versao_do_motor(ANTES[nome]["corpo"]), sem_versao_do_motor(depois[nome]["corpo"]))
    )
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


def test_cada_mudanca_declarada_tem_nome_de_campo_e_etapa():
    assert len(MUDANCAS_DECLARADAS) == 4
    for caminho, regra, par, motivo in MUDANCAS_DECLARADAS:
        assert caminho.startswith(r"\.") or caminho.startswith(r"\.(")
        assert regra in {"igual", "menor", "maior"} and motivo.startswith("etapa ")
        assert (par is not None) == (regra == "igual")


def test_as_mudancas_declaradas_passam_e_so_elas():
    antes = {
        "class_rules": {"brilliant_min_sacrifice": 3},
        "games": [{"classes": {"user": {"blunder": 3, "missed_opportunity": 1}, "opponent": {"blunder": 1, "missed_opportunity": 0}}}],
        "game": {"classes": {"user": {"blunder": 2, "missed_opportunity": 0}}},
        "review": {"counts": {"opponent": {"blunder": 2, "missed_opportunity": 0}}},
        "moves": [{"move_class": "blunder"}],
    }
    depois = {
        "class_rules": {"brilliant_min_sacrifice": 2},
        "games": [{"classes": {"user": {"blunder": 2, "missed_opportunity": 2}, "opponent": {"blunder": 0, "missed_opportunity": 1}}}],
        "game": {"classes": {"user": {"blunder": 1, "missed_opportunity": 1}}},
        "review": {"counts": {"opponent": {"blunder": 1, "missed_opportunity": 1}}},
        "moves": [{"move_class": "missed_opportunity"}],
    }
    assert ausencias(antes, depois) and nao_declaradas(ausencias(antes, depois)) == []


def test_mudanca_fora_da_lista_continua_falhando():
    base = {
        "class_rules": {"brilliant_min_sacrifice": 3, "mistake": 10},
        "games": [{"classes": {"user": {"blunder": 3, "mistake": 4, "missed_opportunity": 1}}}],
        "moves": [{"move_class": "blunder"}],
    }

    def mudado(caminho, valor):
        copia = json.loads(json.dumps(base))
        alvo = copia
        for parte in caminho[:-1]:
            alvo = alvo[parte]
        alvo[caminho[-1]] = valor
        return nao_declaradas(ausencias(base, copia))

    assert mudado(("class_rules", "brilliant_min_sacrifice"), 4)
    assert mudado(("class_rules", "mistake"), 9)
    assert mudado(("games", 0, "classes", "user", "mistake"), 3)
    assert mudado(("games", 0, "classes", "user", "blunder"), 4)
    assert mudado(("games", 0, "classes", "user", "missed_opportunity"), 0)
    assert mudado(("moves", 0, "move_class"), "mistake")
    assert nao_declaradas(ausencias({"games": [1]}, {"games": []}))
    assert nao_declaradas(ausencias({"a": 1}, {}))
