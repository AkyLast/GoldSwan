"""Etapa 8: migração 0006 (tabela position_evals) sobre um banco da 0005 com dados, e o downgrade."""

from pathlib import Path

from alembic import command
from sqlalchemy import func, inspect, select, text

from app.config import Settings
from app.db.database import create_db_engine
from app.db.models import Game, PositionEval, Tip
from app.main import create_app
from tests.motor_support import FIXED_NOW
from tests.test_migracao_0005 import OLD_GAME, config_for


def seed_0005(tmp_path):
    url = f"sqlite:///{tmp_path / 'old.db'}"
    engine = create_db_engine(url)
    with engine.begin() as connection:
        command.upgrade(config_for(connection), "0005")
        connection.execute(OLD_GAME)
        connection.execute(text(
            "INSERT INTO tips (username, batch, position, created_at, provider, model, prompt_version, summary_hash,"
            " title, explanation, priority, source_keys, source_json) VALUES ('alice', 1, 1, '2026-12-09 12:00:00',"
            " 'none', 'm', 1, 'h', 't', 'e', 'high', '[]', '[]')"
        ))
    return url, engine


def test_0005_com_dados_sobe_para_0006_sem_perder_nada_e_desce(tmp_path):
    url, engine = seed_0005(tmp_path)
    assert "position_evals" not in set(inspect(engine).get_table_names())

    app = create_app(Settings(username="alice", database_url=url))  # sobe até o head
    assert "position_evals" in set(inspect(engine).get_table_names())
    with engine.connect() as connection:
        command.check(config_for(connection))  # modelos e migração batem
    with app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Game)) == 1
        assert session.scalar(select(func.count()).select_from(Tip)) == 1
        assert session.scalar(select(func.count()).select_from(PositionEval)) == 0  # a migração não grava nada

    with app.state.session_factory.begin() as session:
        session.add(PositionEval(
            epd="e", depth=12, rank=1, cp=20, mate=None, pv_uci="e2e4", engine_version="Stockfish 16",
            created_at=FIXED_NOW.replace(tzinfo=None),
        ))

    with engine.begin() as connection:
        command.downgrade(config_for(connection), "0005")
    assert "position_evals" not in set(inspect(engine).get_table_names())
    with engine.connect() as connection:  # o resto segue intacto
        counts = [connection.scalar(text(f"SELECT count(*) FROM {t}")) for t in ("games", "tips")]
    assert counts == [1, 1]

    with engine.begin() as connection:  # e dá para subir de novo
        command.upgrade(config_for(connection), "head")
    assert "position_evals" in set(inspect(engine).get_table_names())


def test_position_evals_tem_a_chave_unica_e_nenhum_outro_indice(tmp_path):
    app = create_app(Settings(username="alice", database_url=f"sqlite:///{tmp_path / 'new.db'}"))
    engine = app.state.session_factory.kw["bind"]
    inspector = inspect(engine)
    assert [u["column_names"] for u in inspector.get_unique_constraints("position_evals")] == [
        ["epd", "depth", "rank", "engine_version"]
    ]
    assert inspector.get_indexes("position_evals") == [] or all(
        i["unique"] for i in inspector.get_indexes("position_evals")
    )
    columns = {c["name"]: (c["nullable"]) for c in inspector.get_columns("position_evals")}
    assert columns == {
        "id": False, "epd": False, "depth": False, "rank": False, "cp": True, "mate": True,
        "pv_uci": False, "engine_version": False, "created_at": False,
    }


def test_a_migracao_0006_e_a_cabeca_e_vem_depois_da_0005():
    versions = Path(__file__).resolve().parents[1] / "app/db/migrations/versions"
    text_ = (versions / "0006_avaliacoes_de_posicoes.py").read_text()
    assert "revision = '0006'" in text_ and "down_revision = '0005'" in text_
