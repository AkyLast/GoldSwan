"""Etapa 10: `fen` e `repertoire` (seguidas, desviadas, não alcançadas) em cada abertura do ranking, por PARTIDA."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from tests.conftest import build_test_app
from tests.test_arvore import add_game, get


@pytest.fixture
def app(tmp_path):
    return build_test_app(tmp_path)


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        app.state.index_manager.wait(10)
        yield test_client


def mark(client, line: list[str], move: str, color: str = "white") -> None:
    response = client.put("/api/repertoire", json={"color": color, "line": line, "move": move})
    assert response.status_code == 200, response.text


def ranking(client, **params):
    return {o["family"]: o for o in get(client, "/openings/ranking", color="white", **params)["openings"]}


def seed_london_games(app):
    """Londres (4 partidas) e uma Siciliana. Posição marcada: depois de 1.d4 d5, jogar 2.Bf4."""
    add_game(app, "1. d4 d5 2. Bf4 Nf6 3. e3")  # segue Bf4
    add_game(app, "1. d4 d5 2. Bf4 Nf6 3. Nf3")  # segue Bf4
    add_game(app, "1. d4 d5 2. Nf3 Nf6 3. Bf4")  # desvia: jogou Nf3 em vez de Bf4
    add_game(app, "1. d4 d5 2. Nf3 Nf6 3. Bf4 e6")  # desvia também (mesma posição marcada)
    add_game(app, "1. Nf3 d5 2. d4 Nf6 3. Bf4")  # Londres que chegou por outra ordem: nunca esteve na posição marcada
    add_game(app, "1. e4 c5 2. Nf3")  # Siciliana, sem nenhuma marca ali


def test_sem_marcas_repertoire_e_nulo_e_fen_vem_da_linha(app, client):
    seed_london_games(app)
    openings = ranking(client)
    assert all(o["repertoire"] is None for o in openings.values())
    london = openings["London System"]
    import chess

    board = chess.Board()
    for move in london["line"]:
        board.push_uci(move["uci"])
    assert london["fen"] == board.fen()


def test_seguidas_desviadas_e_nao_alcancadas_por_partida(app, client):
    seed_london_games(app)
    mark(client, ["d2d4", "d7d5"], "c1f4")
    openings = ranking(client)
    london, sicilian = openings["London System"], openings["Sicilian Defense"]
    assert london["games"] == 5
    assert london["repertoire"] == {"marked_positions": 1, "followed": 2, "deviated": 2, "not_reached": 1}  # a 5ª: não alcançou
    assert sum(london["repertoire"][k] for k in ("followed", "deviated", "not_reached")) == london["games"]
    assert sicilian["repertoire"] == {"marked_positions": 0, "followed": 0, "deviated": 0, "not_reached": 1}


def test_marcas_encadeadas_nunca_contam_a_mesma_partida_duas_vezes(app, client):
    seed_london_games(app)
    mark(client, ["d2d4", "d7d5"], "c1f4")
    mark(client, ["d2d4", "d7d5", "c1f4", "g8f6"], "e2e3")  # a 2ª partida segue Bf4 e desvia AQUI (Nf3)
    london = ranking(client)["London System"]["repertoire"]
    assert london == {"marked_positions": 2, "followed": 1, "deviated": 3, "not_reached": 1}
    assert london["followed"] + london["deviated"] + london["not_reached"] == 5


def test_a_soma_dos_desvios_bate_com_a_rota_de_desvios_e_com_um_sql_independente(app, client):
    seed_london_games(app)
    mark(client, ["d2d4", "d7d5"], "c1f4")
    mark(client, ["d2d4", "d7d5", "c1f4", "g8f6"], "e2e3")
    deviated = sum(o["repertoire"]["deviated"] for o in ranking(client).values())
    assert deviated == get(client, "/repertoire/deviations", color="white")["total"]
    with app.state.session_factory() as session:
        independent = session.scalar(text(
            "SELECT count(*) FROM (SELECT gp.game_id FROM game_positions gp"
            " JOIN repertoire_moves r ON r.epd = gp.epd AND r.color = 'white'"
            " WHERE gp.uci IS NOT NULL AND gp.uci != r.uci GROUP BY gp.game_id)"
        ))
    assert deviated == independent


def test_partida_com_indice_desatualizado_fica_fora_do_progresso_como_fica_fora_do_ranking(app, client):
    seed_london_games(app)
    stale = add_game(app, "1. d4 d5 2. Bf4 Nf6")  # segue Bf4, mas o índice dela é de uma versão antiga
    with app.state.session_factory.begin() as session:
        session.execute(text("UPDATE games SET index_version = index_version - 1 WHERE id = :id"), {"id": stale})
    mark(client, ["d2d4", "d7d5"], "c1f4")
    london = ranking(client)["London System"]
    assert london["games"] == 5  # a desatualizada não entra em `games`
    # sem o mesmo corte, `followed` contaria 3 e `followed + deviated + not_reached` passaria de `games`
    assert london["repertoire"] == {"marked_positions": 1, "followed": 2, "deviated": 2, "not_reached": 1}


def test_o_ranking_respeita_filtros_e_a_cor_da_marca(app, client):
    seed_london_games(app)
    add_game(app, "1. d4 d5 2. Nf3", color="black")  # a marca é das brancas: partida de pretas não conta
    mark(client, ["d2d4", "d7d5"], "c1f4")
    assert ranking(client)["London System"]["games"] == 5
    assert get(client, "/openings/ranking", color="black")["openings"][0]["repertoire"] is None  # sem marca de pretas
    still = ranking(client, time_class="blitz")
    assert still == {}  # nenhuma partida: nada a calcular, nada quebra


def test_o_progresso_custa_uma_consulta_sempre_e_duas_a_mais_quando_ha_marcas(app, client):
    from sqlalchemy import event

    seed_london_games(app)
    engine = app.state.session_factory.kw["bind"]

    def count_statements() -> int:
        statements: list[str] = []
        hook = lambda conn, cursor, statement, *rest: statements.append(statement)  # noqa: E731
        event.listen(engine, "before_cursor_execute", hook)
        try:
            get(client, "/openings/ranking", color="white")
        finally:
            event.remove(engine, "before_cursor_execute", hook)
        return len(statements)

    without = count_statements()  # sem marcas: só a checagem "há marcas nesta cor?"
    mark(client, ["d2d4", "d7d5"], "c1f4")
    with_marks = count_statements()
    assert with_marks - without == 2  # por partida e as posições marcadas distintas, de uma vez para todas as famílias
    from unittest import mock

    with mock.patch("app.api.openings.family_progress", return_value=None) as skipped:  # o ranking sem o progresso
        baseline = count_statements()
    assert skipped.called and without - baseline == 1 and with_marks - baseline == 3
