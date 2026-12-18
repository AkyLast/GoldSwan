import csv
import hashlib
import heapq
import io
import json
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import BinaryIO

import chess
import zstandard
from sqlalchemy import delete, insert
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import LichessImport, LichessPuzzle
from app.services.aberturas import get_theory
from app.services.lichess_aberturas import OpeningFamilies
from app.services.lichess_temas import CATALOG_THEMES

HEADER = [
    "PuzzleId", "FEN", "Moves", "Rating", "RatingDeviation", "Popularity", "NbPlays", "Themes", "GameUrl",
    "OpeningTags", "DailyDate",
]
BUCKET_WIDTH = 200
MAX_FEN = 100
MAX_PLIES = 40
MAX_TAGS = 30
MAX_OPENING = 200
MAX_LINE_CHARS = 4_000
MAX_BYTES = 4 * 1024**3
CHUNK = 1 << 16
PUZZLE_ID = re.compile(r"[A-Za-z0-9]{1,8}")
TAG = re.compile(r"[A-Za-z0-9]{1,30}")
OPENING_TAG = re.compile(r"[A-Za-z0-9_'()-]{1,100}")
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"


class ImportProblem(Exception):
    pass


@dataclass(frozen=True)
class ImportParams:
    per_theme: int = 500
    per_opening: int = 100
    rating_min: int = 600
    rating_max: int = 2599
    min_popularity: int = 90
    min_plays: int = 1000
    max_deviation: int = 90
    seed: int = 0

    @property
    def buckets(self) -> int:
        return (self.rating_max - self.rating_min) // BUCKET_WIDTH + 1


@dataclass(frozen=True, slots=True)
class Candidate:
    lichess_id: str
    fen: str
    moves: str
    rating: int
    popularity: int
    nb_plays: int
    tags: str
    opening: str


@dataclass
class Selection:
    params: ImportParams
    sha256: str = ""
    rows: int = 0
    bad_rows: int = 0
    eligible: int = 0
    invalid: int = 0
    chosen: list[dict] = field(default_factory=list)

    @property
    def per_theme(self) -> Counter:
        return Counter(row["catalog_theme"] for row in self.chosen if row["catalog_theme"])

    @property
    def opening_extras(self) -> int:
        return sum(not row["catalog_theme"] for row in self.chosen)


class HashingReader:
    def __init__(self, stream: BinaryIO):
        self.stream = stream
        self.hash = hashlib.sha256()

    def read(self, size: int = CHUNK) -> bytes:
        data = self.stream.read(size)
        self.hash.update(data)
        return data


def is_zstd(head: bytes) -> bool:
    skippable = len(head) == 4 and head[1:] == b"\x2a\x4d\x18" and 0x50 <= head[0] <= 0x5F
    return head == ZSTD_MAGIC or skippable


def zstd_chunks(first: bytes, reader: HashingReader) -> Iterator[bytes]:
    context = zstandard.ZstdDecompressor()
    frame = context.decompressobj()
    inside = False
    data = first
    try:
        while data:
            while data:
                output = frame.decompress(data)
                if output:
                    yield output
                if frame.eof:
                    data, inside = frame.unused_data, False
                    frame = context.decompressobj()
                else:
                    data, inside = b"", True
            data = reader.read()
    except zstandard.ZstdError:
        raise ImportProblem("o arquivo comprimido está corrompido") from None
    if inside:
        raise ImportProblem("o arquivo comprimido está incompleto")


def plain_chunks(first: bytes, reader: HashingReader) -> Iterator[bytes]:
    data = first
    while data:
        yield data
        data = reader.read()


class ChunkStream(io.RawIOBase):
    def __init__(self, chunks: Iterator[bytes], limit: int):
        self.chunks = chunks
        self.pending = memoryview(b"")
        self.left = limit

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:
        while not self.pending:
            chunk = next(self.chunks, None)
            if chunk is None:
                return 0
            self.left -= len(chunk)
            if self.left < 0:
                raise ImportProblem("o arquivo descomprimido passa do tamanho máximo")
            self.pending = memoryview(chunk)
        size = min(len(buffer), len(self.pending))
        buffer[:size] = self.pending[:size]
        self.pending = self.pending[size:]
        return size


def bounded_lines(text: io.TextIOBase) -> Iterator[str]:
    while line := text.readline(MAX_LINE_CHARS):
        if len(line) == MAX_LINE_CHARS and not line.endswith("\n"):
            raise ImportProblem("o arquivo tem uma linha grande demais")
        yield line


def csv_rows(reader: HashingReader) -> Iterator[list[str]]:
    first = reader.read()
    while 0 < len(first) < 4:
        more = reader.read()
        if not more:
            break
        first += more
    chunks = zstd_chunks(first, reader) if is_zstd(first[:4]) else plain_chunks(first, reader)
    stream = io.BufferedReader(ChunkStream(chunks, MAX_BYTES), CHUNK)
    text = io.TextIOWrapper(stream, encoding="utf-8", errors="replace", newline="")
    return csv.reader(bounded_lines(text))


def draw_key(seed: int, lichess_id: str) -> int:
    return int.from_bytes(hashlib.blake2b(f"{seed}:{lichess_id}".encode(), digest_size=8).digest())


class Sample:

    def __init__(self, size: int):
        self.size = size
        self.heaps: dict[tuple[str, int], list] = {}
        self.totals: Counter = Counter()

    def add(self, theme: str, bucket: int, key: int, candidate: Candidate) -> None:
        self.totals[theme] += 1
        heap = self.heaps.setdefault((theme, bucket), [])
        entry = (-key, candidate.lichess_id, candidate)
        if len(heap) < self.size:
            heapq.heappush(heap, entry)
        elif entry > heap[0]:
            heapq.heapreplace(heap, entry)

    def ordered(self, theme: str, bucket: int) -> Iterator[Candidate]:
        for _, _, candidate in sorted(self.heaps.get((theme, bucket), []), reverse=True):
            yield candidate


def read_candidate(row: list[str], params: ImportParams) -> Candidate | None:
    if len(row) != len(HEADER):
        raise ValueError("colunas")
    puzzle_id, fen, moves, rating, deviation, popularity, plays, themes, _url, opening, _daily = row
    rating, deviation, popularity, plays = int(rating), int(deviation), int(popularity), int(plays)
    if not (
        params.rating_min <= rating <= params.rating_max
        and popularity >= params.min_popularity
        and plays >= params.min_plays
        and deviation <= params.max_deviation
    ):
        return None
    if not PUZZLE_ID.fullmatch(puzzle_id) or len(fen) > MAX_FEN or len(moves) > MAX_PLIES * 6:
        raise ValueError("campo")
    return Candidate(puzzle_id, fen, moves, rating, popularity, plays, themes, opening)


def opening_tags(text: str) -> str | None:
    kept: list[str] = []
    for tag in text.split():
        if OPENING_TAG.fullmatch(tag) and len(" ".join([*kept, tag])) <= MAX_OPENING:
            kept.append(tag)
    return " ".join(kept) or None


def is_mate_tag(tag: str) -> bool:
    return tag == "mate" or tag.startswith("mateIn") or tag.endswith("Mate")


def validate(candidate: Candidate) -> dict | None:
    tags = candidate.tags.split()
    if not tags or len(tags) > MAX_TAGS or not all(TAG.fullmatch(tag) for tag in tags):
        return None
    moves = candidate.moves.split()
    if not 2 <= len(moves) <= MAX_PLIES or len(moves) % 2:
        return None
    try:
        board = chess.Board(candidate.fen)
        if not board.is_valid():
            return None
        for uci in moves:
            move = chess.Move.from_uci(uci)
            if move not in board.legal_moves:
                return None
            board.push(move)
    except ValueError:
        return None
    if any(map(is_mate_tag, tags)) and not board.is_checkmate():
        return None
    return {
        "lichess_id": candidate.lichess_id,
        "fen": candidate.fen,
        "moves": " ".join(moves),
        "rating": candidate.rating,
        "popularity": candidate.popularity,
        "nb_plays": candidate.nb_plays,
        "tags": " ".join(tags),
        "opening": opening_tags(candidate.opening),
    }


def pick(
    group: str, wanted_total: int, sample: Sample, params: ImportParams, taken: set[str], selection: Selection,
    catalog_theme: str,
) -> None:
    buckets = range(params.buckets)
    share, extra = divmod(wanted_total, params.buckets)
    pools = [sample.ordered(group, bucket) for bucket in buckets]

    def take(bucket: int, wanted: int) -> int:
        got = 0
        while got < wanted and (candidate := next(pools[bucket], None)) is not None:
            if candidate.lichess_id in taken:
                continue
            taken.add(candidate.lichess_id)
            row = validate(candidate)
            if row is None:
                selection.invalid += 1
                continue
            selection.chosen.append({**row, "catalog_theme": catalog_theme})
            got += 1
        return got

    missing = []
    for bucket in buckets:
        wanted = share + (bucket < extra)
        missing.append(wanted - take(bucket, wanted))
    for bucket in buckets:
        for distance in range(1, params.buckets):
            for neighbor in (bucket - distance, bucket + distance):
                if missing[bucket] and neighbor in buckets:
                    missing[bucket] -= take(neighbor, missing[bucket])


def complete_openings(
    sample: Sample, families: OpeningFamilies, params: ImportParams, taken: set[str], selection: Selection
) -> None:
    covered = Counter(families.of_opening(row["opening"]) for row in selection.chosen if row["opening"])
    for family in sorted(sample.totals):
        pick(family, max(params.per_opening - covered[family], 0), sample, params, taken, selection, "")


def select_puzzles(stream: BinaryIO, params: ImportParams) -> Selection:
    reader = HashingReader(stream)
    rows = csv_rows(reader)
    selection = Selection(params)
    sample = Sample(params.per_theme)
    openings = Sample(params.per_opening)
    families = OpeningFamilies(get_theory())
    themes_wanted = set(CATALOG_THEMES)
    try:
        if next(rows, None) != HEADER:
            raise ImportProblem("o cabeçalho não é o do arquivo de puzzles do Lichess")
        for row in rows:
            selection.rows += 1
            try:
                candidate = read_candidate(row, params)
            except ValueError:
                selection.bad_rows += 1
                continue
            if candidate is None:
                continue
            themes = themes_wanted.intersection(candidate.tags.split())
            opening = opening_tags(candidate.opening) if params.per_opening else None
            if not themes and not opening:
                continue
            selection.eligible += 1
            key = draw_key(params.seed, candidate.lichess_id)
            bucket = (candidate.rating - params.rating_min) // BUCKET_WIDTH
            for theme in themes:
                sample.add(theme, bucket, key, candidate)
            if opening:
                openings.add(families.of_opening(opening), bucket, key, candidate)
    except csv.Error:
        raise ImportProblem("o arquivo não é um CSV válido") from None
    selection.sha256 = reader.hash.hexdigest()
    taken: set[str] = set()
    for theme in sorted(CATALOG_THEMES, key=lambda name: (sample.totals[name], name)):
        pick(theme, params.per_theme, sample, params, taken, selection, theme)
    complete_openings(openings, families, params, taken, selection)
    return selection


def save_catalog(session_factory: sessionmaker[Session], selection: Selection, now: datetime) -> None:
    with session_factory.begin() as session:
        session.execute(delete(LichessPuzzle))
        session.execute(insert(LichessPuzzle), selection.chosen)
        session.add(LichessImport(
            imported_at=now, source_sha256=selection.sha256, puzzles=len(selection.chosen),
            params=json.dumps(asdict(selection.params), sort_keys=True),
        ))
