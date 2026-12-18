import pytest

from app.db.models import Puzzle, PuzzleAttempt, TrainingProgress, TrainingRun
from tests.test_lichess_catalogo import START, count, setup, source

RUN = "/api/training/run-puzzles"


def pedir(client, **consulta):
    resposta = client.get(RUN, params={"mode": "storm", **consulta})
    assert resposta.status_code == 200, resposta.text
    return resposta.json()["puzzles"]


def base(*ratings):
    return [source(f"p{indice}", rating=rating) for indice, rating in enumerate(ratings)]


def test_traz_a_linha_inteira_no_formato_do_lichess(tmp_path):
    client, _ = setup(tmp_path, source("a", rating=900, moves="e2e4 e7e5 g1f3 b8c6"))
    assert client.get(RUN, params={"mode": "streak"}).json() == {
        "mode": "streak",
        "puzzles": [{"lichess_id": "a", "fen": START, "moves": ["e2e4", "e7e5", "g1f3", "b8c6"], "rating": 900}],
    }


def test_rating_crescente_espalhado_e_so_entre_600_e_2400(tmp_path):
    client, _ = setup(tmp_path, *base(*range(400, 2700, 10)))
    ratings = [item["rating"] for item in pedir(client, count=18, seed=1)]
    assert len(ratings) == 18 and ratings == sorted(ratings)
    assert all(600 + 100 * passo <= rating <= 600 + 100 * (passo + 1) for passo, rating in enumerate(ratings))


def test_os_limites_da_faixa_entram(tmp_path):
    client, _ = setup(tmp_path, *base(599, 600, 2400, 2401))
    assert [item["rating"] for item in pedir(client, count=100)] == [600, 2400]


def test_faixa_vazia_e_completada_com_outros_sem_repetir(tmp_path):
    client, _ = setup(tmp_path, *base(*[700] * 8, 2300))
    itens = pedir(client, count=6, seed=3)
    assert len({item["lichess_id"] for item in itens}) == 6
    assert [item["rating"] for item in itens] == sorted(item["rating"] for item in itens)
    assert itens[-1]["rating"] == 2300


def test_semente_repete_a_lista_e_outra_semente_muda(tmp_path):
    client, _ = setup(tmp_path, *base(*range(600, 2401, 5)))
    primeira = pedir(client, count=20, seed=7)
    assert pedir(client, count=20, seed=7) == primeira
    assert pedir(client, count=20, seed=8) != primeira


def test_sem_count_vem_30(tmp_path):
    client, _ = setup(tmp_path, *base(*range(600, 2401, 10)))
    assert len(pedir(client)) == 30


def test_pedir_uma_corrida_nao_grava_nada(tmp_path):
    client, app = setup(tmp_path, *base(800, 900))
    pedir(client)
    assert [count(app, modelo) for modelo in (Puzzle, PuzzleAttempt, TrainingProgress, TrainingRun)] == [0, 0, 0, 0]


def test_sem_importacao_e_409(tmp_path):
    client, _ = setup(tmp_path)
    resposta = client.get(RUN, params={"mode": "storm"})
    assert resposta.status_code == 409 and resposta.json()["error"]["code"] == "catalog_not_imported"


def test_sem_usuario_e_409(tmp_path):
    client, _ = setup(tmp_path, *base(800), username=None)
    resposta = client.get(RUN, params={"mode": "storm"})
    assert resposta.status_code == 409 and resposta.json()["error"]["code"] == "user_not_configured"


@pytest.mark.parametrize(
    "consulta",
    [
        {},
        {"mode": "blitz"},
        {"mode": "storm", "count": 0},
        {"mode": "storm", "count": 101},
        {"mode": "storm", "count": "muitos"},
        {"mode": "storm", "seed": -1},
        {"mode": "storm", "seed": 2_147_483_648},
    ],
)
def test_consulta_invalida_e_422(tmp_path, consulta):
    client, _ = setup(tmp_path, *base(800))
    resposta = client.get(RUN, params=consulta)
    assert resposta.status_code == 422 and resposta.json()["error"]["code"] == "invalid_parameter"
