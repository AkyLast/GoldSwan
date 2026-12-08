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


def test_migration_0001_with_data_to_0002_preserves_data_and_checks(tmp_path):
    from datetime import datetime

    from app.db.models import ArchiveMonth, Game

    db_path = tmp_path / "upgrade_0001_to_0002.db"
    db_url = f"sqlite:///{db_path}"
    engine = create_db_engine(db_url)

    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    with engine.begin() as connection:
        alembic_cfg.attributes["connection"] = connection
        command.upgrade(alembic_cfg, "0001")

    assert {"games", "archive_months", "sync_info"} <= set(inspect(engine).get_table_names())
    assert "game_analyses" not in set(inspect(engine).get_table_names())

    # Insere dados no esquema 0001 antes de migrar para 0002
    with engine.begin() as conn:
        conn.execute(
            Game.__table__.insert().values(
                username="alice",
                uuid="g-0001",
                url="https://www.chess.com/game/live/1",
                end_time=datetime(2026, 12, 1, 12, 0),
                color="white",
                opponent="bob",
                user_rating=1500,
                opponent_rating=1490,
                result="win",
                result_detail="win",
                rated=True,
                time_class="rapid",
                time_control="600",
                eco="C50",
                eco_url=None,
                opening_name="Italian Game",
                opening_family="Italian Game",
                pgn="1. e4 e5 1-0",
                raw_json="{}",
            )
        )
        conn.execute(
            ArchiveMonth.__table__.insert().values(
                username="alice",
                month="2026-11",
                complete=True,
                fetched_at=datetime(2026, 12, 8, 12, 0),
            )
        )

    # Sobe o app (que roda upgrade head para 0002) e preserva os dados da 0001
    app = create_app(Settings(username="alice", database_url=db_url))
    tables = set(inspect(engine).get_table_names())
    assert {"game_analyses", "moves"} <= tables

    with app.state.session_factory() as session:
        assert session.scalars(select(Game.uuid)).all() == ["g-0001"]
        assert session.scalars(select(ArchiveMonth.month)).all() == ["2026-11"]

    with engine.connect() as connection:
        alembic_cfg.attributes["connection"] = connection
        command.check(alembic_cfg)
