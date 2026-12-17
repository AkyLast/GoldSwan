import threading
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select, text

from app.db.models import PuzzleAttempt
from app.main import create_app
from app.config import Settings
from tests.migracao_ciclo_support import contar_linhas, descer, esquema_de, revisao_atual, subir
from tests.puzzle_support import TODAY, make_puzzle, seed_game
from tests.test_migracao_0007 import seed_previous
from tests.test_treino import CURRENT, add, attempt, make_client

REVISAO = "0011"
ANTERIOR = "0010"
COLUNAS = ("duration_ms", "threat_ignored")
LIMITE = 3_600_000
CERTO = "g7g6"
ERRADO = "g8f6"
F4A_COLUNA = pytest.mark.xfail(strict=True, reason="F4a: a coluna duration_ms e a migração 0011 ainda não existem")
F4A_ROTA = pytest.mark.xfail(strict=True, reason="F4a: AttemptRequest ainda não aceita duration_ms e training/stats não traz avg_*")
DOCS = Path(__file__).resolve().parents[2] / "docs" / "API.md"


def gravar(app, puzzle_id, result, duracao, dia=TODAY, counted=True, minuto=0):
    with app.state.session_factory.begin() as session:
        session.add(PuzzleAttempt(
            puzzle_id=puzzle_id, attempted_at=datetime.combine(dia, datetime.min.time()) + timedelta(minutes=minuto),
            attempted_on=dia, move_uci=None if result == "gave_up" else ERRADO, result=result, counted=counted,
            duration_ms=duracao,
        ))


def estatisticas(client, **consulta):
    resposta = client.get("/api/training/stats", params={"today": TODAY.isoformat(), **consulta})
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def medias(corpo):
    return corpo["avg_duration_ms"], corpo["avg_correct_ms"], corpo["avg_wrong_ms"]


def cenario(tmp_path, quantos=1):
    client, app, game_id, clock = make_client(tmp_path)
    ids = add(app, game_id, quantos)
    return client, app, ids, clock


@F4A_COLUNA
def test_migracao_0011_acrescenta_as_duas_colunas_nulas_e_preserva_as_tentativas(tmp_path):
    _, engine = seed_previous(tmp_path)
    subir(engine, ANTERIOR)
    with engine.begin() as conexao:
        conexao.execute(text("INSERT INTO puzzles (id, kind, status, fen, epd, color, phase, theme, loss, solution_uci, line_uci, generation, generated_at) VALUES (1, 'own_mistake', 'ready', 'f', 'e', 'black', 'opening', 'mate', 1.0, 'g7g6', 'g7g6', 'g', '2026-12-02 00:00:00')"))
        conexao.execute(text("INSERT INTO puzzle_attempts (puzzle_id, attempted_at, attempted_on, move_uci, result, counted) VALUES (1, '2026-12-08 10:00:00', '2026-12-08', 'g7g6', 'correct', 1)"))
    antes = contar_linhas(engine, ("puzzles", "puzzle_attempts"))
    subir(engine, REVISAO)
    assert revisao_atual(engine) == REVISAO
    with engine.connect() as conexao:
        colunas = {linha[1]: (linha[2], linha[3]) for linha in conexao.execute(text("PRAGMA table_info(puzzle_attempts)"))}
        linha = conexao.execute(text("SELECT result, counted, duration_ms, threat_ignored FROM puzzle_attempts")).one()
    assert {nome: colunas[nome][0] for nome in COLUNAS} == {"duration_ms": "INTEGER", "threat_ignored": "BOOLEAN"}
    assert all(colunas[nome][1] == 0 for nome in COLUNAS)
    assert tuple(linha) == ("correct", 1, None, None)
    assert contar_linhas(engine, ("puzzles", "puzzle_attempts")) == antes


@F4A_COLUNA
def test_migracao_0011_desce_removendo_so_as_duas_colunas_e_sobe_de_novo(tmp_path):
    _, engine = seed_previous(tmp_path)
    subir(engine, REVISAO)
    com_colunas = esquema_de(engine)
    descer(engine, ANTERIOR)
    colunas = set(esquema_de(engine)["puzzle_attempts"]["colunas"])
    assert not set(COLUNAS) & colunas
    assert {"id", "puzzle_id", "attempted_at", "attempted_on", "move_uci", "result", "counted"} <= colunas
    subir(engine, REVISAO)
    assert esquema_de(engine) == com_colunas


@F4A_COLUNA
def test_o_app_sobe_um_banco_da_anterior_e_as_tentativas_antigas_ficam_nulas(tmp_path):
    _, engine = seed_previous(tmp_path)
    subir(engine, ANTERIOR)
    create_app(Settings(username="alice", database_url=str(engine.url)))
    assert set(COLUNAS) <= set(esquema_de(engine)["puzzle_attempts"]["colunas"])


@F4A_ROTA
@pytest.mark.parametrize("duracao", [-1, LIMITE + 1, True, False, 1.5, "9", [], {}, 10**12])
def test_duration_ms_fora_da_faixa_ou_de_outro_tipo_e_422(tmp_path, duracao):
    client, _, ids, _ = cenario(tmp_path)
    with client:
        resposta = attempt(client, ids[0], move=CERTO, duration_ms=duracao)
    assert resposta.status_code == 422, resposta.text
    assert resposta.json()["error"]["code"] == "invalid_parameter"


@F4A_ROTA
@pytest.mark.parametrize("duracao", [0, 1, 9_000, LIMITE, None])
def test_duration_ms_nos_limites_e_nulo_sao_aceitos_e_gravados(tmp_path, duracao):
    client, app, ids, _ = cenario(tmp_path)
    with client:
        resposta = attempt(client, ids[0], move=CERTO, duration_ms=duracao)
        assert resposta.status_code == 200, resposta.text
    with app.state.session_factory() as session:
        assert session.scalar(select(PuzzleAttempt.duration_ms)) == duracao


@F4A_ROTA
def test_duration_ms_vale_tambem_ao_ver_a_solucao(tmp_path):
    client, app, ids, _ = cenario(tmp_path, 2)
    with client:
        assert attempt(client, ids[0], give_up=True, duration_ms=LIMITE + 1).status_code == 422
        assert attempt(client, ids[1], give_up=True, duration_ms=4_000).status_code == 200
    with app.state.session_factory() as session:
        assert session.execute(select(PuzzleAttempt.result, PuzzleAttempt.duration_ms)).all() == [("gave_up", 4_000)]


@F4A_ROTA
def test_resposta_da_tentativa_nao_ganha_campo_com_a_duracao(tmp_path):
    client, app, ids, _ = cenario(tmp_path, 2)
    with client:
        sem = attempt(client, ids[0], move=CERTO).json()
        com = attempt(client, ids[1], move=CERTO, duration_ms=5_000).json()
    assert set(sem) == set(com)
    assert "duration_ms" not in com
    with app.state.session_factory() as session:
        assert session.scalar(select(PuzzleAttempt.duration_ms).where(PuzzleAttempt.puzzle_id == ids[1])) == 5_000


@F4A_ROTA
def test_erro_depois_de_pedir_dica_grava_wrong_com_a_duracao_e_entra_na_media_de_erros(tmp_path):
    client, app, ids, _ = cenario(tmp_path)
    with client:
        assert attempt(client, ids[0], move=ERRADO, hinted=True, duration_ms=7_000).status_code == 200
        corpo = estatisticas(client)
    with app.state.session_factory() as session:
        assert session.execute(select(PuzzleAttempt.result, PuzzleAttempt.duration_ms)).all() == [("wrong", 7_000)]
    assert medias(corpo) == (7_000, None, 7_000)


@F4A_ROTA
def test_sem_nenhuma_duracao_as_tres_medias_sao_nulas(tmp_path):
    client, app, ids, _ = cenario(tmp_path)
    with client:
        assert medias(estatisticas(client)) == (None, None, None)
        gravar(app, ids[0], "correct", None)
        gravar(app, ids[0], "wrong", None, minuto=1)
        assert medias(estatisticas(client)) == (None, None, None)


@F4A_ROTA
def test_medias_separam_acertos_e_erros_e_a_geral_junta_os_dois(tmp_path):
    client, app, ids, _ = cenario(tmp_path, 4)
    with client:
        for puzzle, resultado, duracao in zip(ids, ["correct", "correct", "wrong", "wrong"], [10_000, 20_000, 4_000, 8_000], strict=True):
            gravar(app, puzzle, resultado, duracao)
        assert medias(estatisticas(client)) == (10_500, 15_000, 6_000)


@F4A_ROTA
def test_so_correct_e_wrong_contadas_da_janela_e_com_duracao_entram(tmp_path):
    client, app, ids, _ = cenario(tmp_path, 8)
    com_data = lambda dias: TODAY - timedelta(days=dias)
    with client:
        gravar(app, ids[0], "correct", 10_000)
        gravar(app, ids[1], "wrong", 30_000)
        gravar(app, ids[2], "gave_up", 99_000)
        gravar(app, ids[3], "hinted", 99_000)
        gravar(app, ids[4], "correct", 99_000, counted=False)
        gravar(app, ids[5], "wrong", 99_000, dia=com_data(40))
        gravar(app, ids[6], "wrong", None)
        assert medias(estatisticas(client, days=30)) == (20_000, 10_000, 30_000)
        assert medias(estatisticas(client, days=90))[2] == round((30_000 + 99_000) / 2)


@F4A_ROTA
@pytest.mark.parametrize(
    "duracoes,esperado",
    [([0, 1], 1), ([2, 3], 3), ([3, 4], 4), ([1, 2, 2], 2), ([10, 11], 11), ([1, 1, 2], 1), ([5], 5), ([0], 0), ([LIMITE, LIMITE], LIMITE)],
)
def test_media_arredonda_ao_inteiro_mais_proximo_com_metade_para_cima(tmp_path, duracoes, esperado):
    client, app, ids, _ = cenario(tmp_path, len(duracoes))
    with client:
        for puzzle, duracao in zip(ids, duracoes, strict=True):
            gravar(app, puzzle, "wrong", duracao)
        corpo = estatisticas(client)
    assert corpo["avg_wrong_ms"] == esperado
    assert corpo["avg_duration_ms"] == esperado
    assert corpo["avg_correct_ms"] is None


@F4A_ROTA
def test_medias_so_olham_o_proprio_usuario_e_mantem_puzzle_descartado_no_historico(tmp_path):
    client, app, ids, _ = cenario(tmp_path, 2)
    outra = seed_game(app, ["e2e4", "e7e5"], uuid="o", username="bob", puzzle_version=CURRENT)
    with app.state.session_factory.begin() as session:
        alheio = make_puzzle(session, outra, ply=21).id
        session.execute(text("UPDATE puzzles SET status = 'discarded', discard_reason = 'manual' WHERE id = :id"), {"id": ids[1]})
    with client:
        gravar(app, ids[0], "correct", 6_000)
        gravar(app, ids[1], "correct", 10_000)
        gravar(app, alheio, "correct", 90_000)
        assert medias(estatisticas(client)) == (8_000, 8_000, None)


@F4A_ROTA
def test_duas_tentativas_simultaneas_gravam_uma_contada_e_cada_uma_com_a_sua_duracao(tmp_path):
    client, app, ids, _ = cenario(tmp_path)
    barreira = threading.Barrier(2)
    respostas = []

    def enviar(duracao):
        barreira.wait()
        respostas.append(attempt(client, ids[0], move=CERTO, duration_ms=duracao))

    with client:
        threads = [threading.Thread(target=enviar, args=(duracao,)) for duracao in (3_000, 4_000)]
        for item in threads:
            item.start()
        for item in threads:
            item.join()
    assert [resposta.status_code for resposta in respostas] == [200, 200]
    with app.state.session_factory() as session:
        linhas = session.execute(select(PuzzleAttempt.counted, PuzzleAttempt.duration_ms)).all()
    assert sorted(linhas) == [(False, 3_000), (True, 4_000)] or sorted(linhas) == [(False, 4_000), (True, 3_000)]
    assert sum(1 for contada, _ in linhas if contada) == 1


@F4A_ROTA
def test_contrato_documentado_e_declarado_para_duracao_e_medias(tmp_path):
    client, _, _, _ = cenario(tmp_path)
    with client:
        esquemas = client.get("/openapi.json").json()["components"]["schemas"]
    corpo = esquemas["AttemptRequest"]["properties"]["duration_ms"]
    assert any(item.get("type") == "integer" for item in corpo.get("anyOf", [corpo]))
    for campo in ("avg_duration_ms", "avg_correct_ms", "avg_wrong_ms"):
        tipos = {item.get("type") for item in esquemas["TrainingStats"]["properties"][campo]["anyOf"]}
        assert tipos == {"integer", "null"}, campo
    texto = DOCS.read_text(encoding="utf-8")
    assert all(nome in texto for nome in ("duration_ms", "avg_duration_ms", "avg_correct_ms", "avg_wrong_ms"))


@F4A_ROTA
def test_mediana_com_quantidade_par_de_acertos_e_a_media_dos_dois_do_meio(tmp_path):
    client, app, ids, _ = cenario(tmp_path, 8)
    with client:
        for puzzle, duracao in zip(ids, [10_000, 20_000, 30_000, 40_000, 50_000, 60_000], strict=False):
            gravar(app, puzzle, "correct", duracao)
        gravar(app, ids[6], "wrong", 17_499)
        gravar(app, ids[7], "wrong", 17_500)
        motivos = {item["reason"]: item["count"] for item in estatisticas(client)["error_reasons"]}
    assert motivos["too_fast"] == 1
