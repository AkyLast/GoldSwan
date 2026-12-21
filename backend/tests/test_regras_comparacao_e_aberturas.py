import pytest
from fastapi.testclient import TestClient

from app.db.models import GameAnalysis, Move
from app.services.chave_classes import accuracy_key
from app.services.revisao import better_than
from tests.dicas_support import add_game
from tests.puzzle_support import MutableClock, build_app
from tests.test_aberturas_painel import make_client, ranking, rows, seed
from tests.test_revisao_tabuleiro import ITALIAN, complete, detail
from tests.test_revisao_tabuleiro import make_client as make_review_client

DEZ = 10
PENDENTES = {}


def definir_precisao(app, game_id, valor, chave=None):
    with app.state.session_factory.begin() as session:
        analise = session.get(GameAnalysis, game_id)
        analise.accuracy_user, analise.accuracy_opponent = valor, 50.0
        analise.accuracy_key = accuracy_key() if chave is None else chave


def partida_com_precisao(app, valor, perdas=None, **opcoes):
    game_id = complete(app, losses=perdas or {}, **opcoes)
    PENDENTES.setdefault(id(app), {})[game_id] = valor
    return game_id


def fixar(app):
    app.state.class_count_manager.wait(timeout=60)
    for game_id, valor in PENDENTES.pop(id(app), {}).items():
        definir_precisao(app, game_id, valor)


def comparacao(client, game_id):
    return detail(client, game_id)["insights"]["standing"]


@pytest.mark.parametrize(
    "valor,outros,maior_e_melhor,esperado",
    [
        (50.0, [10.0] * 10, True, 100),
        (50.0, [90.0] * 10, True, 0),
        (50.0, [50.0] * 10, True, 50),
        (50.0, [10.0] * 5 + [50.0] * 2 + [90.0] * 3, True, 60),
        (50.0, [10.0] * 5 + [50.0] * 2 + [90.0] * 3, False, 40),
        (0.0, [0.0] * 10, False, 50),
        (1.0, [0.0] * 3 + [1.0] * 7, True, 65),
        (7.0, [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 8.0, 9.0, 10.0, 11.0, 12.0], False, 45),
    ],
)
def test_percentual_com_empate_valendo_metade(valor, outros, maior_e_melhor, esperado):
    assert better_than(valor, outros, maior_e_melhor) == esperado


@pytest.mark.parametrize("quantas,esperado", [(DEZ - 1, None), (DEZ, 100), (DEZ + 3, 100)])
def test_so_compara_com_dez_ou_mais_partidas_na_medida(tmp_path, quantas, esperado):
    client, app = make_review_client(tmp_path)
    minha = partida_com_precisao(app, 95.0, {3: 1.0})
    for _ in range(quantas):
        partida_com_precisao(app, 60.0, {3: 30.0})
    with client:
        fixar(app)
        corpo = comparacao(client, minha)
    assert corpo["games"] == quantas
    assert corpo["items"]["accuracy"]["better_than"] == esperado
    assert corpo["items"]["opening"]["better_than"] == esperado


def test_fase_sem_lance_nesta_partida_fica_nula_mesmo_com_muitas_comparaveis(tmp_path):
    client, app = make_review_client(tmp_path)
    minha = partida_com_precisao(app, 80.0, {3: 5.0})
    for numero in range(DEZ + 2):
        partida_com_precisao(app, 50.0 + numero, {3: 10.0})
    with client:
        fixar(app)
        corpo = comparacao(client, minha)
    assert corpo["items"]["middlegame"]["better_than"] is None and corpo["items"]["endgame"]["better_than"] is None
    assert corpo["items"]["accuracy"]["better_than"] == 100


def test_capivaradas_menos_e_melhor_e_empate_vale_meia(tmp_path):
    client, app = make_review_client(tmp_path)
    minha = partida_com_precisao(app, 80.0, {3: 30.0})
    for _ in range(5):
        partida_com_precisao(app, 70.0, {3: 30.0})
    for _ in range(5):
        partida_com_precisao(app, 70.0, {})
    with client:
        fixar(app)
        corpo = comparacao(client, minha)
    assert corpo["items"]["blunders"]["better_than"] == 25
    assert corpo["items"]["accuracy"]["better_than"] == 100


def test_partida_com_precisao_antiga_ou_de_outro_usuario_ou_sem_analise_nao_entra_na_comparacao(tmp_path):
    client, app = make_review_client(tmp_path)
    minha = partida_com_precisao(app, 80.0)
    for _ in range(DEZ):
        partida_com_precisao(app, 60.0)
    antiga = partida_com_precisao(app, 10.0)
    partida_com_precisao(app, 10.0, username="outra")
    add_game(app, ITALIAN, analysis=None)
    with client:
        fixar(app)
        definir_precisao(app, antiga, 10.0, chave="regra-antiga")
        corpo = comparacao(client, minha)
    assert corpo["games"] == DEZ


def test_comparacao_nunca_inclui_a_propria_partida(tmp_path):
    client, app = make_review_client(tmp_path)
    ids = [complete(app, losses={3: 2.0 * (numero + 1)}) for numero in range(DEZ + 1)]
    with client:
        app.state.class_count_manager.wait(timeout=60)
        corpos = [comparacao(client, game_id) for game_id in ids]
    assert all(corpo["games"] == DEZ for corpo in corpos)
    assert [corpo["items"]["accuracy"]["better_than"] for corpo in corpos] == [10 * (DEZ - n) for n in range(DEZ + 1)]


def test_resumo_so_existe_com_analise_completa_e_concluida(tmp_path):
    client, app = make_review_client(tmp_path)
    rapida = complete(app, version=1)
    pendente = add_game(app, ITALIAN, analysis=None)
    falhou = add_game(app, ITALIAN, analysis="failed")
    completa = complete(app)
    with client:
        corpos = {nome: detail(client, game_id) for nome, game_id in dict(rapida=rapida, pendente=pendente, falhou=falhou, completa=completa).items()}
    assert [corpos[nome]["insights"] is None for nome in ("rapida", "pendente", "falhou")] == [True, True, True]
    assert corpos["completa"]["insights"] is not None
    assert all(corpos[nome]["review"]["available"] is False for nome in ("rapida", "pendente", "falhou"))
    assert all(corpos[nome]["review"]["counts_off_book"] is None for nome in ("rapida", "pendente", "falhou"))
    assert all(isinstance(corpos[nome]["review"]["book"]["user"], int) for nome in corpos)


def test_resumo_sem_nenhuma_outra_partida_usa_so_a_propria_precisao(tmp_path):
    client, app = make_review_client(tmp_path)
    unica = partida_com_precisao(app, 77.0)
    with client:
        fixar(app)
        corpo = detail(client, unica)["insights"]
    assert corpo["standing"]["games"] == 0
    assert all(item["better_than"] is None for item in corpo["standing"]["items"].values())
    assert "média" in corpo["headline"] or "precisão" in corpo["headline"]


def test_total_e_lances_de_livro_somam_com_os_lances_fora_do_livro(tmp_path):
    client, app = make_review_client(tmp_path)
    game_id = complete(app, losses={3: 8.0})
    with client:
        corpo = detail(client, game_id)
    revisao = corpo["review"]
    for lado in ("user", "opponent"):
        total = sum(revisao["counts"][lado].values())
        fora = sum(revisao["counts_off_book"][lado].values())
        assert total - fora == revisao["book"][lado]
        assert total == sum(1 for lance in corpo["moves"] if (lance["by_user"] == (lado == "user")) and lance["move_class"])
    assert revisao["book"]["user"] == sum(1 for lance in corpo["moves"] if lance["by_user"] and lance["in_book"])


def seed_aberturas(app):
    seed(app, "Alfa", 0, accuracy=80.0)
    seed(app, "Alfa", 1, accuracy=60.0)
    seed(app, "Alfa", 2, accuracy=None)
    seed(app, "Beta", 3, exit_uci=None)
    seed(app, "Beta", 4, exit_uci=None)
    seed(app, "Gama", 5, accuracy=50.0, color="black")


def test_lance_ate_onde_segue_a_teoria_nas_bordas(tmp_path):
    client, app = make_client(tmp_path)
    for plies in (0, 1):
        seed(app, f"Zero{plies}", plies, exit_uci=None)
    seed(app, "Dois", 2, exit_uci=None)
    seed(app, "Tres", 3, exit_uci=None)
    seed(app, "Meio", 2, exit_uci=None)
    seed(app, "Meio", 3, exit_uci=None)
    with client:
        linhas = rows(client)
    por_nome = {nome: valores[1] for (nome, _), valores in linhas.items()}
    assert por_nome == {"Zero0": 0, "Zero1": 1, "Dois": 1, "Tres": 2, "Meio": 1}


def test_precisao_media_da_abertura_ignora_partida_sem_precisao_e_arredonda_a_uma_casa(tmp_path):
    client, app = make_client(tmp_path)
    seed_aberturas(app)
    seed(app, "Delta", 4, accuracy=33.33)
    seed(app, "Delta", 4, accuracy=33.34)
    with client:
        linhas = rows(client)
    assert linhas[("Alfa", "white")][0] == 70.0
    assert linhas[("Beta", "white")][0] is None
    assert linhas[("Gama", "black")][0] == 50.0
    assert linhas[("Delta", "white")][0] == 33.3


def test_ranking_conta_teoria_e_saida_antes_do_lance_seis_nas_bordas(tmp_path):
    client, app = make_client(tmp_path)
    for plies in (8, 9, 10, 11):
        seed(app, "Alfa", plies)
    seed(app, "Alfa", 4, exit_uci=None)
    with client:
        corpo = ranking(client)
    assert corpo["theory"]["games"] == 5
    assert corpo["theory"]["left_before_move_6"] == 2
    assert corpo["theory"]["avg_moves"] == round((8 + 9 + 10 + 11 + 4) / 5 / 2, 1)


def test_ranking_sem_partida_indexada_tem_teoria_vazia(tmp_path):
    client, _ = make_client(tmp_path)
    with client:
        corpo = ranking(client)
    assert corpo["openings"] == []
    assert corpo["theory"] == {"games": 0, "avg_moves": None, "left_before_move_6": 0}


def test_ranking_teoria_nao_muda_com_limite_nem_minimo_de_partidas(tmp_path):
    client, app = make_client(tmp_path)
    seed_aberturas(app)
    with client:
        todo = ranking(client)
        limitado = ranking(client, limit=1, min_games=2)
    assert len(limitado["openings"]) == 1 and limitado["theory"] == todo["theory"]


def test_ranking_e_aberturas_separam_cores_e_filtram_por_ritmo(tmp_path):
    client, app = make_client(tmp_path)
    seed_aberturas(app)
    with client:
        brancas = ranking(client)
        pretas = ranking(client, color="black")
        so_blitz = client.get("/api/stats/openings", params={"time_class": "blitz"}).json()
    assert {linha["family"] for linha in brancas["openings"]} == {"Alfa", "Beta"}
    assert {linha["family"] for linha in pretas["openings"]} == {"Gama"}
    assert so_blitz == {"openings": []}


def test_aberturas_sem_partidas_e_parametros_invalidos(tmp_path):
    app = build_app(tmp_path, clock=MutableClock())
    with TestClient(app) as client:
        assert client.get("/api/stats/openings").json() == {"openings": []}
        for consulta in ({"limit": 0}, {"limit": 501}, {"min_games": 0}, {"group_by": "x"}, {"color": "azul"}):
            assert client.get("/api/stats/openings", params=consulta).status_code == 422, consulta
        assert client.get("/api/openings/ranking").status_code == 422


def test_precisao_da_linha_nao_aparece_para_partida_so_com_analise_rapida(tmp_path):
    client, app = make_client(tmp_path)
    game_id = seed(app, "Alfa", 6, accuracy=80.0)
    with app.state.session_factory.begin() as session:
        session.get(GameAnalysis, game_id).accuracy_key = None
        session.query(Move).filter(Move.game_id == game_id).delete()
    with client:
        assert rows(client)[("Alfa", "white")][0] is None
