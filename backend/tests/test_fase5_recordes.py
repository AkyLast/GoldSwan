import threading
import time
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text

from tests.migracao_ciclo_support import contar_linhas, descer, esquema_de, revisao_atual, subir
from tests.puzzle_support import TODAY, MutableClock, build_app
from tests.test_migracao_0007 import seed_previous

REVISAO = "0013"
ANTERIOR = "0012"
INDICE = "ix_training_runs_username_mode"
COLUNAS = ("id", "username", "mode", "score", "finished_on", "created_at")
F5_TABELA = pytest.mark.xfail(strict=True, reason="F5: a tabela training_runs e a migração 0013 ainda não existem")
F5_ROTA = pytest.mark.xfail(strict=True, reason="F5: a rota POST /api/training/runs e journey.records ainda não existem")


def montar(tmp_path, **opcoes):
    app = build_app(tmp_path, clock=MutableClock(), **opcoes)
    return TestClient(app), app


def corrida(client, mode="storm", score=10, **extra):
    return client.post("/api/training/runs", json={"mode": mode, "score": score, **extra})


def registrar(client, mode, score):
    resposta = corrida(client, mode, score)
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def semear_outro_usuario(app, usuario, mode, score):
    with app.state.session_factory.begin() as session:
        session.execute(
            text("INSERT INTO training_runs (username, mode, score, finished_on, created_at) VALUES (:u, :m, :s, '2026-12-01', '2026-12-01 10:00:00')"),
            {"u": usuario, "m": mode, "s": score},
        )


def linhas(app):
    with app.state.session_factory() as session:
        return session.execute(text("SELECT username, mode, score, finished_on FROM training_runs ORDER BY id")).all()


@F5_TABELA
def test_migracao_0013_cria_a_tabela_e_o_indice_sem_perder_dados(tmp_path):
    _, engine = seed_previous(tmp_path)
    subir(engine, ANTERIOR)
    antes = contar_linhas(engine, ("games", "game_analyses", "moves"))
    subir(engine, REVISAO)
    assert revisao_atual(engine) == REVISAO
    tabela = esquema_de(engine)["training_runs"]
    assert set(tabela["colunas"]) == set(COLUNAS)
    assert tabela["pk"] == ("id",)
    assert all(not tabela["colunas"][nome][1] for nome in ("username", "mode", "score", "finished_on", "created_at"))
    assert (INDICE, ("username", "mode"), False) in tabela["indices"]
    assert contar_linhas(engine, ("games", "game_analyses", "moves")) == antes


@F5_TABELA
def test_migracao_0013_desce_apagando_a_tabela_e_sobe_de_novo_com_o_mesmo_esquema(tmp_path):
    _, engine = seed_previous(tmp_path)
    subir(engine, REVISAO)
    com_tabela = esquema_de(engine)
    with engine.begin() as conexao:
        conexao.execute(text("INSERT INTO training_runs (username, mode, score, finished_on, created_at) VALUES ('alice', 'storm', 7, '2026-12-01', '2026-12-01 10:00:00')"))
    descer(engine, ANTERIOR)
    assert "training_runs" not in esquema_de(engine)
    assert revisao_atual(engine) == ANTERIOR
    subir(engine, REVISAO)
    assert esquema_de(engine) == com_tabela
    assert contar_linhas(engine, ("training_runs",)) == {"training_runs": 0}


@F5_ROTA
def test_resposta_traz_modo_placar_melhor_e_recorde(tmp_path):
    client, _ = montar(tmp_path)
    with client:
        assert registrar(client, "storm", 12) == {"mode": "storm", "score": 12, "best": 12, "is_record": True}


@F5_ROTA
@pytest.mark.parametrize(
    "placares,esperado",
    [
        ([0], [(0, False)]),
        ([1], [(1, True)]),
        ([5, 5], [(5, True), (5, False)]),
        ([5, 6], [(5, True), (6, True)]),
        ([5, 4], [(5, True), (5, False)]),
        ([0, 0, 1, 0, 1, 2], [(0, False), (0, False), (1, True), (1, False), (1, False), (2, True)]),
        ([10000, 10000], [(10000, True), (10000, False)]),
    ],
)
def test_recorde_so_sobe_e_placar_igual_ou_menor_nao_e_recorde(tmp_path, placares, esperado):
    client, _ = montar(tmp_path)
    with client:
        obtido = [(corpo["best"], corpo["is_record"]) for corpo in (registrar(client, "streak", placar) for placar in placares)]
    assert obtido == esperado


@F5_ROTA
def test_modos_sao_independentes(tmp_path):
    client, _ = montar(tmp_path)
    with client:
        assert registrar(client, "storm", 30)["is_record"] is True
        assert registrar(client, "streak", 4) == {"mode": "streak", "score": 4, "best": 4, "is_record": True}
        assert registrar(client, "storm", 20) == {"mode": "storm", "score": 20, "best": 30, "is_record": False}
        assert registrar(client, "streak", 5)["best"] == 5


@F5_ROTA
def test_usuarios_sao_independentes_e_o_nome_e_gravado_em_minusculas(tmp_path):
    client, app = montar(tmp_path, username="Alice")
    with client:
        semear_outro_usuario(app, "bob", "storm", 900)
        assert registrar(client, "storm", 3) == {"mode": "storm", "score": 3, "best": 3, "is_record": True}
        assert client.get("/api/training/journey", params={"today": TODAY.isoformat()}).json()["records"] == {"storm": 3, "streak": None}
    assert [(usuario, modo, placar) for usuario, modo, placar, _ in linhas(app)] == [("bob", "storm", 900), ("alice", "storm", 3)]


@F5_ROTA
def test_corrida_grava_so_modo_placar_e_dia(tmp_path):
    client, app = montar(tmp_path)
    with client:
        assert corrida(client, "storm", 8, today=(TODAY + timedelta(days=1)).isoformat()).status_code == 200
        assert corrida(client, "streak", 2).status_code == 200
    gravadas = linhas(app)
    assert [(modo, placar) for _, modo, placar, _ in gravadas] == [("storm", 8), ("streak", 2)]
    assert str(gravadas[0][3]) == (TODAY + timedelta(days=1)).isoformat()


@F5_ROTA
@pytest.mark.parametrize("placar", [0, 1, 10000])
def test_placar_nos_limites_e_aceito(tmp_path, placar):
    client, _ = montar(tmp_path)
    with client:
        assert corrida(client, "storm", placar).status_code == 200


@F5_ROTA
@pytest.mark.parametrize(
    "corpo",
    [
        {"mode": "blitz", "score": 5},
        {"mode": "Storm", "score": 5},
        {"mode": None, "score": 5},
        {"score": 5},
        {"mode": "storm"},
        {"mode": "storm", "score": -1},
        {"mode": "storm", "score": 10001},
        {"mode": "storm", "score": True},
        {"mode": "storm", "score": 3.5},
        {"mode": "storm", "score": "5"},
        {"mode": "storm", "score": None},
        {"mode": "storm", "score": 5, "today": "ontem"},
        {"mode": "storm", "score": 5, "today": "2026-12-20"},
        {"mode": "storm", "score": 5, "today": "2026-12-01"},
    ],
)
def test_corpo_invalido_e_422_invalid_parameter_e_nada_e_gravado(tmp_path, corpo):
    client, app = montar(tmp_path)
    with client:
        resposta = client.post("/api/training/runs", json=corpo, params={})
    assert resposta.status_code == 422, resposta.text
    assert resposta.json()["error"]["code"] == "invalid_parameter"
    assert linhas(app) == []


@F5_ROTA
def test_today_a_um_dia_do_servidor_e_aceito(tmp_path):
    client, _ = montar(tmp_path)
    with client:
        assert corrida(client, "storm", 1, today=(TODAY - timedelta(days=1)).isoformat()).status_code == 200
        assert corrida(client, "storm", 1, today=(TODAY + timedelta(days=1)).isoformat()).status_code == 200


@F5_ROTA
def test_sem_usuario_configurado_e_409(tmp_path):
    client, _ = montar(tmp_path, username=None)
    with client:
        resposta = corrida(client)
    assert resposta.status_code == 409 and resposta.json()["error"]["code"] == "user_not_configured"


@F5_ROTA
def test_journey_records_e_nulo_sem_corrida_e_traz_o_maximo_de_cada_modo(tmp_path):
    client, app = montar(tmp_path)
    with client:
        assert client.get("/api/training/journey", params={"today": TODAY.isoformat()}).json()["records"] == {"storm": None, "streak": None}
        for modo, placar in [("storm", 4), ("storm", 9), ("storm", 6), ("streak", 0)]:
            registrar(client, modo, placar)
        semear_outro_usuario(app, "bob", "streak", 77)
        assert client.get("/api/training/journey", params={"today": TODAY.isoformat()}).json()["records"] == {"storm": 9, "streak": 0}


@F5_ROTA
def test_journey_so_acrescenta_records_e_mantem_os_campos_antigos(tmp_path):
    client, _ = montar(tmp_path)
    with client:
        corpo = client.get("/api/training/journey", params={"today": TODAY.isoformat()}).json()
    assert set(corpo) == {"level", "total", "nodes", "daily", "goal", "week_challenge", "records"}


@F5_ROTA
def test_so_post_e_aceito_na_rota_de_corridas(tmp_path):
    client, _ = montar(tmp_path)
    with client:
        assert client.post("/api/training/runs", json={"mode": "storm", "score": 1}).status_code == 200
        assert {client.get("/api/training/runs").status_code, client.put("/api/training/runs", json={}).status_code, client.delete("/api/training/runs").status_code} <= {404, 405}


def corrida_simultanea(tmp_path, ler_antes_e_depois_da_pausa=0.4, melhor_previo=None):
    client, app = montar(tmp_path)
    motor = app.state.session_factory.kw["bind"]
    barreira = threading.Barrier(2)
    leituras = []
    respostas = []

    def pausar(connection, cursor, statement, parameters, context, executemany):
        texto = " ".join(statement.split()).lower()
        if texto.startswith("select") and "from training_runs" in texto:
            leituras.append(threading.get_ident())
            time.sleep(ler_antes_e_depois_da_pausa)

    def enviar():
        barreira.wait(timeout=10)
        respostas.append(corrida(client, "storm", 50))

    with client:
        if melhor_previo is not None:
            semear_outro_usuario(app, "alice", "storm", melhor_previo)
        event.listen(motor, "before_cursor_execute", pausar)
        try:
            threads = [threading.Thread(target=enviar) for _ in range(2)]
            for item in threads:
                item.start()
            for item in threads:
                item.join(timeout=60)
        finally:
            event.remove(motor, "before_cursor_execute", pausar)
    return respostas, leituras, linhas(app)


@F5_ROTA
@pytest.mark.parametrize("melhor_previo", [None, 10])
def test_duas_corridas_de_mesmo_placar_simultaneas_dao_exatamente_um_recorde(tmp_path, melhor_previo):
    respostas, leituras, gravadas = corrida_simultanea(tmp_path, melhor_previo=melhor_previo)
    assert [resposta.status_code for resposta in respostas] == [200, 200]
    assert len(leituras) >= 2, "a pausa injetada não alcançou a leitura do melhor placar"
    assert sum(1 for resposta in respostas if resposta.json()["is_record"]) == 1
    assert {resposta.json()["best"] for resposta in respostas} == {50}
    assert sorted(placar for _, _, placar, _ in gravadas if placar == 50) == [50, 50]
