"""Etapa 6: migração 0005 (tabela tips) sobre um banco da 0004 com dados, e o downgrade."""

from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import func, inspect, select, text

from app.config import Settings
from app.db.database import create_db_engine
from app.db.models import Game, Puzzle, Tip
from app.main import create_app
from tests.puzzle_support import MATE_FEN

BACKEND_DIR = Path(__file__).resolve().parents[1]
OLD_GAME = text(
    "INSERT INTO games (username, uuid, url, end_time, color, opponent, result, result_detail,"
    " rated, time_class, time_control, eco, opening_name, opening_family, pgn, raw_json)"
    " VALUES ('alice', 'g1', 'u', '2026-12-01 12:00:00.000000', 'black', 'bob', 'loss', 'resigned',"
    " 1, 'rapid', '600', 'C20', 'Nome', 'Familia', '1. e4 e5 *', '{}')"
)


def config_for(connection) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["connection"] = connection
    return config


def seed_0004(tmp_path):
    url = f"sqlite:///{tmp_path / 'old.db'}"
    engine = create_db_engine(url)
    with engine.begin() as connection:
        command.upgrade(config_for(connection), "0004")
        connection.execute(OLD_GAME)
        connection.execute(text("INSERT INTO game_analyses VALUES (1, 'done', NULL, 'SF', 12, '2026-12-08 12:00:00', '1:x')"))
        connection.execute(text(
            "INSERT INTO puzzles (kind, game_id, ply, status, fen, epd, color, phase, theme, loss, solution_uci,"
            " line_uci, generation, generated_at) VALUES ('own_mistake', 1, 6, 'ready', :fen, 'e', 'black',"
            " 'opening', 'mate', 52.7, 'g7g6', 'g7g6', '1:x', '2026-12-08 12:00:00')"
        ), {"fen": MATE_FEN})
        connection.execute(text("INSERT INTO training_progress VALUES (1, 2, '2026-12-12', 1, 1, '2026-12-09', '2026-12-09', '2026-12-09 00:00:00')"))
    return url, engine


def test_0004_com_dados_sobe_para_0005_sem_perder_nada_e_desce(tmp_path):
    url, engine = seed_0004(tmp_path)
    assert "tips" not in set(inspect(engine).get_table_names())

    app = create_app(Settings(username="alice", database_url=url))  # sobe até o head (0005)
    assert {"tips", "puzzles", "training_progress"} <= set(inspect(engine).get_table_names())
    with engine.connect() as connection:
        command.check(config_for(connection))  # modelos e migração batem
    with app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Game)) == 1
        assert session.scalar(select(func.count()).select_from(Puzzle)) == 1
        assert session.scalar(select(func.count()).select_from(Tip)) == 0  # a migração não gera nada

    with app.state.session_factory.begin() as session:
        session.add(Tip(
            username="alice", batch=1, position=1, created_at=datetime(2026, 12, 9), provider="anthropic", model="m", prompt_version=1,
            summary_hash="a" * 64, time_class=None, title="t", explanation="e", priority="high",
            source_keys="[]", source_json="[]", action_json=None,
        ))
    with app.state.session_factory() as session:
        assert session.scalar(select(Tip.feedback)) is None  # voto começa vazio

    with engine.begin() as connection:
        command.downgrade(config_for(connection), "0004")
    assert "tips" not in set(inspect(engine).get_table_names())
    with engine.connect() as connection:  # o resto segue intacto
        counts = [connection.scalar(text(f"SELECT count(*) FROM {t}")) for t in ("games", "game_analyses", "puzzles", "training_progress")]
    assert counts == [1, 1, 1, 1]

    with engine.begin() as connection:  # e dá para subir de novo
        command.upgrade(config_for(connection), "head")
    assert "tips" in set(inspect(engine).get_table_names())


def test_tips_tem_os_indices_e_a_unicidade_do_contrato(tmp_path):
    app = create_app(Settings(username="alice", database_url=f"sqlite:///{tmp_path / 'new.db'}"))
    engine = app.state.session_factory.kw["bind"]
    indexes = {i["name"]: i["column_names"] for i in inspect(engine).get_indexes("tips")}
    assert indexes == {
        "ix_tips_username_batch": ["username", "batch"], "ix_tips_created_at": ["created_at"],
        "ix_tips_username_summary_hash_prompt_version_provider_model":
            ["username", "summary_hash", "prompt_version", "provider", "model"],
    }
    uniques = [u["column_names"] for u in inspect(engine).get_unique_constraints("tips")]
    assert ["batch", "position"] in uniques
