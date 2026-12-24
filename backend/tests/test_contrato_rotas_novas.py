import pytest

from app.config import Settings
from app.main import create_app
from tests.contrato_support import (
    anulaveis_de, diferencas_de, esquema_da_resposta, esquema_do_corpo, exemplo_de, propriedades_de,
)
from tests.test_contrato_campos import _juntar

ITEM_PUZZLE = "### Item de puzzle (lista e fila)"
RANKING = "## GET /api/openings/ranking"
CAMPOS_DE_LANCE_ANULAVEIS = [
    "badge", "badge.fallback", "best", "classification", "comment", "eval_after", "eval_after.cp", "eval_after.mate",
    "eval_before", "eval_before.cp", "eval_before.mate", "eval_second", "eval_second.cp", "eval_second.mate",
    "is_sacrifice", "move_class", "only_move", "sacrifice_depth", "sacrifice_loss", "sacrifice_value", "second_margin", "user_win_chance_after",
    "win_chance_after", "win_chance_before", "win_chance_loss",
]
CLASSES_DO_PUZZLE = {
    "classification", "game_id", "last_move", "loss", "opening", "opening.eco", "ply", "progress",
}

ROTAS = {
    ("get", "/api/stats/openings"): {
        "blocos": [("## GET /api/stats/openings", 0, None)],
        "anulaveis": {"openings[].accuracy", "openings[].eco", "openings[].theory_until_move"},
    },
    ("get", "/api/openings/ranking"): {
        "blocos": [(RANKING, 0, None), (RANKING + " (acréscimo: `fen` e `repertoire`) (item 6)", 0, "openings[]")],
        "anulaveis": {
            "openings[].accuracy", "openings[].eco", "openings[].repertoire", "openings[].theory_until_move",
            "theory.avg_moves",
        },
    },
    ("get", "/api/puzzles"): {
        "blocos": [
            ("## GET /api/puzzles", 0, None), (ITEM_PUZZLE, 0, "items[]"), (ITEM_PUZZLE, 1, "items[].progress"),
        ],
        "anulaveis": {"generation.error", "items[].tags"} | {f"items[].{campo}" for campo in CLASSES_DO_PUZZLE},
    },
    ("get", "/api/puzzles/{puzzle_id}"): {
        "blocos": [
            ("## GET /api/puzzles/{id}", 0, None), (ITEM_PUZZLE, 0, "puzzle"), (ITEM_PUZZLE, 1, "puzzle.progress"),
        ],
        "anulaveis": {
            "engine", "game", "game.opponent_rating", "game.user_rating", "generation.error", "rating.current",
            "rating.gain", "rating.loss", "puzzle.tags",
        } | {f"puzzle.{campo}" for campo in CLASSES_DO_PUZZLE},
    },
    ("get", "/api/puzzles/{puzzle_id}/hint"): {
        "blocos": [("## GET /api/puzzles/{id}/hint", 0, None)],
        "anulaveis": set(),
    },
    ("post", "/api/puzzles/{puzzle_id}/attempts"): {
        "blocos": [("## POST /api/puzzles/{id}/attempts", 2, None)],
        "anulaveis": {"line", "mistake", "move", "progress", "reply", "solution"},
    },
    ("get", "/api/training/stats"): {
        "blocos": [("## GET /api/training/stats", 0, None)],
        "anulaveis": {
            "accuracy", "by_box[].accuracy", "by_phase[].accuracy", "by_phase[].rating", "by_theme[].accuracy",
            "by_theme_phase[].accuracy", "by_theme_phase[].rating", "generation.error", "previous_accuracy",
            "rating.current", "rating.delta", "rating.weekly[].rating", "avg_correct_ms", "avg_duration_ms",
            "avg_wrong_ms",
        },
    },
    ("get", "/api/training/map"): {
        "blocos": [("## GET /api/training/map", 0, None)],
        "anulaveis": {"generation.error", "trails[].avg_loss"},
    },
    ("post", "/api/training/runs"): {
        "blocos": [("## POST /api/training/runs", 1, None)],
        "anulaveis": set(),
    },
    ("get", "/api/training/run-puzzles"): {
        "blocos": [("## GET /api/training/run-puzzles", 0, None)],
        "anulaveis": set(),
    },
    ("get", "/api/training/catalog"): {
        "blocos": [("## GET /api/training/catalog", 0, None)],
        "anulaveis": {"imported_at", "stats.accuracy", "stats.rating"},
    },
    ("get", "/api/training/openings"): {
        "blocos": [("## GET /api/training/openings", 0, None)],
        "anulaveis": {"imported_at"},
    },
    ("get", "/api/analysis"): {
        "blocos": [("## GET /api/analysis", 0, None)],
        "anulaveis": {"engine.version", "error", "finished_at", "params", "params.time_class", "progress", "started_at"},
    },
    ("get", "/api/settings"): {
        "blocos": [("## GET /api/settings", 0, None)],
        "anulaveis": {"data.db_size_bytes", "engine.version"},
    },
    ("delete", "/api/engine/cache"): {
        "blocos": [("## DELETE /api/engine/cache", 0, None)],
        "anulaveis": set(),
    },
    ("post", "/api/bot/move"): {
        "blocos": [("## POST /api/bot/move", 1, None)],
        "anulaveis": set(),
    },
    ("get", "/api/games/{game_id}"): {
        "blocos": [
            ("## GET /api/games/{id}", 0, None),
            ("### `GET /api/games` e `GET /api/games/{id}`: o item `game`", 0, "game"),
            ("## GET /api/games (acréscimo: `classes`) (item 5)", 0, "game"),
            ("### `GET /api/games/{id}`: acréscimos", 0, None),
            ("### `GET /api/games/{id}`: livro, frases, efeitos e resumo", 0, None),
        ],
        "extra": {"game": {"accuracy": {"user": 1.0, "opponent": 1.0}}},
        "anulaveis": {
            "engine", "game.accuracy", "game.accuracy.opponent", "game.accuracy.user", "game.analysis_version",
            "game.classes", "game.eco", "game.errors", "game.opponent_rating", "game.reanalysis", "game.user_rating",
            "insights", "review.counts", "review.counts_off_book",
        } | {
            f"insights.phase_grades.{lado}.{grupo}"
            for lado in ("user", "opponent")
            for grupo in ("opening", "tactics", "strategy", "endgame")
        } | {
            f"insights.standing.items.{medida}.better_than"
            for medida in ("accuracy", "opening", "middlegame", "endgame", "blunders")
        } | {f"moves[].{campo}" for campo in CAMPOS_DE_LANCE_ANULAVEIS},
    },
}

LADO_DO_RATING_ANULAVEIS = {
    "reason", "anchor_rating", "recorded_rating", "accuracy", "expected_accuracy", "diff_pp", "estimate", "bound",
    "band", "curve_depth", "analysis_depth",
}
FAIXA = {"band": {"low": 100, "high": 600}}
ROTAS[("get", "/api/game-ratings")] = {
    "blocos": [("## Resposta de GET /api/game-ratings", 0, None)],
    "extra": {"items": [{"user": FAIXA, "opponent": FAIXA}]},
    "anulaveis": {"items[].reason", "items[].user", "items[].opponent"}
    | {f"items[].{lado}.{campo}" for lado in ("user", "opponent") for campo in LADO_DO_RATING_ANULAVEIS},
}

ROTAS[("post", "/api/training/openings/puzzle")] = ROTAS[("get", "/api/puzzles/{puzzle_id}")]

ids = [f"{metodo}-{rota.strip('/').replace('/', '_')}" for metodo, rota in ROTAS]


@pytest.fixture
def openapi(tmp_path):
    return create_app(Settings(username="alice", database_url=f"sqlite:///{tmp_path / 'c.db'}")).openapi()


def exemplo_da_rota(chave):
    exemplo = exemplo_de(*ROTAS[chave]["blocos"])
    return _juntar(exemplo, ROTAS[chave].get("extra", {}))


@pytest.mark.parametrize("chave", ROTAS, ids=ids)
def test_campos_iguais_nos_dois_sentidos_e_em_todos_os_niveis(openapi, chave):
    metodo, rota = chave
    esquema = esquema_da_resposta(openapi, rota, metodo)
    diferencas = diferencas_de(openapi, esquema, exemplo_da_rota(chave))
    assert not diferencas, "\n".join(diferencas)


@pytest.mark.parametrize("chave", ROTAS, ids=ids)
def test_campos_anulaveis(openapi, chave):
    metodo, rota = chave
    assert anulaveis_de(openapi, esquema_da_resposta(openapi, rota, metodo)) == ROTAS[chave]["anulaveis"]


def test_corpo_do_robo_documentado_e_aceito(openapi):
    esquema = esquema_do_corpo(openapi, "/api/bot/move")
    documentado = exemplo_de(("## POST /api/bot/move", 0, None))
    propriedades = propriedades_de(openapi, esquema)
    assert set(propriedades) == set(documentado)
    obrigatorios = openapi["components"]["schemas"]["BotMoveRequest"]["required"]
    assert set(obrigatorios) == {"moves", "level", "color"}


def test_corpo_da_tentativa_aceita_so_os_campos_documentados(openapi):
    esquema = esquema_do_corpo(openapi, "/api/puzzles/{puzzle_id}/attempts")
    assert set(propriedades_de(openapi, esquema)) == {"move", "moves", "give_up", "today", "hinted", "duration_ms"}


def parametros(openapi, rota):
    return {p["name"]: p for p in openapi["paths"][rota]["get"].get("parameters", [])}


def limites(parametro):
    esquema = parametro["schema"]
    inteiro = next((opcao for opcao in esquema.get("anyOf", []) if opcao.get("type") == "integer"), esquema)
    return inteiro.get("minimum"), inteiro.get("maximum"), esquema.get("default")


@pytest.mark.parametrize(
    "rota,nome,esperado",
    [
        ("/api/stats/timeline", "weeks", (1, 52, None)),
        ("/api/stats/diagnosis", "games", (5, 100, 20)),
        ("/api/training/stats", "days", (1, 365, 30)),
        ("/api/stats/openings", "limit", (1, 500, 50)),
        ("/api/openings/ranking", "limit", (1, 500, 50)),
        ("/api/puzzles", "limit", (1, 100, 20)),
    ],
)
def test_limites_de_consulta_iguais_aos_do_contrato(openapi, rota, nome, esperado):
    assert limites(parametros(openapi, rota)[nome]) == esperado


@pytest.mark.parametrize(
    "rota,nomes",
    [
        ("/api/stats/timeline", {"weeks", "time_class", "from", "to", "granularity"}),
        ("/api/stats/diagnosis", {"games", "from", "to", "time_class", "today"}),
        ("/api/training/journey", {"today"}),
        ("/api/training/themes", set()),
        ("/api/training/stats", {"days", "today"}),
    ],
)
def test_consultas_aceitas_sao_as_documentadas(openapi, rota, nomes):
    assert set(parametros(openapi, rota)) == nomes


def test_dificuldade_aceita_so_os_tres_valores_documentados(openapi):
    opcoes = parametros(openapi, "/api/puzzles")["difficulty"]["schema"]["anyOf"]
    assert [opcao["enum"] for opcao in opcoes if "enum" in opcao] == [["easy", "medium", "hard"]]
