import json
import re
from pathlib import Path

import pytest

from app.config import Settings
from app.main import create_app

API_MD = Path(__file__).resolve().parents[2] / "docs" / "API.md"

ROTAS = {
    "/api/settings": {
        "secoes": ["## GET /api/settings"],
        "anulaveis": {"data.db_size_bytes", "engine.version"},
    },
    "/api/training/openings": {
        "secoes": ["## GET /api/training/openings"],
        "anulaveis": {"imported_at"},
    },
    "/api/stats/summary": {
        "secoes": ["## GET /api/stats/summary"],
        "anulaveis": {
            "score", "most_played_opening", "by_color.white.score", "by_color.white.most_played_opening",
            "by_color.black.score", "by_color.black.most_played_opening", "first_game_at", "last_game_at",
            "by_time_class[].score", "accuracy.average", "accuracy.recent", "accuracy.previous", "accuracy.delta",
        },
    },
    "/api/stats/timeline": {
        "secoes": ["## GET /api/stats/timeline"],
        "anulaveis": {
            "granularity", "from", "to", "points[].score", "points[].accuracy", "weeks[].score", "weeks[].accuracy",
        },
    },
    "/api/stats/diagnosis": {
        "secoes": ["## GET /api/stats/diagnosis"],
        "anulaveis": {
            "based_on.from", "based_on.to", "items[].value", "items[].previous", "items[].move_from",
            "items[].move_to", "items[].opening_family", "items[].color", "items[].practice.done",
            "items[].practice.goal", "items[].action.target.theme", "items[].action.target.phase",
            "items[].action.target.family", "items[].action.target.color", "items[].action.target.game_id",
            "items[].action.target.ply",
        },
    },
    "/api/training/themes": {
        "secoes": ["## GET /api/training/themes"],
        "anulaveis": {"themes[].accuracy", "themes[].rating"},
    },
    "/api/training/journey": {
        "secoes": ["## GET /api/training/journey"],
        "anulaveis": {
            "nodes[].puzzle_id", "nodes[].theme", "daily.puzzle_id", "daily.theme", "daily.phase", "daily.difficulty",
            "records.storm", "records.streak",
        },
    },
    "/api/stats/errors": {
        "secoes": ["## GET /api/stats/errors"],
        "anulaveis": {
            f"{grupo}.{contagem}.per_game"
            for grupo in ["overall", "by_phase.opening", "by_phase.middlegame", "by_phase.endgame", "by_color.white", "by_color.black"]
            for contagem in ["inaccuracies", "mistakes", "blunders"]
        },
    },
    "/api/stats/worst-moves": {
        "secoes": ["## GET /api/stats/worst-moves"],
        "anulaveis": {"moves[].best"},
    },
    "/api/games": {
        "secoes": [
            "## GET /api/games",
            "### `GET /api/games` e `GET /api/games/{id}`: o item `game`",
            "## GET /api/games (acréscimo: `classes`) (item 5)",
            "## `GET /api/games` (acréscimo: `accuracy`)",
        ],
        "anulaveis": {
            f"games[].{campo}"
            for campo in [
                "user_rating", "opponent_rating", "eco", "errors", "analysis_version", "reanalysis", "classes",
                "accuracy", "accuracy.user", "accuracy.opponent",
            ]
        },
    },
}


def _secao(titulo):
    linhas = API_MD.read_text(encoding="utf-8").splitlines()
    assert titulo in linhas, f"seção ausente de docs/API.md: {titulo}"
    inicio = linhas.index(titulo) + 1
    nivel = len(titulo.split(" ")[0])
    corpo, dentro_de_bloco = [], False
    for linha in linhas[inicio:]:
        if linha.startswith("```"):
            dentro_de_bloco = not dentro_de_bloco
        elif not dentro_de_bloco and re.match(rf"#{{1,{nivel}}} ", linha):
            break
        corpo.append(linha)
    return "\n".join(corpo)


def _juntar(atual, novo):
    if isinstance(novo, dict):
        junto = dict(atual or {})
        for chave, valor in novo.items():
            if chave != "...":
                junto[chave] = _juntar(junto.get(chave), valor)
        return junto
    if isinstance(novo, list):
        item = None
        for valor in [*(atual or []), *novo]:
            item = _juntar(item, valor)
        return [] if item is None else [item]
    return atual if novo is None else novo


def _exemplo(secoes):
    exemplo = {}
    for titulo in secoes:
        blocos = re.findall(r"^```json\n(.*?)\n```", _secao(titulo), re.S | re.M)
        assert blocos, f"seção sem exemplo json: {titulo}"
        bloco = json.loads(blocos[0])
        if secoes[0] == "## GET /api/games" and "games" not in bloco:
            bloco = {"games": [bloco]}
        exemplo = _juntar(exemplo, bloco)
    return exemplo


def _resolver(esquema, componentes):
    while True:
        if "$ref" in esquema:
            esquema = componentes[esquema["$ref"].rsplit("/", 1)[1]]
        elif "anyOf" in esquema:
            reais = [opcao for opcao in esquema["anyOf"] if opcao.get("type") != "null"]
            if len(reais) != 1:
                return esquema
            esquema = reais[0]
        else:
            return esquema


def _chaves(esquema, componentes):
    if "properties" in esquema:
        return dict(esquema["properties"])
    if "propertyNames" in esquema:
        nomes = _resolver(esquema["propertyNames"], componentes)["enum"]
        return {nome: esquema["additionalProperties"] for nome in nomes}
    return None


def _diferencas(exemplo, esquema, componentes, caminho=""):
    esquema = _resolver(esquema, componentes)
    if exemplo is None:
        return []
    if esquema.get("type") == "array":
        if not isinstance(exemplo, list) or not exemplo:
            return [f"{caminho}: a API devolve lista e docs/API.md não mostra um item"]
        return _diferencas(exemplo[0], esquema["items"], componentes, caminho + "[]")
    chaves = _chaves(esquema, componentes)
    if chaves is None:
        if isinstance(exemplo, (dict, list)):
            return [f"{caminho}: docs/API.md mostra estrutura e a API devolve valor simples"]
        return []
    if not isinstance(exemplo, dict):
        return [f"{caminho}: a API devolve objeto e docs/API.md não"]
    prefixo = f"{caminho}." if caminho else ""
    achados = [f"{prefixo}{nome}: documentado e ausente do OpenAPI" for nome in sorted(set(exemplo) - set(chaves))]
    achados += [f"{prefixo}{nome}: no OpenAPI e sem documentação" for nome in sorted(set(chaves) - set(exemplo))]
    for nome in sorted(set(exemplo) & set(chaves)):
        achados += _diferencas(exemplo[nome], chaves[nome], componentes, prefixo + nome)
    return achados


def _anulaveis(esquema, componentes, caminho=""):
    achados = {caminho} if any(opcao.get("type") == "null" for opcao in esquema.get("anyOf", [])) else set()
    esquema = _resolver(esquema, componentes)
    if esquema.get("type") == "array":
        return achados | _anulaveis(esquema["items"], componentes, caminho + "[]")
    for nome, filho in (_chaves(esquema, componentes) or {}).items():
        achados |= _anulaveis(filho, componentes, f"{caminho}.{nome}" if caminho else nome)
    return achados


@pytest.fixture
def openapi(tmp_path):
    return create_app(Settings(username="alice", database_url=f"sqlite:///{tmp_path / 'c.db'}")).openapi()


def _resposta(openapi, rota):
    return openapi["paths"][rota]["get"]["responses"]["200"]["content"]["application/json"]["schema"]


@pytest.mark.parametrize("rota", ROTAS, ids=[rota.rsplit("/", 1)[1] for rota in ROTAS])
def test_campos_iguais_nos_dois_sentidos_e_em_todos_os_niveis(openapi, rota):
    componentes = openapi["components"]["schemas"]
    diferencas = _diferencas(_exemplo(ROTAS[rota]["secoes"]), _resposta(openapi, rota), componentes)
    assert not diferencas, "\n".join(diferencas)


@pytest.mark.parametrize("rota", ROTAS, ids=[rota.rsplit("/", 1)[1] for rota in ROTAS])
def test_campos_anulaveis(openapi, rota):
    componentes = openapi["components"]["schemas"]
    assert _anulaveis(_resposta(openapi, rota), componentes) == ROTAS[rota]["anulaveis"]
