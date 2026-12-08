"""Converte uma partida do JSON do Chess.com em uma linha da tabela games."""

import io
import json
from datetime import UTC, datetime

import chess
import chess.pgn

from app.db.models import Game
from app.services.aberturas import UNKNOWN, opening_family, opening_name

# Códigos de resultado do Chess.com que significam empate.
DRAW_CODES = {"agreed", "repetition", "stalemate", "insufficient", "50move", "timevsinsufficient"}


class UserNotInGame(ValueError):
    pass


def classify_result(code: str) -> str:
    if code == "win":
        return "win"
    return "draw" if code in DRAW_CODES else "loss"


def is_standard_position(fen: str) -> bool:
    # Compara peças, vez, roque e en passant (ignora os contadores de lance).
    return fen.split()[:4] == chess.STARTING_FEN.split()[:4]


def to_game(raw: dict, username: str) -> Game | None:
    """Devolve None para partidas que devem ser ignoradas (ver docs/API.md).

    Levanta KeyError/ValueError/TypeError se os dados vierem incompletos.
    """
    pgn = raw.get("pgn")
    if raw.get("rules") != "chess" or not pgn:
        return None

    headers = chess.pgn.read_headers(io.StringIO(pgn))
    if headers is None:
        return None
    for fen in (headers.get("FEN"), raw.get("initial_setup")):
        if fen and not is_standard_position(fen):
            return None

    username = username.lower()
    if raw["white"]["username"].lower() == username:
        color, opponent_color = "white", "black"
    elif raw["black"]["username"].lower() == username:
        color, opponent_color = "black", "white"
    else:
        raise UserNotInGame
    user, opponent = raw[color], raw[opponent_color]

    eco_url = headers.get("ECOUrl")
    name = opening_name(eco_url)

    return Game(
        username=username,
        uuid=raw.get("uuid") or raw["url"],  # identificador único
        url=raw.get("url", ""),
        end_time=datetime.fromtimestamp(raw["end_time"], UTC).replace(tzinfo=None),
        color=color,
        opponent=opponent["username"],
        user_rating=user.get("rating"),
        opponent_rating=opponent.get("rating"),
        result=classify_result(user["result"]),
        result_detail=user["result"],
        rated=bool(raw.get("rated")),
        time_class=raw["time_class"],
        time_control=raw.get("time_control", ""),
        eco=headers.get("ECO") if name != UNKNOWN else None,
        eco_url=eco_url,
        opening_name=name,
        opening_family=opening_family(name),
        pgn=pgn,
        raw_json=json.dumps({key: value for key, value in raw.items() if key != "pgn"}),
    )
