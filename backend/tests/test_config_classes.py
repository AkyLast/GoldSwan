"""Etapa 9: o modo de análise e os cortes das classes vêm do .env, com validação na subida."""

import pytest

from app.config import load_settings
from app.services.classes import ClassRules

NAMES = (
    "ANALYSIS_MODE", "CLASS_EXCELLENT_LOSS", "CLASS_GREAT_MARGIN", "CLASS_BRILLIANT_BAND", "CLASS_BRILLIANT_MIN_AFTER",
    "CLASS_BRILLIANT_MIN_SACRIFICE", "CLASS_MISSED_OPPONENT_LOSS", "CLASS_MISSED_MIN_CHANCE",
    "CLASS_BRILLIANT_MAX_LOSS", "SACRIFICE_DEPTH",
)


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)


def settings(tmp_path, text: str):
    env = tmp_path / ".env"
    env.write_text(text)
    return load_settings(env)


def test_padroes(tmp_path):
    s = settings(tmp_path, "")
    assert s.analysis_mode == "full"
    assert s.class_rules == ClassRules(2.0, 10.0, 5.0, 50.0, 2, 10.0, 50.0, 2, 90.0, 3.0, 18)


def test_valores_do_env(tmp_path):
    s = settings(tmp_path, (
        "ANALYSIS_MODE=fast\nCLASS_EXCELLENT_LOSS=1,5\nCLASS_GREAT_MARGIN=15\nCLASS_BRILLIANT_BAND=10\n"
        "CLASS_BRILLIANT_MIN_AFTER=45.5\nCLASS_BRILLIANT_MIN_SACRIFICE=2\nCLASS_MISSED_OPPONENT_LOSS=12\nCLASS_MISSED_MIN_CHANCE=40\n"
        "CLASS_BRILLIANT_MAX_LOSS=2,5\nSACRIFICE_DEPTH=20\n"
    ))
    assert s.analysis_mode == "fast"
    assert s.class_rules == ClassRules(1.5, 15.0, 10.0, 45.5, 2, 12.0, 40.0, 2, 90.0, 2.5, 20)


def test_a_variavel_de_ambiente_vale_mais_que_o_arquivo(tmp_path, monkeypatch):
    monkeypatch.setenv("CLASS_GREAT_MARGIN", "30")
    assert settings(tmp_path, "CLASS_GREAT_MARGIN=15\n").class_rules.great_margin == 30.0


@pytest.mark.parametrize(
    "line",
    [
        "ANALYSIS_MODE=turbo", "ANALYSIS_MODE=FULL", "ANALYSIS_MODE=Fast", "CLASS_EXCELLENT_LOSS=0", "CLASS_EXCELLENT_LOSS=5", "CLASS_GREAT_MARGIN=0.5",
        "CLASS_GREAT_MARGIN=101", "CLASS_BRILLIANT_BAND=50", "CLASS_BRILLIANT_BAND=-1", "CLASS_BRILLIANT_MIN_AFTER=101",
        "CLASS_BRILLIANT_MIN_SACRIFICE=1", "CLASS_BRILLIANT_MIN_SACRIFICE=10", "CLASS_BRILLIANT_MIN_SACRIFICE=2,5",
        "CLASS_MISSED_OPPONENT_LOSS=0", "CLASS_MISSED_MIN_CHANCE=101", "CLASS_BRILLIANT_MAX_LOSS=0", "CLASS_BRILLIANT_MAX_LOSS=10,1",
        "SACRIFICE_DEPTH=11", "SACRIFICE_DEPTH=25", "SACRIFICE_DEPTH=18,5", "CLASS_GREAT_MARGIN=abc", "CLASS_GREAT_MARGIN=nan",
    ],
)
def test_valor_invalido_derruba_a_subida_com_o_nome_da_variavel(tmp_path, line):
    with pytest.raises(ValueError, match=line.split("=")[0]):
        settings(tmp_path, line + "\n")
