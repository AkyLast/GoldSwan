"""Etapa 10: migração 0008 (contagem de classes por partida) sobre um banco da revisão anterior com dados."""

from alembic import command
from sqlalchemy import inspect, text

from app.config import Settings
from app.main import create_app
from tests.test_migracao_0005 import config_for
from tests.test_migracao_0007 import seed_previous, seed_with_triggers, triggers
from tests.migracao_support import VERSIONS_DIR

REVISION = "0008"
PREVIOUS = "0007"
FILE_NAME = "0008_contagem_de_classes_por_partida.py"
COLUMNS = ("class_counts", "class_counts_key")


def analysis_columns(engine) -> dict:
    return {column["name"]: column for column in inspect(engine).get_columns("game_analyses")}


def test_banco_da_revisao_anterior_sobe_sem_perder_nada_com_as_colunas_nulas_e_desce(tmp_path):
    url, engine = seed_previous(tmp_path)
    with engine.begin() as connection:  # a 0007 ainda não tem a 0008
        command.upgrade(config_for(connection), PREVIOUS)
    assert not set(COLUMNS) & set(analysis_columns(engine))

    app = create_app(Settings(username="alice", database_url=url))
    columns = analysis_columns(engine)
    assert set(COLUMNS) <= set(columns) and all(columns[name]["nullable"] for name in COLUMNS)
    with engine.connect() as connection:
        command.check(config_for(connection))  # modelos e migração batem
        row = connection.execute(text("SELECT status, puzzle_version, analysis_version, class_counts, class_counts_key FROM game_analyses")).one()
        assert tuple(row) == ("done", "1:x", 1, None, None)
        assert connection.scalar(text("SELECT count(*) FROM moves")) == 1
    assert app

    with engine.begin() as connection:
        command.downgrade(config_for(connection), PREVIOUS)
    assert not set(COLUMNS) & set(analysis_columns(engine))
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT status FROM game_analyses")) == "done"
        assert connection.scalar(text("SELECT count(*) FROM moves")) == 1

    with engine.begin() as connection:
        command.upgrade(config_for(connection), "head")
    assert set(COLUMNS) <= set(analysis_columns(engine))


def test_os_gatilhos_sobrevivem_ao_upgrade_e_ao_downgrade_da_0008(tmp_path):
    url, engine = seed_with_triggers(tmp_path)
    expected = {"trg_revision_moves", "trg_revision_game_analyses"}
    create_app(Settings(username="alice", database_url=url))
    assert triggers(engine) == expected
    with engine.begin() as connection:
        connection.execute(text("UPDATE game_analyses SET class_counts_key = 'k'"))
        assert connection.scalar(text("SELECT value FROM revisions_sim WHERE name = 'game_analyses'")) == 1

    with engine.begin() as connection:
        command.downgrade(config_for(connection), PREVIOUS)
    assert triggers(engine) == expected  # DROP COLUMN direto, sem recriar a tabela
    with engine.begin() as connection:
        connection.execute(text("UPDATE game_analyses SET analysis_version = 2"))
        assert connection.scalar(text("SELECT value FROM revisions_sim WHERE name = 'game_analyses'")) == 2


def test_a_migracao_so_acrescenta_colunas_e_aponta_para_a_anterior():
    text_ = (VERSIONS_DIR / FILE_NAME).read_text()
    assert "batch_alter_table" not in text_ and "create_check_constraint" not in text_
    assert text_.count("op.add_column") == 2 and text_.count("op.drop_column") == 2
    assert f"revision = '{REVISION}'" in text_ and f"down_revision = '{PREVIOUS}'" in text_
