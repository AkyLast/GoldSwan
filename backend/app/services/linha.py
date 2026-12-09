"""A "linha": lances em UCI desde a posição inicial. É como a API identifica uma posição."""

from dataclasses import dataclass

import chess

from app.schemas import MoveRef, OpeningInfo
from app.services.aberturas import Opening, Theory


class InvalidLine(ValueError):
    pass


@dataclass(frozen=True)
class Line:
    board: chess.Board  # posição no fim da linha
    moves: list[MoveRef]
    opening: Opening | None  # a posição nomeada mais profunda do caminho

    @property
    def epd(self) -> str:
        return self.board.epd()

    @property
    def uci_text(self) -> str:
        return ",".join(move.uci for move in self.moves)


def split_line(text: str) -> list[str]:
    """ "e2e4,c7c5" -> ["e2e4", "c7c5"]; vazio é a posição inicial."""
    return text.split(",") if text else []


def parse_move(board: chess.Board, uci: str) -> chess.Move:
    try:
        move = board.parse_uci(uci)  # confere se é legal e padroniza o roque (e1g1)
    except ValueError:
        raise InvalidLine(f"lance ilegal ou inválido: {uci!r}") from None
    if not move:  # "0000", o lance nulo, passa pelo parse_uci
        raise InvalidLine(f"lance ilegal ou inválido: {uci!r}")
    return move


def replay(ucis: list[str], theory: Theory, max_length: int) -> Line:
    if len(ucis) > max_length:
        raise InvalidLine(f"linha com mais de {max_length} lances")
    board = chess.Board()
    moves: list[MoveRef] = []
    opening = None
    for uci in ucis:
        move = parse_move(board, uci)
        moves.append(MoveRef(uci=move.uci(), san=board.san(move)))
        board.push(move)
        opening = theory.named.get(board.epd(), opening)  # sem nome: herda o anterior
    return Line(board, moves, opening)


def opening_info(opening: Opening | None) -> OpeningInfo | None:
    if opening is None:
        return None
    return OpeningInfo(eco=opening.eco, name=opening.name, family=opening.family)


def color_name(turn: chess.Color) -> str:
    return "white" if turn == chess.WHITE else "black"


def move_number(ply: int) -> int:
    return (ply + 1) // 2
