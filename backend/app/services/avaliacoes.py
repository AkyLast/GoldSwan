"""Cache de avaliações de posições (tabela `position_evals`, etapa 8).

Regras (docs/API.md, "Etapa 8", seção "O cache `position_evals`"):

- chave: `(epd, depth, rank, engine_version)`; avaliação sempre das brancas;
- **acerto**: existe um `depth` >= pedido com TODAS as ranks de 1 até `min(multipv, lances legais)`;
  entre os que servem vale o maior. Com `exact=True` (etapa 10, filhos da árvore) só vale o `depth` IGUAL ao
  pedido: dois termos de um mesmo `loss` precisam da mesma profundidade;
- o conjunto de linhas de um `(epd, depth)` vem sempre de UMA busca: ao gravar, as linhas antigas
  daquele `(epd, depth)` são trocadas, e uma busca com MENOS linhas nunca substitui uma com mais
  (misturar o rank 1 de uma busca com o rank 2 de outra poderia repetir o mesmo lance);
- teto de linhas: passou do teto, apaga as mais antigas (menor `id`) AOS POUCOS, no máximo
  `TRIM_BATCH` por escrita. Apagar milhares de uma vez trava o SQLite por segundos (medido: 30 mil
  linhas = 16 s); apagar umas poucas a cada escrita custa ~25 ms.
"""

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

import chess
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.clock import utcnow
from app.db.models import PositionEval
from app.services.classificador import Evaluation

logger = logging.getLogger(__name__)

PV_MAX_PLIES = 16  # variante guardada: cobre os 8 a 12 meios-lances da análise profunda
TRIM_BATCH = 500  # no máximo, linhas apagadas pela poda a cada escrita
DEEP_MIN_DEPTH = 20


@dataclass(frozen=True)
class EvalLine:
    rank: int  # 1 = a melhor
    evaluation: Evaluation  # das brancas
    pv: list[chess.Move]  # o primeiro lance é o da linha


@dataclass(frozen=True)
class EvalResult:
    epd: str
    depth: int  # profundidade das linhas devolvidas (0 em posição terminal)
    requested_depth: int
    requested_multipv: int
    lines: list[EvalLine]
    source: str  # "cache" | "engine" | "rules"
    truncated: bool  # a trava de tempo parou a busca antes da profundidade pedida
    engine_version: str | None
    terminal: str | None = None  # "checkmate" | "stalemate" (então `lines` é vazia)
    stored: bool = True


@dataclass(frozen=True)
class CachedEval:
    depth: int
    lines: list[EvalLine]


@dataclass(frozen=True)
class NewLine:
    """O que uma busca produziu para uma posição (já cortado em PV_MAX_PLIES na gravação)."""

    evaluation: Evaluation
    pv: list[chess.Move]


@dataclass
class CacheCounters:
    hits: int = 0
    misses: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def hit(self) -> None:
        with self._lock:
            self.hits += 1

    def miss(self) -> None:
        with self._lock:
            self.misses += 1

    def reset(self) -> None:
        with self._lock:
            self.hits = self.misses = 0


class EvalCache:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        max_rows: int,
        clock: Callable[[], datetime] = utcnow,
    ):
        self._session_factory = session_factory
        self._max_rows = max_rows
        self._clock = clock
        self._rows_lock = threading.RLock()  # protege _rows; a escrita inteira segura o lock (o SQLite já escreve um por vez)
        self._rows: int | None = None  # contado uma vez; depois mantido a cada escrita
        self.counters = CacheCounters()

    @property
    def max_rows(self) -> int:
        return self._max_rows

    # --- leitura ---

    def lookup(
        self, epd: str, engine_version: str, depth: int, multipv: int, legal_moves: int, exact: bool = False
    ) -> CachedEval | None:
        """Aplica a regra de acerto. `legal_moves`: lances legais da posição (limita as ranks exigidas).
        `exact`: só o conjunto gravado exatamente em `depth` (em vez de `depth` ou mais)."""
        needed = min(multipv, legal_moves)
        if needed < 1:
            return None
        query = (
            select(PositionEval.depth, PositionEval.rank, PositionEval.cp, PositionEval.mate, PositionEval.pv_uci)
            .where(
                PositionEval.epd == epd,
                PositionEval.engine_version == engine_version,
                PositionEval.depth == depth if exact else PositionEval.depth >= depth,
                PositionEval.rank <= needed,
            )
            .order_by(PositionEval.depth.desc(), PositionEval.rank)
        )
        with self._session_factory() as session:
            rows = session.execute(query).all()
        board = chess.Board(epd + " 0 1")
        by_depth: dict[int, list] = {}
        for row in rows:
            by_depth.setdefault(row.depth, []).append(row)
        for found_depth, group in by_depth.items():  # do maior depth para o menor
            if [row.rank for row in group] != list(range(1, needed + 1)):
                continue
            lines = [_to_line(row, board) for row in group]
            if None in lines:  # linha adulterada ou corrompida: trata como se não existisse (a próxima busca regrava o conjunto)
                logger.warning("Cache de avaliações: linha de PV inválida ignorada (depth=%s)", found_depth)
                continue
            return CachedEval(found_depth, lines)
        return None

    def rows_snapshot(self) -> int:
        """Linhas na tabela, SEM esperar uma escrita lenta (o status não pode travar atrás da poda).
        Usa o contador mantido a cada escrita; só conta no banco enquanto ele ainda não existe."""
        known = self._rows
        return known if known is not None else self.count()

    def count(self) -> int:
        """Linhas na tabela agora (e atualiza o contador interno)."""
        with self._session_factory() as session:
            total = session.scalar(select(func.count()).select_from(PositionEval)) or 0
        if self._rows_lock.acquire(blocking=False):  # uma escrita em andamento mantém o contador; não espera por ela
            try:
                self._rows = total
            finally:
                self._rows_lock.release()
        return total

    # --- escrita ---

    def clear(self) -> int:
        with self._rows_lock:
            with self._session_factory.begin() as session:
                removed = session.execute(delete(PositionEval)).rowcount
            self._rows = 0
        self.counters.reset()
        return removed

    def store(self, epd: str, engine_version: str, depth: int, lines: list[NewLine]) -> bool:
        """Grava o conjunto de linhas de `(epd, depth)`. Falso se não gravou (busca com menos linhas)."""
        if not lines:
            return False
        now = self._clock().replace(tzinfo=None)
        with self._rows_lock:
            known = self._known_rows()
            with self._session_factory.begin() as session:
                same_set = (
                    PositionEval.epd == epd, PositionEval.engine_version == engine_version, PositionEval.depth == depth
                )
                existing = session.scalar(select(func.count()).select_from(PositionEval).where(*same_set)) or 0
                if len(lines) < existing:
                    return False  # o conjunto guardado é maior: nunca encolhe
                session.execute(delete(PositionEval).where(*same_set))
                session.add_all(
                    PositionEval(
                        epd=epd, depth=depth, rank=rank, cp=line.evaluation.cp, mate=line.evaluation.mate,
                        pv_uci=" ".join(move.uci() for move in line.pv[:PV_MAX_PLIES]),
                        engine_version=engine_version, created_at=now,
                    )
                    for rank, line in enumerate(lines, start=1)
                )
                session.flush()
                total = known - existing + len(lines)
                trimmed = self._trim(session, total)
            self._rows = total - trimmed  # só chega aqui se a transação gravou
        return True

    def _known_rows(self) -> int:
        known = self._rows
        return known if known is not None else self.count()

    def _trim(self, session: Session, total: int) -> int:
        """Apaga as linhas mais antigas se passou do teto (até TRIM_BATCH por vez). Devolve quantas."""
        excess = total - self._max_rows
        if excess <= 0:
            return 0
        oldest = select(PositionEval.id).order_by(PositionEval.id).limit(min(excess, TRIM_BATCH))
        return session.execute(delete(PositionEval).where(PositionEval.id.in_(oldest))).rowcount


def _to_line(row, root: chess.Board) -> EvalLine | None:
    """Linha do banco -> `EvalLine`; `None` se o PV está vazio, ilegível ou tem lance ilegal na posição.

    O banco é do usuário e pode ser editado ou corrompido: nada vindo dele pode virar 500 nem lance impossível na tela.
    """
    board = root.copy(stack=False)
    pv: list[chess.Move] = []
    for uci in row.pv_uci.split():
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            return None
        if move not in board.legal_moves:
            return None
        pv.append(move)
        board.push(move)
    if not pv:
        return None
    return EvalLine(row.rank, Evaluation(cp=row.cp, mate=row.mate), pv)
