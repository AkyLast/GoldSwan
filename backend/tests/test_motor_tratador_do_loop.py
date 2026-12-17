import asyncio
import logging
from types import SimpleNamespace

import chess
import chess.engine
import pytest

from app.logging_setup import configure_logging
from app.services.stockfish import StockfishEngine, _on_engine_loop_error
from tests.motor_support import E4_FEN, wait_until
from tests.test_stockfish_real import STOCKFISH_BIN

BOARD_ONLY = E4_FEN.split()[0]


class FakeAnalysis:
    def __init__(self) -> None:
        self.errors: list[BaseException] = []

    def set_exception(self, error: BaseException) -> None:
        self.errors.append(error)


def context_for(error: BaseException, analysis: FakeAnalysis) -> dict:
    protocol = SimpleNamespace(command=SimpleNamespace(analysis=analysis))
    return {"message": f"Exception in callback com a posição {E4_FEN}", "exception": error, "protocol": protocol}


@pytest.fixture
def loop():
    event_loop = asyncio.new_event_loop()
    yield event_loop
    event_loop.close()


@pytest.fixture
def root_log(caplog):
    configure_logging()
    caplog.set_level(logging.DEBUG)
    return caplog


def test_excecao_que_nao_e_do_motor_nao_vaza_a_fen_e_nao_encerra_a_busca(loop, root_log):
    analysis = FakeAnalysis()
    error = ValueError(f"posição inválida {E4_FEN}")

    _on_engine_loop_error(loop, context_for(error, analysis))

    assert root_log.records
    assert BOARD_ONLY not in root_log.text
    assert "ValueError" in root_log.text
    assert analysis.errors == []


def test_excecao_do_motor_encerra_a_busca_sem_vazar_a_fen(loop, root_log):
    analysis = FakeAnalysis()
    error = chess.engine.EngineError(f"resposta inválida para {E4_FEN}")

    _on_engine_loop_error(loop, context_for(error, analysis))

    assert BOARD_ONLY not in root_log.text
    assert len(analysis.errors) == 1 and isinstance(analysis.errors[0], chess.engine.EngineError)


def test_excecao_sem_mensagem_nem_busca_em_andamento_so_e_registrada(loop, root_log):
    _on_engine_loop_error(loop, {"exception": chess.engine.EngineError("falha")})
    _on_engine_loop_error(loop, {})

    assert "EngineError" in root_log.text and "NoneType" in root_log.text


@pytest.mark.skipif(STOCKFISH_BIN is None, reason="Stockfish não encontrado no ambiente")
def test_motor_real_segue_utilizavel_depois_de_erro_que_nao_e_do_motor(root_log):
    engine = StockfishEngine(STOCKFISH_BIN, 6)
    try:
        loop = engine._engine.protocol.loop
        wait_until(lambda: loop.get_exception_handler() is _on_engine_loop_error, 5, "o tratador do loop não foi instalado")

        loop.call_soon_threadsafe(loop.call_exception_handler, context_for(ValueError(f"posição {E4_FEN}"), FakeAnalysis()))
        wait_until(lambda: "ValueError" in root_log.text, 5, "o erro não foi registrado")
        result = engine.evaluate(chess.Board())
    finally:
        engine.close()

    assert result.best_move is not None
    assert BOARD_ONLY not in root_log.text
