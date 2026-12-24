import threading

import chess
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import GameAnalysis, Move
from app.services.analise import CURRENT_ANALYSIS_VERSION, MoveExtras
from app.services.classes import ClassRules
from tests.puzzle_support import seed_game
from tests.test_completar import (
    PUZZLE_VERSION,
    QUEEN_LOST,
    UCIS,
    RecordingEngine,
    build,
    fresh_engine as fresh_engine,
    new_columns,
    snapshot,
    wait_idle,
)

STALE = {
    1: {"eval_second_cp": 33, "sacrifice_value": 4},
    2: {"eval_second_cp": 34, "sacrifice_value": 7, "sacrifice_loss": 1.5, "sacrifice_depth": 12},
    3: {"eval_second_cp": 35, "sacrifice_value": 1},
    4: {"eval_second_cp": 36, "sacrifice_value": 2},
}
SECONDS = [(33, None), (34, None), (35, None), (36, None)]


def before_fen_of_queen_move():
    board = chess.Board()
    for uci in QUEEN_LOST[:2]:
        board.push_uci(uci)
    return board.fen()


def v2_game(app, uuid="g", **options):
    options.setdefault("extras", STALE)
    options.setdefault("engine_version", RecordingEngine.name)
    return seed_game(app, QUEEN_LOST, uuid=uuid, analysis_version=2, puzzle_version=PUZZLE_VERSION, **options)


def second_columns(app, game_id):
    with app.state.session_factory() as session:
        rows = session.scalars(select(Move).where(Move.game_id == game_id).order_by(Move.ply)).all()
        return [(row.eval_second_cp, row.eval_second_mate) for row in rows]


def recheck(client, app):
    assert client.post("/api/analysis/complete").status_code == 202
    wait_idle(app)
    return client.get("/api/analysis").json()


def lines_at_calls():
    return [call for call in RecordingEngine.calls if call[0] == "lines_at"]


def test_so_grava_o_sacrificio_e_nao_toca_no_resto_nem_na_segunda_linha(tmp_path):
    fen = before_fen_of_queen_move()
    RecordingEngine.lines = {fen: [chess.Move.from_uci("d1g4")]}
    app = build(tmp_path)
    game_id = v2_game(app)
    before = snapshot(app, game_id)
    with TestClient(app) as client:
        status = recheck(client, app)
    assert status["state"] == "completed"
    assert status["progress"] == {"games_total": 1, "games_done": 1, "games_failed": 0}
    assert snapshot(app, game_id) == before
    assert second_columns(app, game_id) == SECONDS
    version, columns = new_columns(app, game_id)
    assert version == CURRENT_ANALYSIS_VERSION
    assert [column[2:] for column in columns] == [(0, None, None), (0, None, None), (9, 0.0, 18), (0, None, None)]
    assert lines_at_calls() == [("lines_at", fen, 18)]
    assert RecordingEngine.count("evaluate") == 0 and RecordingEngine.count("moves") == 0


def test_valor_estatico_sem_chance_de_candidato_e_gravado_mas_nao_vai_ao_motor(tmp_path):
    app = build(tmp_path)
    game_id = v2_game(app, evals={3: (-900, -900)})
    with TestClient(app) as client:
        recheck(client, app)
    version, columns = new_columns(app, game_id)
    assert version == CURRENT_ANALYSIS_VERSION
    assert columns[2][2:] == (9, None, None)
    assert RecordingEngine.calls == []


def test_partida_sem_candidato_nao_abre_motor_alem_do_teste_da_fila(tmp_path):
    opened = []

    def factory():
        opened.append(1)
        return RecordingEngine()

    app = build(tmp_path, engine_factory=factory)
    for uuid in ("a", "b"):
        seed_game(app, UCIS, uuid=uuid, analysis_version=2, extras={2: {"sacrifice_value": 5}}, engine_version=RecordingEngine.name)
    with TestClient(app) as client:
        status = recheck(client, app)
    assert status["progress"] == {"games_total": 2, "games_done": 2, "games_failed": 0}
    assert len(opened) == 1


def test_candidato_abre_um_motor_a_mais_que_o_teste_da_fila(tmp_path):
    opened = []

    def factory():
        opened.append(1)
        return RecordingEngine()

    app = build(tmp_path, engine_factory=factory)
    v2_game(app)
    with TestClient(app) as client:
        recheck(client, app)
    assert len(opened) == 2


def test_pgn_diferente_dos_lances_gravados_falha_sem_gravar(tmp_path):
    app = build(tmp_path)
    game_id = v2_game(app)
    with app.state.session_factory.begin() as session:
        row = session.scalar(select(Move).where(Move.game_id == game_id, Move.ply == 2))
        row.uci = "a7a6"
    before = (snapshot(app, game_id), new_columns(app, game_id), second_columns(app, game_id))
    with TestClient(app) as client:
        status = recheck(client, app)
    assert status["progress"] == {"games_total": 1, "games_done": 0, "games_failed": 1}
    assert (snapshot(app, game_id), new_columns(app, game_id), second_columns(app, game_id)) == before


def test_ignora_a_versao_do_motor_da_partida(tmp_path):
    app = build(tmp_path)
    game_id = v2_game(app, engine_version="Outro Motor 9")
    with TestClient(app) as client:
        recheck(client, app)
    with app.state.session_factory() as session:
        analysis = session.get(GameAnalysis, game_id)
        assert (analysis.analysis_version, analysis.engine_version) == (CURRENT_ANALYSIS_VERSION, "Outro Motor 9")
    assert RecordingEngine.count("evaluate") == 0


def test_partida_sem_candidato_sobe_para_a_versao_nova_sem_abrir_o_motor_de_busca(tmp_path):
    app = build(tmp_path)
    game_id = seed_game(app, UCIS, analysis_version=2, extras={2: {"sacrifice_value": 5}}, engine_version=RecordingEngine.name)
    with TestClient(app) as client:
        recheck(client, app)
    version, columns = new_columns(app, game_id)
    assert version == CURRENT_ANALYSIS_VERSION
    assert [column[2:] for column in columns] == [(0, None, None)] * 4
    assert RecordingEngine.calls == []


def test_retoma_de_onde_parou_com_limit_e_so_conta_as_partidas_na_versao_2(tmp_path):
    app = build(tmp_path)
    first = v2_game(app, uuid="a")
    second = v2_game(app, uuid="b")
    with TestClient(app) as client:
        assert client.get("/api/analysis").json()["pending_sacrifice"] == 2
        assert client.post("/api/analysis/complete?limit=1").status_code == 202
        wait_idle(app)
        assert client.get("/api/analysis").json()["pending_sacrifice"] == 1
        versions = {game_id: new_columns(app, game_id)[0] for game_id in (first, second)}
        assert sorted(versions.values()) == [2, CURRENT_ANALYSIS_VERSION]
        recheck(client, app)
        assert client.get("/api/analysis").json()["pending_sacrifice"] == 0
    assert {new_columns(app, game_id)[0] for game_id in (first, second)} == {CURRENT_ANALYSIS_VERSION}


def test_parar_no_meio_da_medida_deixa_a_partida_na_versao_2_como_estava(tmp_path):
    RecordingEngine.measure_gate = threading.Event()
    app = build(tmp_path)
    game_id = v2_game(app)
    before = (snapshot(app, game_id), new_columns(app, game_id), second_columns(app, game_id))
    with TestClient(app) as client:
        client.post("/api/analysis/complete")
        assert RecordingEngine.measure_entered.wait(10)
        client.post("/api/analysis/stop")
        RecordingEngine.measure_gate.set()
        wait_idle(app)
    assert (snapshot(app, game_id), new_columns(app, game_id), second_columns(app, game_id)) == before
    assert before[1][0] == 2


def test_motor_que_cai_na_medida_deixa_a_partida_na_versao_2_e_conta_como_falha(tmp_path):
    RecordingEngine.crash_measure = True
    app = build(tmp_path)
    game_id = v2_game(app)
    before = (snapshot(app, game_id), new_columns(app, game_id), second_columns(app, game_id))
    with TestClient(app) as client:
        status = recheck(client, app)
    assert status["progress"] == {"games_total": 1, "games_done": 0, "games_failed": 1}
    assert (snapshot(app, game_id), new_columns(app, game_id), second_columns(app, game_id)) == before


def test_analise_nova_no_meio_descarta_o_recalculo(tmp_path):
    app = build(tmp_path)
    game_id = v2_game(app)
    manager = app.state.analysis_manager
    with app.state.session_factory() as session:
        seen = session.get(GameAnalysis, game_id).analyzed_at
    manager._save(game_id, "SF novo", [], error=None, analysis_version=1)
    assert manager._save_completion(game_id, seen, {1: MoveExtras(None, 3)}, rechecking=True) is False
    with app.state.session_factory() as session:
        assert session.get(GameAnalysis, game_id).analysis_version == 1
        assert session.scalar(select(Move).where(Move.game_id == game_id)) is None


def test_recalculo_ja_feito_nao_regrava(tmp_path):
    app = build(tmp_path)
    game_id = v2_game(app)
    manager = app.state.analysis_manager
    with app.state.session_factory() as session:
        seen = session.get(GameAnalysis, game_id).analyzed_at
    assert manager._save_completion(game_id, seen, {1: MoveExtras(None, 0)}, rechecking=True) is True
    assert manager._save_completion(game_id, seen, {1: MoveExtras(None, 5)}, rechecking=True) is False
    assert new_columns(app, game_id)[1][0][2] == 0


def test_a_contagem_de_classes_entra_na_mesma_transacao_do_recalculo(tmp_path):
    fen = before_fen_of_queen_move()
    RecordingEngine.lines = {fen: [chess.Move.from_uci("d1g4")]}
    app = build(tmp_path)
    game_id = v2_game(app)
    with app.state.session_factory() as session:
        assert session.get(GameAnalysis, game_id).class_counts is None
    with TestClient(app) as client:
        recheck(client, app)
        with app.state.session_factory() as session:
            analysis = session.get(GameAnalysis, game_id)
            assert analysis.class_counts_key is not None and '"brilliant":1' in analysis.class_counts.replace(" ", "")
        item = client.get("/api/games").json()["games"][0]
    assert item["classes"]["user"]["brilliant"] == 1


def test_pending_sacrifice_e_pending_review_sao_independentes(tmp_path):
    app = build(tmp_path)
    seed_game(app, UCIS, uuid="v1", analysis_version=1)
    seed_game(app, UCIS, uuid="v2", analysis_version=2)
    seed_game(app, UCIS, uuid="v3", analysis_version=CURRENT_ANALYSIS_VERSION)
    seed_game(app, UCIS, uuid="falha", analysis="failed", analysis_version=2)
    with TestClient(app) as client:
        body = client.get("/api/analysis").json()
    assert (body["pending_review"], body["pending_sacrifice"]) == (1, 1)


def test_recalculo_mede_o_sacrificio_na_profundidade_do_env(tmp_path):
    app = build(tmp_path, class_rules=ClassRules(sacrifice_depth=14, brilliant_max_loss=2.0))
    game_id = v2_game(app)
    with TestClient(app) as client:
        recheck(client, app)
    assert [call[2] for call in lines_at_calls()] == [14]
    assert new_columns(app, game_id)[1][2][4] == 14
