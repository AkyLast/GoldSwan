"""Motor interativo (etapa 8): Stockfish dedicado a quem está esperando na tela, mais o cache.

Contrato: docs/API.md, "Etapa 8". Resumo do desenho:

- Threads do próprio processo, cada uma dona de UM processo Stockfish (mesmo desenho da fila de análise,
  ADR-007), mas com fila e motores SEPARADOS: o interativo nunca espera a fila de análise.
- O motor só abre quando há trabalho (a subida do app não custa nada) e fecha depois de um tempo parado.
- Trabalho = busca com uma CHAVE (posição, profundidade, MultiPV...). Pedidos com a mesma chave viram um
  trabalho só; repetir o pedido (polling) renova o "último pedido" do trabalho. Quem ninguém pede há `ttl`
  segundos some da fila antes de rodar.
- Ordem: menor número de prioridade primeiro; entre iguais, o pedido mais recente. Sem preempção.
- Motor que cai: a busca é refeita uma vez com um processo novo; caiu de novo, o trabalho falha (e a falha
  fica `failure_ttl` s na memória, para o polling não martelar o motor).

Regra que evita corridas (não quebrar): fila, registro de trabalhos, estado dos trabalhos e contadores só
mudam com `_cond` (o cadeado). Quem busca grava no cache e SÓ DEPOIS tira o trabalho do registro; assim, quem
não acha o trabalho no registro encontra o resultado no cache. O trabalho ainda consulta o cache logo antes
de buscar, o que fecha a janela entre "a rota olhou o cache" e "o trabalho entrou na fila".

Erro do banco ao ler/gravar o cache NUNCA derruba a avaliação: o resultado calculado é devolvido mesmo assim
(só se perde a economia do cache), o motor continua aberto e a falha não é lembrada como se fosse do motor.
O que o cache não guarda (resultado truncado, `evaluate_moves`, gravação que falhou) fica retido por `ttl`
segundos em `_finished`, no máximo `FINISHED_LIMIT`: quem faz polling não recomeça uma busca de 30 s.
"""

import logging
import threading
import time
from collections.abc import Callable, Hashable
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from enum import IntEnum
from typing import Any

import chess
from sqlalchemy.exc import SQLAlchemyError

from app.clock import utcnow
from app.services.avaliacoes import DEEP_MIN_DEPTH, EvalCache, EvalLine, EvalResult, NewLine
from app.services.classificador import Evaluation
from app.services.stockfish import EngineCrashed, EngineNotFound, SearchEngine, SearchLine, StopFlag

logger = logging.getLogger(__name__)

MAX_DEPTH = 30  # limites do serviço (as rotas são mais estreitas)
MAX_MULTIPV = 8
IDLE_SECONDS = 300.0  # sem trabalho: o processo Stockfish fecha (a thread continua)
FAILURE_TTL = 10.0  # uma falha fica lembrada por este tempo
KILL_GRACE = 5.0  # motor que não responde até `time_limit` + isto é morto
SHUTDOWN_TIMEOUT = 5.0
DEFAULT_TTL = 10.0  # trabalho de rota que ninguém repete por este tempo é descartado
FINISHED_LIMIT = 64  # resultados concluídos lembrados ao mesmo tempo (os velhos saem antes)
LIVE_MIN_DEPTH = 10
ABANDON_SECONDS = 1.5
PANEL_LIMIT = 64
# Textos FIXOS para o `last_error` do status: nada de caminho do Stockfish, FEN ou mensagem de biblioteca.
NOT_FOUND_MESSAGE = "O Stockfish não foi encontrado ou não iniciou."
CRASH_MESSAGE = "O motor caiu durante uma busca."

STATUS_REASONS = {  # nomes de chess.Status (python-chess 2) -> motivo em português
    "EMPTY_BOARD": "o tabuleiro está vazio",
    "MISSING_KING": "falta um rei",
    "TOO_MANY_KINGS": "há reis demais",
    "TOO_MUCH_MATERIAL": "há peças ou peões demais",
    "PAWNS_ON_BACKRANK": "há peão na primeira ou na última fileira",
    "INVALID_CASTLING_RIGHTS": "os direitos de roque não combinam com as peças",
    "INVALID_EP_SQUARE": "a casa de en passant é impossível",
    "OPPOSITE_CHECK": "o lado que não joga está em xeque",
    "IMPOSSIBLE_CHECK": "o xeque é impossível",
}


class Priority(IntEnum):
    HIGH = 0
    NORMAL = 1
    LOW = 2


class InvalidPosition(Exception):
    """FEN que não se lê ou posição ilegal. A mensagem já vem em português, para o usuário."""


class EngineFailed(Exception):
    """O motor caiu duas vezes seguidas nesta busca (ou o serviço está desligando)."""


class QueueFull(Exception):
    """Fila cheia de trabalhos que não expiram: nada pode ser expulso."""


@dataclass(eq=False)  # identidade: dois trabalhos nunca são "iguais" (entram em conjuntos e em remove())
class Job:
    key: Hashable
    task: Callable[[Any, StopFlag], Any]
    priority: Priority
    ttl: float | None  # None: nunca expira (só sai por cancel())
    time_limit: float
    last_requested: float
    created: float
    state: str = "queued"  # queued | running | done | failed | cancelled
    result: Any = None
    error: Exception | None = None
    stop: StopFlag = field(default_factory=StopFlag)
    done: threading.Event = field(default_factory=threading.Event)
    live: bool = False
    speculative: bool = False
    anchored: bool = False
    waiters: int = 0
    partial: tuple[int, tuple[SearchLine, ...]] | None = None


@dataclass(frozen=True)
class Pending:
    """A busca existe mas não terminou. Repetir o pedido (mesma chave) continua de onde parou."""

    key: Hashable
    state: str  # "queued" | "running"
    queue_position: int | None  # 1 = a próxima a rodar
    job: Job  # quem quiser esperar de verdade pode usar job.done.wait()
    partial: tuple[int, tuple[SearchLine, ...]] | None = None


@dataclass(frozen=True)
class MovesResult:
    """Melhor linha entre APENAS os lances pedidos (searchmoves)."""

    epd: str
    depth: int
    evaluation: Evaluation  # das brancas
    pv: list[chess.Move]
    engine_version: str


@dataclass(frozen=True)
class EngineStatus:
    available: bool
    version: str | None
    state: str  # idle | busy | unavailable
    workers: int
    engines_running: int
    busy: int
    queued: int
    queue_limit: int
    time_limit: float
    searches_run: int
    restarts: int
    last_error: dict | None
    cache_rows: int
    cache_max_rows: int
    cache_hits: int
    cache_misses: int


def parse_position(position: "chess.Board | str") -> chess.Board:
    """Posição canônica: só o EPD vale (sem relógios nem histórico), com 0 e 1 nos contadores."""
    if isinstance(position, str):
        if len(position) > 100:
            raise InvalidPosition("FEN inválida: não foi possível ler a posição.")
        try:
            board = chess.Board(position)
        except ValueError as error:
            raise InvalidPosition("FEN inválida: não foi possível ler a posição.") from error
    else:
        board = position
    status = board.status()
    if status:  # Status.VALID é zero
        reasons = [text for name, text in STATUS_REASONS.items() if status & chess.Status[name]]
        reasons = reasons or ["a posição é impossível"]
        raise InvalidPosition(f"Posição ilegal: {', '.join(reasons)}.")
    return chess.Board(board.epd() + " 0 1")


class EngineService:
    def __init__(
        self,
        engine_factory: Callable[[], SearchEngine],
        cache: EvalCache,
        *,
        workers: int = 1,
        queue_limit: int = 32,
        time_limit: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
        utc_clock: Callable[[], datetime] = utcnow,
        idle_seconds: float = IDLE_SECONDS,
        failure_ttl: float = FAILURE_TTL,
        kill_grace: float = KILL_GRACE,
    ):
        self._engine_factory = engine_factory
        self._cache = cache
        self._workers = workers
        self._queue_limit = queue_limit
        self._time_limit = time_limit
        self._clock = clock  # para expirar trabalhos e lembrar falhas; os testes podem trocar
        self._utc_clock = utc_clock
        self._idle_seconds = idle_seconds
        self._failure_ttl = failure_ttl
        self._kill_grace = kill_grace

        self._cond = threading.Condition()  # protege TUDO o que vem abaixo
        self._jobs: dict[Hashable, Job] = {}  # na fila ou rodando (a chave deduplica)
        self._panels: dict[str, tuple[Hashable, float]] = {}
        self._queue: list[Job] = []
        self._running: set[Job] = set()
        self._failed: dict[Hashable, tuple[Exception, float]] = {}
        self._finished: dict[Hashable, tuple[Job, float]] = {}  # concluídos de rota, por `ttl`
        self._engine_down: tuple[Exception, float] | None = None
        self._threads: list[threading.Thread] = []
        self._open: set[SearchEngine] = set()
        self._closed = False
        self._version: str | None = None
        self._searches_run = 0
        self._restarts = 0
        self._crashed_engine = False  # o último processo caiu: o próximo que abrir conta como reinício
        self._last_error: dict | None = None
        self._probe_lock = threading.Lock()  # uma sondagem de versão por vez

    # ------------------------------------------------------------------ interface pública

    def evaluate(
        self,
        position: "chess.Board | str",
        depth: int,
        multipv: int = 1,
        *,
        wait: float = 0.0,
        priority: Priority = Priority.NORMAL,
        time_limit: float | None = None,
        ttl: float | None = DEFAULT_TTL,
        exact_depth: bool = False,
        prefetch: bool = False,
        panel: str | None = None,
    ) -> "EvalResult | Pending":
        """Avaliação da posição: do cache, ou de uma busca (espera até `wait` s; senão `Pending`).

        `exact_depth`: o cache só serve com a profundidade IGUAL à pedida (e não "ou mais"). Para quem compara
        duas avaliações (o `loss` dos filhos da árvore): as duas precisam ter a mesma profundidade.
        """
        _check_limits(depth, multipv)
        board = parse_position(position)
        epd = board.epd()
        legal = board.legal_moves.count()
        limit = time_limit or self._time_limit
        key = ("eval", epd, depth, multipv, limit, "exact") if exact_depth else ("eval", epd, depth, multipv, limit)
        anchored = panel is None and not prefetch
        with self._moving_panel(panel, key):
            if legal == 0:  # mate ou afogamento: nem o motor nem o cache
                terminal = "checkmate" if board.is_check() else "stalemate"
                return EvalResult(epd, 0, depth, multipv, [], "rules", False, None, terminal)

            job = self._join(key, priority, prefetch, anchored)
            if job is None:
                version = self._engine_version()
                cached = self._lookup(epd, version, depth, multipv, legal, exact_depth)
                if cached is not None:
                    self._cache.counters.hit()
                    return EvalResult(epd, cached.depth, depth, multipv, cached.lines, "cache", False, version)
                task = self._eval_task(epd, depth, multipv, legal, limit, exact_depth)
                job, _created = self._create(
                    key, task, priority, ttl, limit, live=True, speculative=prefetch, anchored=anchored
                )
        return self._wait(job, wait)

    def peek(self, position: "chess.Board | str", depth: int, multipv: int = 1) -> EvalResult | None:
        """Só lê o cache: nunca liga o motor. `None` também quando a versão do motor ainda é desconhecida
        (nenhum motor abriu desde que o servidor subiu)."""
        _check_limits(depth, multipv)
        board = parse_position(position)
        legal = board.legal_moves.count()
        version = self._version
        if legal == 0 or version is None:
            return None
        epd = board.epd()
        cached = self._lookup(epd, version, depth, multipv, legal)
        if cached is None:
            return None
        return EvalResult(epd, cached.depth, depth, multipv, cached.lines, "cache", False, version)

    def evaluate_moves(
        self,
        position: "chess.Board | str",
        moves: list[chess.Move],
        depth: int,
        *,
        wait: float = 0.0,
        priority: Priority = Priority.HIGH,
        time_limit: float | None = None,
        ttl: float | None = DEFAULT_TTL,
    ) -> "MovesResult | Pending | None":
        """A melhor linha só entre `moves` (searchmoves). NÃO usa o cache. `None`: o motor não achou linha."""
        _check_limits(depth, 1)
        board = parse_position(position)
        if not moves or any(move not in board.legal_moves for move in moves):
            raise InvalidPosition("Lance ilegal na posição.")
        limit = time_limit or self._time_limit
        epd = board.epd()

        def task(engine: SearchEngine, stop: StopFlag):
            with self._watchdog(engine, limit):
                lines = engine.search(board, depth, 1, limit, stop, root_moves=list(moves))
            if lines is None:
                return None
            if not lines:
                return NO_LINE
            self._count_search()
            return MovesResult(epd, lines[0].depth, lines[0].evaluation, lines[0].pv, engine.name)

        key = ("moves", epd, tuple(sorted(move.uci() for move in moves)), depth, limit)
        job, _created = self._create(key, task, priority, ttl, limit)
        outcome = self._wait(job, wait)
        return None if outcome is NO_LINE else outcome

    def submit(
        self,
        key: Hashable,
        task: Callable[[SearchEngine, StopFlag], Any],
        *,
        priority: Priority,
        wait: float = 0.0,
        ttl: float | None = None,
        time_limit: float | None = None,
    ) -> "Any | Pending":
        """Gancho genérico (o bot da etapa 12): roda `task(engine, stop)` no motor dedicado, com a mesma
        fila, prioridade, trava de tempo e tratamento de queda. A tarefa que mexer em opções UCI deve
        restaurá-las num `finally`. Devolve o que a tarefa devolveu, ou `Pending`.
        """
        limit = time_limit or self._time_limit

        def guarded(engine: SearchEngine, stop: StopFlag):
            with self._watchdog(engine, limit):  # a tarefa do chamador é só a busca (e opções UCI): vale o limite todo
                return task(engine, stop)

        job, _created = self._create(("task", key), guarded, priority, ttl, limit)
        return self._wait(job, wait)

    @contextmanager
    def batch(self):
        """Vários pedidos entram na fila antes de qualquer worker pegar um: a ordem de serviço vale.

        Sem isto, com o motor ocioso, o primeiro pedido começa na hora e a "ordem" (o mais recente primeiro)
        só vale para os outros. Só com `wait=0`: dentro do bloco o cadeado está preso e esperar travaria tudo.

        A versão do motor é resolvida ANTES de prender o cadeado: a sondagem segura `_probe_lock` e depois pede
        `_cond`; entrar com `_cond` e pedir `_probe_lock` inverteria a ordem e as duas threads ficariam presas.
        """
        self._engine_version()
        with self._cond:
            yield

    def cancel(self, key: Hashable) -> bool:
        """Tira da fila, ou manda `stop` na busca em andamento (o resultado é descartado e nada vai ao
        cache). `key` é a de `Pending.key`. Falso se não há esse trabalho."""
        with self._cond:
            self._finished.pop(key, None)
            job = self._jobs.get(key)
            if job is None:
                return False
            if job.state == "queued":
                self._queue.remove(job)
                self._settle(job, "cancelled")
                return True
            stopping = job
        stopping.stop.set()  # fora do lock: acorda a busca (UCI stop)
        return True

    def version(self) -> str:
        return self._engine_version()

    def status(self, probe: bool = True) -> EngineStatus:
        """Estado do serviço. A primeira chamada abre e fecha UM motor só para ler a versão."""
        if probe and self._version is None:
            try:
                self._engine_version()
            except EngineNotFound:
                pass
        rows = self._rows_for_status()
        with self._cond:
            version = self._version
            down = self._engine_down is not None and self._clock() - self._engine_down[1] < self._failure_ttl
            busy, queued = len(self._running), len(self._queue)
            state = "unavailable" if version is None and down else ("busy" if busy or queued else "idle")
            return EngineStatus(
                available=version is not None,
                version=version,
                state=state,
                workers=self._workers,
                engines_running=len(self._open),
                busy=busy,
                queued=queued,
                queue_limit=self._queue_limit,
                time_limit=self._time_limit,
                searches_run=self._searches_run,
                restarts=self._restarts,
                last_error=dict(self._last_error) if self._last_error else None,
                cache_rows=rows,
                cache_max_rows=self._cache.max_rows,
                cache_hits=self._cache.counters.hits,
                cache_misses=self._cache.counters.misses,
            )

    def shutdown(self, timeout: float = SHUTDOWN_TIMEOUT) -> None:
        """Desligamento: cancela a fila, manda `stop` na busca em andamento e fecha todos os processos."""
        with self._cond:
            if self._closed:
                return
            self._closed = True
            for job in list(self._queue):
                self._settle(job, "cancelled")
            self._queue.clear()
            running = list(self._running)
            threads = list(self._threads)
            self._cond.notify_all()
        for job in running:
            job.stop.set()
        deadline = time.monotonic() + timeout
        for thread in threads:
            thread.join(max(0.0, deadline - time.monotonic()))
        with self._cond:
            stuck = list(self._open)
        for engine in stuck:  # motor travado: mata e fecha à força
            _kill_quietly(engine)
            self._close_engine(engine)
        for thread in threads:
            thread.join(1.0)

    # ------------------------------------------------------------------ registro e fila (sob _cond)

    @contextmanager
    def _moving_panel(self, panel: str | None, key: Hashable):
        released = None if panel is None else self._switch_panel(panel, key)
        try:
            yield
        finally:
            if released is not None:
                released.stop.set()

    def _switch_panel(self, panel: str, key: Hashable) -> Job | None:
        with self._cond:
            now = self._clock()
            previous = self._panels.pop(panel, None)
            self._panels[panel] = (key, now)
            if len(self._panels) > PANEL_LIMIT:
                del self._panels[next(iter(self._panels))]
            if previous is None or previous[0] == key:
                return None
            return self._release(previous[0], now)

    def _release(self, key: Hashable, now: float) -> Job | None:
        job = self._jobs.get(key)
        if job is None or not job.live or job.anchored:
            return None
        if any(other == key and now - seen <= ABANDON_SECONDS for other, seen in self._panels.values()):
            return None
        if job.state == "queued":
            self._queue.remove(job)
            self._settle(job, "cancelled")
            return None
        del self._jobs[key]
        return job

    def _join(self, key: Hashable, priority: Priority, prefetch: bool = False, anchored: bool = False) -> Job | None:
        with self._cond:
            job = self._jobs.get(key)
            if job is not None:
                self._touch(job, priority, prefetch, anchored)
            return job

    def _touch(self, job: Job, priority: Priority, prefetch: bool = False, anchored: bool = False) -> None:
        job.last_requested = self._clock()
        job.anchored = job.anchored or anchored
        job.priority = min(job.priority, priority)
        if not prefetch:
            job.speculative = False

    def _create(
        self, key: Hashable, task: Callable, priority: Priority, ttl: float | None, time_limit: float,
        *, live: bool = False, speculative: bool = False, anchored: bool = False,
    ) -> tuple[Job, bool]:
        """Entra na fila (ou junta-se ao trabalho de mesma chave). Devolve (trabalho, criou)."""
        with self._cond:
            if self._closed:
                raise EngineFailed("O serviço do motor está desligando.")
            existing = self._jobs.get(key)
            if existing is not None:
                self._touch(existing, priority, speculative, anchored)
                return existing, False
            now = self._clock()
            finished = self._finished.get(key)
            if finished is not None:  # acabou há pouco e ninguém buscou o resultado: entrega, não recomeça
                if now - finished[1] <= (finished[0].ttl or 0):
                    return finished[0], False
                del self._finished[key]
            if len(self._failed) > 64:  # falhas velhas não acumulam
                self._failed = {k: v for k, v in self._failed.items() if now - v[1] < self._failure_ttl}
            failure = self._failed.get(key)
            if failure is not None:
                if now - failure[1] < self._failure_ttl:
                    raise failure[0]
                del self._failed[key]
            if self._engine_down is not None:
                if now - self._engine_down[1] < self._failure_ttl:
                    raise self._engine_down[0]
                self._engine_down = None
            job = Job(
                key, task, priority, ttl, time_limit, last_requested=now, created=now,
                live=live, speculative=speculative, anchored=anchored,
            )
            if len(self._queue) >= self._queue_limit and self._make_room_or_reject(job):
                return job, False  # o próprio pedido era o pior: não entra na fila (volta como pendente)
            self._jobs[key] = job
            self._queue.append(job)
            self._start_workers()
            self._cond.notify()
            victims = self._to_stop(job, now)
        for victim in victims:
            victim.stop.set()
        return job, True

    def _to_stop(self, newcomer: Job, now: float) -> list[Job]:
        if newcomer.priority > Priority.NORMAL:
            return []
        return [
            job for job in self._running
            if job is not newcomer and job.live and job.ttl is not None and job.waiters == 0
            and (job.speculative or (job.priority <= Priority.NORMAL and now - job.last_requested > ABANDON_SECONDS))
        ]

    def _make_room_or_reject(self, newcomer: Job) -> bool:
        """Fila cheia: sai o trabalho de pior prioridade e, entre iguais, o mais antigo (só os que expiram).

        O pedido NOVO também concorre: um LOW não expulsa um NORMAL que já espera. Se o pior é o novo,
        ele não é enfileirado (devolve verdadeiro, e a rota responde `pending` para repetir depois).
        """
        candidates = [job for job in self._queue if job.ttl is not None]
        if newcomer.ttl is not None:
            candidates.append(newcomer)
        if not candidates:
            raise QueueFull("A fila do motor está cheia.")
        worst = max(candidates, key=lambda job: (job.priority, -job.last_requested))
        if worst is newcomer:
            newcomer.state = "cancelled"
            newcomer.done.set()
            return True
        self._queue.remove(worst)
        self._settle(worst, "cancelled")
        return False

    def _settle(self, job: Job, state: str, *, result: Any = None, error: Exception | None = None) -> None:
        """Encerra um trabalho: tira do registro e acorda quem espera. Chamar com _cond."""
        job.state, job.result, job.error = state, result, error
        self._running.discard(job)
        if self._jobs.get(job.key) is job:
            del self._jobs[job.key]
        if state == "failed" and error is not None:
            self._failed[job.key] = (error, self._clock())
        if state == "done" and job.ttl is not None and _cache_cannot_serve(result):
            self._remember_finished(job)
        job.done.set()

    def _remember_finished(self, job: Job) -> None:
        now = self._clock()
        self._finished.pop(job.key, None)
        self._finished[job.key] = (job, now)
        if len(self._finished) > FINISHED_LIMIT:
            self._finished = {k: v for k, v in self._finished.items() if now - v[1] <= (v[0].ttl or 0)}
        while len(self._finished) > FINISHED_LIMIT:
            del self._finished[next(iter(self._finished))]

    def _order(self) -> list[Job]:
        return sorted(self._queue, key=lambda job: (job.priority, -job.last_requested))

    def _pop_next(self) -> Job | None:
        """Próximo trabalho a rodar (descarta antes os que ninguém pede há `ttl`). Chamar com _cond."""
        now = self._clock()
        for job in [j for j in self._queue if j.ttl is not None and now - j.last_requested > j.ttl]:
            self._queue.remove(job)
            self._settle(job, "cancelled")
        if not self._queue:
            return None
        job = self._order()[0]
        self._queue.remove(job)
        job.state = "running"
        self._running.add(job)
        return job

    def _wait(self, job: Job, wait: float) -> Any:
        if wait > 0:
            with self._cond:
                job.waiters += 1
            try:
                job.done.wait(wait)
            finally:
                with self._cond:
                    job.waiters -= 1
        with self._cond:
            if job.state in ("queued", "running"):
                job.last_requested = self._clock()
            if job.state == "done":
                return job.result
            if job.state == "failed":
                raise job.error
            if job.state == "cancelled":
                if self._closed:
                    raise EngineFailed("O serviço do motor está desligando.")
                return Pending(job.key, "queued", len(self._queue) + 1, job)  # expulso/recusado: repetir recria a busca
            if job.state == "running":
                return Pending(job.key, "running", None, job, job.partial)
            position = self._order().index(job) + 1
            return Pending(job.key, "queued", position, job)

    # ------------------------------------------------------------------ threads

    def _start_workers(self) -> None:  # com _cond
        if self._threads:
            return
        for number in range(self._workers):
            thread = threading.Thread(target=self._worker, name=f"motor-interativo-{number}", daemon=True)
            self._threads.append(thread)
            thread.start()

    def _worker(self) -> None:
        engine: SearchEngine | None = None
        try:
            while True:
                job, idle = self._next_job(engine is not None)
                if job is None:
                    if self._closed:
                        break
                    if idle and engine is not None:  # tempo parado: fecha o processo (a thread fica)
                        self._close_engine(engine)
                        engine = None
                    continue
                engine = self._run_job(job, engine)
        finally:
            if engine is not None:
                self._close_engine(engine)

    def _next_job(self, has_engine: bool) -> tuple[Job | None, bool]:
        with self._cond:
            if self._closed:
                return None, False
            job = self._pop_next()
            if job is not None:
                return job, False
            signaled = self._cond.wait(self._idle_seconds if has_engine else None)
            return None, has_engine and not signaled

    def _run_job(self, job: Job, engine: SearchEngine | None) -> SearchEngine | None:
        """Roda o trabalho (refaz uma vez se o motor cair). Devolve o motor para a próxima vez, ou None."""
        for attempt in (1, 2):
            if job.stop.is_set():
                with self._cond:
                    self._settle(job, "cancelled")
                return engine
            try:
                if engine is None:
                    engine = self._open_engine()
                result = self._execute(job, engine)
            except EngineNotFound as error:
                logger.warning("Stockfish não encontrado: %s", error)
                with self._cond:
                    self._engine_down = (error, self._clock())
                    self._note_error("engine_not_found", NOT_FOUND_MESSAGE)
                    self._settle(job, "failed", error=error)
                return None
            except EngineCrashed as error:
                cause = type(error.__cause__).__name__ if error.__cause__ else "-"
                logger.warning("O motor interativo caiu (tentativa %s): %s", attempt, cause)  # sem texto de biblioteca
                if engine is not None:
                    self._close_engine(engine)
                engine = None
                with self._cond:
                    self._crashed_engine = True  # o próximo processo aberto conta como reinício (em _open_engine)
                    self._note_error("engine_failed", CRASH_MESSAGE)
                    job.partial = None
                if attempt == 2:
                    failure = EngineFailed("O motor caiu duas vezes seguidas nesta busca.")
                    with self._cond:
                        self._settle(job, "failed", error=failure)
                    return None
                continue
            except Exception as error:  # falha do próprio código: não deixa o trabalho pendurado
                logger.error("Falha inesperada no motor interativo (%s)", type(error).__name__)
                if engine is not None:
                    self._close_engine(engine)
                with self._cond:
                    self._note_error("internal_error", type(error).__name__)
                    self._settle(job, "failed", error=EngineFailed("Falha inesperada no motor."))
                return None
            with self._cond:
                if job.stop.is_set():
                    self._settle(job, "cancelled")
                else:
                    self._settle(job, "done", result=result)
            return engine
        return engine  # inalcançável: o laço sempre retorna

    def _execute(self, job: Job, engine: SearchEngine) -> Any:
        if job.live:
            return job.task(engine, job.stop, lambda lines: self._publish(job, lines))
        return job.task(engine, job.stop)  # cada tarefa vigia só a sua busca (`_watchdog`), não o banco

    def _publish(self, job: Job, lines: list[SearchLine]) -> None:
        with self._cond:
            job.partial = (lines[0].depth, tuple(lines))

    @contextmanager
    def _watchdog(self, engine: SearchEngine, limit: float):
        """Vigia: motor vivo mas mudo além do limite é morto (a busca vira EngineCrashed).

        Só em volta da BUSCA: uma gravação lenta do cache (disco ocupado) não pode matar um motor saudável.
        """
        timer = threading.Timer(limit + self._kill_grace, _kill_quietly, args=(engine,))
        timer.daemon = True
        timer.start()
        try:
            yield
        finally:
            timer.cancel()

    def _open_engine(self) -> SearchEngine:
        engine = self._engine_factory()  # EngineNotFound sobe daqui
        with self._cond:
            self._open.add(engine)
            self._version = engine.name
            self._engine_down = None
            if self._crashed_engine:  # `restarts` = processos reabertos depois de uma queda
                self._restarts += 1
                self._crashed_engine = False
        return engine

    def _close_engine(self, engine: SearchEngine) -> None:
        with self._cond:
            self._open.discard(engine)
        try:
            engine.close()
        except Exception:
            logger.warning("Falha ao fechar o motor interativo", exc_info=True)

    # ------------------------------------------------------------------ apoio

    def _engine_version(self) -> str:
        """Versão do motor (chave do cache). Se ainda não se sabe, abre e fecha UM motor para ler."""
        if self._version is not None:
            return self._version
        with self._probe_lock:
            if self._version is not None:
                return self._version
            with self._cond:
                if self._engine_down is not None and self._clock() - self._engine_down[1] < self._failure_ttl:
                    raise self._engine_down[0]
            try:
                engine = self._engine_factory()
            except EngineNotFound as error:
                logger.warning("Stockfish não encontrado: %s", error)
                with self._cond:
                    self._engine_down = (error, self._clock())
                    self._note_error("engine_not_found", NOT_FOUND_MESSAGE)
                raise
            try:
                name = engine.name
            finally:
                engine.close()
            with self._cond:
                self._version = name
            return name

    def _note_error(self, code: str, message: str) -> None:  # com _cond
        self._last_error = {"code": code, "message": message, "at": self._utc_clock()}

    def _count_search(self) -> None:
        with self._cond:
            self._searches_run += 1

    def _lookup(self, epd: str, version: str, depth: int, multipv: int, legal: int, exact: bool = False):
        """Consulta o cache; erro do banco vale como "não achei" (a avaliação segue pelo motor)."""
        try:
            return self._cache.lookup(epd, version, depth, multipv, legal, exact)
        except SQLAlchemyError as error:
            logger.warning("Cache de avaliações indisponível na leitura (%s)", type(error).__name__)  # sem FEN nem SQL
            return None

    def _rows_for_status(self) -> int:
        try:
            return self._cache.rows_snapshot()
        except SQLAlchemyError as error:
            logger.warning("Cache de avaliações indisponível na contagem (%s)", type(error).__name__)
            return 0

    def _eval_task(self, epd: str, depth: int, multipv: int, legal: int, limit: float, exact: bool = False):
        def task(engine: SearchEngine, stop: StopFlag, publish: Callable[[list[SearchLine]], None]) -> EvalResult | None:
            cached = self._lookup(epd, engine.name, depth, multipv, legal, exact)
            if cached is not None:  # outro trabalho acabou de calcular: não roda de novo
                self._cache.counters.hit()
                return EvalResult(epd, cached.depth, depth, multipv, cached.lines, "cache", False, engine.name)
            self._cache.counters.miss()
            def publish_live(found: list[SearchLine]) -> None:
                if LIVE_MIN_DEPTH <= found[0].depth < depth:
                    publish(found)

            with self._watchdog(engine, limit):
                lines = engine.search(chess.Board(epd + " 0 1"), depth, multipv, limit, stop, publish=publish_live)
            if lines is None:
                return None
            if not lines:
                raise EngineCrashed("o motor não devolveu nenhuma linha")
            reached = min(line.depth for line in lines)
            saved = False
            if reached >= depth or reached < DEEP_MIN_DEPTH:
                try:
                    self._cache.store(epd, engine.name, reached, [NewLine(line.evaluation, line.pv) for line in lines])
                    saved = True
                except SQLAlchemyError as error:  # banco travado/cheio/somente leitura: a avaliação já foi paga, entrega
                    logger.warning("Cache de avaliações indisponível na gravação (%s)", type(error).__name__)
            self._count_search()
            stored = [EvalLine(rank, line.evaluation, line.pv[:16]) for rank, line in enumerate(lines, start=1)]
            return EvalResult(epd, reached, depth, multipv, stored, "engine", reached < depth, engine.name, stored=saved)

        return task


NO_LINE = object()  # o motor não devolveu linha em evaluate_moves


def _cache_cannot_serve(result: Any) -> bool:
    if isinstance(result, EvalResult):
        return result.truncated or not result.stored
    return True


def _check_limits(depth: int, multipv: int) -> None:
    if not 1 <= depth <= MAX_DEPTH:
        raise ValueError(f"depth deve ir de 1 a {MAX_DEPTH}")
    if not 1 <= multipv <= MAX_MULTIPV:
        raise ValueError(f"multipv deve ir de 1 a {MAX_MULTIPV}")


def _kill_quietly(engine: SearchEngine) -> None:
    kill = getattr(engine, "kill", None)
    if kill is not None:
        try:
            kill()
        except Exception:
            logger.warning("Falha ao matar o motor interativo", exc_info=True)
