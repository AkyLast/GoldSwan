"""Dependências compartilhadas pelas rotas."""

from collections.abc import Callable, Iterator
from datetime import date, datetime
from typing import Annotated

from fastapi import Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.schemas import Color, IndexStatus, PuzzleGeneration, TimeClass
from app.services.aberturas import Theory, get_theory
from app.services.classes import ClassRules
from app.services.contagem_classes import ClassCountManager
from app.services.estatisticas import Filters
from app.services.fila_analise import AnalysisManager
from app.services.linha import InvalidLine, Line, replay, split_line
from app.services.sincronizacao import SyncManager


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


def get_sync_manager(request: Request) -> SyncManager:
    return request.app.state.sync_manager


def get_analysis_manager(request: Request) -> AnalysisManager:
    return request.app.state.analysis_manager


def get_class_count_manager(request: Request) -> ClassCountManager:
    return request.app.state.class_count_manager


def get_username(request: Request) -> str | None:
    return request.app.state.settings.username


def require_username(request: Request) -> str:
    username = get_username(request)
    if not username:
        raise ApiError(
            409,
            "user_not_configured",
            "Defina CHESSCOM_USERNAME no arquivo .env e reinicie o servidor.",
        )
    return username


def get_class_rules(request: Request) -> ClassRules:
    return request.app.state.settings.class_rules


SessionDep = Annotated[Session, Depends(get_session)]
ClassRulesDep = Annotated[ClassRules, Depends(get_class_rules)]
SyncManagerDep = Annotated[SyncManager, Depends(get_sync_manager)]
AnalysisManagerDep = Annotated[AnalysisManager, Depends(get_analysis_manager)]
ClassCountManagerDep = Annotated[ClassCountManager, Depends(get_class_count_manager)]
OptionalUsernameDep = Annotated[str | None, Depends(get_username)]
UsernameDep = Annotated[str, Depends(require_username)]


def period(
    date_from: Annotated[date | None, Query(alias="from")] = None,  # "from" é palavra do Python
    date_to: Annotated[date | None, Query(alias="to")] = None,
) -> tuple[date | None, date | None]:
    if date_from and date_to and date_from > date_to:
        raise ApiError(422, "invalid_parameter", "Parâmetro inválido: from é depois de to.")
    return date_from, date_to


PeriodDep = Annotated[tuple[date | None, date | None], Depends(period)]


# --- árvore de aberturas e repertório ---

MAX_LINE = 40
LineQuery = Annotated[str, Query(max_length=300)]  # lances UCI separados por vírgula


def color_filters(
    username: UsernameDep,
    dates: PeriodDep,
    color: Color,  # sem valor padrão: obrigatório
    time_class: TimeClass | None = None,
) -> Filters:
    return Filters(username, *dates, time_class, color)


def index_status(request: Request, username: UsernameDep, session: SessionDep) -> IndexStatus:
    return request.app.state.index_manager.status(session, username)


def get_clock(request: Request) -> Callable[[], datetime]:
    return request.app.state.clock


def invalid_parameter(reason: str) -> ApiError:
    return ApiError(422, "invalid_parameter", f"Parâmetro inválido: {reason}.")


def read_line(text: str, theory: Theory) -> Line:
    try:
        return replay(split_line(text), theory, MAX_LINE)
    except InvalidLine as error:
        raise invalid_parameter(str(error)) from None


ColorFiltersDep = Annotated[Filters, Depends(color_filters)]
IndexStatusDep = Annotated[IndexStatus, Depends(index_status)]
TheoryDep = Annotated[Theory, Depends(get_theory)]
ClockDep = Annotated[Callable[[], datetime], Depends(get_clock)]


# --- puzzles e treino (etapa 5) ---


def puzzle_generation(request: Request, username: UsernameDep, session: SessionDep) -> PuzzleGeneration:
    return request.app.state.puzzle_manager.status(session, username)


TODAY_PATTERN = r"^\d{4}-\d{2}-\d{2}$"  # exatamente AAAA-MM-DD: "2026-12-09T00:00" é recusado
TodayQuery = Annotated[str | None, Query(pattern=TODAY_PATTERN)]


def resolve_today(clock_now: datetime, today: str | None) -> date:
    """O "hoje" do treino: a data local que o front mandou, ou a data UTC do servidor.

    Aceita no máximo 1 dia de diferença da data UTC (fusos vão de UTC-12 a UTC+14, mas o
    app é de uso pessoal e uma data muito distante só pode ser erro).
    """
    utc_today = clock_now.date()
    if today is None:
        return utc_today
    try:
        chosen = date.fromisoformat(today)
    except ValueError:  # ex.: mês 13
        raise invalid_parameter("today não é uma data válida") from None
    if abs((chosen - utc_today).days) > 1:
        raise invalid_parameter("today está a mais de 1 dia da data do servidor")
    return chosen


def today_param(clock: ClockDep, today: TodayQuery = None) -> date:
    return resolve_today(clock(), today)


GenerationDep = Annotated[PuzzleGeneration, Depends(puzzle_generation)]
TodayDep = Annotated[date, Depends(today_param)]
