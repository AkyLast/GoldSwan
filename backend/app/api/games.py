from typing import Annotated

from fastapi import APIRouter, Path, Query, Request, Response

from app.api.analysis import engine_not_found_error, queue_stopping_error
from app.api.deps import AnalysisManagerDep, ClassCountManagerDep, ClassRulesDep, PeriodDep, SessionDep, UsernameDep
from app.api.errors import ApiError
from app.db.models import Game
from app.schemas import (
    AnalysisMode,
    Color,
    GameAnalysisRequest,
    GameAnalysisState,
    GameDetail,
    GameList,
    GroupBy,
    Result,
    TimeClass,
)
from app.services.consulta_partidas import GameFilters, get_game_analysis, get_game_detail, list_games
from app.services.estatisticas import Filters
from app.services.fila_analise import AnalysisInProgress
from app.services.stockfish import EngineNotFound

router = APIRouter(prefix="/games")

MAX_ID = 2**63 - 1  # maior inteiro que o banco aceita
GameId = Annotated[int, Path(le=MAX_ID)]
NO_STORE = {"Cache-Control": "no-store"}


def find_game(session: SessionDep, game_id: int, username: str) -> Game:
    game = session.get(Game, game_id)
    # Partida de outro usuário responde igual a inexistente.
    if game is None or game.username != username.lower():
        raise ApiError(404, "game_not_found", "Partida não encontrada.")
    return game


@router.get("")
def games(
    username: UsernameDep,
    session: SessionDep,
    manager: AnalysisManagerDep,
    class_counts: ClassCountManagerDep,
    rules: ClassRulesDep,
    dates: PeriodDep,
    color: Color | None = None,
    result: Result | None = None,
    time_class: TimeClass | None = None,
    opening: str | None = None,
    opening_group: GroupBy = "family",
    analyzed: bool | None = None,
    opponent: Annotated[str | None, Query(max_length=50)] = None,
    q: Annotated[str | None, Query(min_length=1, max_length=50)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=MAX_ID)] = 0,
) -> GameList:
    filters = GameFilters(
        base=Filters(username, *dates, time_class, color),
        result=result,
        opening=opening,
        opening_group=opening_group,
        analyzed=analyzed,
        opponent=opponent,
        q=q,
    )
    queue, completion = manager.queue_states(), manager.completion_states()  # antes de ler o banco
    classes_index = class_counts.status(session, username)  # o estado da recontagem, antes da página
    return list_games(session, filters, queue, limit, offset, completion, rules, classes_index)


@router.get("/{game_id}")
def game_detail(
    request: Request, game_id: GameId, username: UsernameDep, session: SessionDep, manager: AnalysisManagerDep,
    rules: ClassRulesDep,
) -> GameDetail:
    queue, completion = manager.queue_states(), manager.completion_states()  # antes de ler o banco
    return get_game_detail(
        session, find_game(session, game_id, username), queue, rules, completion, request.app.state.standing_cache
    )


@router.get("/{game_id}/analysis")
def game_analysis(
    game_id: GameId, username: UsernameDep, session: SessionDep, manager: AnalysisManagerDep, response: Response
) -> GameAnalysisState:
    find_game(session, game_id, username)
    work = manager.work_of(game_id)
    response.headers.update(NO_STORE)
    return get_game_analysis(session, game_id, work)


@router.post("/{game_id}/analysis", status_code=202)
def analyze_one_game(
    game_id: GameId,
    username: UsernameDep,
    session: SessionDep,
    manager: AnalysisManagerDep,
    response: Response,
    mode: AnalysisMode | None = None,
) -> GameAnalysisRequest:
    find_game(session, game_id, username)
    session.close()  # devolve a conexão: a fila usa as próprias
    try:
        analysis_status, queue_status = manager.request_game(game_id, username, mode)
    except AnalysisInProgress:
        raise queue_stopping_error() from None
    except EngineNotFound:
        raise engine_not_found_error() from None
    if analysis_status == "done":
        response.status_code = 200  # nada a fazer
    return GameAnalysisRequest(
        game_id=game_id, analysis_status=analysis_status, analysis=queue_status
    )
