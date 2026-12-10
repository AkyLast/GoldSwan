"""Dicas com LLM: prompt, links montados pelo servidor, gravação e consulta (etapa 6).

Contrato: docs/API.md, "Etapa 6". A geração em si (thread) está em `geracao_dicas.py`; a conferência
da resposta, em `dicas_validacao.py`.
"""

import json
import logging
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.db.models import Tip
from app.schemas import TipItem
from app.services.dicas_resumo import SummaryBuild
from app.services.dicas_validacao import Tip as ValidTip
from app.services.llm import LLMConfig

logger = logging.getLogger(__name__)

PROMPT_VERSION = 2  # aponta para prompts/dicas_v2.md; texto mudou = arquivo novo e versão nova (a v1 fica para o histórico)
PROMPT_FILE = Path(__file__).resolve().parents[1] / "prompts" / f"dicas_v{PROMPT_VERSION}.md"
USER_PREFIX = "Resumo das estatísticas do jogador (JSON). Gere no máximo {max_tips} dicas."
RETRY_NOTICE = (
    "Sua resposta anterior não seguiu o formato. Responda apenas com o JSON pedido, "
    "usando somente ids do resumo."
)

PHASE_LABELS = {"opening": "abertura", "middlegame": "meio-jogo", "endgame": "final"}
THEME_LABELS = {
    "mate": "mate", "fork": "garfo", "skewer": "raio-x", "pin": "cravada", "hanging": "peça pendurada",
    "other": "outros",
}
COLOR_LABELS = {"white": "brancas", "black": "pretas"}


# --- prompt ---


def system_prompt(max_tips: int) -> str:
    return PROMPT_FILE.read_text(encoding="utf-8").replace("{max_tips}", str(max_tips)).strip()


def user_prefix(max_tips: int) -> str:
    return USER_PREFIX.format(max_tips=max_tips)


def user_message(build: SummaryBuild, max_tips: int, retry: bool = False) -> str:
    """O que o provedor recebe como mensagem do usuário: a linha fixa e o JSON canônico do resumo."""
    message = user_prefix(max_tips) + "\n" + build.canonical
    return message + "\n\n" + RETRY_NOTICE if retry else message


# --- links montados pelo servidor ---


def resolve_action(build: SummaryBuild, action: dict) -> dict:
    """{"type", "ref"} (conferido) -> {"type", "label", "target"}. O modelo nunca escreve o destino."""
    kind, ref = action["type"], action["ref"]
    item = build.items[ref]
    if kind == "open_trail":
        phase, theme = item.get("phase"), item.get("theme")
        parts = [PHASE_LABELS[phase] if phase else None, THEME_LABELS[theme] if theme else None]
        label = "Treinar: " + " · ".join(part for part in parts if part)
        target = {"phase": phase, "theme": theme}
    elif kind == "open_opening":
        target = build.targets[ref]
        if ref.startswith("opening."):
            label = f"Ver na árvore: {item['family']}"
        else:
            label = f"Ver o desvio no lance {item['move_number']} na árvore ({COLOR_LABELS[target['color']]})"
    else:  # open_position
        target = build.targets[ref]
        label = f"Ver o lance {item['move_number']} da partida"
    return {"type": kind, "label": label, "target": target}


# --- gravação ---


def save_batch(
    session: Session,
    username: str,
    build: SummaryBuild,
    tips: list[ValidTip],
    config: LLMConfig,
    time_class: str | None,
    now: datetime,
) -> int:
    """Grava as dicas como um lote novo e devolve o número dele. Só uma geração roda por vez."""
    batch = (session.scalar(select(func.max(Tip.batch))) or 0) + 1
    for position, tip in enumerate(tips, start=1):
        session.add(
            Tip(
                username=username, batch=batch, position=position, created_at=now, provider=config.provider, model=config.model,
                prompt_version=PROMPT_VERSION, summary_hash=build.hash, time_class=time_class,
                title=tip.title, explanation=tip.explanation, priority=tip.priority,
                source_keys=json.dumps(tip.source_keys),
                # Retrato dos itens citados: o texto e os números que o sustentam ficam juntos.
                source_json=json.dumps([{"key": key, "stat": build.items[key]} for key in tip.source_keys]),
                action_json=json.dumps(resolve_action(build, tip.action)) if tip.action else None,
            )
        )
    return batch


# --- consulta ---


def find_reusable(session: Session, username: str, summary_hash: str, provider: str, model: str) -> int | None:
    """Lote já gerado para este resumo, com este prompt, provedor e modelo (não precisa chamar de novo)."""
    return session.scalar(
        select(func.max(Tip.batch)).where(
            Tip.username == username, Tip.summary_hash == summary_hash, Tip.prompt_version == PROMPT_VERSION,
            Tip.provider == provider, Tip.model == model,
        )
    )


def latest_batch(session: Session, username: str) -> int | None:
    return session.scalar(select(func.max(Tip.batch)).where(Tip.username == username))


def batch_summaries(session: Session, username: str, limit: int, batch: int | None = None) -> list[dict]:
    """Um item por lote, do mais novo ao mais antigo."""
    query = (
        select(
            Tip.batch, func.max(Tip.created_at), func.max(Tip.provider), func.max(Tip.model),
            func.max(Tip.prompt_version), func.max(Tip.summary_hash), func.max(Tip.time_class),
            func.count(),
            func.sum(case((Tip.feedback == "useful", 1), else_=0)),
            func.sum(case((Tip.feedback == "dismissed", 1), else_=0)),
        )
        .where(Tip.username == username)
        .group_by(Tip.batch)
        .order_by(Tip.batch.desc())
        .limit(limit)
    )
    if batch is not None:
        query = query.where(Tip.batch == batch)
    return [
        {
            "id": number, "created_at": created.replace(tzinfo=UTC), "provider": provider, "model": model,
            "prompt_version": version, "summary_hash": digest, "time_class": time_class,
            "tips": count, "useful": useful, "dismissed": dismissed,
        }
        for number, created, provider, model, version, digest, time_class, count, useful, dismissed
        in session.execute(query)
    ]


def tip_to_dict(tip: Tip) -> dict:
    return {
        "id": tip.id, "position": tip.position, "title": tip.title, "explanation": tip.explanation,
        "priority": tip.priority, "feedback": tip.feedback,
        "sources": json.loads(tip.source_json),
        "action": json.loads(tip.action_json) if tip.action_json else None,
    }


def readable_tip(tip: Tip) -> dict | None:
    """A dica pronta para a resposta, ou None se a linha estiver adulterada (JSON quebrado, campo fora do contrato).

    Uma linha ruim não pode derrubar a tela inteira com 500: ela é pulada. O WARNING traz só o id e o tipo do erro
    (nada do conteúdo da linha, que pode ter texto do modelo ou dados do resumo).
    """
    try:
        item = tip_to_dict(tip)
        TipItem(**item)  # confere tipos e valores permitidos (priority, feedback, action.type...)
        return item
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        logger.warning("Dica %s ignorada: registro inválido (%s)", tip.id, type(error).__name__)
        return None


def batch_tips(session: Session, username: str, batch: int) -> list[dict]:
    rows = session.scalars(select(Tip).where(Tip.username == username, Tip.batch == batch).order_by(Tip.position))
    return [item for item in map(readable_tip, rows) if item is not None]


def set_feedback(session: Session, username: str, tip_id: int, feedback: str | None, now: datetime) -> dict | None:
    tip = session.get(Tip, tip_id)
    if tip is None or tip.username != username or readable_tip(tip) is None:  # de outra conta ou adulterada: não existe
        return None
    tip.feedback = feedback
    tip.feedback_at = now.replace(tzinfo=None) if feedback else None
    session.commit()
    return tip_to_dict(tip)
