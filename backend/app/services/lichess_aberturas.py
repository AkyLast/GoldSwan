import unicodedata

from app.services.aberturas import GENERIC_FAMILIES, SYSTEMS, Theory

LICHESS_ALIASES = {
    "Russian_Game": "Petrov's Defense",
    "Englund_Gambit_Complex": "Englund Gambit",
    "Englund_Gambit_Complex_Declined": "Englund Gambit Declined",
    "Giuoco_Piano": "Italian Game",
    "Kings_Pawn": "King's Pawn Game",
    "System_Double_Duck_Formation": "Bird Opening",
}


def family_key(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).lower()
    return "".join(char for char in plain if char.isascii() and char.isalnum())


class OpeningFamilies:
    def __init__(self, theory: Theory):
        self.known = {family_key(opening.family): opening.family for opening in theory.named.values()}
        self.generic = {family_key(name) for name in GENERIC_FAMILIES}
        self.systems = {family_key(variation): family for variation, family in SYSTEMS.items()}

    def of_tag(self, tag: str) -> str:
        if tag in LICHESS_ALIASES:
            return LICHESS_ALIASES[tag]
        for name in (tag, tag.split("_with_")[0]):
            if family := self.known.get(family_key(name)):
                return family
        return tag.replace("_", " ")

    def of_opening(self, opening: str) -> str:
        first, *others = opening.split()
        if first == "System" and others:
            return self.of_tag(others[0])
        if family_key(first) in self.generic and others and others[0].startswith(f"{first}_"):
            if system := self.systems.get(family_key(others[0].removeprefix(f"{first}_"))):
                return system
        return self.of_tag(first)
