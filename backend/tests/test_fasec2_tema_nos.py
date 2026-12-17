import pytest
from sqlalchemy import event, select

from app.db.models import Puzzle
from tests.puzzle_support import TODAY
from tests.test_treino import add, attempt, make_client

CERTO = "g7g6"
FC2 = pytest.mark.xfail(strict=True, reason="FC2: JourneyNode ainda não tem o campo theme")
CONSULTAS_ANTES = 4
TEMAS = {"mate", "fork", "skewer", "pin", "hanging", "other"}


def jornada(client):
    resposta = client.get("/api/training/journey", params={"today": TODAY.isoformat()})
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def temas_do_banco(app):
    with app.state.session_factory() as session:
        return dict(session.execute(select(Puzzle.id, Puzzle.theme)).all())


def cenario_com_todos_os_estados(tmp_path):
    client, app, game_id, clock = make_client(tmp_path)
    resolvido = add(app, game_id, 1, start_ply=10, theme="mate")[0]
    add(app, game_id, 6, start_ply=20, theme="fork", phase="middlegame")
    with client:
        attempt(client, resolvido, move=CERTO)
    return client, app, resolvido, clock


@FC2
def test_todo_no_traz_theme_e_o_atual_traz_null(tmp_path):
    client, app, _, _ = cenario_com_todos_os_estados(tmp_path)
    with client:
        corpo = jornada(client)
    assert all("theme" in no for no in corpo["nodes"])
    assert [no["theme"] for no in corpo["nodes"] if no["state"] == "current"] == [None]
    assert all(no["theme"] in TEMAS for no in corpo["nodes"] if no["state"] != "current")


@FC2
def test_tema_dos_nos_feito_aberto_e_trancado_e_o_do_puzzle(tmp_path):
    client, app, resolvido, _ = cenario_com_todos_os_estados(tmp_path)
    with client:
        corpo = jornada(client)
    banco = temas_do_banco(app)
    estados = [no["state"] for no in corpo["nodes"]]
    assert estados == ["done", "current"] + ["open"] * 4 + ["locked"]
    for no in corpo["nodes"]:
        esperado = None if no["state"] == "current" else banco[no["puzzle_id"]]
        assert no["theme"] == esperado, no
    assert corpo["nodes"][0]["theme"] == "mate" and corpo["nodes"][0]["puzzle_id"] == resolvido
    assert corpo["nodes"][-1]["theme"] == "fork"


@FC2
def test_tema_do_atual_nao_aparece_em_nenhum_lugar_do_no(tmp_path):
    client, app, _, _ = cenario_com_todos_os_estados(tmp_path)
    with client:
        atual = next(no for no in jornada(client)["nodes"] if no["state"] == "current")
    assert atual["theme"] is None
    assert set(atual) == {"position", "puzzle_id", "state", "theme"}


@FC2
def test_tema_so_acrescenta_o_campo_e_mantem_os_antigos(tmp_path):
    client, app, _, _ = cenario_com_todos_os_estados(tmp_path)
    with client:
        corpo = jornada(client)
    assert set(corpo) - {"records"} == {"level", "total", "nodes", "daily", "goal", "week_challenge"}
    assert all(set(no) == {"position", "puzzle_id", "state", "theme"} for no in corpo["nodes"])
    assert [no["position"] for no in corpo["nodes"]] == list(range(1, len(corpo["nodes"]) + 1))


def test_jornada_sem_puzzle_continua_sem_no(tmp_path):
    client, _, _, _ = make_client(tmp_path)
    with client:
        corpo = jornada(client)
    assert corpo["nodes"] == [] and corpo["total"] == 0


def contar_consultas(client, app):
    consultas = []
    motor = app.state.session_factory.kw["bind"]

    def registrar(connection, cursor, statement, parameters, context, executemany):
        consultas.append(" ".join(statement.split()))

    event.listen(motor, "before_cursor_execute", registrar)
    try:
        corpo = jornada(client)
    finally:
        event.remove(motor, "before_cursor_execute", registrar)
    return corpo, consultas


@FC2
def test_tema_vem_do_dado_ja_carregado_sem_consulta_nova(tmp_path):
    client, app, _, _ = cenario_com_todos_os_estados(tmp_path)
    with client:
        jornada(client)
        corpo, consultas = contar_consultas(client, app)
    assert all("theme" in no for no in corpo["nodes"])
    assert len([item for item in consultas if "training_runs" not in item]) == CONSULTAS_ANTES
