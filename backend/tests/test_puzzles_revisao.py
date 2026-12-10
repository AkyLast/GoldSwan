"""Etapa 5, rodada de revisão: confirmação do lance único, corridas, desligamento, partidas puladas e afins."""

import threading
from datetime import datetime, timedelta

import chess
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from app.db.models import GameAnalysis, Puzzle, PuzzleAttempt, TrainingProgress
from app.services.puzzles import PuzzleParams, judge
from app.services.stockfish import EngineCrashed
from tests.puzzle_support import (
    MATE_FEN, MATE_LINE, FakeLineEngine, MutableClock, TODAY, build_app, line, make_puzzle, seed_game,
)
from tests.test_puzzles_geracao import SCHOLAR, UNIQUE, puzzles, run, version_of

CURRENT = PuzzleParams().version
# A posição do puzzle #47 do QA: g1g2 parece único em MultiPV 2 prof. 14, mas g1f2 é igualmente bom (prof. 18).
FEN47 = "r6k/4N1pp/p4p2/P4N1P/1p2R3/8/2P4P/1Rbr2K1 w - - 0 1"


def plant(app, game_id: int, fen: str, best_uci: str, ply: int = 1) -> chess.Move:
    """Troca a posição de um lance semeado por `fen` (o lance jogado é qualquer legal que não é o melhor)."""
    board = chess.Board(fen)
    played = next(m for m in board.legal_moves if m.uci() != best_uci)
    with app.state.session_factory.begin() as session:
        session.execute(
            text("UPDATE moves SET fen_before=:f, uci=:u, san=:s, best_uci=:b, color=:c, phase='middlegame' WHERE game_id=:g AND ply=:p"),
            {"f": fen, "u": played.uci(), "s": board.san(played), "b": best_uci,
             "c": "white" if board.turn else "black", "g": game_id, "p": ply},
        )
    return played


def planted_app(tmp_path, engine, fen=FEN47, best="g1g2", **settings):
    app = build_app(tmp_path, puzzle_engine=engine, **settings)
    game_id = seed_game(app, SCHOLAR, color="white", losses={1: 40.0}, best={1: "d2d4"})
    plant(app, game_id, fen, best)
    return app, game_id


# ================================================================ 1. confirmação do lance único


def test_caso_47_passa_no_filtro_rapido_mas_cai_na_confirmacao(tmp_path):
    engine = FakeLineEngine(
        {FEN47: [line("g1g2", cp=436), line("g1f2", cp=210)]},  # MultiPV 2 prof. 14: margem ~15
        deep_by_fen={FEN47: (line("g1g2", cp=410), line("g1f2", cp=433))},  # prof. 18: g1f2 é tão bom quanto
    )
    app, _ = planted_app(tmp_path, engine)
    run(app)
    (puzzle,) = puzzles(app)
    assert (puzzle.status, puzzle.discard_reason) == ("discarded", "not_unique_deep")
    assert (puzzle.depth, puzzle.eval_best_cp, puzzle.eval_second_cp) == (18, 410, 433)  # do passo que decidiu
    # A confirmação são duas buscas na profundidade 18: o melhor sozinho e TODAS as outras jogadas.
    (best_call, others_call) = engine.deep_calls
    assert best_call == (FEN47, ["g1g2"], 18)
    legal = {m.uci() for m in chess.Board(FEN47).legal_moves}
    assert set(others_call[1]) == legal - {"g1g2"} and others_call[2] == 18


def test_confirmacao_que_sustenta_a_margem_vira_puzzle_com_dados_da_confirmacao(tmp_path):
    engine = FakeLineEngine(
        {FEN47: [line("g1g2", cp=436), line("g1f2", cp=210)]},
        deep_by_fen={FEN47: (line("g1g2", cp=400, rest="b1b4"), line("g1f2", cp=-100))},
    )
    app, game_id = planted_app(tmp_path, engine)
    run(app)
    (puzzle,) = puzzles(app)
    assert (puzzle.status, puzzle.solution_uci, puzzle.depth) == ("ready", "g1g2", 18)
    assert (puzzle.eval_best_cp, puzzle.eval_second_cp) == (400, -100)
    assert puzzle.line_uci == "g1g2 b1b4"  # a linha também é a da confirmação
    assert version_of(app, game_id) == "1:mistake=10:3:10:14:18"


def test_filtro_rapido_que_reprova_nao_gasta_a_confirmacao(tmp_path):
    engine = FakeLineEngine({FEN47: [line("g1g2", cp=100), line("g1f2", cp=95)]})
    app, _ = planted_app(tmp_path, engine)
    run(app)
    assert puzzles(app)[0].discard_reason == "not_unique" and engine.deep_calls == []


def test_profundidade_de_confirmacao_vem_da_configuracao(tmp_path):
    engine = FakeLineEngine({FEN47: [line("g1g2", cp=436), line("g1f2", cp=-50)]})
    app, _ = planted_app(tmp_path, engine, puzzle_depth=12, puzzle_verify_depth=22)
    run(app)
    assert {call[2] for call in engine.deep_calls} == {22} and puzzles(app)[0].depth == 22


def test_mudar_a_profundidade_de_confirmacao_refaz_os_puzzles(tmp_path):
    engine = FakeLineEngine({FEN47: [line("g1g2", cp=436), line("g1f2", cp=-50)]})
    app, game_id = planted_app(tmp_path, engine)
    run(app)
    assert len(engine.deep_calls) == 2
    app2 = build_app(tmp_path, puzzle_engine=engine, puzzle_verify_depth=20)
    run(app2)
    assert len(engine.deep_calls) == 4 and puzzles(app2)[0].depth == 20


@pytest.mark.skipif(
    not __import__("shutil").which("stockfish") and not __import__("os").path.exists("/usr/games/stockfish"),
    reason="Stockfish não encontrado no ambiente",
)
def test_caso_47_com_stockfish_real_nao_vira_puzzle(tmp_path):
    from app.services.stockfish import StockfishEngine

    app = build_app(tmp_path)
    app.state.puzzle_manager._engine_factory = lambda: StockfishEngine(None, 14)
    game_id = seed_game(app, SCHOLAR, color="white", losses={1: 40.0}, best={1: "d2d4"})
    plant(app, game_id, FEN47, "g1g2")
    run(app)
    (puzzle,) = puzzles(app)
    # Em MultiPV 2 prof. 14 a margem parece boa; na confirmação (prof. 18) g1f2 vale o mesmo que g1g2.
    assert puzzle.status == "discarded" and puzzle.discard_reason in ("not_unique", "not_unique_deep")


def test_judge_so_declara_lance_forcado_com_um_unico_lance_legal():
    played = chess.Move.from_uci("a2a3")
    assert judge([line("e2e4", cp=0)], played, "white", 10, legal_moves=1).reason == "single_legal_move"
    # Resposta incompleta do motor (uma linha em posição com 20 lances) não é "lance forçado".
    assert judge([line("e2e4", cp=0)], played, "white", 10, legal_moves=20) is None


def test_motor_que_devolve_uma_linha_so_nao_marca_single_legal_move(tmp_path):
    engine = FakeLineEngine({MATE_FEN: [line("g7g6", cp=-20)]})  # posição com muitos lances legais
    app = build_app(tmp_path, puzzle_engine=engine)
    game_id = seed_game(app, SCHOLAR, color="black", losses={6: 50.0}, best={6: "g7g6"})
    run(app)
    assert puzzles(app) == [] and version_of(app, game_id) == CURRENT  # não julgado, partida processada


def test_candidato_nao_julgado_nao_tira_o_puzzle_antigo_de_ready(tmp_path):
    engine = FakeLineEngine({MATE_FEN: UNIQUE})
    app = build_app(tmp_path, puzzle_engine=engine)
    seed_game(app, SCHOLAR, color="black", losses={6: 50.0}, best={6: "g7g6"})
    run(app)
    assert puzzles(app)[0].status == "ready"
    engine.lines_by_fen[MATE_FEN] = [line("g7g6", cp=-20)]  # agora o motor responde pela metade
    app2 = build_app(tmp_path, puzzle_engine=engine, puzzle_margin=11.0)  # nova versão: refaz
    run(app2)
    assert (puzzles(app2)[0].status, puzzles(app2)[0].discard_reason) == ("ready", None)


# ================================================================ 2. corrida reanálise x geração


class ReanalyzingEngine(FakeLineEngine):
    """No meio do trabalho do motor, a partida é reanalisada (como se o usuário pedisse de novo)."""

    def __init__(self, *args, on_first, **kwargs):
        super().__init__(*args, **kwargs)
        self.on_first = on_first

    def evaluate_lines(self, board, count):
        if self.on_first:
            action, self.on_first = self.on_first, None
            action()
        return super().evaluate_lines(board, count)


def test_reanalise_no_meio_da_geracao_nao_grava_e_a_partida_volta_para_a_fila(tmp_path):
    holder = {}
    engine = ReanalyzingEngine(
        {MATE_FEN: UNIQUE}, on_first=lambda: holder["app"].state.analysis_manager._save(holder["id"], "SF novo", [])
    )
    app = build_app(tmp_path, puzzle_engine=engine, clock=MutableClock())
    holder["app"] = app
    holder["id"] = seed_game(app, SCHOLAR, color="black", losses={6: 50.0}, best={6: "g7g6"})
    with app.state.session_factory() as session:  # a análise gravada é a mais antiga: o instante muda
        assert session.scalar(select(GameAnalysis.analyzed_at)) == datetime(2026, 12, 2)
    run(app)
    # A primeira passada calculou com a análise antiga e NÃO gravou nada. A partida voltou a pendente,
    # foi refeita sobre a análise nova (sem lances) e só então ganhou a versão.
    assert puzzles(app) == []
    assert len(engine.calls) == 1
    assert version_of(app, holder["id"]) == CURRENT
    with app.state.session_factory() as session:
        assert session.scalar(select(GameAnalysis.analyzed_at)) > datetime(2026, 12, 2)


# ================================================================ 3. tentativas: contagem e atomicidade


def client_with_puzzle(tmp_path, clock=None):
    clock = clock or MutableClock()
    app = build_app(tmp_path, clock=clock)
    game_id = seed_game(app, ["e2e4", "e7e5"], color="black", puzzle_version=CURRENT)
    with app.state.session_factory.begin() as session:
        pid = make_puzzle(session, game_id).id
    return app, pid, clock


def post(client, pid, **body):
    return client.post(f"/api/puzzles/{pid}/attempts", json=body).json()


def test_today_que_volta_um_dia_nao_conta(tmp_path):
    app, pid, clock = client_with_puzzle(tmp_path)
    tomorrow = (clock.today + timedelta(days=1)).isoformat()
    client = TestClient(app)
    first = post(client, pid, move="a7a6", today=tomorrow)
    assert first["counted"] and first["progress"]["box"] == 1
    back = post(client, pid, move="g7g6", today=clock.today.isoformat())  # voltou um dia
    assert back["counted"] is False and back["correct"] is True
    assert back["progress"] == first["progress"]  # nada mudou
    assert post(client, pid, move="g7g6", today=tomorrow)["counted"] is False  # o mesmo dia não conta de novo
    later = post(client, pid, move="g7g6", today=(clock.today + timedelta(days=1)).isoformat())
    assert later["counted"] is False


def test_duas_abas_ao_mesmo_tempo_contam_uma_so_vez(tmp_path):
    app, pid, _ = client_with_puzzle(tmp_path)
    threads_count = 8
    barrier = threading.Barrier(threads_count)
    results, errors = [], []

    def tab():
        client = TestClient(app)  # uma "aba": cliente próprio, sem lifespan
        barrier.wait()
        try:
            response = client.post(f"/api/puzzles/{pid}/attempts", json={"move": "g7g6"})
            results.append((response.status_code, response.json()))
        except Exception as error:  # noqa: BLE001
            errors.append(error)

    threads = [threading.Thread(target=tab) for _ in range(threads_count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == [] and [code for code, _ in results] == [200] * threads_count
    assert sum(1 for _, body in results if body["counted"]) == 1
    with app.state.session_factory() as session:
        progress = session.get(TrainingProgress, pid)
        assert (progress.attempts, progress.hits, progress.box) == (1, 1, 2)
        assert session.scalar(select(func.count()).select_from(PuzzleAttempt)) == threads_count
        assert session.scalar(select(func.count()).select_from(PuzzleAttempt).where(PuzzleAttempt.counted.is_(True))) == 1


def test_duas_abas_no_dia_seguinte_tambem_contam_uma_so_vez(tmp_path):
    app, pid, clock = client_with_puzzle(tmp_path)
    post(TestClient(app), pid, move="g7g6")
    clock.advance(1)
    barrier = threading.Barrier(6)
    counted = []

    def tab():
        client = TestClient(app)
        barrier.wait()
        counted.append(client.post(f"/api/puzzles/{pid}/attempts", json={"move": "g7g6"}).json()["counted"])

    threads = [threading.Thread(target=tab) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert counted.count(True) == 1
    with app.state.session_factory() as session:
        assert (session.get(TrainingProgress, pid).attempts, session.get(TrainingProgress, pid).box) == (2, 3)


# ================================================================ 4. desligamento


def pending_app(tmp_path, engine=None, **kw):
    engine = engine or FakeLineEngine({MATE_FEN: UNIQUE})
    app = build_app(tmp_path, puzzle_engine=engine, **kw)
    seed_game(app, SCHOLAR, color="black", losses={6: 50.0}, best={6: "g7g6"})
    return app, engine


def test_depois_do_stop_nada_religa_a_geracao(tmp_path):
    app, engine = pending_app(tmp_path)
    manager = app.state.puzzle_manager
    manager.stop()
    manager.start()
    manager.wait(2)
    assert engine.calls == [] and puzzles(app) == []
    with app.state.session_factory() as session:
        assert manager.status(session, "alice").state == "idle"


def test_aviso_de_analise_depois_do_desligamento_nao_religa(tmp_path):
    app, engine = pending_app(tmp_path)
    with TestClient(app):
        assert app.state.puzzle_manager.wait(120), "a geração de puzzles não terminou"
    engine.calls.clear()
    with app.state.session_factory.begin() as session:  # algo novo ficou pendente
        session.execute(text("UPDATE game_analyses SET puzzle_version = ''"))
    app.state.analysis_manager._notify_analyzed()  # a análise avisando atrasada
    app.state.puzzle_manager.wait(2)
    assert engine.calls == []


def test_desligamento_para_a_analise_antes_da_geracao(tmp_path, monkeypatch):
    app, _ = pending_app(tmp_path)
    order = []
    real_shutdown, real_stop = app.state.analysis_manager.shutdown, app.state.puzzle_manager.stop
    monkeypatch.setattr(app.state.analysis_manager, "shutdown", lambda: (order.append("analise"), real_shutdown()))
    monkeypatch.setattr(app.state.puzzle_manager, "stop", lambda: (order.append("puzzles"), real_stop()))
    with TestClient(app):
        pass
    assert order == ["analise", "puzzles"]


def test_o_motor_fecha_fora_do_lock(tmp_path):
    app, engine = pending_app(tmp_path)
    manager = app.state.puzzle_manager
    seen = []
    engine.on_close = lambda: seen.append(manager._lock.locked())
    run(app)
    assert seen and not any(seen)  # nenhum close() aconteceu com o _lock preso


# ================================================================ 5. desempenho: detalhe sem o conjunto todo


def test_detalhe_nao_carrega_todos_os_puzzles(tmp_path, monkeypatch):
    app, pid, _ = client_with_puzzle(tmp_path)
    import app.api.puzzles as route

    def forbidden(*_a, **_k):
        raise AssertionError("o detalhe não pode carregar a visão geral inteira")

    monkeypatch.setattr(route, "load_overview", forbidden)
    response = TestClient(app).get(f"/api/puzzles/{pid}")
    assert response.status_code == 200 and response.json()["puzzle"]["locked"] is False


def test_load_single_concorda_com_a_visao_geral_em_trilha_com_empates_e_sem_perda(tmp_path):
    from app.services.treino import load_overview, load_single

    app = build_app(tmp_path)
    game_id = seed_game(app, ["e2e4", "e7e5"], color="black", puzzle_version=CURRENT)
    losses = [50.0, 50.0, 40.0, None, 33.3, 33.3, 33.3, 70.0, None, 12.0, 12.0, 90.0, 55.5, None]
    losses += [20.0 + n for n in range(10)]
    with app.state.session_factory.begin() as session:
        ids = [make_puzzle(session, game_id, ply=10 + n, loss=loss, theme="fork", phase="middlegame").id for n, loss in enumerate(losses)]
        make_puzzle(session, game_id, ply=80, theme="pin")  # outra trilha: não pode contar
        for pid in ids[:4]:  # 4 resolvidos: 5 + 5 * (4 // 3) = 10 liberados
            session.add(TrainingProgress(
                puzzle_id=pid, box=2, due_on=TODAY, attempts=1, hits=1, first_seen_on=TODAY,
                last_counted_on=TODAY, updated_at=datetime(2026, 12, 9),
            ))
    with app.state.session_factory() as session:
        overview = load_overview(session, "alice")
        assert sum(1 for pid in ids if pid in overview.locked) == len(ids) - 10
        for row in overview.rows:
            single = load_single(session, "alice", row.id)
            assert single is not None and single[0] == row and single[1] == (row.id in overview.locked), row.id


# ================================================================ 6 e 7. estatísticas e reanálise que falha


def test_estatisticas_mantem_tentativas_de_puzzle_descartado(tmp_path):
    app, pid, clock = client_with_puzzle(tmp_path)
    client = TestClient(app)
    post(client, pid, move="g7g6")
    before = client.get("/api/training/stats?days=3").json()
    with app.state.session_factory.begin() as session:
        session.execute(text("UPDATE puzzles SET status='discarded', discard_reason='not_unique_deep'"))
    after = client.get("/api/training/stats?days=3").json()
    assert after == before
    assert (after["reviewed"], after["correct"], after["streak_days"]) == (1, 1, 1)
    assert after["by_theme"] == [{"theme": "mate", "reviewed": 1, "correct": 1, "accuracy": 1.0}]
    assert client.get("/api/puzzles").json()["total"] == 0  # mas o puzzle em si saiu das rotas


def test_regeracao_que_descarta_mantem_tema_solucao_e_progresso(tmp_path):
    engine = FakeLineEngine({MATE_FEN: UNIQUE})
    app = build_app(tmp_path, puzzle_engine=engine)
    seed_game(app, SCHOLAR, color="black", losses={6: 50.0}, best={6: "g7g6"})
    run(app)
    (old,) = puzzles(app)
    assert old.theme == "mate"
    with app.state.session_factory.begin() as session:
        session.add(TrainingProgress(
            puzzle_id=old.id, box=3, due_on=TODAY, attempts=2, hits=2, first_seen_on=TODAY,
            last_counted_on=TODAY, updated_at=datetime(2026, 12, 9),
        ))
    engine.lines_by_fen[MATE_FEN] = [line("d8e7", cp=-20), line("g7g6", cp=-15)]  # agora é ambíguo
    app2 = build_app(tmp_path, puzzle_engine=engine, puzzle_margin=11.0)
    run(app2)
    (new,) = puzzles(app2)
    assert (new.status, new.discard_reason) == ("discarded", "not_unique")
    assert (new.theme, new.solution_uci, new.line_uci) == ("mate", "g7g6", MATE_LINE)  # nada do que ele era mudou
    with app2.state.session_factory() as session:
        assert session.get(TrainingProgress, old.id).box == 3


def test_analise_que_falhou_esconde_os_puzzles_e_eles_voltam_com_a_analise(tmp_path):
    app, pid, clock = client_with_puzzle(tmp_path)
    client = TestClient(app)
    post(client, pid, move="g7g6")
    assert client.get("/api/puzzles").json()["total"] == 1
    with app.state.session_factory.begin() as session:
        session.execute(text("UPDATE game_analyses SET status='failed'"))
    clock.advance(1)
    assert client.get("/api/puzzles").json()["total"] == 0
    assert client.get(f"/api/puzzles/{pid}").status_code == 404
    assert client.post(f"/api/puzzles/{pid}/attempts", json={"give_up": True}).status_code == 404
    assert client.get("/api/training/queue").json()["items"] == []
    assert client.get("/api/training/map").json()["trails"] == []
    assert client.get("/api/training/stats").json()["reviewed"] == 1  # o histórico fica
    with app.state.session_factory.begin() as session:
        session.execute(text("UPDATE game_analyses SET status='done'"))
    assert client.get("/api/puzzles").json()["total"] == 1
    assert client.get(f"/api/puzzles/{pid}").json()["puzzle"]["progress"]["hits"] == 1  # nada se perdeu


# ================================================================ 9. motor que cai, partidas puladas


class FlakyEngine(FakeLineEngine):
    """Cai (EngineCrashed ou outro erro) nas primeiras `crashes` chamadas e depois funciona."""

    def __init__(self, *args, crashes: int, error=EngineCrashed, **kwargs):
        super().__init__(*args, **kwargs)
        self.crashes, self.error = crashes, error

    def evaluate_lines(self, board, count):
        if self.crashes > 0:
            self.crashes -= 1
            raise self.error("morreu")
        return super().evaluate_lines(board, count)


def flaky_app(tmp_path, crashes, games=3, error=EngineCrashed):
    shared = FlakyEngine({MATE_FEN: UNIQUE}, crashes=crashes, error=error)
    app = build_app(tmp_path)
    opened = []

    def factory():
        opened.append(1)
        return shared

    app.state.puzzle_manager._engine_factory = factory
    for n in range(games):
        seed_game(app, SCHOLAR, uuid=f"g{n}", color="black", end_time=datetime(2026, 11, n + 1), losses={6: 50.0}, best={6: "g7g6"})
    return app, shared, opened


def generation(app):
    with app.state.session_factory() as session:
        return app.state.puzzle_manager.status(session, "alice")


def test_motor_que_cai_uma_vez_tenta_de_novo_com_motor_novo_e_a_partida_nao_e_pulada(tmp_path):
    app, engine, opened = flaky_app(tmp_path, crashes=1, games=2)
    run(app)
    status = generation(app)
    assert (status.state, status.pending, status.skipped, status.error) == ("idle", 0, 0, None)
    assert len(puzzles(app)) == 2
    assert len(opened) == 2  # o segundo motor abriu depois da queda; o terceiro não foi preciso


def test_motor_que_cai_duas_vezes_na_partida_pula_e_o_estado_diz_games_skipped(tmp_path):
    app, engine, _ = flaky_app(tmp_path, crashes=2, games=3)
    run(app)
    status = generation(app)
    # Primeira partida (a mais nova) pulada; as outras 2 viraram puzzle.
    assert (status.state, status.error, status.skipped, status.pending) == ("failed", "games_skipped", 1, 1)
    assert len(puzzles(app)) == 2
    body = TestClient(app).get("/api/puzzles").json()["generation"]
    assert body == {"state": "failed", "total": 3, "pending": 1, "error": "games_skipped", "skipped": 1}
    # A próxima partida analisada (ou a próxima subida) tenta de novo as puladas, já com o motor bom.
    run(app)
    status = generation(app)
    assert (status.state, status.error, status.skipped, status.pending) == ("idle", None, 0, 0)
    assert len(puzzles(app)) == 3


def test_erro_inesperado_numa_partida_tambem_a_pula(tmp_path):
    app, _, _ = flaky_app(tmp_path, crashes=1, games=2, error=ValueError)
    run(app)
    status = generation(app)
    assert (status.state, status.error, status.skipped, status.pending) == ("failed", "games_skipped", 1, 1)
    assert len(puzzles(app)) == 1


def test_idle_com_pendentes_nao_fica_para_sempre(tmp_path):
    # Qualquer fim de execução com partida pendente é "failed" com o motivo, nunca "idle".
    app, _, _ = flaky_app(tmp_path, crashes=2, games=1)
    run(app)
    status = generation(app)
    assert status.pending == 1 and status.state == "failed" and status.error == "games_skipped"


# ================================================================ 10. today estrito


@pytest.mark.parametrize("value", ["2026-12-09T00:00", "2026-12-09T00:00:00Z", "20261209", "2026-12-9", "2026-13-01", "ontem", ""])
def test_today_mal_formado_e_recusado(tmp_path, value):
    app, pid, _ = client_with_puzzle(tmp_path)
    client = TestClient(app)
    for response in (
        client.get("/api/training/queue", params={"today": value}),
        client.get("/api/puzzles", params={"today": value}),
        client.post(f"/api/puzzles/{pid}/attempts", json={"move": "g7g6", "today": value}),
    ):
        assert (response.status_code, response.json()["error"]["code"]) == (422, "invalid_parameter"), value
    with app.state.session_factory() as session:
        assert session.get(TrainingProgress, pid) is None


def test_today_valido_continua_funcionando(tmp_path):
    app, pid, clock = client_with_puzzle(tmp_path)
    client = TestClient(app)
    assert client.get("/api/training/queue", params={"today": clock.today.isoformat()}).status_code == 200
    assert post(client, pid, move="g7g6", today=clock.today.isoformat())["counted"] is True
