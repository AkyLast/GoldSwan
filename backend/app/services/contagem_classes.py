"""Contagem das nove classes por partida, guardada para a lista (etapa 10). Contrato: docs/API.md, "Etapa 10".

Por que guardar: a classe de um lance depende de recaptura (PGN) e do lance anterior; calcular isso para as 100
partidas de uma página deixava a lista 2,8x mais lenta. A contagem sai da MESMA função da revisão
(`build_moves` + `count_classes`, a única implementação) e é guardada em `game_analyses.class_counts`, junto com
`class_counts_key`, um resumo das regras com que foi feita. Mudou um `CLASS_*` (ou o código das classes): a chave
não bate, a lista mostra `classes: null` e uma thread em segundo plano recontará (ADR-004: mudar corte vale sem
reanalisar).

Quem grava a análise grava as duas colunas na mesma transação (`counts_columns`); a thread de recontagem só
escreve se a partida continua como foi lida (`analyzed_at`, versão e chave), como as demais threads do app.
"""

import logging
import threading
from dataclasses import dataclass

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Game, GameAnalysis, Move
from app.schemas import ClassCounts, ClassesIndex
from app.services.classes import ClassRules
from app.services.chave_classes import accuracy_key, no_accuracy, no_counts, rules_key
from app.services.consulta_partidas import accuracy_of, build_moves, build_review

logger = logging.getLogger(__name__)

BATCH = 25  # partidas por transação de escrita: um fsync por lote, não por partida (HDD: 75 s -> ~16 s nas 857)
SHUTDOWN_TIMEOUT = 2


def count_game(game: Game, rows: dict[int, Move], rules: ClassRules) -> ClassCounts:
    """As nove classes dos dois lados de uma partida analisada na versão 2 (mesma conta da revisão)."""
    review = build_review(build_moves(game, rows, 2, rules), available=True)
    return ClassCounts(**review.counts.model_dump())


def class_values(game: Game, rows: dict[int, Move], rules: ClassRules) -> dict:
    counts = count_game(game, rows, rules)
    return {"class_counts": counts.model_dump_json(), "class_counts_key": rules_key(rules)}


def accuracy_values(game: Game, rows: dict[int, Move]) -> dict:
    accuracy = accuracy_of(game, rows)
    return {"accuracy_user": accuracy.user, "accuracy_opponent": accuracy.opponent, "accuracy_key": accuracy_key()}


def counts_columns(game: Game, rows: dict[int, Move], rules: ClassRules) -> dict:
    """Valores das duas colunas para uma análise versão 2. Falha na conta nunca derruba a gravação da análise."""
    try:
        return class_values(game, rows, rules)
    except Exception:
        logger.exception("Não foi possível contar as classes da partida %s", game.id)
        return no_counts()


def accuracy_columns(game: Game, rows: dict[int, Move]) -> dict:
    try:
        return accuracy_values(game, rows)
    except Exception:
        logger.exception("Não foi possível calcular a precisão da partida %s", game.id)
        return no_accuracy()


def analysis_columns(game: Game, rows: dict[int, Move], rules: ClassRules, analysis_version: int) -> dict:
    classes = counts_columns(game, rows, rules) if analysis_version >= 2 else no_counts()
    return {**classes, **accuracy_columns(game, rows)}


def failed_columns() -> dict:
    return {**no_counts(), **no_accuracy()}


def classes_pending(rules: ClassRules):
    return and_(
        GameAnalysis.analysis_version >= 2,
        or_(GameAnalysis.class_counts_key.is_(None), GameAnalysis.class_counts_key != rules_key(rules)),
    )


def accuracy_pending():
    return or_(GameAnalysis.accuracy_key.is_(None), GameAnalysis.accuracy_key != accuracy_key())


def pending_condition(rules: ClassRules):
    """Partidas analisadas cuja contagem de classes (só na versão 2) ou cuja precisão (qualquer versão) falta ou
    foi feita com outras regras."""
    return GameAnalysis.status == "done", or_(classes_pending(rules), accuracy_pending())


@dataclass
class Recount:
    classes: dict | None
    accuracy: dict | None


class ClassCountManager:
    """Recontagem em segundo plano (mesma ideia do preenchimento do índice de posições)."""

    def __init__(self, session_factory: sessionmaker[Session], rules: ClassRules):
        self._session_factory = session_factory
        self._rules = rules
        self._lock = threading.Lock()
        self._state = "idle"
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._state = "running"  # antes da thread: ninguém vê "idle" com pendências
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.wait(SHUTDOWN_TIMEOUT)

    def wait(self, timeout: float | None = None) -> None:
        with self._lock:
            thread = self._thread
        if thread:
            thread.join(timeout)

    def status(self, session: Session, username: str) -> ClassesIndex:
        """Parada (`idle`): nada a recontar, sem consultar o banco. Rodando ou falha: um COUNT, sem ler lances.

        `idle` sempre diz `pending_games: 0`. Uma partida cuja contagem falhou (erro no log) fica com
        `classes: null` e não é tentada de novo até a próxima subida; o front não precisa esperá-la.
        O estado é lido ANTES do COUNT: se já diz "running", a contagem não passa do que a thread ainda faz.
        """
        with self._lock:
            state = self._state
        if state == "idle":
            return ClassesIndex(state="idle", pending_games=0)
        pending = session.scalar(
            select(func.count())
            .select_from(GameAnalysis)
            .join(Game)
            .where(Game.username == username.lower(), *pending_condition(self._rules))
        )
        return ClassesIndex(state=state, pending_games=pending)

    # --- executado na thread de background ---

    def _run(self) -> None:
        try:
            done = self._fill()
            if done:
                logger.info("Contagem de classes: %s partidas", done)
        except Exception:
            logger.exception("A contagem de classes das partidas parou")
            self._set_state("failed")
            return
        self._set_state("idle")

    def _fill(self) -> int:
        done = last_id = 0
        while not self._stop.is_set():
            with self._session_factory() as session:
                batch = session.execute(
                    select(
                        GameAnalysis.game_id, GameAnalysis.analyzed_at,
                        classes_pending(self._rules).label("classes"), accuracy_pending().label("accuracy"),
                    )
                    .where(GameAnalysis.game_id > last_id, *pending_condition(self._rules))
                    .order_by(GameAnalysis.game_id)
                    .limit(BATCH)
                ).all()
            if not batch:
                break
            done += self._count_batch(batch)
            last_id = batch[-1].game_id  # o cursor não volta a uma partida que falhou: ela fica pendente
        return done

    def _count_batch(self, batch) -> int:
        """Conta cada partida do lote (lendo) e grava o lote inteiro numa transação só."""
        counted = []
        for game_id, seen_at, classes, accuracy in batch:
            if self._stop.is_set():
                break
            try:
                result = self._count(game_id, bool(classes), bool(accuracy))
            except Exception:  # uma partida ruim não para as outras
                logger.exception("Não foi possível recontar a partida %s", game_id)
                continue
            if result is not None:
                counted.append((game_id, seen_at, result))
        try:
            with self._session_factory.begin() as session:
                return sum(self._write(session, game_id, seen_at, result) for game_id, seen_at, result in counted)
        except Exception:  # o lote não coube (banco ocupado, por exemplo): uma a uma, para só perder a que falhar
            logger.exception("Não foi possível gravar o lote de contagens; gravando uma a uma")
        written = 0
        for game_id, seen_at, result in counted:
            try:
                with self._session_factory.begin() as session:
                    written += self._write(session, game_id, seen_at, result)
            except Exception:
                logger.exception("Não foi possível gravar a recontagem da partida %s", game_id)
        return written

    def _count(self, game_id: int, classes: bool = True, accuracy: bool = True) -> Recount | None:
        """Lê a partida e conta, fora de qualquer transação de escrita (a conta é a parte lenta). Cada parte falha
        sozinha: sem classes a precisão ainda é gravada, e o PGN só é lido quando as classes estão pendentes."""
        with self._session_factory() as session:
            game = session.get(Game, game_id)
            if game is None:
                return None
            rows = {row.ply: row for row in session.scalars(select(Move).where(Move.game_id == game_id))}
        result = Recount(classes=None, accuracy=None)
        if classes:
            try:
                result.classes = class_values(game, rows, self._rules)
            except Exception:
                logger.exception("Não foi possível contar as classes da partida %s", game_id)
        if accuracy:
            try:
                result.accuracy = accuracy_values(game, rows)
            except Exception:
                logger.exception("Não foi possível calcular a precisão da partida %s", game_id)
        return None if result.classes is None and result.accuracy is None else result

    def _write(self, session: Session, game_id: int, seen_at, result: Recount) -> int:
        """Grava cada parte só se a partida continua como foi lida e a parte ainda não tem a chave atual (1 se gravou)."""
        written = 0
        if result.classes is not None:
            written += session.execute(
                update(GameAnalysis)
                .where(
                    GameAnalysis.game_id == game_id,
                    GameAnalysis.status == "done",
                    GameAnalysis.analysis_version >= 2,
                    GameAnalysis.analyzed_at == seen_at,
                    or_(
                        GameAnalysis.class_counts_key.is_(None),
                        GameAnalysis.class_counts_key != result.classes["class_counts_key"],
                    ),
                )
                .values(**result.classes)
            ).rowcount
        if result.accuracy is not None:
            written += session.execute(
                update(GameAnalysis)
                .where(
                    GameAnalysis.game_id == game_id,
                    GameAnalysis.status == "done",
                    GameAnalysis.analyzed_at == seen_at,
                    or_(
                        GameAnalysis.accuracy_key.is_(None),
                        GameAnalysis.accuracy_key != result.accuracy["accuracy_key"],
                    ),
                )
                .values(**result.accuracy)
            ).rowcount
        return min(written, 1)

    def _count_one(self, game_id: int, seen_at, classes: bool = True, accuracy: bool = True) -> int:
        """Uma partida, uma transação (os testes usam direto)."""
        result = self._count(game_id, classes, accuracy)
        if result is None:
            return 0
        with self._session_factory.begin() as session:
            return self._write(session, game_id, seen_at, result)

    def _set_state(self, state: str) -> None:
        with self._lock:
            self._state = state
