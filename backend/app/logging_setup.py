"""Logs do app visíveis em INFO (etapa 6: uma linha por chamada ao provedor de LLM).

Num `uvicorn` normal só os loggers `uvicorn.*` são configurados; o logger `app` fica sem handler e no nível
WARNING do logger raiz, então um `logger.info(...)` some. Aqui o `app` passa para INFO e, **só se ninguém mais
tiver configurado um handler** (nem ele nem o logger raiz), ganha um handler simples no stderr.

Por que "só se ninguém mais":
- sob o pytest (`caplog`) ou num script que já configurou o logging, o handler existente recebe as mensagens
  (propagam para o raiz) e um segundo handler duplicaria cada linha;
- o uvicorn aplica `dictConfig` com `disable_existing_loggers=False`, então não desliga o `app` nem o nosso handler.

Chamar de novo é inofensivo (não empilha handlers).
"""

import logging
import sys

HANDLER_NAME = "goldfish-app"
FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def configure_logging() -> None:
    logger = logging.getLogger("app")
    logger.setLevel(logging.INFO)
    if logger.hasHandlers() or any(handler.get_name() == HANDLER_NAME for handler in logger.handlers):
        return
    handler = logging.StreamHandler(sys.stderr)
    handler.set_name(HANDLER_NAME)
    handler.setFormatter(logging.Formatter(FORMAT))
    logger.addHandler(handler)
