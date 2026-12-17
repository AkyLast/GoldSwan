from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app import security
from app.config import Settings
from app.main import create_app
from app.services.chesscom import ChessComClient
from app.services.stockfish import EngineNotFound

DEFAULT_DATA_DIRS = (Path(__file__).resolve().parents[1] / "data", Path.cwd() / "data")  # sqlite:///data/treinador.db


@pytest.fixture(autouse=True)
def never_create_default_database():
    """Teste nenhum pode criar `backend/data/`: isso é o banco REAL do usuário (DATABASE_URL padrão).

    Se um teste (ou o app, o alembic, o reclassificar) abrir o banco padrão sem querer, ele falha aqui, pelo nome.
    """
    existed = [folder.exists() for folder in DEFAULT_DATA_DIRS]
    yield
    created = [str(folder) for folder, before in zip(DEFAULT_DATA_DIRS, existed) if not before and folder.exists()]
    assert not created, f"este teste criou o banco padrão do usuário: {created}"


@pytest.fixture(autouse=True)
def accept_testclient_host(monkeypatch):
    """O TestClient chama `http://testserver`: só nos testes esse Host é aceito (em produção a lista é fixa)."""
    monkeypatch.setattr(security, "LOCAL_HOSTS", (*security.LOCAL_HOSTS, "testserver"))


DEFAULT_NOW = datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC)
DEFAULT_END_TIME = int(DEFAULT_NOW.timestamp())


def make_pgn(
    *,
    eco: str | None = "B20",
    eco_url: str | None = "https://www.chess.com/openings/Sicilian-Defense",
    fen: str | None = None,
    moves: str = "1. e4 c5 2. Nf3 d6 1-0",
    result: str = "1-0",
) -> str:
    headers = [
        '[Event "Live Chess"]',
        '[Site "Chess.com"]',
        '[White "alice"]',
        '[Black "bob"]',
        f'[Result "{result}"]',
    ]
    if eco is not None:
        headers.append(f'[ECO "{eco}"]')
    if eco_url is not None:
        headers.append(f'[ECOUrl "{eco_url}"]')
    if fen is not None:
        headers.append('[SetUp "1"]')
        headers.append(f'[FEN "{fen}"]')
    return "\n".join(headers) + ("\n\n" + moves if moves else f"\n\n{result}")


def make_raw_game(
    *,
    uuid: str = "game-1",
    url: str | None = None,
    end_time: int = DEFAULT_END_TIME,
    white: str = "alice",
    black: str = "bob",
    white_result: str = "win",
    black_result: str = "checkmated",
    white_rating: int | None = 1500,
    black_rating: int | None = 1480,
    rules: str = "chess",
    time_class: str = "rapid",
    time_control: str = "600",
    rated: bool = True,
    pgn: str | None = None,
    initial_setup: str | None = None,
) -> dict:
    if pgn is None:
        pgn = make_pgn()
    game: dict = {
        "uuid": uuid,
        "url": url or f"https://www.chess.com/game/live/{uuid}",
        "end_time": end_time,
        "rules": rules,
        "time_class": time_class,
        "time_control": time_control,
        "rated": rated,
        "white": {"username": white, "rating": white_rating, "result": white_result},
        "black": {"username": black, "rating": black_rating, "result": black_result},
    }
    if pgn is not None:
        game["pgn"] = pgn
    if initial_setup is not None:
        game["initial_setup"] = initial_setup
    return game


def no_engine():
    """Motor interativo dos testes que não falam de motor: nenhum Stockfish de verdade é aberto por engano."""
    raise EngineNotFound("sem Stockfish nos testes")


def build_test_app(
    tmp_path: Path,
    *,
    username: str | None = "alice",
    handler: Callable[[httpx.Request], httpx.Response] | None = None,
    now: datetime | Callable[[], datetime] = DEFAULT_NOW,
    sleep_calls: list[float] | None = None,
    interactive_engine_factory=no_engine,
    **settings,
):
    db_path = tmp_path / "test.db"
    clock_fn = now if callable(now) else (lambda: now)

    def default_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    transport = httpx.MockTransport(handler or default_handler)

    def sleep_fn(seconds: float) -> None:
        if sleep_calls is not None:
            sleep_calls.append(seconds)

    app = create_app(
        Settings(username=username, database_url=f"sqlite:///{db_path}", **settings),
        client_factory=lambda: ChessComClient(transport=transport, sleep=sleep_fn),
        clock=clock_fn,
        interactive_engine_factory=interactive_engine_factory,
    )
    return app


def run_sync_and_wait(client: TestClient):
    response = client.post("/api/sync")
    assert client.app.state.sync_manager.wait(timeout=120), "a sincronização não terminou"
    return response


def pytest_configure(config):
    config.addinivalue_line("markers", "desempenho: orçamento de tempo medido com banco sintético")
