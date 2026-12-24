"""Etapa 5: regras de lance único e descarte, candidatos e a thread de geração."""

import threading
import time
from datetime import datetime

import chess
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update

from app.db.models import GameAnalysis, Puzzle, TrainingProgress
from app.services.classificador import Evaluation, win_chance
from app.services.fila_analise import AnalysisManager
from app.services.puzzles import GameData, PuzzleParams, judge, select_candidates
from app.services.stockfish import EngineNotFound, LineResult
from tests.puzzle_support import (
    MATE_FEN, MATE_LINE, SCHOLAR_PGN, FakeLineEngine, MutableClock, build_app, line, seed_game,
)

# 1.e4 e5 2.Bc4 Nc6 3.Qh5 Nf6?? 4.Qxf7#  (pretas erram no meio-lance 6)
SCHOLAR = ["e2e4", "e7e5", "f1c4", "b8c6", "d1h5", "g8f6", "h5f7"]
UNIQUE = [line("g7g6", cp=-20, rest="h5f3 g8f6"), line("d8e7", cp=400)]  # g6 vence por muito


def run(app):
    app.state.puzzle_manager.start()
    assert app.state.puzzle_manager.wait(120), "a geração de puzzles não terminou"


def puzzles(app):
    with app.state.session_factory() as session:
        return list(session.scalars(select(Puzzle).order_by(Puzzle.id)))


def version_of(app, game_id):
    with app.state.session_factory() as session:
        return session.scalar(select(GameAnalysis.puzzle_version).where(GameAnalysis.game_id == game_id))


# ---------------------------------------------------------------- judge (regras puras)


def lines(best_cp=None, second_cp=None, best_mate=None, second_mate=None, best_uci="e2e4", second_uci="d2d4"):
    return [line(best_uci, cp=best_cp, mate=best_mate), line(second_uci, cp=second_cp, mate=second_mate)]


PLAYED = chess.Move.from_uci("a2a3")


def test_lance_unico_com_margem_grande():
    verdict = judge(lines(best_cp=300, second_cp=0), PLAYED, "white", margin=10)
    assert (verdict.status, verdict.reason) == ("ready", None)


def test_margem_exata_passa_e_um_pouco_menos_descarta():
    gap = win_chance(Evaluation(cp=300), "white") - win_chance(Evaluation(cp=100), "white")
    assert judge(lines(best_cp=300, second_cp=100), PLAYED, "white", margin=gap).status == "ready"
    verdict = judge(lines(best_cp=300, second_cp=100), PLAYED, "white", margin=gap + 0.01)
    assert (verdict.status, verdict.reason) == ("discarded", "not_unique")


def test_dois_lances_equivalentes_descartam():
    assert judge(lines(best_cp=50, second_cp=48), PLAYED, "white", 10).reason == "not_unique"


def test_mate_mais_lento_e_equivalente():
    # Mate em 3 e mate em 5 valem 100 para quem joga: quem fez o mais lento não errou.
    verdict = judge(lines(best_mate=3, second_mate=5), PLAYED, "white", 10)
    assert verdict.reason == "not_unique"


def test_mate_contra_lance_comum_e_unico():
    assert judge(lines(best_mate=2, second_cp=100), PLAYED, "white", 10).status == "ready"


def test_melhor_igual_ao_jogado_descarta():
    verdict = judge(lines(best_cp=300, second_cp=0, best_uci="a2a3"), PLAYED, "white", 10)
    assert verdict.reason == "played_is_best"


def test_um_unico_lance_legal_descarta():
    verdict = judge([line("e2e4", cp=0)], PLAYED, "white", 10)
    assert verdict.reason == "single_legal_move"


def test_sem_linhas_nao_ha_veredito():
    assert judge([], PLAYED, "white", 10) is None


def test_pretas_medem_a_margem_do_ponto_de_vista_delas():
    # Avaliações das brancas: -300 é ótimo para as pretas, -50 só um pouco bom. Margem grande.
    assert judge(lines(best_cp=-300, second_cp=-50), PLAYED, "black", 10).status == "ready"
    # Se o ponto de vista fosse o das brancas, o "melhor" seria 250 pior que o segundo.
    assert judge(lines(best_cp=-50, second_cp=-300), PLAYED, "black", 10).reason == "not_unique"


def test_pretas_com_mate_proprio_contra_lance_comum():
    # mate=-2 das brancas = pretas dão mate em 2.
    assert judge(lines(best_mate=-2, second_cp=-100), PLAYED, "black", 10).status == "ready"


# ---------------------------------------------------------------- candidatos


def moves_for(app, game_id):
    from app.services.puzzles import load_game

    with app.state.session_factory() as session:
        return load_game(session, game_id)


def test_candidatos_so_do_usuario_na_classe_minima_e_ate_o_teto(tmp_path):
    app = build_app(tmp_path)
    losses = {1: 30.0, 2: 30.0, 3: 12.0, 5: 7.0, 7: 25.0, 9: 15.0}
    best = {ply: "a2a3" for ply in losses}  # qualquer lance diferente do jogado
    ucis = SCHOLAR + ["e8f7", "d2d3", "d7d6", "b1c3"]  # só precisa de lances legais? não: lances ilegais
    # Partida longa e legal: 1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 4.Ba4 Nf6 5.O-O Be7 6.Re1 b5
    ucis = ["e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "a7a6", "b5a4", "g8f6", "e1g1", "f8e7", "f1e1", "b7b5"]
    game_id = seed_game(app, ucis, color="white", losses=losses, best={p: "h2h3" for p in losses})
    data = moves_for(app, game_id)

    chosen = select_candidates(data, PuzzleParams(min_class="mistake", max_per_game=3))
    # Brancas jogam os plies ímpares; ply 2 (preta) fora; 5 (loss 7) é só imprecisão; ordem por perda.
    assert [m.ply for m in chosen] == [1, 7, 9]

    wide = select_candidates(data, PuzzleParams(min_class="inaccuracy", max_per_game=10))
    assert sorted(m.ply for m in wide) == [1, 3, 5, 7, 9]

    only_blunders = select_candidates(data, PuzzleParams(min_class="blunder", max_per_game=10))
    assert [m.ply for m in only_blunders] == [1, 7]  # perdas 30 e 25; a de 15 é só erro


def test_lance_igual_ao_melhor_gravado_nao_e_candidato(tmp_path):
    app = build_app(tmp_path)
    game_id = seed_game(app, SCHOLAR, color="black", losses={6: 50.0})  # best padrão = o jogado
    assert select_candidates(moves_for(app, game_id), PuzzleParams()) == []


# ---------------------------------------------------------------- geração de ponta a ponta


def scholar_app(tmp_path, engine=None, **settings):
    engine = engine or FakeLineEngine({MATE_FEN: UNIQUE})
    app = build_app(tmp_path, puzzle_engine=engine, **settings)
    game_id = seed_game(app, SCHOLAR, color="black", losses={6: 52.7}, best={6: "g7g6"})
    return app, engine, game_id


def test_gera_puzzle_com_todos_os_campos(tmp_path):
    app, engine, game_id = scholar_app(tmp_path)
    run(app)
    (puzzle,) = puzzles(app)
    assert (puzzle.kind, puzzle.status, puzzle.game_id, puzzle.ply) == ("own_mistake", "ready", game_id, 6)
    assert (puzzle.fen, puzzle.color, puzzle.phase) == (MATE_FEN, "black", "opening")
    assert puzzle.theme == "mate"  # g6 acaba com a ameaça Qxf7#
    assert (puzzle.solution_uci, puzzle.line_uci) == ("g7g6", MATE_LINE)
    assert (puzzle.mistake_uci, puzzle.mistake_san) == ("g8f6", "Nf6")
    assert (puzzle.last_move_uci, puzzle.last_move_san) == ("d1h5", "Qh5")
    assert puzzle.loss == pytest.approx(52.7)
    assert (puzzle.eval_best_cp, puzzle.eval_second_cp) == (-20, 400)
    assert puzzle.opening_line == "e2e4,e7e5,f1c4,b8c6,d1h5"
    assert (puzzle.engine_version, puzzle.depth) == ("FakeLines 1.0", 18)  # a profundidade da confirmação
    assert puzzle.generation == "1:mistake=10:3:10:14:18"
    assert version_of(app, game_id) == "1:mistake=10:3:10:14:18"
    assert engine.closed  # o motor fecha quando não sobra nada a fazer


def test_descartes_ficam_gravados_com_o_motivo(tmp_path):
    cases = {
        "not_unique": [line("g7g6", cp=-20), line("d8e7", cp=-15)],
        "played_is_best": [line("g8f6", cp=-20), line("d8e7", cp=400)],
    }
    for reason, engine_lines in cases.items():
        app, _, game_id = scholar_app(tmp_path / reason if False else tmp_path, FakeLineEngine({MATE_FEN: engine_lines}))
        run(app)
        (puzzle,) = puzzles(app)
        assert (puzzle.status, puzzle.discard_reason, puzzle.theme) == ("discarded", reason, "other")
        assert version_of(app, game_id) != ""  # processada, mesmo sem puzzle
        (tmp_path / "test.db").unlink()
        for suffix in ("-wal", "-shm"):
            (tmp_path / f"test.db{suffix}").unlink(missing_ok=True)


def test_so_partida_com_analise_done_gera_puzzle(tmp_path):
    engine = FakeLineEngine({MATE_FEN: UNIQUE})
    app = build_app(tmp_path, puzzle_engine=engine)
    seed_game(app, SCHOLAR, uuid="a", color="black", analysis=None, losses={6: 50.0}, best={6: "g7g6"})
    seed_game(app, SCHOLAR, uuid="b", color="black", analysis="failed", best={6: "g7g6"})
    run(app)
    assert puzzles(app) == [] and engine.calls == []


def test_idempotente_e_retomavel(tmp_path):
    app, engine, game_id = scholar_app(tmp_path)
    run(app)
    first = puzzles(app)
    run(app)
    assert len(engine.calls) == 1  # a segunda execução não tem o que fazer
    assert [p.id for p in puzzles(app)] == [p.id for p in first]


def test_nova_versao_refaz_mantem_ids_e_progresso(tmp_path):
    app, engine, game_id = scholar_app(tmp_path)
    run(app)
    (old,) = puzzles(app)
    with app.state.session_factory.begin() as session:
        session.add(TrainingProgress(
            puzzle_id=old.id, box=3, due_on=datetime(2026, 12, 20).date(), attempts=2, hits=2,
            first_seen_on=datetime(2026, 12, 1).date(), last_counted_on=datetime(2026, 12, 8).date(),
            updated_at=datetime(2026, 12, 8),
        ))

    # Mudou o parâmetro (margem): outra versão, e a partida volta a ser pendente.
    app2 = build_app(tmp_path, puzzle_engine=engine, puzzle_margin=20.0)
    with app2.state.session_factory() as session:
        status = app2.state.puzzle_manager.status(session, "alice")
    assert (status.total, status.pending) == (1, 1)
    run(app2)
    (new,) = puzzles(app2)
    assert new.id == old.id and new.generation == "1:mistake=10:3:20:14:18"
    with app2.state.session_factory() as session:
        assert session.get(TrainingProgress, old.id).box == 3  # mesma solução: progresso fica


def test_solucao_diferente_apaga_so_o_progresso(tmp_path):
    app, engine, game_id = scholar_app(tmp_path)
    run(app)
    (old,) = puzzles(app)
    with app.state.session_factory.begin() as session:
        session.add(TrainingProgress(
            puzzle_id=old.id, box=2, due_on=datetime(2026, 12, 12).date(), attempts=1, hits=1,
            first_seen_on=datetime(2026, 12, 9).date(), last_counted_on=datetime(2026, 12, 9).date(),
            updated_at=datetime(2026, 12, 9),
        ))
    engine.lines_by_fen[MATE_FEN] = [line("d8e7", cp=-20, rest="h5f3"), line("g7g6", cp=400)]
    app2 = build_app(tmp_path, puzzle_engine=engine, puzzle_depth=15)
    run(app2)
    (new,) = puzzles(app2)
    assert (new.id, new.solution_uci) == (old.id, "d8e7")
    with app2.state.session_factory() as session:
        assert session.get(TrainingProgress, old.id) is None


def test_deixou_de_ser_candidato_vira_descartado_sem_apagar(tmp_path):
    app, engine, game_id = scholar_app(tmp_path)
    run(app)
    app2 = build_app(tmp_path, puzzle_engine=engine, puzzle_min_class="blunder", puzzle_max_per_game=1)
    # 52,7 ainda é capivarada: continua. Sobe a classe mínima além disso mexendo na perda gravada.
    with app2.state.session_factory.begin() as session:
        session.execute(text("UPDATE moves SET win_chance_loss = 12 WHERE ply = 6"))
    run(app2)
    (puzzle,) = puzzles(app2)
    assert (puzzle.status, puzzle.discard_reason) == ("discarded", "no_longer_candidate")


def test_teto_por_partida_chama_o_motor_so_para_os_maiores(tmp_path):
    ucis = ["e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "a7a6", "b5a4", "g8f6", "e1g1", "f8e7", "f1e1", "b7b5"]
    losses = {1: 15.0, 3: 40.0, 5: 25.0, 7: 12.0, 9: 30.0}
    engine = FakeLineEngine(default=[line("h2h3", cp=300), line("a2a3", cp=0)])
    app = build_app(tmp_path, puzzle_engine=engine, puzzle_max_per_game=3)
    seed_game(app, ucis, losses=losses, best={p: "h2h3" for p in losses})
    run(app)
    assert sorted(p.ply for p in puzzles(app)) == [3, 5, 9]
    assert len(engine.calls) == 3


def test_mais_recentes_primeiro(tmp_path):
    engine = FakeLineEngine({MATE_FEN: UNIQUE})
    app = build_app(tmp_path, puzzle_engine=engine)
    old = seed_game(app, SCHOLAR, uuid="old", color="black", end_time=datetime(2026, 1, 1), losses={6: 50.0}, best={6: "g7g6"})
    new = seed_game(app, SCHOLAR, uuid="new", color="black", end_time=datetime(2026, 12, 1), losses={6: 50.0}, best={6: "g7g6"})
    run(app)
    assert [p.game_id for p in puzzles(app)] == [new, old]


def test_reanalise_zera_a_versao_dos_puzzles(tmp_path):
    app, engine, game_id = scholar_app(tmp_path)
    run(app)
    assert version_of(app, game_id) != ""
    manager = app.state.analysis_manager
    # É o que a análise faz ao terminar a partida de novo; aqui sem lances, para ver o efeito.
    manager._save(game_id, "FakeStockfish 2", [])
    assert version_of(app, game_id) == ""  # voltou a ser pendente
    run(app)
    assert version_of(app, game_id) != ""
    (puzzle,) = puzzles(app)  # a análise nova não tem erro: o puzzle antigo fica descartado
    assert (puzzle.status, puzzle.discard_reason) == ("discarded", "no_longer_candidate")


def test_analise_termina_e_dispara_a_geracao(tmp_path):
    from tests.test_games_etapa3 import FakeEngine

    def evaluator(board: chess.Board):
        from app.services.stockfish import PositionResult

        fen = board.fen()
        if fen == MATE_FEN:
            return PositionResult(Evaluation(cp=-20), chess.Move.from_uci("g7g6"))
        if board.move_stack and board.peek().uci() == "g8f6":
            return PositionResult(Evaluation(mate=1), chess.Move.from_uci("h5f7"))
        return PositionResult(Evaluation(cp=0), next(iter(board.legal_moves)))

    from app.config import Settings
    from app.main import create_app
    import httpx
    from app.services.chesscom import ChessComClient
    from tests.puzzle_support import NOW

    puzzle_engine = FakeLineEngine({MATE_FEN: UNIQUE})
    app = create_app(
        Settings(username="alice", database_url=f"sqlite:///{tmp_path / 'e2e.db'}"),
        client_factory=lambda: ChessComClient(transport=httpx.MockTransport(lambda _: httpx.Response(404)), sleep=lambda _: None),
        clock=lambda: NOW,
        engine_factory=lambda: FakeEngine(evaluator),
        puzzle_engine_factory=lambda: puzzle_engine,
    )
    game_id = seed_game(app, SCHOLAR, color="black", analysis=None)
    with app.state.session_factory.begin() as session:
        from app.db.models import Game
        session.get(Game, game_id).pgn = SCHOLAR_PGN
    with TestClient(app) as client:
        assert client.post(f"/api/games/{game_id}/analysis").status_code == 202
        assert app.state.analysis_manager.wait(120), "a análise não terminou"
        assert app.state.puzzle_manager.wait(120), "a geração de puzzles não terminou"
        data = client.get("/api/puzzles").json()
    assert data["total"] == 1 and data["items"][0]["theme"] == "mate"
    assert data["generation"] == {"state": "idle", "total": 1, "pending": 0, "error": None, "skipped": 0}


# ---------------------------------------------------------------- falhas, parada, concorrência


def test_motor_ausente_vira_failed_e_a_proxima_tentativa_funciona(tmp_path):
    attempts = []
    working = FakeLineEngine({MATE_FEN: UNIQUE})

    def factory():
        attempts.append(1)
        if len(attempts) == 1:
            raise EngineNotFound("sem stockfish")
        return working

    app = build_app(tmp_path)
    app.state.puzzle_manager._engine_factory = factory
    seed_game(app, SCHOLAR, color="black", losses={6: 50.0}, best={6: "g7g6"})
    run(app)
    with app.state.session_factory() as session:
        status = app.state.puzzle_manager.status(session, "alice")
    assert (status.state, status.error, status.pending) == ("failed", "engine_not_found", 1)
    run(app)  # "retomado na próxima partida analisada"
    assert len(puzzles(app)) == 1


class CrashingEngine(FakeLineEngine):
    def evaluate_lines(self, board, count):
        from app.services.stockfish import EngineCrashed

        raise EngineCrashed("morreu")


def test_tres_partidas_seguidas_derrubando_o_motor_encerram_com_failed(tmp_path):
    app = build_app(tmp_path, puzzle_engine=CrashingEngine())
    for n in range(4):
        seed_game(app, SCHOLAR, uuid=f"g{n}", color="black", end_time=datetime(2026, 11, n + 1), losses={6: 50.0}, best={6: "g7g6"})
    run(app)
    with app.state.session_factory() as session:
        status = app.state.puzzle_manager.status(session, "alice")
    assert (status.state, status.error, status.pending) == ("failed", "engine_crashed", 4)
    assert puzzles(app) == []


def test_parar_no_meio_nao_grava_a_partida_em_andamento(tmp_path):
    engine = FakeLineEngine({MATE_FEN: UNIQUE}, delay=0.3)
    app = build_app(tmp_path, puzzle_engine=engine)
    for n in range(3):
        seed_game(app, SCHOLAR, uuid=f"g{n}", color="black", end_time=datetime(2026, 11, n + 1), losses={6: 50.0}, best={6: "g7g6"})
    manager = app.state.puzzle_manager
    manager.start()
    time.sleep(0.1)  # dentro da primeira posição
    started = time.monotonic()
    manager.stop()
    assert time.monotonic() - started < 3
    # A partida que estava no motor não foi gravada pela metade: ou tem puzzle e versão, ou nenhum dos dois.
    for puzzle in puzzles(app):
        assert version_of(app, puzzle.game_id) != ""
    with app.state.session_factory() as session:
        status = manager.status(session, "alice")
    assert status.pending >= 1
    assert engine.closed
    # Depois do stop() este gerenciador não liga mais; na próxima subida do app a geração retoma de onde parou.
    app2 = build_app(tmp_path, puzzle_engine=engine)
    run(app2)
    assert len(puzzles(app2)) == 3


def test_convive_com_outro_escritor_sem_database_is_locked(tmp_path):
    engine = FakeLineEngine({MATE_FEN: UNIQUE}, delay=0.002)
    app = build_app(tmp_path, puzzle_engine=engine)
    for n in range(15):
        seed_game(app, SCHOLAR, uuid=f"g{n}", color="black", end_time=datetime(2026, 10, 1, n % 24, n), losses={6: 50.0}, best={6: "g7g6"})
    errors: list[Exception] = []
    stop = threading.Event()

    def writer():  # imita a sincronização: muitas transações curtas de escrita
        from app.db.models import SyncInfo

        n = 0
        while not stop.is_set():
            try:
                with app.state.session_factory.begin() as session:
                    session.merge(SyncInfo(username="alice", last_success_at=datetime(2026, 12, 9, 0, 0, n % 60)))
                n += 1
                time.sleep(0.002)  # a sincronização real também respira entre as gravações
            except Exception as error:  # noqa: BLE001
                errors.append(error)
                return

    thread = threading.Thread(target=writer)
    thread.start()
    try:
        app.state.puzzle_manager.start()
        app.state.puzzle_manager.wait(60)
    finally:
        stop.set()
        thread.join()
    assert errors == []
    with app.state.session_factory() as session:
        assert app.state.puzzle_manager.status(session, "alice").state == "idle"
    assert len(puzzles(app)) == 15


def test_subir_e_desligar_o_app_nao_espera_a_geracao(tmp_path):
    engine = FakeLineEngine({MATE_FEN: UNIQUE}, delay=0.2)
    app = build_app(tmp_path, puzzle_engine=engine)
    for n in range(20):
        seed_game(app, SCHOLAR, uuid=f"g{n}", color="black", end_time=datetime(2026, 10, 1, 1, n), losses={6: 50.0}, best={6: "g7g6"})
    started = time.monotonic()
    with TestClient(app) as client:
        assert time.monotonic() - started < 2  # a subida não esperou os 20 puzzles (4 s)
        assert client.get("/api/health").status_code == 200
        body = client.get("/api/puzzles").json()
        assert body["generation"]["state"] == "running" and body["generation"]["pending"] > 0
    assert time.monotonic() - started < 4  # desligar também não espera
    assert engine.closed


def test_reanalisar_a_partida_do_puzzle_do_dia_no_mesmo_dia_mantem_o_puzzle_e_o_feito(tmp_path):
    clock = MutableClock()
    app = build_app(tmp_path, clock=clock, puzzle_engine=FakeLineEngine({MATE_FEN: UNIQUE}))
    for uuid in ("g1", "g2"):
        seed_game(app, SCHOLAR[:6], uuid=uuid, color="black", losses={6: 52.7}, best={6: "g7g6"})

    def daily(client):
        body = client.get("/api/training/journey", params={"today": clock.today.isoformat()}).json()
        return {key: body["daily"][key] for key in ("puzzle_id", "done")}

    with TestClient(app) as client:
        run(app)
        clock.advance(1)
        before = daily(client)
        resposta = client.post(f"/api/puzzles/{before['puzzle_id']}/attempts", json={"move": "g7g6"})
        assert resposta.json()["correct"] is True
        assert daily(client) == {**before, "done": True}
        with app.state.session_factory.begin() as session:
            game_id = session.scalar(select(Puzzle.game_id).where(Puzzle.id == before["puzzle_id"]))
            session.execute(
                update(GameAnalysis)
                .where(GameAnalysis.game_id == game_id)
                .values(puzzle_version="", analyzed_at=clock().replace(tzinfo=None))
            )
        run(app)
        assert version_of(app, game_id) == PuzzleParams().version
        assert daily(client) == {**before, "done": True}


def test_descartar_e_voltar_com_outra_solucao_mantem_a_data_em_que_o_puzzle_apareceu(tmp_path):
    clock = MutableClock()
    engine = FakeLineEngine({MATE_FEN: UNIQUE})
    app, engine, game_id = scholar_app(tmp_path, engine=engine, clock=clock)
    run(app)
    (first,) = puzzles(app)

    def refazer(lines):
        engine.lines_by_fen[MATE_FEN] = lines
        clock.advance(1)
        with app.state.session_factory.begin() as session:
            session.execute(
                update(GameAnalysis)
                .where(GameAnalysis.game_id == game_id)
                .values(puzzle_version="", analyzed_at=clock().replace(tzinfo=None))
            )
        run(app)
        (puzzle,) = puzzles(app)
        return puzzle

    discarded = refazer([line("g7g6", cp=-20), line("d8e7", cp=-18)])
    assert (discarded.id, discarded.status, discarded.generated_at) == (first.id, "discarded", first.generated_at)
    back = refazer([line("d8e7", cp=-20, rest="h5f3"), line("g7g6", cp=400)])
    assert (back.id, back.status, back.solution_uci) == (first.id, "ready", "d8e7")
    assert back.generated_at == first.generated_at
