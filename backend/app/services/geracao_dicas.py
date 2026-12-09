"""Geração das dicas em segundo plano (etapa 6): uma por vez, estado só em memória.

Por que thread e não resposta direta: um modelo local leva dezenas de segundos (ou minutos), e uma
requisição presa tanto tempo estoura timeouts de navegador e de proxy. O front faz polling, como na sync.

Cuidados (os mesmos de `geracao_puzzles.py`): nenhuma transação aberta durante a chamada ao provedor
(o SQLite ficaria travado para a sync e a análise); a gravação é uma transação curta no fim.
Só `start()` dispara, e só quando o usuário clica: nada aqui roda sozinho.
"""

import logging
import threading
import traceback
from collections import Counter
from collections.abc import Callable
from datetime import datetime

from sqlalchemy.orm import sessionmaker

from app.clock import utcnow
from app.schemas import TipsGeneration
from app.services.dicas import save_batch, system_prompt, user_message
from app.services.dicas_resumo import SummaryBuild
from app.services.dicas_validacao import Discard, InvalidResponse, Tip, validate_response
from app.services.llm import LLMClient, LLMConfig, LLMError, scrub

logger = logging.getLogger(__name__)

MESSAGES = {
    "invalid_response": "O modelo não devolveu o JSON no formato esperado, mesmo após uma nova tentativa.",
    "no_valid_tips": "Nenhuma dica do modelo passou na validação. Tente de novo ou use outro modelo.",
    "internal_error": "Falha inesperada ao gerar as dicas.",
}
# O que o motivo dominante dos descartes quer dizer, para a mensagem de `no_valid_tips`.
REASON_PHRASES = {
    "unknown_source": "citavam fontes que não existem no resumo",
    "unknown_action": "pediam ações que não existem",
    "number_not_in_summary": "usavam números que não estão no resumo",
    "move_not_in_summary": "citavam lances ou posições que não estão no resumo",
    "malformed": "vieram fora do formato (campo faltando, tipo errado ou texto grande demais)",
}
NO_TIPS_MESSAGE = "Os dados ainda não sustentam dicas; analise mais partidas."


def discard_reasons(discarded: list[Discard]) -> dict[str, int]:
    """Quantas dicas caíram por cada motivo (do mais frequente ao menos; empate: ordem em que apareceram)."""
    return dict(Counter(d.reason for d in discarded).most_common())


class GenerationFailed(Exception):
    def __init__(self, code: str, discarded: list[Discard] | None = None, retried: bool = False):
        super().__init__(code)
        self.code = code
        self.discarded = discarded or []  # só em `no_valid_tips`: o que o modelo mandou e foi derrubado
        self.retried = retried


class TipsManager:
    def __init__(
        self,
        session_factory: sessionmaker,
        config: LLMConfig,
        client_factory: Callable[[LLMConfig], LLMClient],
        max_tips: int,
        clock: Callable[[], datetime] = utcnow,
    ):
        self._session_factory = session_factory
        self.config = config
        self._client_factory = client_factory
        self._max_tips = max_tips
        self._clock = clock

        self._lock = threading.Lock()  # protege tudo abaixo
        self._state = "idle"
        self._step: str | None = None
        self._started_at: datetime | None = None
        self._finished_at: datetime | None = None
        self._error: str | None = None
        self._message: str | None = None
        self._sent: bool | None = None
        self._result: dict | None = None
        self._closed = False
        self._thread: threading.Thread | None = None

    # --- consulta ---

    def status(self) -> TipsGeneration:
        with self._lock:
            return TipsGeneration(
                state=self._state, step=self._step, started_at=self._started_at, finished_at=self._finished_at,
                error=self._error, message=self._message, data_may_have_been_sent=self._sent, result=self._result,
            )

    @property
    def running(self) -> bool:
        with self._lock:
            return self._state == "running"

    def forget_last_run(self) -> None:
        """Esquece o resultado da última geração (a tela não deve mostrar "dicas geradas" de uma execução antiga).

        Usado quando uma geração pedida foi atendida por reaproveitamento: nada rodou e nada foi salvo agora, então
        `generation` volta ao estado neutro. Uma geração em andamento nunca é tocada.
        """
        with self._lock:
            if self._state == "running":
                return
            self._state, self._step = "idle", None
            self._started_at = self._finished_at = None
            self._error = self._message = self._sent = self._result = None

    # --- controle ---

    def start(self, username: str, build: SummaryBuild, time_class: str | None) -> bool:
        """Dispara a geração. False: já há uma rodando (ou o app está desligando)."""
        with self._lock:
            if self._closed or self._state == "running":
                return False
            self._state, self._step = "running", "waiting_provider"
            self._started_at, self._finished_at = self._clock(), None
            self._error = self._message = self._sent = self._result = None
            self._thread = threading.Thread(target=self._run, args=(username, build, time_class), daemon=True)
            self._thread.start()
            return True

    def stop(self) -> None:
        """Desligamento: não aceita mais geração. A thread é daemon: não esperamos o provedor responder."""
        with self._lock:
            self._closed = True
            thread = self._thread
        if thread is not None:
            thread.join(1)

    def wait(self, timeout: float | None = None) -> None:
        with self._lock:
            thread = self._thread
        if thread is not None:
            thread.join(timeout)

    # --- thread ---

    def _set_step(self, step: str) -> None:
        with self._lock:
            self._step = step

    def _finish(
        self, *, error: str | None = None, message: str | None = None, sent: bool | None = None,
        result: dict | None = None,
    ) -> None:
        with self._lock:
            self._state = "failed" if error else "idle"
            self._step, self._finished_at = None, self._clock()
            self._error, self._message, self._sent, self._result = error, message, sent, result

    def _run(self, username: str, build: SummaryBuild, time_class: str | None) -> None:
        try:
            tips, discarded, retried = self._ask(build)
            if tips:
                self._set_step("saving")
                with self._session_factory.begin() as session:  # transação curta, só agora
                    batch = save_batch(
                        session, username, build, tips, self.config, time_class, self._clock().replace(tzinfo=None)
                    )
            else:  # o modelo respondeu bem e disse que não há o que dizer: sucesso, sem lote vazio
                batch = None
            result = {
                "outcome": "saved" if tips else "no_tips",
                "batch": batch, "tips": len(tips), "retried": retried,
                "discarded": [{"reason": d.reason, "title": d.title} for d in discarded],
                "discard_reasons": discard_reasons(discarded),
            }
            self._finish(result=result, message=None if tips else NO_TIPS_MESSAGE)
        except LLMError as error:
            self._finish(error=error.code, message=error.message, sent=error.data_may_have_been_sent)
        except GenerationFailed as error:
            result = message = None
            if error.code == "no_valid_tips":  # o front explica melhor com o que foi descartado e por quê
                reasons = discard_reasons(error.discarded)
                result = {
                    "outcome": "no_valid_tips", "batch": None, "tips": 0, "retried": error.retried,
                    "discarded": [{"reason": d.reason, "title": d.title} for d in error.discarded],
                    "discard_reasons": reasons,
                }
                top = next(iter(reasons), None)
                if top in REASON_PHRASES:
                    message = f"Nenhuma dica do modelo passou na validação: a maioria {REASON_PHRASES[top]}. Tente de novo ou use outro modelo."
            self._finish(error=error.code, message=message or MESSAGES[error.code], sent=True, result=result)
        except Exception as error:
            # Nunca loga prompt, resumo ou resposta. A chave é trocada por *** mesmo se a exceção a carregar.
            trace = "".join(traceback.format_exception(error))
            logger.error("Falha inesperada ao gerar dicas:\n%s", scrub(trace, self.config.api_key))
            # Não dá para saber em que ponto falhou: supõe o pior para a privacidade (o resumo pode ter saído).
            self._finish(error="internal_error", message=MESSAGES["internal_error"], sent=True)

    def _ask(self, build: SummaryBuild) -> tuple[list[Tip], list[Discard], bool]:
        """Pergunta ao modelo; resposta mal formada (ou sem nenhuma dica aproveitável) ganha UMA nova tentativa.

        Falha de rede, tempo ou autenticação não é repetida: o usuário clica de novo (evita dobrar a espera).
        """
        client = self._client_factory(self.config)
        system = system_prompt(self._max_tips)
        ids = set(build.items)
        failure, dropped = "invalid_response", []
        for attempt in (1, 2):
            if attempt == 2:
                self._set_step("retrying")
            text = client.complete(system, user_message(build, self._max_tips, retry=attempt == 2))
            try:
                tips, discarded = validate_response(text, build.summary, ids, self._max_tips)
            except InvalidResponse:
                failure = "invalid_response"
                continue
            if tips:
                return tips, discarded, attempt == 2
            if not discarded:  # {"tips": []}: nada a dizer. Não é falha e repetir só dobraria o custo.
                return [], [], attempt == 2
            failure, dropped = "no_valid_tips", discarded
        raise GenerationFailed(failure, dropped if failure == "no_valid_tips" else None, retried=True)

