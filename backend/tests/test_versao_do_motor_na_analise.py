from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import GameAnalysis
from tests.puzzle_support import seed_game
from tests.test_completar import UCIS, PUZZLE_VERSION, RecordingEngine, build, new_columns, wait_idle

OLD_VERSION = "Stockfish 16"
NEW_VERSION = "Stockfish 19"


class NewEngine(RecordingEngine):
    name = NEW_VERSION


@pytest.fixture(autouse=True)
def fresh_engine():
    RecordingEngine.reset()


def seed_quick(app, uuid, engine_version, day):
    return seed_game(
        app, UCIS, uuid=uuid, end_time=datetime(2026, 12, day, 12, 0), puzzle_version=PUZZLE_VERSION,
        engine_version=engine_version, losses={2: 7.5, 3: 12.25},
    )


def analysis_of(app, game_id):
    with app.state.session_factory() as session:
        row = session.get(GameAnalysis, game_id)
        return row.engine_version, row.analysis_version, row.status


def test_completar_partida_rapida_de_outra_versao_do_motor_vira_analise_nova_completa(tmp_path):
    app = build(tmp_path, engine_factory=NewEngine)
    game_id = seed_quick(app, "velha", OLD_VERSION, 3)
    with TestClient(app) as client:
        assert client.post("/api/analysis/complete").status_code == 202
        wait_idle(app)
        status = client.get("/api/analysis").json()
    assert status["progress"] == {"games_total": 1, "games_done": 1, "games_failed": 0}
    assert analysis_of(app, game_id) == (NEW_VERSION, 2, "done")
    assert RecordingEngine.count("evaluate") == len(UCIS) + 1
    assert new_columns(app, game_id)[0] == 2


def test_completar_partida_da_mesma_versao_continua_gravando_so_os_extras(tmp_path):
    app = build(tmp_path, engine_factory=NewEngine)
    game_id = seed_quick(app, "atual", NEW_VERSION, 3)
    with TestClient(app) as client:
        client.post("/api/analysis/complete")
        wait_idle(app)
    assert analysis_of(app, game_id) == (NEW_VERSION, 2, "done")
    assert RecordingEngine.count("evaluate") == 0


def test_lote_misto_completa_a_da_mesma_versao_e_reanalisa_so_a_da_outra(tmp_path):
    app = build(tmp_path, engine_factory=NewEngine)
    old_id = seed_quick(app, "velha", OLD_VERSION, 3)
    same_id = seed_quick(app, "atual", NEW_VERSION, 4)
    with TestClient(app) as client:
        client.post("/api/analysis/complete")
        wait_idle(app)
        status = client.get("/api/analysis").json()
    assert status["progress"] == {"games_total": 2, "games_done": 2, "games_failed": 0}
    assert analysis_of(app, old_id) == (NEW_VERSION, 2, "done")
    assert analysis_of(app, same_id) == (NEW_VERSION, 2, "done")
    assert RecordingEngine.count("evaluate") == len(UCIS) + 1


def test_partida_rapida_de_outra_versao_pedida_avulsa_tambem_nao_mistura_os_motores(tmp_path):
    app = build(tmp_path, engine_factory=NewEngine)
    game_id = seed_quick(app, "velha", OLD_VERSION, 3)
    with TestClient(app) as client:
        response = client.post(f"/api/games/{game_id}/analysis", params={"mode": "full"})
        assert response.status_code == 202
        wait_idle(app)
    assert analysis_of(app, game_id) == (NEW_VERSION, 2, "done")
    assert RecordingEngine.count("evaluate") == len(UCIS) + 1


def test_analise_gravada_continua_com_o_nome_do_motor_que_a_fez_ate_ser_refeita(tmp_path):
    app = build(tmp_path, engine_factory=NewEngine)
    game_id = seed_quick(app, "velha", OLD_VERSION, 3)
    with TestClient(app) as client:
        body = client.get(f"/api/games/{game_id}").json()
    assert body["engine"]["version"] == OLD_VERSION
    with app.state.session_factory() as session:
        assert list(session.scalars(select(GameAnalysis.engine_version))) == [OLD_VERSION]
