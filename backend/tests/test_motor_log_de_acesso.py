"""Etapa 8: nenhum log imprime a FEN pedida em /api/engine/eval (privacidade): acesso do uvicorn e erros do python-chess."""

import logging
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote

import httpx
import pytest

import chess
import chess.engine

from app.logging_setup import FEN_PLACEHOLDER, HideFen, MaskAccessQuery, configure_logging

BACKEND = Path(__file__).resolve().parents[1]
FEN = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1"


def access_record(path: str) -> logging.LogRecord:
    """Um registro como o do uvicorn: args = (cliente, método, caminho com query, versão do HTTP, status)."""
    return logging.LogRecord(
        "uvicorn.access", logging.INFO, "x", 1, '%s - "%s %s HTTP/%s" %d', ("127.0.0.1:5000", "GET", path, "1.1", 200), None
    )


ENGINE_EVAL = "/api/engine/eval"


@pytest.mark.parametrize(
    ("path", "shown"),
    [
        (f"{ENGINE_EVAL}?fen={quote(FEN)}&depth=14", f"{ENGINE_EVAL}?<omitido>"),
        (f"{ENGINE_EVAL}?fen=", f"{ENGINE_EVAL}?<omitido>"),
        # caminhos que uma comparação exata com a rota deixaria passar:
        (f"/api/%65ngine/eval?fen={quote(FEN)}", "/api/%65ngine/eval?<omitido>"),
        (f"{ENGINE_EVAL}/?fen={quote(FEN)}", f"{ENGINE_EVAL}/?<omitido>"),
        (f"//api/engine/eval?fen={quote(FEN)}", "//api/engine/eval?<omitido>"),
        (f"/API/ENGINE/EVAL?fen={quote(FEN)}", "/API/ENGINE/EVAL?<omitido>"),
        (f"/api/engine/./eval?fen={quote(FEN)}", "/api/engine/./eval?<omitido>"),
        ("/api/openings/position?color=white&line=e2e4", "/api/openings/position?<omitido>"),  # toda query some
        (ENGINE_EVAL, ENGINE_EVAL),  # sem query: nada a esconder
        ("/api/engine/status", "/api/engine/status"),
    ],
)
def test_filtro_tira_a_query_de_toda_linha_de_acesso(path, shown):
    record = access_record(path)
    assert MaskAccessQuery().filter(record) is True  # nunca descarta o registro
    message = record.getMessage()
    assert f"GET {shown} HTTP/1.1" in message and "200" in message and "127.0.0.1:5000" in message
    for secret in ("rnbqkbnr", "4P3", "KQkq", "fen="):
        assert secret not in message


def test_registro_de_outro_formato_passa_sem_quebrar():
    record = logging.LogRecord("uvicorn.access", logging.INFO, "x", 1, "texto %s", ("fen=rnbqkbnr",), None)
    assert MaskAccessQuery().filter(record) is True and record.getMessage() == "texto fen=rnbqkbnr"


def test_configure_logging_poe_os_filtros_uma_vez_so():
    targets = [
        (logging.getLogger("uvicorn.access"), MaskAccessQuery),
        (logging.getLogger("chess.engine"), HideFen),
        (logging.getLogger("chess.pgn"), HideFen),
    ]
    saved = [(logger, [f for f in logger.filters if isinstance(f, kind)]) for logger, kind in targets]
    for logger, items in saved:
        for item in items:
            logger.removeFilter(item)
    try:
        configure_logging()
        configure_logging()
        for logger, kind in targets:
            assert len([f for f in logger.filters if isinstance(f, kind)]) == 1
    finally:
        for logger, kind in targets:
            for item in [f for f in logger.filters if isinstance(f, kind)]:
                logger.removeFilter(item)
        for logger, items in saved:
            for item in items:
                logger.addFilter(item)


# ---- python-chess: "Exception parsing pv from info ..., position at root: <FEN>"

@pytest.fixture
def chess_logs(caplog):
    configure_logging()  # create_app faz isto; aqui garante o filtro no logger chess.engine
    caplog.set_level(logging.DEBUG, logger="chess.engine")
    return caplog


def test_pv_ilegivel_do_motor_nao_poe_a_fen_no_log(chess_logs):
    board = chess.Board(FEN)
    chess.engine._parse_uci_info("depth 5 score cp 10 pv e7e1 e8e9", board)  # lances que não existem
    text = chess_logs.text
    assert "pv" in text and FEN_PLACEHOLDER in text  # o erro continua registrado, só a posição some
    for secret in ("rnbqkbnr", "PPPP1PPP", "KQkq", FEN):
        assert secret not in text


CORRUPT_PGN = '[White "SegredoBranco"]\n[Black "SegredoPreto"]\n\n1. e4 e5 2. Qxx7 Nc6 3. Nf3 *\n'


def test_pgn_corrompido_nao_poe_fen_nem_nomes_no_log(chess_logs):
    import io

    import chess.pgn

    game = chess.pgn.read_game(io.StringIO(CORRUPT_PGN))
    assert game.errors  # o python-chess achou o lance ilegal e registrou
    text = chess_logs.text
    assert "illegal san" in text and FEN_PLACEHOLDER in text and "cabeçalhos omitidos" in text  # o erro fica, o resto some
    for secret in ("SegredoBranco", "SegredoPreto", "rnbqkbnr", "PPPP1PPP", "KQkq"):
        assert secret not in text


def test_o_python_chess_sem_o_filtro_poe_fen_e_nomes_do_pgn_no_log(caplog):
    """Sonda: sem o filtro o PGN corrompido vaza a FEN e os nomes (prova que o teste acima pega o vazamento)."""
    import io

    import chess.pgn

    logger = logging.getLogger("chess.pgn")
    saved = [f for f in logger.filters if isinstance(f, HideFen)]
    for item in saved:
        logger.removeFilter(item)
    try:
        caplog.set_level(logging.DEBUG, logger="chess.pgn")
        chess.pgn.read_game(io.StringIO(CORRUPT_PGN))
        assert "rnbqkbnr" in caplog.text and "SegredoBranco" in caplog.text
    finally:
        for item in saved:
            logger.addFilter(item)


def test_o_python_chess_sem_o_filtro_realmente_poe_a_fen_no_log(caplog):
    """Sonda: prova que o teste acima pega o vazamento (sem o filtro a FEN aparece)."""
    logger = logging.getLogger("chess.engine")
    saved = [f for f in logger.filters if isinstance(f, HideFen)]
    for item in saved:
        logger.removeFilter(item)
    try:
        caplog.set_level(logging.DEBUG, logger="chess.engine")
        chess.engine._parse_uci_info("depth 5 score cp 10 pv e7e1", chess.Board(FEN))
        assert "rnbqkbnr" in caplog.text
    finally:
        for item in saved:
            logger.addFilter(item)


@pytest.mark.parametrize(
    "text",
    [
        f"position at root: {FEN}",
        "root: rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR",  # só o campo das peças
        "r3k2r/pp3ppp/8/8/8/8/PPP2PPP/R3K2R w KQkq - 0 1 e depois texto",
        "8/8/8/4k3/8/8/4K3/8 w - - 12 40",
    ],
)
def test_hidefen_troca_qualquer_forma_de_fen(text):
    record = logging.LogRecord("chess.engine", logging.ERROR, "x", 1, "%s", (text,), None)
    assert HideFen().filter(record) is True
    message = record.getMessage()
    assert FEN_PLACEHOLDER in message and "/8/" not in message and "PPP" not in message and "pppp" not in message


def test_hidefen_nao_mexe_em_mensagem_sem_fen_nem_quebra_com_formato_ruim():
    ok = logging.LogRecord("chess.engine", logging.WARNING, "x", 1, "%s: Unexpected engine output: %r", ("sf", "info foo"), None)
    assert HideFen().filter(ok) is True and ok.getMessage() == "sf: Unexpected engine output: 'info foo'"
    bad = logging.LogRecord("chess.engine", logging.WARNING, "x", 1, "%d", ("não é número",), None)
    assert HideFen().filter(bad) is True


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_uvicorn_real_nao_imprime_a_fen_no_log_de_acesso(tmp_path):
    """Sobe o `uvicorn --factory` como no README e confere o stderr: a FEN não aparece; o resto do acesso sim."""
    port = free_port()
    env = {
        **{k: v for k, v in os.environ.items() if not k.startswith(("LLM_", "TIPS_", "DATABASE_", "ENGINE_"))},
        "DATABASE_URL": f"sqlite:///{tmp_path / 'uvicorn.db'}", "CHESSCOM_USERNAME": "alice",
        "NO_PROXY": "127.0.0.1", "STOCKFISH_PATH": "/nao/existe",  # 503 na rota: o que importa é a linha de acesso
    }
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:create_app", "--factory", "--port", str(port), "--log-level", "info"],
        cwd=BACKEND, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(300):
            try:
                if httpx.get(f"{base}/api/health", trust_env=False, timeout=30).status_code == 200:
                    break
            except httpx.TransportError:
                time.sleep(0.1)
        else:
            pytest.fail("o uvicorn não subiu")
        response = httpx.get(f"{base}/api/engine/eval", params={"fen": FEN, "depth": 14}, trust_env=False, timeout=30)
        assert response.status_code == 503  # o pedido foi mesmo atendido (e logado)
        httpx.get(f"{base}/api/engine/status", trust_env=False, timeout=30)
        for sneaky in (f"/api/engine/eval/?fen={quote(FEN)}", f"/api/%65ngine/eval?fen={quote(FEN)}", f"//api/engine/eval?fen={quote(FEN)}",
                       f"/API/ENGINE/EVAL?fen={quote(FEN)}", f"/api/games?q={quote(FEN)}"):
            httpx.get(f"{base}{sneaky}", trust_env=False, timeout=30)  # 404/307 etc.: o que importa é o log
    finally:
        server.terminate()
        output, _ = server.communicate(timeout=10)
    access_lines = [line for line in output.splitlines() if "GET /api/engine" in line]
    assert any("GET /api/engine/eval?<omitido> HTTP/1.1" in line and "503" in line for line in access_lines), output
    assert output.count("?<omitido>") >= 6  # todas as variações tiveram a query tirada
    assert any("GET /api/engine/status HTTP/1.1" in line for line in access_lines)  # o resto do log fica normal
    for secret in ("rnbqkbnr", "4P3", "KQkq", "fen="):
        assert secret not in output
