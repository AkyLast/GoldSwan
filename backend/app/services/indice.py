"""Índice de uma partida para a árvore de aberturas: do PGN às posições e ao nome.

Usado pela sincronização (partida nova) e pelo preenchimento (partidas já salvas).
Não acessa o banco. As regras estão em docs/API.md, "Etapa 4".
"""

import logging
from dataclasses import dataclass

from app.db.models import Game, GamePosition
from app.services.aberturas import UNKNOWN, Opening, Theory, get_theory
from app.services.analise import read_pgn

logger = logging.getLogger(__name__)

# Aumente quando a base ou alguma regra daqui mudar: as partidas salvas são refeitas.
INDEX_VERSION = 1
MAX_PLY = 40  # meios-lances que entram na árvore


@dataclass(frozen=True)
class GameIndex:
    columns: dict  # valores para as colunas de `games`
    positions: list[dict]  # linhas de `game_positions`, ainda sem game_id


class TheoryUnavailable(RuntimeError):
    """A base não pôde ser lida: nenhuma partida pode ser marcada como processada."""


def load_theory() -> Theory:
    try:
        return get_theory()
    except Exception as error:
        raise TheoryUnavailable("não foi possível ler a base de aberturas") from error


def index_pgn(pgn: str) -> GameIndex:
    """Uma partida estranha não pode travar a sync nem o preenchimento: vira índice vazio."""
    theory = load_theory()  # fora do try: falha da base é outro problema
    try:
        return _index(pgn, theory)
    except Exception:
        logger.exception("Partida não pôde ser indexada")
        return GameIndex(empty_columns(), [])


def empty_columns() -> dict:
    return {
        "eco": None,
        "opening_name": UNKNOWN,
        "opening_family": UNKNOWN,
        "family_line": "",
        "theory_plies": 0,
        "theory_exit_epd": None,
        "theory_exit_uci": None,
        "theory_exit_san": None,
        "index_version": INDEX_VERSION,
    }


def _index(pgn: str, theory: Theory) -> GameIndex:
    board, moves, readable = read_pgn(pgn)
    columns = empty_columns()
    positions: list[dict] = []
    seen: set[str] = set()  # só a primeira passagem por uma posição vira linha
    played: list[str] = []  # lances em UCI até a posição atual
    named: list[tuple[int, Opening]] = []  # (quantos lances, abertura) de cada posição nomeada
    last_theory = None  # (quantos lances, EPD, lance seguinte em UCI e SAN)

    epd = board.epd()  # calculada uma vez por posição: é a parte cara
    for ply, move in enumerate(moves[:MAX_PLY], start=1):
        # Tudo que depende da posição antes do lance é lido antes do push.
        uci, san = move.uci(), board.san(move)
        if epd not in seen:
            seen.add(epd)
            positions.append({"ply": ply, "epd": epd, "uci": uci, "san": san})
        if epd in theory.positions:
            last_theory = (ply - 1, epd, uci, san)
        board.push(move)
        played.append(uci)
        epd = board.epd()
        if opening := theory.named.get(epd):
            named.append((ply, opening))

    # `epd` agora é a posição em que a leitura parou. `ended` diz se a partida terminou ali
    # de fato: antes do limite e com o PGN lido inteiro.
    ended = len(played) < MAX_PLY and readable
    if ended and epd not in seen:
        positions.append({"ply": len(played) + 1, "epd": epd, "uci": None, "san": None})
    if epd in theory.positions:
        # Parou ainda na base. Se terminou ali, não houve saída (tudo None). Se só a leitura
        # parou, a saída é DESCONHECIDA: guarda-se a posição, sem lance.
        last_theory = (len(played), None if ended else epd, None, None)

    if last_theory:
        plies, exit_epd, exit_uci, exit_san = last_theory
        columns.update(
            theory_plies=plies,
            theory_exit_epd=exit_epd,
            theory_exit_uci=exit_uci,
            theory_exit_san=exit_san,
        )

    if named:
        deepest = named[-1][1]
        # Primeiro ponto da partida em que ela já estava na família final.
        entered = next(count for count, opening in named if opening.family == deepest.family)
        columns.update(
            eco=deepest.eco,
            opening_name=deepest.name,
            opening_family=deepest.family,
            family_line=",".join(played[:entered]),
        )
    return GameIndex(columns, positions)


def apply_index(game: Game) -> None:
    """Preenche uma partida nova (ainda não gravada) com o nome e as posições."""
    index = index_pgn(game.pgn)
    for column, value in index.columns.items():
        setattr(game, column, value)
    game.positions = [GamePosition(**position) for position in index.positions]
