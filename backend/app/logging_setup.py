"""Logs do app visíveis em INFO (etapa 6: uma linha por chamada ao provedor de LLM).

Num `uvicorn` normal só os loggers `uvicorn.*` são configurados; o logger `app` fica sem handler e no nível
WARNING do logger raiz, então um `logger.info(...)` some. Aqui o `app` passa para INFO e, **só se ninguém mais
tiver configurado um handler** (nem ele nem o logger raiz), ganha um handler simples no stderr.

Por que "só se ninguém mais":
- sob o pytest (`caplog`) ou num script que já configurou o logging, o handler existente recebe as mensagens
  (propagam para o raiz) e um segundo handler duplicaria cada linha;
- o uvicorn aplica `dictConfig` com `disable_existing_loggers=False`, então não desliga o `app` nem o nosso handler.

Chamar de novo é inofensivo (não empilha handlers).

Etapa 8 (privacidade das posições): a FEN pedida em `GET /api/engine/eval?fen=...` não pode ir a log.
- `uvicorn.access` imprime a URL inteira. O filtro `MaskAccessQuery` tira a query de **toda** linha de acesso
  (não só da rota do motor): comparar o caminho com uma lista de rotas falharia com `%65`, barra final,
  maiúsculas ou `//`, e nenhuma query desta API é útil para depurar o suficiente para justificar o risco.
  A linha continua mostrando o caminho, o método e o status; a query vira `?<omitido>`.
- O python-chess registra, em ERROR, "Exception parsing pv from info ..., position at root: <FEN>" quando o
  motor manda uma linha ilegível. O filtro `HideFen` do logger `chess.engine` troca qualquer FEN por um aviso.
- O mesmo vale para o logger `chess.pgn`: um PGN com lance ilegal (a recontagem das classes lê todos na subida)
  vira "illegal san ... in <FEN> while parsing <Game at 0x... ('Branco' vs. 'Preto', ...)>", com a posição e os
  nomes dos jogadores. O `HideFen` troca a FEN e a lista de cabeçalhos do `<Game ...>`.
"""

import logging
import re
import sys

HANDLER_NAME = "goldfish-app"
FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
QUERY_PLACEHOLDER = "?<omitido>"
# Uma FEN (ou só o campo das peças): 8 fileiras separadas por "/", opcionalmente seguidas de vez, roque, en passant e contadores.
FEN_PATTERN = re.compile(
    r"[prnbqkPRNBQK1-8]{1,8}(?:/[prnbqkPRNBQK1-8]{1,8}){7}(?:\s+[wb]\s+(?:-|[KQkqA-Ha-h]{1,4})\s+(?:-|[a-h][36])(?:\s+\d+\s+\d+)?)?"
)
FEN_PLACEHOLDER = "<posição omitida>"
# `<Game at 0x... ('Branco' vs. 'Preto', '2026.12.01' at 'Local')>`: a representação de um jogo do python-chess traz os nomes.
GAME_PATTERN = re.compile(r"<Game at (0x[0-9a-fA-F]+) \(.*\)>")
GAME_PLACEHOLDER = r"<Game at \1 (cabeçalhos omitidos)>"


class MaskAccessQuery(logging.Filter):
    """Tira a query (onde viaja a FEN) de toda linha de acesso do uvicorn."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        # uvicorn: args = (cliente, método, caminho com query, versão do HTTP, status)
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str) and "?" in args[2]:
            record.args = (*args[:2], args[2].split("?", 1)[0] + QUERY_PLACEHOLDER, *args[3:])
        return True


class HideFen(logging.Filter):
    """Troca por um aviso a FEN e os nomes dos jogadores que o python-chess põe na mensagem (pv ou PGN ilegível)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.exc_info:
            record.exc_text = _hide(logging.Formatter().formatException(record.exc_info))
            record.exc_info = None
        try:
            message = record.getMessage()
        except (TypeError, ValueError):  # formato quebrado: deixa como está
            return True
        hidden = _hide(message)
        if hidden != message:
            record.msg, record.args = hidden, None
        return True


def _hide(text: str) -> str:
    return GAME_PATTERN.sub(GAME_PLACEHOLDER, FEN_PATTERN.sub(FEN_PLACEHOLDER, text))


def configure_logging() -> None:
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(item, MaskAccessQuery) for item in access.filters):
        access.addFilter(MaskAccessQuery())
    for name in ("chess.engine", "chess.pgn"):
        chess_logger = logging.getLogger(name)
        if not any(isinstance(item, HideFen) for item in chess_logger.filters):
            chess_logger.addFilter(HideFen())
    logger = logging.getLogger("app")
    logger.setLevel(logging.INFO)
    if logger.hasHandlers() or any(handler.get_name() == HANDLER_NAME for handler in logger.handlers):
        return
    handler = logging.StreamHandler(sys.stderr)
    handler.set_name(HANDLER_NAME)
    handler.setFormatter(logging.Formatter(FORMAT))
    logger.addHandler(handler)
