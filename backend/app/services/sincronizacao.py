"""Sincronização das partidas, rodando em uma thread de background.

O estado da execução fica em memória; o que precisa sobreviver a um reinício fica no banco.
"""

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.clock import utcnow
from app.db.models import ArchiveMonth, Game, SyncInfo
from app.schemas import SyncError, SyncProgress, SyncStatus
from app.services.chesscom import (
    BadResponse,
    ChessComClient,
    ChessComUnavailable,
    RateLimited,
    UserNotFound,
)
from app.services.indice import apply_index
from app.services.partidas import UserNotInGame, to_game

logger = logging.getLogger(__name__)

ERROR_MESSAGES = {
    "user_not_found": "O usuário configurado não existe no Chess.com.",
    "rate_limited": "O Chess.com limitou as requisições. Tente de novo em alguns minutos.",
    "chesscom_unavailable": "Não foi possível falar com o Chess.com. Verifique a internet e tente de novo.",
    "internal_error": "Falha inesperada durante a sincronização. Veja o log do servidor.",
}


def failed_months_message(months: list[str]) -> str:
    return (
        f"O Chess.com falhou nestes meses: {', '.join(months)}. "
        "Os demais foram salvos; sincronize de novo mais tarde."
    )


class SyncInProgress(Exception):
    pass


def is_month_closed(month: str, now: datetime) -> bool:
    """Um mês só é dado como fechado um dia depois de terminar.

    A folga cobre o cache do Chess.com e diferenças de fuso na virada do mês.
    """
    return month < (now - timedelta(days=1)).strftime("%Y-%m")


class SyncManager:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        client_factory: Callable[[], ChessComClient],
        clock: Callable[[], datetime] = utcnow,
    ):
        self._session_factory = session_factory
        self._client_factory = client_factory
        self._clock = clock
        self._lock = threading.Lock()  # protege _status, lido e escrito por threads diferentes
        self._status = SyncStatus()
        self._thread: threading.Thread | None = None

    def start(self, username: str) -> SyncStatus:
        last_success_at = self._last_success_at(username)
        with self._lock:
            if self._status.state == "running":
                raise SyncInProgress
            self._status = SyncStatus(state="running", started_at=self._clock(), progress=SyncProgress())
            initial = self._status.model_copy(deep=True)  # copiado antes de a thread mexer
            self._thread = threading.Thread(target=self._run, args=(username.lower(),), daemon=True)
            self._thread.start()
        initial.last_success_at = last_success_at
        return initial

    def status(self, username: str | None) -> SyncStatus:
        with self._lock:
            status = self._status.model_copy(deep=True)
        if username:
            status.last_success_at = self._last_success_at(username)
        return status

    def wait(self, timeout: float | None = None) -> bool:
        """Espera a sincronização em andamento terminar (útil em testes)."""
        if self._thread:
            self._thread.join(timeout)
            return not self._thread.is_alive()
        return True

    # --- executado na thread de background ---

    def _run(self, username: str) -> None:
        try:
            failed_months = self._download(username)
        except UserNotFound:
            self._finish("user_not_found")
        except RateLimited:
            self._finish("rate_limited")
        except ChessComUnavailable:
            logger.warning("Chess.com indisponível", exc_info=True)
            self._finish("chesscom_unavailable")
        except Exception:
            logger.exception("Falha na sincronização")
            self._finish("internal_error")
        else:
            if failed_months:
                self._finish("chesscom_unavailable", failed_months_message(failed_months))
            else:
                self._finish(None)

    def _download(self, username: str) -> list[str]:
        """Baixa os meses pendentes e devolve os que falharam.

        Um erro só daquele mês (BadResponse) não impede os outros. Falha de rede e
        rate limit sobem como exceção e interrompem a sincronização.
        """
        with self._client_factory() as client, self._session_factory() as session:
            months = client.list_months(username)
            closed = set(
                session.scalars(
                    select(ArchiveMonth.month).where(
                        ArchiveMonth.username == username, ArchiveMonth.complete
                    )
                )
            )
            pending = [month for month in months if month not in closed]
            self._update(months_total=len(pending))

            known = set(session.scalars(select(Game.uuid).where(Game.username == username)))
            failed: list[str] = []
            done = added = ignored = 0
            for month in pending:
                self._update(current_month=month)
                fetched_at = self._clock()
                try:
                    raw_games = client.get_month_games(username, month)
                except BadResponse as error:
                    logger.warning("Mês %s pulado: %s", month, error)
                    failed.append(month)  # sem registro em archive_months: continua aberto
                    continue

                for raw in raw_games:
                    game = self._convert(raw, username)
                    if game is None:
                        ignored += 1
                    elif game.uuid not in known:  # já salvas não são duplicadas
                        apply_index(game)  # nome da abertura e posições da árvore
                        session.add(game)
                        known.add(game.uuid)
                        added += 1

                session.merge(
                    ArchiveMonth(
                        username=username,
                        month=month,
                        complete=is_month_closed(month, fetched_at),
                        fetched_at=fetched_at.replace(tzinfo=None),
                    )
                )
                session.commit()  # um commit por mês: uma falha não perde os meses anteriores
                done += 1
                self._update(months_done=done, games_added=added, games_ignored=ignored)

            if not failed:
                session.merge(SyncInfo(username=username, last_success_at=self._clock().replace(tzinfo=None)))
                session.commit()
            return failed

    @staticmethod
    def _convert(raw: dict, username: str) -> Game | None:
        """None se a partida deve ser ignorada."""
        try:
            return to_game(raw, username)
        except UserNotInGame:
            logger.warning("Partida ignorada, o usuário não está em nenhuma das cores: %s", raw.get("url"))
            return None
        except (KeyError, ValueError, TypeError, AttributeError):
            # Uma partida estranha não pode travar a sincronização inteira.
            logger.warning("Partida com dados incompletos ignorada", exc_info=True)
            return None

    def _update(self, **changes) -> None:
        with self._lock:
            self._status.progress = self._status.progress.model_copy(update=changes)

    def _finish(self, error_code: str | None, message: str | None = None) -> None:
        with self._lock:
            self._status.progress.current_month = None
            self._status.finished_at = self._clock()
            if error_code is None:
                self._status.state = "completed"
            else:
                self._status.state = "failed"
                self._status.error = SyncError(
                    code=error_code, message=message or ERROR_MESSAGES[error_code]
                )

    def _last_success_at(self, username: str) -> datetime | None:
        with self._session_factory() as session:
            info = session.get(SyncInfo, username.lower())
            return info.last_success_at.replace(tzinfo=UTC) if info else None
