import asyncio
import logging
import re
import subprocess
import tomllib
from pathlib import Path
from unittest.mock import MagicMock

import chess.engine
import pytest

from app.logging_setup import configure_logging
from app.services import stockfish

RAIZ = Path(__file__).resolve().parents[2]
FEN_FICTICIA = "8/8/4k3/8/8/4K3/8/7R w - - 12 34"


def contexto(erro, mensagem="Exception in callback"):
    analise = MagicMock()
    contexto = {"message": mensagem, "exception": erro, "protocol": MagicMock()}
    contexto["protocol"].command.analysis = analise
    return contexto, analise


@pytest.fixture
def registros(caplog):
    configure_logging()
    caplog.set_level(logging.DEBUG)
    return caplog


def texto_dos_registros(caplog):
    return "\n".join(f"{item.name} {item.getMessage()} {item.exc_text or ''}" for item in caplog.records)


def test_tratador_nunca_delega_ao_tratador_padrao_do_asyncio():
    laco = MagicMock(spec=asyncio.AbstractEventLoop)
    dados, _ = contexto(ValueError(f"posição {FEN_FICTICIA}"), f"falha em {FEN_FICTICIA}")
    stockfish._on_engine_loop_error(laco, dados)
    laco.default_exception_handler.assert_not_called()
    laco.call_exception_handler.assert_not_called()


def test_excecao_alheia_ao_motor_nao_vaza_fen_em_nenhum_registro(registros):
    laco = MagicMock(spec=asyncio.AbstractEventLoop)
    erro = ValueError(f"posição {FEN_FICTICIA}")
    dados, _ = contexto(erro, f"falha em {FEN_FICTICIA}")
    stockfish._on_engine_loop_error(laco, dados)
    assert registros.records
    assert FEN_FICTICIA not in texto_dos_registros(registros)
    assert not re.search(r"[1-8pnbrqkPNBRQK/]{8,} [wb] ", texto_dos_registros(registros))


def test_excecao_alheia_ao_motor_nao_usa_o_logger_do_asyncio(registros):
    laco = MagicMock(spec=asyncio.AbstractEventLoop)
    dados, _ = contexto(ValueError(f"posição {FEN_FICTICIA}"))
    stockfish._on_engine_loop_error(laco, dados)
    assert [item for item in registros.records if item.name.startswith("asyncio")] == []


def test_erro_do_motor_continua_encerrando_a_busca():
    laco = MagicMock(spec=asyncio.AbstractEventLoop)
    dados, analise = contexto(chess.engine.EngineError("falha"))
    stockfish._on_engine_loop_error(laco, dados)
    analise.set_exception.assert_called_once()
    assert isinstance(analise.set_exception.call_args.args[0], chess.engine.EngineError)


@pytest.mark.xfail(strict=True, reason="F0: o tratador chama set_exception para qualquer exceção, sem isinstance(EngineError)")
def test_so_o_erro_do_motor_encerra_a_busca():
    laco = MagicMock(spec=asyncio.AbstractEventLoop)
    dados, analise = contexto(ValueError(f"posição {FEN_FICTICIA}"))
    stockfish._on_engine_loop_error(laco, dados)
    analise.set_exception.assert_not_called()


@pytest.mark.xfail(strict=True, reason="F0: pyproject.toml ainda declara chess>=1.11 sem teto")
def test_versao_do_python_chess_fixada_em_2_0():
    dados = tomllib.loads((RAIZ / "backend" / "pyproject.toml").read_text(encoding="utf-8"))
    chess_dep = [item.replace(" ", "") for item in dados["project"]["dependencies"] if item.startswith("chess")]
    assert chess_dep == ["chess>=2.0,<2.1"]


def git(*args):
    return subprocess.run(["git", "-C", str(RAIZ), *args], capture_output=True, text=True, check=False)


@pytest.mark.xfail(strict=True, reason="F0: o .gitignore não lista *.egg-info/ nem .pytest_tmp/")
def test_gitignore_cobre_egg_info_e_pasta_temporaria_dos_testes():
    linhas = {linha.strip() for linha in (RAIZ / ".gitignore").read_text(encoding="utf-8").splitlines()}
    assert {"*.egg-info/", ".pytest_tmp/"} <= linhas


@pytest.mark.xfail(strict=True, reason="F0: backend/goldfish_backend.egg-info ainda está no índice do git")
def test_egg_info_fora_do_indice_do_git():
    resposta = git("ls-files")
    assert resposta.returncode == 0
    assert [caminho for caminho in resposta.stdout.splitlines() if "egg-info" in caminho] == []
