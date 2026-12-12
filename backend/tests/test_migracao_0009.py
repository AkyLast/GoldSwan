from alembic import command
from sqlalchemy import inspect, text

from app.config import Settings
from app.main import create_app
from tests.migracao_support import VERSIONS_DIR
from tests.test_migracao_0005 import config_for
from tests.test_migracao_0007 import seed_previous, triggers

REVISION = "0009"
PREVIOUS = "0008"
FILE_NAME = "0009_precisao_por_partida.py"
COLUMNS = ("accuracy_user", "accuracy_opponent", "accuracy_key")
TABLES = (
    "games", "game_positions", "game_analyses", "moves", "puzzles", "training_progress", "puzzle_attempts",
    "repertoire_moves",
)
EVENTS = ("insert", "update", "delete")
EXPECTED_TRIGGERS = {f"trg_revision_{table}_{event}" for table in TABLES for event in EVENTS}


def analysis_columns(engine) -> dict:
    return {column["name"]: column for column in inspect(engine).get_columns("game_analyses")}


def seed_with_24_triggers(tmp_path):
    url, engine = seed_previous(tmp_path)
    with engine.begin() as connection:
        command.upgrade(config_for(connection), PREVIOUS)
        connection.execute(text("CREATE TABLE data_revisions (table_name TEXT PRIMARY KEY, revision INTEGER)"))
        for table in TABLES:
            connection.execute(text(f"INSERT INTO data_revisions VALUES ('{table}', 0)"))
            for event in EVENTS:
                connection.execute(text(
                    f"CREATE TRIGGER trg_revision_{table}_{event} AFTER {event.upper()} ON {table} "
                    f"BEGIN UPDATE data_revisions SET revision = revision + 1 WHERE table_name = '{table}'; END"
                ))
    return url, engine


def revisions(engine) -> dict:
    with engine.connect() as connection:
        return dict(connection.execute(text("SELECT table_name, revision FROM data_revisions")).all())


def test_banco_da_revisao_anterior_sobe_sem_perder_nada_com_as_colunas_nulas_e_desce(tmp_path):
    url, engine = seed_previous(tmp_path)
    with engine.begin() as connection:
        command.upgrade(config_for(connection), PREVIOUS)
    assert not set(COLUMNS) & set(analysis_columns(engine))

    create_app(Settings(username="alice", database_url=url))
    columns = analysis_columns(engine)
    assert set(COLUMNS) <= set(columns) and all(columns[name]["nullable"] for name in COLUMNS)
    with engine.connect() as connection:
        command.check(config_for(connection))
        row = connection.execute(text(
            "SELECT status, puzzle_version, analysis_version, accuracy_user, accuracy_opponent, accuracy_key FROM game_analyses"
        )).one()
        assert tuple(row) == ("done", "1:x", 1, None, None, None)
        assert connection.scalar(text("SELECT count(*) FROM moves")) == 1

    with engine.begin() as connection:
        command.downgrade(config_for(connection), PREVIOUS)
    assert not set(COLUMNS) & set(analysis_columns(engine))
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT status FROM game_analyses")) == "done"
        assert connection.scalar(text("SELECT count(*) FROM moves")) == 1

    with engine.begin() as connection:
        command.upgrade(config_for(connection), "head")
    assert set(COLUMNS) <= set(analysis_columns(engine))


def test_os_24_gatilhos_sobrevivem_ao_upgrade_ao_downgrade_e_ao_upgrade_de_novo(tmp_path):
    url, engine = seed_with_24_triggers(tmp_path)
    assert len(EXPECTED_TRIGGERS) == 24 and triggers(engine) == EXPECTED_TRIGGERS
    before = revisions(engine)

    create_app(Settings(username="alice", database_url=url))
    assert triggers(engine) == EXPECTED_TRIGGERS
    assert revisions(engine) == before

    with engine.begin() as connection:
        command.downgrade(config_for(connection), PREVIOUS)
    assert triggers(engine) == EXPECTED_TRIGGERS
    assert not set(COLUMNS) & set(analysis_columns(engine))
    assert revisions(engine) == before

    with engine.begin() as connection:
        command.upgrade(config_for(connection), "head")
    assert triggers(engine) == EXPECTED_TRIGGERS
    assert revisions(engine) == before

    with engine.begin() as connection:
        connection.execute(text("UPDATE game_analyses SET accuracy_key = 'k'"))
    assert revisions(engine)["game_analyses"] == before["game_analyses"] + 1


def test_a_migracao_so_acrescenta_colunas_e_aponta_para_a_anterior():
    text_ = (VERSIONS_DIR / FILE_NAME).read_text()
    assert "batch_alter_table" not in text_ and "create_check_constraint" not in text_ and "create_table" not in text_
    assert text_.count("op.add_column") == 3 and text_.count("op.drop_column") == 3
    assert f"revision = '{REVISION}'" in text_ and f"down_revision = '{PREVIOUS}'" in text_
