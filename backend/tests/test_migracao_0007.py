"""Etapa 9: migração da classificação completa sobre um banco da revisão anterior com dados, e o downgrade."""

import pytest
from alembic import command
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError

from app.config import Settings
from app.db.database import create_db_engine
from app.db.models import GameAnalysis, Move
from app.main import create_app
from tests.migracao_support import FILE_NAME, PREVIOUS, REVISION, VERSIONS_DIR
from tests.test_migracao_0005 import OLD_GAME, config_for

MOVE_COLUMNS = ("eval_second_cp", "eval_second_mate", "sacrifice_value")


def seed_previous(tmp_path):
    url = f"sqlite:///{tmp_path / 'old.db'}"
    engine = create_db_engine(url)
    with engine.begin() as connection:
        command.upgrade(config_for(connection), PREVIOUS)
        connection.execute(OLD_GAME)
        connection.execute(text(
            "INSERT INTO game_analyses (game_id, status, engine_version, depth, analyzed_at, puzzle_version)"
            " VALUES (1, 'done', 'SF', 12, '2026-12-08 12:00:00', '1:x')"
        ))
        connection.execute(text(
            "INSERT INTO moves (game_id, ply, move_number, color, san, uci, fen_before, eval_before_cp, eval_after_cp,"
            " best_uci, best_san, phase, win_chance_loss) VALUES (1, 1, 1, 'white', 'e4', 'e2e4', 'f', 20, 25,"
            " 'e2e4', 'e4', 'opening', 0.0)"
        ))
    return url, engine


def move_columns(engine):
    return {column["name"] for column in inspect(engine).get_columns("moves")}


def test_banco_da_revisao_anterior_sobe_sem_perder_nada_fica_na_versao_1_e_desce(tmp_path):
    url, engine = seed_previous(tmp_path)
    assert not set(MOVE_COLUMNS) & move_columns(engine)

    app = create_app(Settings(username="alice", database_url=url))
    assert set(MOVE_COLUMNS) <= move_columns(engine)
    with engine.connect() as connection:
        command.check(config_for(connection))  # modelos e migração batem
    with app.state.session_factory() as session:
        analysis = session.get(GameAnalysis, 1)
        assert (analysis.analysis_version, analysis.status, analysis.puzzle_version) == (1, "done", "1:x")
        move = session.scalars(select(Move)).one()
        assert (move.eval_before_cp, move.eval_after_cp, move.best_uci, move.win_chance_loss) == (20, 25, "e2e4", 0.0)
        assert (move.eval_second_cp, move.eval_second_mate, move.sacrifice_value) == (None, None, None)

    with engine.begin() as connection:
        command.downgrade(config_for(connection), PREVIOUS)
    assert not set(MOVE_COLUMNS) & move_columns(engine)
    assert "analysis_version" not in {c["name"] for c in inspect(engine).get_columns("game_analyses")}
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM moves")) == 1
        assert connection.scalar(text("SELECT best_uci FROM moves")) == "e2e4"

    with engine.begin() as connection:
        command.upgrade(config_for(connection), "head")
    assert set(MOVE_COLUMNS) <= move_columns(engine)


def test_a_segunda_linha_nao_pode_ser_cp_e_mate_ao_mesmo_tempo(tmp_path):
    url, engine = seed_previous(tmp_path)
    app = create_app(Settings(username="alice", database_url=url))
    with app.state.session_factory.begin() as session:
        session.execute(text("UPDATE moves SET eval_second_cp = -30"))
        session.execute(text("UPDATE moves SET eval_second_cp = NULL, eval_second_mate = 3"))
    with pytest.raises(IntegrityError):
        with app.state.session_factory.begin() as session:
            session.execute(text("UPDATE moves SET eval_second_cp = 10, eval_second_mate = 2"))


def test_colunas_novas_aceitam_nulo_e_a_versao_e_obrigatoria(tmp_path):
    app = create_app(Settings(username="alice", database_url=f"sqlite:///{tmp_path / 'new.db'}"))
    inspector = inspect(app.state.session_factory.kw["bind"])
    moves = {c["name"]: c["nullable"] for c in inspector.get_columns("moves")}
    assert all(moves[name] for name in MOVE_COLUMNS)
    analyses = {c["name"]: c for c in inspector.get_columns("game_analyses")}
    assert analyses["analysis_version"]["nullable"] is False


def test_a_migracao_aponta_para_a_anterior():
    text_ = (VERSIONS_DIR / FILE_NAME).read_text()
    assert f"revision = '{REVISION}'" in text_ and f"down_revision = '{PREVIOUS}'" in text_
