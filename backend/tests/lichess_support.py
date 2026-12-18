import zstandard
from sqlalchemy import text

from app.importar_lichess import main
from app.services.lichess_importacao import HEADER
from tests.puzzle_support import MATE_FEN

QUIET_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
QUIET_MOVES = "e2e4 e7e5"
MATE_MOVES = "g8f6 h5f7"
GAME_URL = "https://lichess.org/segredoURL"


def row(puzzle_id, themes="fork middlegame", *, fen=QUIET_FEN, moves=QUIET_MOVES, rating=1500, deviation=75,
        popularity=95, plays=5000, opening="", url=GAME_URL):
    return ",".join(
        str(value) for value in
        (puzzle_id, fen, moves, rating, deviation, popularity, plays, themes, url, opening, "")
    )


def mate_row(puzzle_id, themes="mate mateIn1", **options):
    return row(puzzle_id, themes, fen=MATE_FEN, moves=MATE_MOVES, **options)


def csv_text(rows, header=None):
    return "\n".join([header or ",".join(HEADER), *rows]) + "\n"


def write_csv(tmp_path, rows, name="puzzles.csv", header=None):
    path = tmp_path / name
    path.write_text(csv_text(rows, header), encoding="utf-8")
    return path


def zstd_frames(*parts: str) -> bytes:
    compressor = zstandard.ZstdCompressor()
    skippable = (0x184D2A50).to_bytes(4, "little") + (4).to_bytes(4, "little") + b"pulo"
    return skippable.join(compressor.compress(part.encode()) for part in parts)


def database(tmp_path, monkeypatch, name="lichess.db") -> str:
    url = f"sqlite:///{tmp_path / name}"
    monkeypatch.setenv("DATABASE_URL", url)
    return url


def run(*args) -> int:
    return main([str(arg) for arg in args])


def catalog(engine):
    with engine.connect() as connection:
        rows = connection.execute(text("SELECT * FROM lichess_puzzles ORDER BY lichess_id")).mappings().all()
    return {item["lichess_id"]: dict(item) for item in rows}
