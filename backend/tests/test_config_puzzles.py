"""Etapa 5: os critérios de geração vêm do .env e entram na versão de geração."""

import pytest

from app.config import load_settings
from app.services.puzzles import PuzzleParams


def settings(tmp_path, text: str):
    env = tmp_path / ".env"
    env.write_text(text)
    return load_settings(env)


def test_padroes(tmp_path, monkeypatch):
    for name in ("PUZZLE_MIN_CLASS", "PUZZLE_MAX_PER_GAME", "PUZZLE_MARGIN", "PUZZLE_DEPTH", "PUZZLE_VERIFY_DEPTH"):
        monkeypatch.delenv(name, raising=False)
    s = settings(tmp_path, "")
    assert (s.puzzle_min_class, s.puzzle_max_per_game, s.puzzle_margin, s.puzzle_depth, s.puzzle_verify_depth) == ("mistake", 3, 10.0, 14, 18)


def test_valores_do_env(tmp_path, monkeypatch):
    for name in ("PUZZLE_MIN_CLASS", "PUZZLE_MAX_PER_GAME", "PUZZLE_MARGIN", "PUZZLE_DEPTH", "PUZZLE_VERIFY_DEPTH"):
        monkeypatch.delenv(name, raising=False)
    s = settings(tmp_path, "PUZZLE_MIN_CLASS=Blunder\nPUZZLE_MAX_PER_GAME=5\nPUZZLE_MARGIN=12,5\nPUZZLE_DEPTH=16\nPUZZLE_VERIFY_DEPTH=20\n")
    assert (s.puzzle_min_class, s.puzzle_max_per_game, s.puzzle_margin, s.puzzle_depth, s.puzzle_verify_depth) == ("blunder", 5, 12.5, 16, 20)


@pytest.mark.parametrize(
    "line",
    ["PUZZLE_MIN_CLASS=grave", "PUZZLE_MAX_PER_GAME=0", "PUZZLE_MAX_PER_GAME=51", "PUZZLE_MARGIN=-1",
     "PUZZLE_MARGIN=101", "PUZZLE_MARGIN=0", "PUZZLE_MARGIN=nan", "PUZZLE_MARGIN=abc", "PUZZLE_DEPTH=25", "PUZZLE_DEPTH=x", "PUZZLE_VERIFY_DEPTH=27", "PUZZLE_VERIFY_DEPTH=0"],
)
def test_valor_invalido_impede_subir(tmp_path, monkeypatch, line):
    monkeypatch.delenv(line.split("=")[0], raising=False)
    with pytest.raises(ValueError, match=line.split("=")[0]):
        settings(tmp_path, line + "\n")


def test_cada_parametro_muda_a_versao_de_geracao():
    base = PuzzleParams()
    versions = {
        base.version,
        PuzzleParams(min_class="inaccuracy").version,
        PuzzleParams(max_per_game=4).version,
        PuzzleParams(margin=12.0).version,
        PuzzleParams(depth=15).version,
        PuzzleParams(verify_depth=20).version,
    }
    assert len(versions) == 6
    assert base.version == "1:mistake=10:3:10:14:18"
    assert PuzzleParams(margin=10).version == PuzzleParams(margin=10.0).version  # 10 e 10.0 são a mesma versão


def test_confirmacao_nao_pode_ser_mais_rasa_que_o_filtro(tmp_path, monkeypatch):
    for name in ("PUZZLE_DEPTH", "PUZZLE_VERIFY_DEPTH"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(ValueError, match="PUZZLE_VERIFY_DEPTH"):
        settings(tmp_path, "PUZZLE_DEPTH=20\nPUZZLE_VERIFY_DEPTH=16\n")
    assert settings(tmp_path, "PUZZLE_DEPTH=20\nPUZZLE_VERIFY_DEPTH=20\n").puzzle_verify_depth == 20


def test_versao_nao_perde_precisao_da_margem():
    assert PuzzleParams(margin=10.000001).version != PuzzleParams(margin=10.0).version
    assert PuzzleParams(margin=12.5).version == "1:mistake=10:3:12.5:14:18"


def test_env_example_traz_os_cinco_parametros():
    from pathlib import Path

    text = (Path(__file__).resolve().parents[2] / ".env.example").read_text()
    for name in ("PUZZLE_MIN_CLASS", "PUZZLE_MAX_PER_GAME", "PUZZLE_MARGIN", "PUZZLE_DEPTH", "PUZZLE_VERIFY_DEPTH"):
        assert f"\n{name}=" in text
