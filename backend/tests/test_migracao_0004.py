"""Etapa 5: migração 0004 sobre um banco da 0003 com dados, e o downgrade."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import func, inspect, select, text

from app.config import Settings
from app.db.database import create_db_engine
from app.db.models import Game, GameAnalysis, GamePosition, Move, Puzzle, RepertoireMove
from app.main import create_app
from tests.puzzle_support import MATE_FEN, make_puzzle

BACKEND_DIR = Path(__file__).resolve().parents[1]
OLD_GAME = text(
    "INSERT INTO games (username, uuid, url, end_time, color, opponent, result, result_detail,"
    " rated, time_class, time_control, eco, opening_name, opening_family, pgn, raw_json)"
    " VALUES ('alice', :uuid, 'u', '2026-12-01 12:00:00.000000', 'black', 'bob', 'loss', 'resigned',"
    " 1, 'rapid', '600', 'C20', 'Nome', 'Familia', '1. e4 e5 *', '{}')"
)


def config_for(connection) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["connection"] = connection
    return config


def seed_0003(tmp_path):
    url = f"sqlite:///{tmp_path / 'old.db'}"
    engine = create_db_engine(url)
    with engine.begin() as connection:
        command.upgrade(config_for(connection), "0003")
        connection.execute(OLD_GAME, {"uuid": "g1"})
        connection.execute(OLD_GAME, {"uuid": "g2"})
        connection.execute(text("INSERT INTO game_analyses VALUES (1, 'done', NULL, 'SF', 12, '2026-12-08 12:00:00')"))
        connection.execute(text(
            "INSERT INTO moves (game_id, ply, move_number, color, san, uci, fen_before, eval_before_cp,"
            " eval_after_cp, phase, win_chance_loss) VALUES (1, 6, 3, 'black', 'Nf6', 'g8f6', :fen, -20, -900, 'opening', 52.7)"
        ), {"fen": MATE_FEN})
        connection.execute(text(
            "INSERT INTO repertoire_moves VALUES ('alice', 'black', 'epd', 'e7e5', 'e2e4', '2026-12-08 12:00:00')"
        ))
    return url, engine


def test_0003_com_dados_sobe_para_0004_sem_perder_nada_e_desce(tmp_path):
    url, engine = seed_0003(tmp_path)

    app = create_app(Settings(username="alice", database_url=url))  # sobe até a 0004
    with app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Game)) == 2
        assert session.scalar(select(func.count()).select_from(Move)) == 1
        assert session.scalar(select(func.count()).select_from(RepertoireMove)) == 1
        assert session.scalar(select(GameAnalysis.puzzle_version)) == ""  # a análise antiga fica pendente
        assert session.scalar(select(func.count()).select_from(Puzzle)) == 0  # a migração não gera nada
    assert {"puzzles", "training_progress", "puzzle_attempts"} <= set(inspect(engine).get_table_names())
    with engine.connect() as connection:
        command.check(config_for(connection))  # modelos e migração batem

    with app.state.session_factory.begin() as session:  # dados da etapa 5 para o downgrade apagar
        make_puzzle(session, 1, ply=6)
        session.execute(text("INSERT INTO training_progress VALUES (1, 2, '2026-12-12', 1, 1, '2026-12-09', '2026-12-09', '2026-12-09 00:00:00')"))
        session.execute(text("INSERT INTO puzzle_attempts (puzzle_id, attempted_at, attempted_on, move_uci, result, counted) VALUES (1, '2026-12-09 00:00:00', '2026-12-09', 'g7g6', 'correct', 1)"))

    with engine.begin() as connection:
        command.downgrade(config_for(connection), "0003")
    tables = set(inspect(engine).get_table_names())
    assert not {"puzzles", "training_progress", "puzzle_attempts"} & tables
    assert "puzzle_version" not in {c["name"] for c in inspect(engine).get_columns("game_analyses")}
    with engine.connect() as connection:  # o resto segue intacto
        counts = [connection.scalar(text(f"SELECT count(*) FROM {t}")) for t in ("games", "moves", "game_analyses", "repertoire_moves")]
    assert counts == [2, 1, 1, 1]

    with engine.begin() as connection:  # e dá para subir de novo
        command.upgrade(config_for(connection), "head")
    assert "puzzles" in set(inspect(engine).get_table_names())


def test_banco_novo_chega_ao_head_com_colunas_opcionais_para_outros_tipos(tmp_path):
    app = create_app(Settings(username="alice", database_url=f"sqlite:///{tmp_path / 'new.db'}"))
    with app.state.session_factory.begin() as session:
        # Puzzle sem partida (como seria um do Lichess): precisa caber sem migração.
        session.add(Puzzle(
            kind="lichess", status="ready", fen=MATE_FEN, epd="x", color="black", phase="opening", theme="fork",
            solution_uci="g7g6", line_uci="g7g6", generation="x", generated_at=__import__("datetime").datetime(2026, 12, 9),
        ))
    with app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Puzzle).where(Puzzle.game_id.is_(None))) == 1
