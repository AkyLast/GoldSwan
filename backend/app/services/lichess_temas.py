GROUPS = {
    "tactics": (
        "fork", "pin", "skewer", "discoveredAttack", "doubleCheck", "hangingPiece", "xRayAttack",
        "deflection", "attraction", "interference", "capturingDefender", "intermezzo", "trappedPiece",
        "zugzwang", "clearance", "sacrifice", "quietMove", "defensiveMove", "discoveredCheck",
    ),
    "mates": (
        "mateIn1", "mateIn2", "mateIn3", "mateIn4", "backRankMate", "smotheredMate", "arabianMate",
        "anastasiaMate", "bodenMate", "hookMate",
    ),
    "middlegame": (
        "kingsideAttack", "queensideAttack", "exposedKing", "attackingF2F7", "advancedPawn", "promotion",
    ),
    "endgames": (
        "endgame", "pawnEndgame", "rookEndgame", "bishopEndgame", "knightEndgame", "queenEndgame",
        "queenRookEndgame",
    ),
}
GROUP_OF = {theme: group for group, themes in GROUPS.items() for theme in themes}
CATALOG_THEMES = tuple(GROUP_OF)
