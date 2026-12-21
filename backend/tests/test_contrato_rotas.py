"""Rede de segurança permanente (TAREFA 3 do pen_regr.txt).

1. Compara as rotas do OpenAPI do app com docs/API.md: toda rota documentada existe no app
   e toda rota do app aparece no contrato (salvo exceções listadas).
2. Sobe o app com banco vazio e chama todas as rotas GET sem parametros obrigatorios,
   esperando nunca 500.

Nenhuma chamada real ao Chess.com nem ao Stockfish: o app eh construido com banco em tmp_path
e transporte de rede falso (conftest/puzzle_support).
"""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.puzzle_support import build_app

API_MD = Path(__file__).resolve().parents[2] / "docs" / "API.md"

# Rotas que o FastAPI expoe por padrao e nao fazem parte do contrato front/back.
EXCECOES = {("GET", "/openapi.json")}

_ROTA = re.compile(r"(GET|POST|PUT|PATCH|DELETE)\s+(/api/[^\s`\)]+)")
_PARAM = re.compile(r"\{[^}]+\}")


def _norm(caminho: str) -> str:
    """Normaliza nomes de parametros de path para comparacao ({id} == {game_id} == {param})."""
    return _PARAM.sub("{param}", caminho)


# Documentadas mas ainda nao implementadas (etapas futuras / fora do escopo atual).
NAO_IMPLEMENTADAS: set[tuple[str, str]] = set()


def rotas_documentadas() -> set[tuple[str, str]]:
    """Extrai (METODO, caminho base) de docs/API.md, ignorando exemplos de uso com query."""
    texto = API_MD.read_text(encoding="utf-8")
    rotas: set[tuple[str, str]] = set()
    for metodo, bruto in _ROTA.findall(texto):
        # Remove a query string de exemplos de uso (ex.: /api/games?opening=X&limit=20).
        caminho = bruto.split("?", 1)[0].strip().rstrip(",).")
        # Ignora exemplos ilustrativos com placeholders ou codificados.
        if "<" in caminho or "%" in caminho:
            continue
        caminho = _norm(caminho)
        rotas.add((metodo.upper(), caminho))
    return rotas - NAO_IMPLEMENTADAS


def rotas_app(tmp_path: Path) -> set[tuple[str, str]]:
    """(METODO, caminho) registradas no OpenAPI do app."""
    app = build_app(tmp_path)
    spec = app.openapi()
    rotas: set[tuple[str, str]] = set()
    for caminho, operacoes in spec["paths"].items():
        for metodo in operacoes:
            rotas.add((metodo.upper(), _norm(caminho)))
    return rotas


@pytest.fixture
def app_routes(tmp_path):
    return rotas_app(tmp_path)


def test_toda_rota_documentada_existe_no_app(app_routes):
    faltando = rotas_documentadas() - app_routes
    assert not faltando, f"Rotas documentadas em API.md ausentes do app: {sorted(faltando)}"


def test_toda_rota_do_app_esta_documentada(app_routes):
    documento = rotas_documentadas() | EXCECOES
    extras = app_routes - documento
    assert not extras, f"Rotas do app nao documentadas em API.md: {sorted(extras)}"


# --- GETs sem parametros obrigatorios nunca retornam 500 com banco vazio ---

_GETS_SEM_OBRIGATORIOS = [
    "/api/health",
    "/api/sync",
    "/api/analysis",
    "/api/stats/summary",
    "/api/stats/openings",
    "/api/stats/errors",
    "/api/stats/worst-moves",
    "/api/stats/timeline",
    "/api/stats/diagnosis",
    "/api/games",
    "/api/openings/index",
    "/api/puzzles",
    "/api/tips",
    "/api/tips/status",
    "/api/tips/summary",
    "/api/tips/batches",
    "/api/training/queue",
    "/api/training/map",
    "/api/training/stats",
    "/api/training/themes",
    "/api/training/journey",
    "/api/bot/move",
    "/api/engine/cache",
    "/api/puzzles/{puzzle_id}/hint",
    "/api/engine/status",
]


@pytest.mark.parametrize("caminho", _GETS_SEM_OBRIGATORIOS)
def test_get_sem_parametros_obrigatorios_nunca_retorna_500(tmp_path, caminho):
    app = build_app(tmp_path)
    with TestClient(app) as client:
        resposta = client.get(caminho)
        assert resposta.status_code != 500, (
            f"GET {caminho} retornou 500 com banco vazio: {resposta.text[:200]}"
        )
