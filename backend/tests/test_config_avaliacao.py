"""Etapa 10: a profundidade, o MultiPV e os limiares da avaliação na árvore vêm do .env, com validação na subida."""

import pytest

from app.config import load_settings
from app.services.regras_avaliacao import TreeEvalRules

NAMES = (
    "OPENINGS_EVAL_DEPTH", "OPENINGS_EVAL_CHILD_DEPTH", "OPENINGS_EVAL_MULTIPV",
    "OPENINGS_EVAL_BEST_LOSS", "OPENINGS_EVAL_NOTABLE_LOSS",
)


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)


def settings(tmp_path, text: str):
    env = tmp_path / ".env"
    env.write_text(text)
    return load_settings(env)


def test_padroes_do_contrato(tmp_path):
    assert settings(tmp_path, "").tree_eval == TreeEvalRules(14, 12, 3, 0.5, 2.0)


def test_valores_do_env(tmp_path):
    s = settings(tmp_path, (
        "OPENINGS_EVAL_DEPTH=16\nOPENINGS_EVAL_CHILD_DEPTH=10\nOPENINGS_EVAL_MULTIPV=5\n"
        "OPENINGS_EVAL_BEST_LOSS=0,8\nOPENINGS_EVAL_NOTABLE_LOSS=3.5\n"
    ))
    assert s.tree_eval == TreeEvalRules(16, 10, 5, 0.8, 3.5)


def test_a_variavel_de_ambiente_vale_mais_que_o_arquivo(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENINGS_EVAL_DEPTH", "18")
    assert settings(tmp_path, "OPENINGS_EVAL_DEPTH=16\n").tree_eval.depth == 18


@pytest.mark.parametrize(
    "line",
    [
        "OPENINGS_EVAL_DEPTH=7", "OPENINGS_EVAL_DEPTH=23", "OPENINGS_EVAL_DEPTH=abc", "OPENINGS_EVAL_DEPTH=14.5",
        "OPENINGS_EVAL_CHILD_DEPTH=0", "OPENINGS_EVAL_CHILD_DEPTH=30",
        "OPENINGS_EVAL_MULTIPV=0", "OPENINGS_EVAL_MULTIPV=6",
        "OPENINGS_EVAL_BEST_LOSS=-1", "OPENINGS_EVAL_BEST_LOSS=2.5", "OPENINGS_EVAL_BEST_LOSS=nan",
        "OPENINGS_EVAL_NOTABLE_LOSS=0.4", "OPENINGS_EVAL_NOTABLE_LOSS=11", "OPENINGS_EVAL_NOTABLE_LOSS=abc",
    ],
)
def test_valor_invalido_derruba_a_subida_com_o_nome_da_variavel(tmp_path, line):
    with pytest.raises(ValueError, match=line.split("=")[0]):
        settings(tmp_path, line + "\n")


def test_as_regras_chegam_ate_o_avaliador_e_a_resposta(tmp_path):
    from fastapi.testclient import TestClient

    from tests.conftest import build_test_app
    from tests.motor_support import FakeEngines

    app = build_test_app(
        tmp_path, tree_eval=TreeEvalRules(14, 12, 3, 0.8, 4.0), interactive_engine_factory=FakeEngines()
    )
    with TestClient(app) as client:
        body = client.get("/api/openings/position", params={"color": "white", "line": "e2e4"}).json()
    assert body["eval"]["rules"] == {"best_loss": 0.8, "notable_loss": 4.0}
