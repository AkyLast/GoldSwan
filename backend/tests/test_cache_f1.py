from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

import chess
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.models import (
    ArchiveMonth, Base, Game, GameAnalysis, LichessImport, LichessPuzzle, Move, PuzzleAttempt, SyncInfo, Tip,
    TrainingProgress, TrainingRun,
)
from app.services import diagnostico
from app.services.avaliacoes import NewLine
from app.services.classificador import Evaluation
from tests.dicas_support import add_game
from tests.puzzle_support import TODAY, MutableClock, build_app, make_puzzle, seed_game
from tests.test_regras_diagnostico import HANGING_PGN, PERDAS, semear_pendurada
from tests.test_treino import CURRENT

TABELAS_QUE_FICAM = {tabela.name for tabela in Base.metadata.sorted_tables} - {"position_evals"}


def contagens(app):
    with app.state.session_factory() as session:
        return {
            tabela.name: session.scalar(select(func.count()).select_from(tabela))
            for tabela in Base.metadata.sorted_tables
        }


def popular_todas_as_tabelas(app, client):
    partida = add_game(app, HANGING_PGN, losses=PERDAS)
    jogo = seed_game(app, ["e2e4", "e7e5"], uuid="treino", color="black", puzzle_version=CURRENT)
    with app.state.session_factory.begin() as session:
        puzzle = make_puzzle(session, jogo, ply=10)
        session.add(TrainingProgress(
            puzzle_id=puzzle.id, box=2, due_on=date(2026, 12, 3), attempts=1, hits=1,
            first_seen_on=date(2026, 12, 2), last_counted_on=date(2026, 12, 2), updated_at=datetime(2026, 12, 2),
        ))
        session.add(PuzzleAttempt(
            puzzle_id=puzzle.id, attempted_at=datetime(2026, 12, 2), attempted_on=date(2026, 12, 2),
            move_uci="g7g6", result="correct", counted=True,
        ))
        session.add(Tip(
            username="alice", batch=1, position=1, created_at=datetime(2026, 12, 9), provider="anthropic", model="m",
            prompt_version=1, summary_hash="a" * 64, time_class=None, title="t", explanation="e", priority="high",
            source_keys="[]", source_json="[]", action_json=None,
        ))
        session.add(ArchiveMonth(username="alice", month="2026-12", complete=False, fetched_at=datetime(2026, 12, 9)))
        session.add(SyncInfo(username="alice", last_success_at=datetime(2026, 12, 9)))
        session.add(LichessPuzzle(
            lichess_id="a", fen=chess.STARTING_FEN, moves="e2e4 e7e5", rating=1200, popularity=95, nb_plays=5000,
            tags="fork", opening=None, catalog_theme="fork",
        ))
        session.add(TrainingRun(username="alice", mode="storm", score=3, finished_on=date(2026, 12, 2), created_at=datetime(2026, 12, 2)))
        session.add(LichessImport(imported_at=datetime(2026, 12, 9), source_sha256="0" * 64, puzzles=1, params="{}"))
    assert client.put("/api/repertoire", json={"color": "white", "line": [], "move": "e2e4"}).status_code == 200
    for lance in ("e2e4", "d2d4", "g1f3"):
        tabuleiro = chess.Board()
        app.state.eval_cache.store(tabuleiro.epd(), "Falso", 10, [NewLine(Evaluation(cp=10), [chess.Move.from_uci(lance)])])
    return partida


def test_limpar_cache_com_todas_as_outras_tabelas_cheias_so_apaga_as_avaliacoes(tmp_path):
    app = build_app(tmp_path, clock=MutableClock())
    with TestClient(app) as client:
        popular_todas_as_tabelas(app, client)
        antes = contagens(app)
        resposta = client.delete("/api/engine/cache")
        depois = contagens(app)
        analise = client.get("/api/stats/diagnosis").json()
        estado = client.get("/api/engine/status").json()["cache"]
    assert all(antes[nome] >= 1 for nome in antes), antes
    assert resposta.status_code == 200 and resposta.json() == {"removed": 1}
    assert depois == antes | {"position_evals": 0}
    assert {nome for nome in depois if depois[nome] == antes[nome]} == TABELAS_QUE_FICAM
    assert analise["based_on"]["analyzed"] >= 1
    assert (estado["rows"], estado["hits"], estado["misses"]) == (0, 0, 0)


def test_limpar_cache_vazio_e_repetido_devolve_zero_e_nao_falha(tmp_path):
    app = build_app(tmp_path)
    with TestClient(app) as client:
        respostas = [client.delete("/api/engine/cache") for _ in range(3)]
    assert [r.status_code for r in respostas] == [200, 200, 200]
    assert [r.json() for r in respostas] == [{"removed": 0}] * 3


def test_limpar_cache_so_aceita_delete_e_recusa_host_de_fora(tmp_path):
    app = build_app(tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/engine/cache").status_code == 405
        assert client.post("/api/engine/cache").status_code == 405
        assert client.delete("/api/engine/cache", headers={"Host": "evil.example"}).status_code == 403


def test_limpar_cache_mantem_o_contador_certo_para_novas_gravacoes(tmp_path):
    app = build_app(tmp_path)
    cache = app.state.eval_cache
    linha = NewLine(Evaluation(cp=10), [chess.Move.from_uci("e2e4")])
    with TestClient(app) as client:
        cache.store(chess.Board().epd(), "Falso", 10, [linha])
        client.delete("/api/engine/cache")
        cache.store(chess.Board().epd(), "Falso", 10, [linha, linha])
        assert cache.rows_snapshot() == cache.count() == 2
        assert client.delete("/api/engine/cache").json() == {"removed": 2}


@pytest.fixture
def construcoes(monkeypatch):
    chamadas = []
    original = diagnostico.build_diagnosis

    def contar(session, filters, size, date_from, date_to):
        chamadas.append((filters.time_class, size, date_from, date_to))
        return original(session, filters, size, date_from, date_to)

    monkeypatch.setattr(diagnostico, "build_diagnosis", contar)
    return chamadas


def assentar(app):
    app.state.class_count_manager.wait(timeout=60)
    app.state.index_manager.wait(timeout=60)
    app.state.puzzle_manager.wait(timeout=60)


def diagnostico_da_rota(client, **consulta):
    resposta = client.get("/api/stats/diagnosis", params={"today": TODAY.isoformat(), **consulta})
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def mudar_analise(app, **valores):
    with app.state.session_factory.begin() as session:
        analise = session.scalars(select(GameAnalysis).order_by(GameAnalysis.game_id.desc())).first()
        for nome, valor in valores.items():
            setattr(analise, nome, valor)


def test_diagnostico_repetido_nao_refaz_a_conta(tmp_path, construcoes):
    app = build_app(tmp_path, clock=MutableClock())
    semear_pendurada(app, 3)
    with TestClient(app) as client:
        assentar(app)
        primeiro = diagnostico_da_rota(client)
        segundo = diagnostico_da_rota(client)
    assert primeiro == segundo and len(construcoes) == 1


@pytest.mark.parametrize(
    "mudanca",
    [
        "partida_analisada_nova", "partida_sem_analise_nova", "reanalise", "classe_mudou", "precisao_recontada",
        "perda_regravada", "partida_apagada", "analise_falhou", "versao_da_analise",
    ],
)
def test_diagnostico_e_refeito_quando_algo_que_ele_le_muda(tmp_path, construcoes, mudanca):
    app = build_app(tmp_path, clock=MutableClock())
    semear_pendurada(app, 3)
    with TestClient(app) as client:
        assentar(app)
        diagnostico_da_rota(client)
        assert len(construcoes) == 1
        if mudanca == "partida_analisada_nova":
            semear_pendurada(app, 1, comeco=20)
        elif mudanca == "partida_sem_analise_nova":
            add_game(app, "1. e4 e5", analysis=None, end_time=datetime(2026, 12, 1, 13))
        elif mudanca == "reanalise":
            mudar_analise(app, analyzed_at=datetime(2026, 12, 12))
        elif mudanca == "classe_mudou":
            mudar_analise(app, accuracy_key="outra")
        elif mudanca == "precisao_recontada":
            mudar_analise(app, accuracy_user=55.5)
        elif mudanca == "perda_regravada":
            with app.state.session_factory.begin() as session:
                lance = session.scalars(select(Move).order_by(Move.id)).first()
                lance.win_chance_loss = lance.win_chance_loss + 3.5
        elif mudanca == "partida_apagada":
            with app.state.session_factory.begin() as session:
                session.delete(session.scalars(select(Game).order_by(Game.id.desc())).first())
        elif mudanca == "analise_falhou":
            mudar_analise(app, status="failed")
        else:
            mudar_analise(app, analysis_version=2)
        diagnostico_da_rota(client)
    assert len(construcoes) == 2


def test_diagnostico_com_dado_novo_reflete_na_resposta_e_nao_serve_resposta_velha(tmp_path):
    app = build_app(tmp_path, clock=MutableClock())
    semear_pendurada(app, 1)
    with TestClient(app) as client:
        assentar(app)
        antes = diagnostico_da_rota(client)
        semear_pendurada(app, 1, comeco=3)
        depois = diagnostico_da_rota(client)
    assert antes["based_on"]["analyzed"] == 1 and depois["based_on"]["analyzed"] == 2
    assert depois["items"][0]["occurrences"] == 2


def test_pratica_muda_sem_refazer_o_diagnostico(tmp_path, construcoes):
    app = build_app(tmp_path, clock=MutableClock())
    semear_pendurada(app, 1)
    jogo = seed_game(app, ["e2e4", "e7e5"], uuid="treino", color="black", puzzle_version=CURRENT)
    with app.state.session_factory.begin() as session:
        puzzle = make_puzzle(session, jogo, ply=10, theme="hanging").id
    with TestClient(app) as client:
        assentar(app)
        antes = diagnostico_da_rota(client)["items"][0]["practice"]["done"]
        resposta = client.post(f"/api/puzzles/{puzzle}/attempts", json={"move": "g7g6", "today": TODAY.isoformat()})
        assert resposta.status_code == 200
        depois = diagnostico_da_rota(client)["items"][0]["practice"]["done"]
    assert (antes, depois) == (0, 1) and len(construcoes) == 1


def test_chaves_diferentes_nao_se_misturam(tmp_path, construcoes):
    app = build_app(tmp_path, clock=MutableClock())
    semear_pendurada(app, 6)
    with TestClient(app) as client:
        assentar(app)
        a = diagnostico_da_rota(client, games=5)
        b = diagnostico_da_rota(client, games=6)
        c = diagnostico_da_rota(client, games=5, time_class="rapid")
        d = diagnostico_da_rota(client, games=5, time_class="blitz")
        e = diagnostico_da_rota(client, **{"from": "2026-11-28"})
        diagnostico_da_rota(client, games=5)
        diagnostico_da_rota(client, **{"from": "2026-11-28"})
    assert (a["based_on"]["analyzed"], b["based_on"]["analyzed"], c["based_on"]["analyzed"]) == (5, 6, 5)
    assert d["based_on"]["analyzed"] == 0 and e["based_on"]["analyzed"] == 4
    assert len(construcoes) == 5


def test_cache_do_diagnostico_guarda_no_maximo_oito_entradas_e_descarta_a_mais_antiga(tmp_path, construcoes):
    app = build_app(tmp_path, clock=MutableClock())
    semear_pendurada(app, 5)
    tamanhos = list(range(5, 15))
    with TestClient(app) as client:
        assentar(app)
        for tamanho in tamanhos:
            diagnostico_da_rota(client, games=tamanho)
        assert len(construcoes) == 10
        diagnostico_da_rota(client, games=14)
        assert len(construcoes) == 10
        diagnostico_da_rota(client, games=5)
        assert len(construcoes) == 11
    assert len(app.state.diagnosis_cache._entries) == diagnostico.DiagnosisCache.MAX_ENTRIES


def test_temas_do_treino_reaproveitam_o_diagnostico_das_vinte_ultimas(tmp_path, construcoes):
    app = build_app(tmp_path, clock=MutableClock())
    semear_pendurada(app, 2)
    with TestClient(app) as client:
        assentar(app)
        diagnostico_da_rota(client)
        temas = client.get("/api/training/themes").json()
    assert len(construcoes) == 1 and temas["recent_games"] == 20


def test_diagnostico_de_um_usuario_nunca_mostra_partida_de_outro(tmp_path):
    app = build_app(tmp_path, clock=MutableClock())
    semear_pendurada(app, 2)
    semear_pendurada(app, 3, comeco=10, username="bob")
    with TestClient(app) as client:
        assentar(app)
        alice = diagnostico_da_rota(client)
        semear_pendurada(app, 1, comeco=30, username="bob")
        de_novo = diagnostico_da_rota(client)
    assert alice == de_novo and alice["based_on"]["analyzed"] == 2


def test_duas_threads_pedindo_o_mesmo_diagnostico_recebem_o_mesmo_resultado(tmp_path):
    app = build_app(tmp_path, clock=MutableClock())
    semear_pendurada(app, 4)
    with TestClient(app) as client:
        assentar(app)
        with ThreadPoolExecutor(4) as pool:
            corpos = list(pool.map(lambda _: diagnostico_da_rota(client), range(8)))
    assert all(corpo == corpos[0] for corpo in corpos)


def test_horario_nao_entra_na_chave(tmp_path, construcoes):
    relogio = MutableClock()
    app = build_app(tmp_path, clock=relogio)
    semear_pendurada(app, 2)
    with TestClient(app) as client:
        assentar(app)
        diagnostico_da_rota(client)
        relogio.now += timedelta(hours=3)
        diagnostico_da_rota(client)
    assert len(construcoes) == 1
