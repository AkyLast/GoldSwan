"""Teoria de aberturas: a base lichess-org/chess-openings, lida de app/aberturas_base/.

Uma posição é identificada pela EPD (os 4 primeiros campos da FEN: peças, vez, roque e
en passant só quando a captura é legal). Assim, ordens de lances diferentes que chegam à
mesma posição contam como a mesma (transposições). As regras estão em docs/API.md.
"""

import csv
import threading
from dataclasses import dataclass
from pathlib import Path

import chess

UNKNOWN = "Desconhecida"
BASE_DIR = Path(__file__).resolve().parents[1] / "aberturas_base"

# Sistemas que a base registra como variação de um começo genérico ganham família própria.
GENERIC_FAMILIES = {"Queen's Pawn Game", "Indian Defense"}
SYSTEMS = {
    "London System": "London System",
    "Accelerated London System": "London System",
    "Colle System": "Colle System",
    "Torre Attack": "Torre Attack",
}


@dataclass(frozen=True)
class Opening:
    eco: str
    name: str
    family: str


@dataclass(frozen=True)
class Theory:
    named: dict[str, Opening]  # EPD -> abertura que termina nessa posição
    positions: frozenset[str]  # todas as EPDs de todas as linhas, inclusive as intermediárias


def opening_family(name: str) -> str:
    """ "Sicilian Defense: Najdorf Variation" -> "Sicilian Defense"."""
    base, _, variation = name.partition(": ")
    base = base.split(", with ")[0]  # "London System, with Be2" -> "London System"
    if base in GENERIC_FAMILIES:
        return SYSTEMS.get(variation.split(", ")[0], base)
    return base


def read_theory(directory: Path = BASE_DIR) -> Theory:
    start = chess.Board()
    # As linhas repetem muito o começo umas das outras: cada prefixo é jogado uma vez só.
    boards: dict[tuple[str, ...], chess.Board] = {(): start}
    named: dict[str, Opening] = {}
    positions = {start.epd()}

    for letter in "abcde":
        with open(directory / f"{letter}.tsv", encoding="utf-8", newline="") as file:
            for row in csv.DictReader(file, delimiter="\t"):
                prefix: tuple[str, ...] = ()
                for token in row["pgn"].split():
                    if token.endswith("."):  # número do lance
                        continue
                    previous, prefix = prefix, (*prefix, token)
                    if prefix not in boards:
                        board = boards[previous].copy(stack=False)
                        board.push_san(token)
                        boards[prefix] = board
                        positions.add(board.epd())
                name = row["name"]
                named[boards[prefix].epd()] = Opening(row["eco"], name, opening_family(name))

    return Theory(named, frozenset(positions))


_theory: Theory | None = None
_theory_lock = threading.Lock()


def get_theory() -> Theory:
    """Carregada na primeira vez que alguém precisa (cerca de 1 s) e guardada na memória."""
    global _theory
    with _theory_lock:  # duas threads pedindo juntas: só uma lê os arquivos
        if _theory is None:
            _theory = read_theory()
        return _theory
