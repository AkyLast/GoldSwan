"""T1 (lado back): contrato docs/API.md x OpenAPI nos campos e nulos.

Só valida o back: o OpenAPI gerado pelo app deve expor os campos documentados em
docs/API.md com a nulidade correta (campos opcionais aparecem; nulos usam anyOf com null).
Sem rede real."""

import tempfile

from app.config import Settings
from app.main import create_app


def _schemas():
    with tempfile.TemporaryDirectory() as tmp:
        app = create_app(Settings(username="alice", database_url=f"sqlite:///{tmp}/c.db"))
        return app.openapi()["components"]["schemas"]


def _prop(schemas, nome, campo):
    return schemas[nome]["properties"][campo]


def _e_nulo(propriedade):
    """True quando o esquema aceita null (Optional em docs/API.md)."""
    return any(
        alternativa.get("type") == "null"
        for alternativa in propriedade.get("anyOf", [])
    ) or propriedade.get("nullable") is True


def test_stats_errors_campos_e_nulos():
    schemas = _schemas()
    resumo = schemas["ErrorSummary"]
    assert set(resumo["properties"]) == {
        "total_games", "analyzed_games", "failed_games",
        "thresholds", "overall", "by_phase", "by_color",
    }
    assert set(resumo["required"]) == {
        "total_games", "analyzed_games", "failed_games",
        "thresholds", "overall", "by_phase", "by_color",
    }
    contagem = schemas["ErrorCount"]
    assert set(contagem["properties"]) == {"count", "per_game"}
    # per_game e float | None (nulo quando nao há partidas analisadas)
    assert _e_nulo(_prop(schemas, "ErrorCount", "per_game"))
    assert "per_game" in contagem["required"]


def test_stats_worst_moves_campos_e_nulos():
    schemas = _schemas()
    lista = schemas["WorstMoveList"]
    assert set(lista["properties"]) == {"thresholds", "moves"}
    lance = schemas["WorstMove"]
    assert set(lance["properties"]) == {
        "game", "ply", "move_number", "phase", "classification",
        "fen_before", "played", "best", "win_chance_before",
        "win_chance_after", "win_chance_loss",
    }
    # best e MoveRef | None
    assert _e_nulo(_prop(schemas, "WorstMove", "best"))
    assert "best" in lance["required"]
    assert lance["properties"]["classification"]["enum"] == [
        "inaccuracy", "mistake", "blunder",
    ]


def test_games_lista_campos_e_nulos():
    schemas = _schemas()
    item = schemas["GameItem"]
    esperados = {
        "id", "url", "end_time", "color", "opponent", "user_rating",
        "opponent_rating", "result", "time_class", "time_control",
        "rated", "eco", "opening_name", "opening_family",
        "analysis_status", "errors", "analysis_version", "reanalysis",
        "classes", "accuracy",
    }
    assert esperados <= set(item["properties"])
    # Campos opcionais que podem vir nulos (documentados com | None em API.md)
    for campo in ("user_rating", "opponent_rating", "eco", "errors",
                  "analysis_version", "classes", "accuracy"):
        assert _e_nulo(_prop(schemas, "GameItem", campo)), campo
