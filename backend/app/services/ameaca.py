import chess

from app.services.sacrificio import exposed_squares
from app.services.temas import mates_in_one


def ignores_threat(board: chess.Board, move: chess.Move) -> bool:
    me = board.turn
    after = board.copy(stack=False)
    after.push(move)
    still_exposed = exposed_squares(board, me, legal_only=False) & exposed_squares(after, me, legal_only=True)
    return bool(still_exposed) or (threatens_mate(board) and mates_in_one(after))


def threatens_mate(board: chess.Board) -> bool:
    if board.is_check():
        return False
    waiting = board.copy(stack=False)
    waiting.push(chess.Move.null())
    return mates_in_one(waiting)
