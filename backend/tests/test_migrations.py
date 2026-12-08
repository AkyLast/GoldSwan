from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select

from app.config import Settings
from app.db.database import create_db_engine
from app.db.migrate import upgrade_to_head
from app.db.models import SyncInfo
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parents[1]


def test_alembic_upgrade_head_is_idempotent_and_matches_models(tmp_path):
    db_path = tmp_path / "migrated.db"
    db_url = f"sqlite:///{db_path}"

    engine = create_db_engine(db_url)
    upgrade_to_head(engine)

    tables = set(inspect(engine).get_table_names())
    assert {"games", "archive_months", "sync_info", "alembic_version"} <= tables

    # Segunda inicialização do app no mesmo banco não falha e preserva os dados
    app1 = create_app(Settings(username="alice", database_url=db_url))
    with app1.state.session_factory() as session:
        from datetime import datetime

        session.add(SyncInfo(username="alice", last_success_at=datetime(2026, 12, 8, 12, 0, 0)))
        session.commit()

    app2 = create_app(Settings(username="alice", database_url=db_url))
    with app2.state.session_factory() as session:
        assert session.scalars(select(SyncInfo.username)).all() == ["alice"]

    # Modelos batem com a migração (alembic check)
    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    with engine.connect() as connection:
        alembic_cfg.attributes["connection"] = connection
        command.check(alembic_cfg)
