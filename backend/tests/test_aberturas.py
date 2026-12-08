import pytest

from app.services.aberturas import UNKNOWN, opening_family, opening_name


@pytest.mark.parametrize(
    ("eco_url", "expected_name", "expected_family"),
    [
        (
            "https://www.chess.com/openings/Scandinavian-Defense-Mieses-Kotrc-Main-Line-4.g3-Nf6",
            "Scandinavian Defense Mieses Kotrc Main Line",
            "Scandinavian Defense",
        ),
        (
            "https://www.chess.com/openings/Italian-Game-Giuoco-Piano-Main-Line-5.d3",
            "Italian Game Giuoco Piano Main Line",
            "Italian Game",
        ),
        (
            "https://www.chess.com/openings/Queens-Gambit-Declined-with-3.Nc3",
            "Queens Gambit Declined",
            "Queens Gambit",
        ),
        (
            "https://www.chess.com/openings/Sicilian-Defense-2...Nc6",
            "Sicilian Defense",
            "Sicilian Defense",
        ),
        (
            "https://www.chess.com/openings/Kings-Indian-Attack-Spasov-Variation-and-5.O-O",
            "Kings Indian Attack Spasov Variation",
            "Kings Indian Attack",
        ),
        (
            "https://www.chess.com/openings/London-System/",
            "London System",
            "London System",
        ),
        (
            "https://www.chess.com/openings/Reti-Opening-1.Nf3-d5",
            "Reti Opening",
            "Reti Opening",
        ),
        (
            "https://www.chess.com/openings/Ponziani-Steinitz-Trap",
            "Ponziani Steinitz Trap",
            "Ponziani Steinitz Trap",
        ),
        (None, UNKNOWN, UNKNOWN),
        ("", UNKNOWN, UNKNOWN),
        ("https://www.chess.com/openings/Undefined", UNKNOWN, UNKNOWN),
        ("https://www.chess.com/openings/1.e4-e5", UNKNOWN, UNKNOWN),
        ("https://www.chess.com/analysis", UNKNOWN, UNKNOWN),
    ],
)
def test_opening_name_and_family_from_eco_url(
    eco_url: str | None, expected_name: str, expected_family: str
):
    name = opening_name(eco_url)
    assert name == expected_name
    assert opening_family(name) == expected_family
