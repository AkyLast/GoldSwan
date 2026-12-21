import chess
from fastapi import APIRouter, Request

from app.api.errors import ApiError
from app.schemas import BotMove, BotMoveRequest
from app.services.motor_interativo import InvalidPosition, parse_position
from app.services.robo import MAX_LEVEL, MIN_LEVEL, GameOver, IllegalGame, NotBotTurn, check_counters, replay_game
from app.services.stockfish import EngineCrashed, EngineNotFound

router = APIRouter(prefix="/bot")


@router.post("/move")
def bot_move(request: Request, body: BotMoveRequest) -> BotMove:
    level = body.level
    if level != "max" and not (isinstance(level, int) and MIN_LEVEL <= level <= MAX_LEVEL):
        raise ApiError(422, "bot_level_invalid", "Nível do robô inválido: use de 400 a 3190 ou max.")
    try:
        start = body.start_fen or chess.STARTING_FEN
        parse_position(start)
        check_counters(start)
        board = replay_game(chess.Board(start), body.moves, body.color)
    except (InvalidPosition, IllegalGame):
        raise ApiError(422, "invalid_position", "Posição ou lance inválido.") from None
    except GameOver:
        raise ApiError(409, "game_over", "A partida já terminou.") from None
    except NotBotTurn:
        raise ApiError(409, "not_bot_turn", "Não é a vez do robô.") from None
    try:
        move, thinking_ms = request.app.state.bot_service.move(board, level, body.seed)
    except EngineNotFound:
        raise ApiError(503, "engine_not_found", "O Stockfish não foi encontrado ou não iniciou.") from None
    except EngineCrashed:
        raise ApiError(503, "engine_failed", "O motor caiu durante uma busca.") from None
    return BotMove(uci=move.uci(), thinking_ms=thinking_ms)
