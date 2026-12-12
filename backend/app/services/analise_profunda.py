import logging
import math
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

import chess
from sqlalchemy.exc import SQLAlchemyError

from app.services.avaliacoes import DEEP_MIN_DEPTH, PV_MAX_PLIES, EvalCache, EvalLine, NewLine
from app.services.motor_interativo import parse_position
from app.services.stockfish import DeepEngine, EngineCrashed, EngineNotFound, SearchLine, StopFlag

logger = logging.getLogger(__name__)

ABANDON_SECONDS = 15.0
KEEP_SECONDS = 600.0
KEEP_LIMIT = 32
RATE_LIMIT = 30
RATE_WINDOW = 60.0
IDLE_SECONDS = 60.0
KILL_GRACE = 5.0
REAP_SECONDS = 1.0
SHUTDOWN_TIMEOUT = 5.0
ACTIVE = ("queued", "running")
REUSABLE = ("queued", "running", "done")


class DeepNotFound(Exception):
    pass


class DeepQueueFull(Exception):
    pass


class DeepClosed(Exception):
    pass


class DeepRateLimited(Exception):
    def __init__(self, retry_after: int):
        super().__init__(retry_after)
        self.retry_after = retry_after


@dataclass(eq=False)
class DeepJob:
    id: str
    epd: str
    depth: int
    multipv: int
    last_seen: float
    status: str = "queued"
    source: str = "engine"
    engine_version: str | None = None
    terminal: str | None = None
    lines: list[EvalLine] = field(default_factory=list)
    reached: int = 0
    error: str | None = None
    started: float | None = None
    finished: float | None = None
    stopped_at: float | None = None
    stop: StopFlag = field(default_factory=StopFlag)


@dataclass(frozen=True)
class DeepView:
    id: str
    epd: str
    status: str
    requested_depth: int
    requested_multipv: int
    depth: int
    source: str
    engine_version: str | None
    terminal: str | None
    queue_position: int | None
    elapsed: float
    lines: list[EvalLine]
    error: str | None


class DeepAnalysisService:
    def __init__(
        self,
        engine_factory: Callable[[], DeepEngine],
        cache: EvalCache,
        version: Callable[[], str],
        *,
        depth: int = 20,
        multipv: int = 3,
        time_limit: float = 120.0,
        queue_limit: int = 2,
        clock: Callable[[], float] = time.monotonic,
        abandon_seconds: float = ABANDON_SECONDS,
        keep_seconds: float = KEEP_SECONDS,
        keep_limit: int = KEEP_LIMIT,
        rate_limit: int = RATE_LIMIT,
        idle_seconds: float = IDLE_SECONDS,
        kill_grace: float = KILL_GRACE,
        reap_seconds: float = REAP_SECONDS,
    ):
        self._engine_factory = engine_factory
        self._cache = cache
        self._version = version
        self.default_depth = depth
        self.default_multipv = multipv
        self.time_limit = time_limit
        self._queue_limit = queue_limit
        self._clock = clock
        self._abandon_seconds = abandon_seconds
        self._keep_seconds = keep_seconds
        self._keep_limit = keep_limit
        self._rate_limit = rate_limit
        self._idle_seconds = idle_seconds
        self._kill_grace = kill_grace
        self._reap_seconds = reap_seconds

        self._cond = threading.Condition()
        self._jobs: dict[str, DeepJob] = {}
        self._queue: deque[DeepJob] = deque()
        self._accepted: deque[float] = deque()
        self._searching: tuple[DeepEngine, DeepJob, float] | None = None
        self._engine: DeepEngine | None = None
        self._threads: list[threading.Thread] = []
        self._closing = threading.Event()

    @property
    def cache(self) -> EvalCache:
        return self._cache

    def request(
        self, position: "chess.Board | str", depth: int | None = None, multipv: int | None = None
    ) -> DeepView:
        board = parse_position(position)
        depth = depth or self.default_depth
        multipv = multipv or self.default_multipv
        epd = board.epd()
        legal = board.legal_moves.count()
        self.reap()
        with self._cond:
            job = self._find(epd, depth, multipv)
            if job is not None:
                return self._view(job)

        terminal = version = cached = None
        if legal == 0:
            terminal = "checkmate" if board.is_check() else "stalemate"
        else:
            version = self._version()
            cached = self._lookup(epd, version, depth, multipv, legal)

        with self._cond:
            if self._closing.is_set():
                raise DeepClosed()
            job = self._find(epd, depth, multipv)
            if job is not None:
                return self._view(job)
            now = self._clock()
            job = DeepJob(secrets.token_urlsafe(12), epd, depth, multipv, now, engine_version=version)
            if terminal is not None:
                job.status, job.source, job.terminal, job.finished = "done", "rules", terminal, now
            elif cached is not None:
                self._cache.counters.hit()
                job.status, job.source, job.finished = "done", "cache", now
                job.lines, job.reached = cached.lines, cached.depth
            else:
                self._admit(now)
                self._queue.append(job)
                self._start_threads()
                self._cond.notify_all()
            self._jobs[job.id] = job
            self._evict(now)
            return self._view(job)

    def get(self, job_id: str) -> DeepView:
        self.reap()
        with self._cond:
            job = self._jobs.get(job_id)
            if job is None:
                raise DeepNotFound()
            job.last_seen = self._clock()
            return self._view(job)

    def cancel(self, job_id: str) -> None:
        self.reap()
        with self._cond:
            job = self._jobs.get(job_id)
            if job is None:
                raise DeepNotFound()
            if job.status not in ACTIVE:
                return
            self._mark_cancelled(job, self._clock())
        job.stop.set()

    def reap(self) -> None:
        stops: list[StopFlag] = []
        hung: DeepEngine | None = None
        with self._cond:
            now = self._clock()
            for job in list(self._jobs.values()):
                if job.status in ACTIVE and now - job.last_seen > self._abandon_seconds:
                    self._mark_cancelled(job, now)
                    stops.append(job.stop)
            if self._searching is not None:
                engine, job, since = self._searching
                overdue = now - since > self.time_limit + self._kill_grace
                deaf = job.stopped_at is not None and now - job.stopped_at > self._kill_grace
                if overdue or deaf:
                    hung, self._searching = engine, None
            self._evict(now)
        for stop in stops:
            stop.set()
        if hung is not None:
            _kill_quietly(hung)

    def shutdown(self, timeout: float = SHUTDOWN_TIMEOUT) -> None:
        with self._cond:
            if self._closing.is_set():
                return
            self._closing.set()
            now = self._clock()
            active = [job for job in self._jobs.values() if job.status in ACTIVE]
            for job in active:
                self._mark_cancelled(job, now)
            self._cond.notify_all()
            threads = list(self._threads)
        for job in active:
            job.stop.set()
        deadline = time.monotonic() + timeout
        for thread in threads:
            thread.join(max(0.0, deadline - time.monotonic()))
        with self._cond:
            stuck = self._engine
        if stuck is not None:
            _kill_quietly(stuck)
        for thread in threads:
            thread.join(1.0)

    def _find(self, epd: str, depth: int, multipv: int) -> DeepJob | None:
        for job in self._jobs.values():
            if (job.epd, job.depth, job.multipv) == (epd, depth, multipv) and job.status in REUSABLE:
                job.last_seen = self._clock()
                return job
        return None

    def _admit(self, now: float) -> None:
        if sum(job.status in ACTIVE for job in self._jobs.values()) >= 1 + self._queue_limit:
            raise DeepQueueFull()
        while self._accepted and now - self._accepted[0] >= RATE_WINDOW:
            self._accepted.popleft()
        if len(self._accepted) >= self._rate_limit:
            raise DeepRateLimited(max(1, math.ceil(self._accepted[0] + RATE_WINDOW - now)))
        self._accepted.append(now)

    def _mark_cancelled(self, job: DeepJob, now: float) -> None:
        if job.status == "queued":
            self._queue.remove(job)
        job.status, job.stopped_at, job.finished = "cancelled", now, now

    def _evict(self, now: float) -> None:
        finished = sorted(
            (job for job in self._jobs.values() if job.status not in ACTIVE), key=lambda job: job.finished
        )
        excess = len(finished) - self._keep_limit
        for index, job in enumerate(finished):
            if index < excess or now - job.finished >= self._keep_seconds:
                del self._jobs[job.id]

    def _view(self, job: DeepJob) -> DeepView:
        position = self._queue.index(job) + 1 if job.status == "queued" else None
        elapsed = 0.0
        if job.started is not None:
            elapsed = (job.finished if job.finished is not None else self._clock()) - job.started
        return DeepView(
            job.id, job.epd, job.status, job.depth, job.multipv, job.reached, job.source,
            None if job.terminal else job.engine_version, job.terminal, position, elapsed, list(job.lines), job.error,
        )

    def _start_threads(self) -> None:
        if self._threads:
            return
        for name, target in (("analise-profunda", self._worker), ("analise-profunda-vigia", self._watch)):
            thread = threading.Thread(target=target, name=name, daemon=True)
            self._threads.append(thread)
            thread.start()

    def _watch(self) -> None:
        while not self._closing.wait(self._reap_seconds):
            self.reap()

    def _worker(self) -> None:
        try:
            while True:
                job, idle = self._next_job()
                if job is not None:
                    self._run(job)
                elif self._closing.is_set():
                    break
                elif idle:
                    self._close_engine()
        finally:
            self._close_engine()

    def _next_job(self) -> tuple[DeepJob | None, bool]:
        with self._cond:
            if self._closing.is_set():
                return None, False
            if self._queue:
                job = self._queue.popleft()
                job.status, job.started = "running", self._clock()
                return job, False
            has_engine = self._engine is not None
            signaled = self._cond.wait(self._idle_seconds if has_engine else None)
            return None, has_engine and not signaled

    def _run(self, job: DeepJob) -> None:
        legal = chess.Board(job.epd + " 0 1").legal_moves.count()
        cached = self._lookup(job.epd, job.engine_version, job.depth, job.multipv, legal)
        if cached is not None:
            self._cache.counters.hit()
            with self._cond:
                if job.status == "running":
                    job.status, job.source, job.finished = "done", "cache", self._clock()
                    job.lines, job.reached, job.started = cached.lines, cached.depth, None
            return
        self._cache.counters.miss()
        snapshot: list[SearchLine] = []
        name, error = job.engine_version, None
        for attempt in (1, 2):
            if job.stop.is_set():
                break
            snapshot.clear()
            try:
                engine = self._open_engine()
                name = engine.name
                self._search(engine, job, snapshot)
                break
            except EngineNotFound:
                error = "engine_not_found"
                break
            except EngineCrashed as crash:
                cause = type(crash.__cause__).__name__ if crash.__cause__ else "-"
                logger.warning("O motor da análise profunda caiu (tentativa %s): %s", attempt, cause)
                self._close_engine()
                snapshot.clear()
                if attempt == 2 and not job.stop.is_set():
                    error = "engine_failed"
            except Exception as unexpected:
                logger.error("Falha inesperada na análise profunda (%s)", type(unexpected).__name__)
                self._close_engine()
                snapshot.clear()
                error = "engine_failed"
                break
        self._finish(job, name, snapshot, error)

    def _search(self, engine: DeepEngine, job: DeepJob, snapshot: list[SearchLine]) -> None:
        def publish(lines: list[SearchLine]) -> None:
            snapshot[:] = lines
            self._publish(job, lines)

        with self._cond:
            self._searching = (engine, job, self._clock())
        try:
            engine.deep_search(
                chess.Board(job.epd + " 0 1"), job.depth, job.multipv, self.time_limit, job.stop, publish
            )
        finally:
            with self._cond:
                self._searching = None

    def _publish(self, job: DeepJob, lines: list[SearchLine]) -> None:
        depth = min(line.depth for line in lines)
        with self._cond:
            if job.status != "running" or depth < job.reached:
                return
            job.reached = depth
            job.lines = [
                EvalLine(rank, line.evaluation, line.pv[:PV_MAX_PLIES]) for rank, line in enumerate(lines, start=1)
            ]

    def _finish(self, job: DeepJob, name: str, snapshot: list[SearchLine], error: str | None) -> None:
        if snapshot and snapshot[0].depth >= DEEP_MIN_DEPTH:
            try:
                self._cache.store(job.epd, name, snapshot[0].depth, [NewLine(x.evaluation, x.pv) for x in snapshot])
            except SQLAlchemyError as failure:
                logger.warning("Cache de avaliações indisponível na gravação (%s)", type(failure).__name__)
        with self._cond:
            now = self._clock()
            if job.status == "running":
                job.finished = now
                if error is None and job.lines:
                    job.status = "done"
                else:
                    job.status, job.error = "failed", error or "engine_failed"
            result, duration = job.status, now - job.started
        logger.info(
            "análise profunda: depth=%s multipv=%s resultado=%s duração=%d ms",
            job.depth, job.multipv, result, round(duration * 1000),
        )

    def _lookup(self, epd: str, version: str, depth: int, multipv: int, legal: int):
        try:
            return self._cache.lookup(epd, version, depth, multipv, legal)
        except SQLAlchemyError as error:
            logger.warning("Cache de avaliações indisponível na leitura (%s)", type(error).__name__)
            return None

    def _open_engine(self) -> DeepEngine:
        if self._engine is None:
            engine = self._engine_factory()
            with self._cond:
                self._engine = engine
        return self._engine

    def _close_engine(self) -> None:
        with self._cond:
            engine, self._engine = self._engine, None
        if engine is None:
            return
        try:
            engine.close()
        except Exception as error:
            logger.warning("Falha ao fechar o motor da análise profunda (%s)", type(error).__name__)


def _kill_quietly(engine: DeepEngine) -> None:
    try:
        engine.kill()
    except Exception as error:
        logger.warning("Falha ao matar o motor da análise profunda (%s)", type(error).__name__)
