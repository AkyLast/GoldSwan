"""Preenchimento do índice das partidas já salvas, numa thread em segundo plano.

Convive com a sincronização e a análise porque o SQLite aceita um escritor por vez:

1. lê um lote pequeno e fecha a conexão;
2. calcula o índice SEM nenhuma transação aberta (é a parte demorada);
3. grava o lote numa transação curta. Quem quiser escrever nesse meio tempo espera
   alguns instantes (o `timeout` da conexão em db/database.py), sem erro.

Retomável e idempotente: uma partida só recebe `index_version` junto com as posições,
na mesma transação. Interrompido a qualquer momento, recomeça do que falta.
"""

import logging
import threading

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Game, GamePosition
from app.schemas import IndexStatus
from app.services.aberturas import get_theory
from app.services.indice import INDEX_VERSION, GameIndex, index_pgn

logger = logging.getLogger(__name__)

BATCH = 100
# Desligar não espera mais que isto. A thread é "daemon" e as transações são atômicas:
# se o processo sair no meio, o lote é desfeito e refeito na próxima subida.
SHUTDOWN_TIMEOUT = 2


class IndexManager:
    def __init__(self, session_factory: sessionmaker[Session]):
        self._session_factory = session_factory
        self._lock = threading.Lock()  # protege _state e _thread
        self._state = "idle"
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def start(self) -> None:
        """Chamado quando o app sobe. Volta na hora."""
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
        """Espera a thread terminar (útil em testes)."""
        with self._lock:
            thread = self._thread
        if thread:
            thread.join(timeout)

    def status(self, session: Session, username: str) -> IndexStatus:
        # O estado é lido ANTES das contagens: se já diz "idle", a contagem é a final.
        with self._lock:
            state = self._state
        mine = Game.username == username.lower()
        total = session.scalar(select(func.count()).select_from(Game).where(mine))
        pending = session.scalar(
            select(func.count()).select_from(Game).where(mine, Game.index_version != INDEX_VERSION)
        )
        return IndexStatus(state=state, total_games=total, pending_games=pending)

    # --- executado na thread de background ---

    def _run(self) -> None:
        try:
            done = self._fill()
            if done:
                logger.info("Índice de aberturas: %s partidas preenchidas", done)
        except Exception:
            logger.exception("O preenchimento do índice de aberturas parou")
            self._set_state("failed")
            return
        self._set_state("idle")
        try:
            get_theory()  # já deixa a base na memória para a primeira consulta
        except Exception:
            logger.exception("Não foi possível ler a base de aberturas")

    def _fill(self) -> int:
        """Percorre as pendentes por id e devolve quantas preencheu."""
        done = last_id = 0
        while not self._stop.is_set():
            with self._session_factory() as session:
                batch = session.execute(
                    select(Game.id, Game.pgn)
                    .where(Game.id > last_id, Game.index_version != INDEX_VERSION)
                    .order_by(Game.id)
                    .limit(BATCH)
                ).all()
            if not batch:
                break

            indexes: list[tuple[int, GameIndex]] = []
            for game_id, pgn in batch:
                if self._stop.is_set():
                    break  # o que já foi calculado ainda é gravado
                indexes.append((game_id, index_pgn(pgn)))

            self._save(indexes)
            done += len(indexes)
            last_id = batch[-1].id
        return done

    def _save(self, indexes: list[tuple[int, GameIndex]]) -> None:
        """Um lote por transação. Apagar antes de inserir permite refazer uma partida."""
        if not indexes:
            return
        ids = [game_id for game_id, _ in indexes]
        positions = [
            {"game_id": game_id, **position}
            for game_id, index in indexes
            for position in index.positions
        ]
        with self._session_factory.begin() as session:
            # A primeira instrução já é de escrita: pega a vez de escrever logo no começo.
            session.execute(delete(GamePosition).where(GamePosition.game_id.in_(ids)))
            if positions:
                session.execute(insert(GamePosition), positions)
            session.execute(
                update(Game), [{"id": game_id, **index.columns} for game_id, index in indexes]
            )

    def _set_state(self, state: str) -> None:
        with self._lock:
            self._state = state
