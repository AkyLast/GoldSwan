from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse

from app.api.deps import (
    ColorFiltersDep,
    IndexStatusDep,
    LineQuery,
    SessionDep,
    TheoryDep,
    UsernameDep,
    invalid_parameter,
    read_line,
)
from app.schemas import Color, IndexResponse, PositionDetail, PositionEvals, PositionGameList, Ranking
from app.services.arvore import get_position, get_position_games, get_ranking
from app.services.arvore_avaliacao import TreeEvaluator
from app.services.repertorio import family_progress
from app.services.linha import InvalidLine, parse_move

router = APIRouter(prefix="/openings")

MAX_ID = 2**63 - 1
MAX_EVAL_MOVES = 12  # filhos por chamada de /position/evals
NO_STORE = {"Cache-Control": "no-store"}  # a posição é privada (como nas rotas do motor)


@router.get("/index")
def index_status(index: IndexStatusDep) -> IndexResponse:
    return IndexResponse(index=index)


@router.get("/ranking")
def ranking(
    index: IndexStatusDep,  # primeiro: lido antes das consultas
    filters: ColorFiltersDep,
    session: SessionDep,
    theory: TheoryDep,
    min_games: Annotated[int, Query(ge=1, le=MAX_ID)] = 1,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
) -> Ranking:
    return get_ranking(
        session, filters, theory, min_games, limit, index,
        progress_of=lambda games_by_family: family_progress(session, filters, games_by_family),
    )


def tree_evaluator(request: Request) -> TreeEvaluator:
    return TreeEvaluator(request.app.state.engine_service, request.app.state.settings.tree_eval)


@router.get("/position", response_model=PositionDetail)
def position(
    request: Request,
    index: IndexStatusDep,
    filters: ColorFiltersDep,
    session: SessionDep,
    theory: TheoryDep,
    line: LineQuery = "",
    eval_mode: Annotated[Literal["on", "off"], Query(alias="eval")] = "on",
):
    parsed = read_line(line, theory)
    detail = get_position(session, filters, parsed, theory, index)
    if eval_mode == "off":  # o campo nem aparece, e o motor não é tocado
        return JSONResponse(detail.model_dump(mode="json", exclude={"eval"}))
    # Só olha o cache e enfileira (wait=0): quem repete a pergunta é /position/evals.
    detail.eval = tree_evaluator(request).position(parsed.board, filters.color).shown
    return detail


@router.get("/position/evals", response_model=PositionEvals)
def position_evals(
    request: Request,
    _username: UsernameDep,
    theory: TheoryDep,
    color: Color,
    line: LineQuery = "",
    moves: Annotated[str, Query(max_length=80)] = "",  # 12 lances de 5 caracteres e 11 vírgulas
    wait_ms: Annotated[int, Query(ge=0, le=5000)] = 1000,
):
    parsed = read_line(line, theory)
    result = tree_evaluator(request).tree(parsed.board, color, read_child_moves(parsed.board, moves), wait_ms / 1000)
    result.line = parsed.moves
    body = result.model_dump(mode="json")
    if result.complete:
        del body["retry_after_ms"]  # ausente quando não há o que repetir
    return JSONResponse(body, headers=NO_STORE)


def read_child_moves(board, text: str) -> list:
    """Os lances filhos pedidos, na ordem. `parse_move` padroniza o roque e não põe a FEN em mensagem de erro."""
    texts = text.split(",") if text else []
    if len(texts) > MAX_EVAL_MOVES:
        raise invalid_parameter(f"moves com mais de {MAX_EVAL_MOVES} lances")
    moves = []
    for item in texts:
        try:
            move = parse_move(board, item)
        except InvalidLine as error:
            raise invalid_parameter(str(error)) from None
        if move in moves:
            raise invalid_parameter("moves tem lance repetido")
        moves.append(move)
    return moves


@router.get("/position/games")
def position_games(
    index: IndexStatusDep,
    filters: ColorFiltersDep,
    session: SessionDep,
    theory: TheoryDep,
    line: LineQuery = "",
    move: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=MAX_ID)] = 0,
) -> PositionGameList:
    parsed = read_line(line, theory)
    if move:
        try:
            move = parse_move(parsed.board, move).uci()
        except InvalidLine as error:
            raise invalid_parameter(str(error)) from None
    return get_position_games(session, filters, parsed.epd, move, limit, offset, index)
