"""Nome da abertura a partir do header ECOUrl do PGN.

Ex.: https://www.chess.com/openings/Scandinavian-Defense-Main-Line-4.g3-Nf6
     nome:    "Scandinavian Defense Main Line"
     família: "Scandinavian Defense"
"""

import re
from urllib.parse import unquote

UNKNOWN = "Desconhecida"
FAMILY_WORDS = {"Defense", "Game", "Opening", "Gambit", "Attack", "System"}
# A sequência de lances começa em "..." ou em um número de lance ("-4.").
MOVES_START = re.compile(r"\.\.\.|-?\d+\.")


def opening_name(eco_url: str | None) -> str:
    if not eco_url or "/openings/" not in eco_url:
        return UNKNOWN
    slug = unquote(eco_url.split("/openings/", 1)[1]).strip("/")
    slug = MOVES_START.split(slug)[0].strip("-.")
    slug = re.sub(r"-(with|and)$", "", slug)  # sobra de "...-with-3.Nc3"
    if slug in ("", "Undefined"):
        return UNKNOWN
    return slug.replace("-", " ")


def opening_family(name: str) -> str:
    """Corta o nome na primeira palavra que fecha o nome de uma família (aproximação)."""
    words = name.split()
    for position, word in enumerate(words):
        if word in FAMILY_WORDS:
            return " ".join(words[: position + 1])
    return name
