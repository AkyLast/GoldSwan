import json
import re
import tempfile
from pathlib import Path

from app.config import Settings
from app.main import create_app

API_MD = Path(__file__).resolve().parents[2] / "docs" / "API.md"


def _schemas():
    with tempfile.TemporaryDirectory() as tmp:
        app = create_app(Settings(username="alice", database_url=f"sqlite:///{tmp}/c.db"))
        return app.openapi()["components"]["schemas"]


def _blocos_json():
    texto = open(API_MD, encoding="utf-8").read()
    resultado = []
    for bruto in re.findall(r"```json\n(.*?)\n```", texto, re.S):
        try:
            obj = json.loads(bruto)
        except Exception:
            continue
        if isinstance(obj, dict):
            resultado.append(obj)
    return resultado


def _encontrar(blocos, chaves):
    for bloco in blocos:
        if isinstance(bloco, dict) and all(chave in bloco for chave in chaves):
            return bloco
    raise AssertionError(f"bloco nao encontrado para {chaves}")


def _e_nulo(propriedade):
    return any(
        alt.get("type") == "null" for alt in propriedade.get("anyOf", [])
    ) or propriedade.get("nullable") is True


def _verificar(bloco, schema):
    propriedades = set(schema["properties"])
    documentadas = set(bloco.keys())
    ausentes = documentadas - propriedades
    assert not ausentes, f"campos documentados ausentes do OpenAPI: {sorted(ausentes)}"


def test_contrato_campos_stats_errors():
    schemas = _schemas()
    bloco = _encontrar(_blocos_json(), ["total_games", "analyzed_games", "failed_games", "by_phase"])
    _verificar(bloco, schemas["ErrorSummary"])
    assert _e_nulo(schemas["ErrorCount"]["properties"]["per_game"])


def test_contrato_campos_stats_worst_moves():
    schemas = _schemas()
    bloco = _encontrar(_blocos_json(), ["thresholds", "moves"])
    _verificar(bloco, schemas["WorstMoveList"])
    assert _e_nulo(schemas["WorstMove"]["properties"]["best"])


def test_contrato_campos_games():
    schemas = _schemas()
    bloco = _encontrar(_blocos_json(), ["total", "limit", "offset", "games"])
    _verificar(bloco, schemas["GameList"])
    assert _e_nulo(schemas["GameItem"]["properties"]["user_rating"])
