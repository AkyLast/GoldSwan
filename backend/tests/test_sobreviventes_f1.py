from datetime import datetime, timedelta

import chess
import pytest

from app.db.models import TrainingProgress
from app.services.revisao import better_than
from app.services.robo import replay_game
from tests.dicas_support import add_game
from tests.puzzle_support import TODAY, build_app
from tests.test_diagnostico import game, scanned
from tests.test_regras_diagnostico import lances_com_relogio
from tests.test_regras_rating_treino import estatisticas, gravar
from tests.test_treino import add, attempt, make_client, progress

CERTO = "g7g6"
ERRADO = "g8f6"


def relogio_da_segunda_metade(segundos):
    ciclo = ["Nf3", "Nc6", "Ng1", "Nb8"]
    lances = []
    for indice in range(100):
        marca = "0:01:40" if indice < 50 else f"0:00:{segundos:02d}"
        lances.append(f"{ciclo[indice % 4]} {{[%clk {marca}]}}")
    return f'[Event "x"]\n\n{" ".join(lances)} *'


@pytest.mark.parametrize("segundos,liga,fora_do_tempo_baixo", [(29, True, False), (30, False, True), (31, False, True), (1, True, False)])
def test_tempo_baixo_exclui_o_relogio_de_exatamente_trinta_segundos(segundos, liga, fora_do_tempo_baixo):
    achado = scanned([game(1)], {1: lances_com_relogio({81, 83, 85, 87})}, {1: relogio_da_segunda_metade(segundos)})[0]["low_time"]
    assert achado.applies is liga
    assert (achado.out_of == 0) is fora_do_tempo_baixo
    if fora_do_tempo_baixo:
        assert achado.value is None and achado.occurrences == 0


@pytest.mark.parametrize(
    "valor,outros,maior_e_melhor,esperado",
    [
        (0.3, [0.1 + 0.2] * 10, True, 50),
        (0.1 + 0.2, [0.3] * 10, True, 50),
        (0.3, [0.1 + 0.2] * 5 + [0.2] * 5, True, 75),
        (0.3, [0.1 + 0.2] * 10, False, 50),
        (1 / 3, [0.333333] * 10, True, 50),
        (1 / 3, [0.3333334] * 10, True, 50),
        (0.3, [0.300001] * 10, True, 0),
    ],
)
def test_comparacao_arredonda_a_seis_casas_antes_de_comparar_empates(valor, outros, maior_e_melhor, esperado):
    assert better_than(valor, outros, maior_e_melhor) == esperado


def test_resumo_ordena_os_ritmos_por_quantidade_e_desempata_pelo_nome(tmp_path):
    from fastapi.testclient import TestClient

    app = build_app(tmp_path)
    for numero, ritmo in enumerate(["rapid"] * 3 + ["daily", "bullet", "blitz", "blitz"]):
        add_game(app, "1. e4 e5 2. Nf3 Nc6", time_class=ritmo, end_time=datetime(2026, 12, 1, 12) + timedelta(hours=numero), analysis=None)
    with TestClient(app) as client:
        corpo = client.get("/api/stats/summary").json()
    assert [(item["time_class"], item["total"]) for item in corpo["by_time_class"]] == [
        ("rapid", 3), ("blitz", 2), ("bullet", 1), ("daily", 1),
    ]


def hoje(client):
    return {"today": TODAY.isoformat()}


def diario(client):
    return client.get("/api/training/journey", params=hoje(client)).json()["daily"]


def test_comportamento_atual_de_hinted_mantem_a_caixa_e_nao_conta_acerto(tmp_path):
    client, app, game_id, clock = make_client(tmp_path)
    puzzle_id = add(app, game_id)[0]
    with client:
        for _ in range(2):
            assert attempt(client, puzzle_id, move=CERTO).status_code == 200
            clock.advance(1)
        assert (progress(app, puzzle_id).box, progress(app, puzzle_id).hits) == (3, 2)
        assert attempt(client, puzzle_id, move=CERTO, hinted=True).json()["counted"] is True
        depois = progress(app, puzzle_id)
        assert (depois.box, depois.hits, depois.attempts) == (3, 2, 3)
        assert depois.due_on == clock.today + timedelta(days=7)
        clock.advance(1)
        assert attempt(client, puzzle_id, move=ERRADO).status_code == 200
        assert progress(app, puzzle_id).box == 1


def test_comportamento_atual_de_hinted_mantem_a_caixa_no_historico_das_estatisticas(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    puzzle_id = add(app, game_id)[0]
    with client:
        gravar(app, puzzle_id, TODAY - timedelta(days=3), "correct")
        gravar(app, puzzle_id, TODAY - timedelta(days=2), "hinted")
        gravar(app, puzzle_id, TODAY - timedelta(days=1), "correct")
        por_caixa = {item["box"]: (item["reviewed"], item["correct"]) for item in estatisticas(client)["by_box"]}
    assert por_caixa == {1: (1, 1), 2: (2, 1), 3: (0, 0), 4: (0, 0), 5: (0, 0)}


PEN1 = pytest.mark.xfail(strict=True, reason="PEN-1: daily.done ainda conta a tentativa hinted (treino.py in_((correct, hinted)))")


@pytest.mark.parametrize(
    "resultado,esperado",
    [
        ("correct", True),
        pytest.param("hinted", False, marks=PEN1),
        ("wrong", False),
        ("gave_up", False),
    ],
)
def test_puzzle_do_dia_conta_como_feito_so_com_acerto_sem_dica(tmp_path, resultado, esperado):
    client, app, game_id, _ = make_client(tmp_path)
    puzzle_id = add(app, game_id)[0]
    with client:
        antes = diario(client)
        assert (antes["puzzle_id"], antes["done"]) == (puzzle_id, False)
        gravar(app, puzzle_id, TODAY, resultado)
        depois = diario(client)
    assert (depois["puzzle_id"], depois["done"]) == (puzzle_id, esperado)


@PEN1
def test_acerto_com_dica_pela_rota_nao_fecha_o_puzzle_do_dia_e_o_acerto_sem_dica_depois_fecha(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    puzzle_id = add(app, game_id)[0]
    with client:
        assert attempt(client, puzzle_id, move=CERTO, hinted=True).status_code == 200
        assert diario(client)["done"] is False
        gravar(app, puzzle_id, TODAY, "correct", minute=5)
        assert diario(client)["done"] is True


def test_acerto_com_dica_continua_nao_subindo_a_caixa_nem_resolvendo_a_trilha_na_mesma_rota(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    puzzle_id = add(app, game_id)[0]
    with client:
        assert attempt(client, puzzle_id, move=CERTO, hinted=True).json()["correct"] is True
        assert (progress(app, puzzle_id).box, progress(app, puzzle_id).hits) == (1, 0)
        assert client.get("/api/training/map").json()["trails"][0]["solved"] == 0


def test_puzzle_do_dia_nao_conta_tentativa_de_outro_dia_nem_de_outro_puzzle(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    ids = add(app, game_id, 2)
    with client:
        escolhido = diario(client)["puzzle_id"]
        outro = next(item for item in ids if item != escolhido)
        gravar(app, escolhido, TODAY - timedelta(days=1), "correct")
        gravar(app, outro, TODAY, "correct")
        assert diario(client)["done"] is False
        gravar(app, escolhido, TODAY, "correct")
        assert diario(client)["done"] is True


def test_sem_puzzle_no_dia_o_diario_vem_sem_puzzle_e_nao_feito(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    with client:
        sem_nada = diario(client)
    assert sem_nada["puzzle_id"] is None and sem_nada["done"] is False


def test_errou_e_depois_acertou_no_mesmo_dia_fecha_o_puzzle_do_dia(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    puzzle_id = add(app, game_id)[0]
    with client:
        gravar(app, puzzle_id, TODAY, "wrong")
        assert diario(client)["done"] is False
        gravar(app, puzzle_id, TODAY, "correct", minute=5)
        depois = diario(client)
    assert (depois["puzzle_id"], depois["done"]) == (puzzle_id, True)


def test_acerto_nao_contado_tambem_fecha_o_puzzle_do_dia_porque_o_diario_nao_filtra_counted(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    puzzle_id = add(app, game_id)[0]
    with client:
        gravar(app, puzzle_id, TODAY, "wrong")
        gravar(app, puzzle_id, TODAY, "gave_up", minute=1)
        assert diario(client)["done"] is False
        gravar(app, puzzle_id, TODAY, "correct", counted=False, minute=2)
        assert diario(client)["done"] is True


def trilha(client):
    trilhas = client.get("/api/training/map").json()["trails"]
    assert len(trilhas) == 1
    return trilhas[0]


def test_comportamento_atual_de_hinted_nao_resolve_o_puzzle_e_a_trilha_so_fecha_com_acerto(tmp_path):
    client, app, game_id, clock = make_client(tmp_path)
    primeiro, segundo = add(app, game_id, 2)
    with client:
        assert (trilha(client)["solved"], trilha(client)["total"], trilha(client)["status"]) == (0, 2, "open")
        attempt(client, primeiro, move=CERTO)
        assert (trilha(client)["solved"], trilha(client)["status"]) == (1, "open")
        clock.advance(1)
        attempt(client, segundo, move=CERTO, hinted=True)
        assert (trilha(client)["solved"], trilha(client)["status"]) == (1, "open")
        clock.advance(1)
        attempt(client, segundo, move=CERTO)
        assert (trilha(client)["solved"], trilha(client)["status"]) == (2, "done")


def test_trilha_de_um_so_puzzle_fecha_no_primeiro_acerto(tmp_path):
    client, app, game_id, _ = make_client(tmp_path)
    puzzle_id = add(app, game_id)[0]
    with client:
        assert trilha(client)["status"] == "open"
        attempt(client, puzzle_id, move=CERTO)
        assert trilha(client)["status"] == "done"
    assert isinstance(progress(app, puzzle_id), TrainingProgress)


@pytest.mark.parametrize("lance,rei,torre", [("e1g1", chess.G1, chess.F1), ("e1h1", chess.G1, chess.F1), ("e1c1", chess.C1, chess.D1), ("e1a1", chess.C1, chess.D1)])
def test_comportamento_atual_do_robo_aceita_o_rei_sobre_a_torre_como_roque(lance, rei, torre):
    tabuleiro = replay_game(chess.Board("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1"), [lance], "black")
    assert tabuleiro.king(chess.WHITE) == rei
    assert tabuleiro.piece_at(torre) == chess.Piece(chess.ROOK, chess.WHITE)
