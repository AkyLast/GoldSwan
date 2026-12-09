"""Rotas das dicas com LLM (etapa 6). Contrato: docs/API.md, "Etapa 6".

Só `POST /generate` pode falar com o provedor. Nenhuma outra rota (nem a subida do app) abre
conexão externa.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, Response

from app.api.deps import ClockDep, SessionDep, TheoryDep, UsernameDep
from app.api.errors import ApiError
from app.schemas import (
    Destination,
    FeedbackRequest,
    GenerateRequest,
    GenerateResponse,
    SummaryDestination,
    SummaryPrompt,
    TimeClass,
    TipBatch,
    TipBatchList,
    TipItem,
    TipList,
    TipsLimits,
    TipsStatus,
    TipsSummary,
)
from app.services import dicas
from app.services.dicas_resumo import SummaryBuild
from app.services.geracao_dicas import TipsManager

router = APIRouter(prefix="/tips")

MAX_ID = 2**63 - 1  # maior inteiro que o SQLite aceita: acima disso a consulta estoura (OverflowError)


def get_manager(request: Request) -> TipsManager:
    return request.app.state.tips_manager


ManagerDep = Annotated[TipsManager, Depends(get_manager)]


def make_summary(
    request: Request, session, username: str, time_class: str | None, theory, *, cached: bool = False
) -> SummaryBuild:
    """`cached=True` só nas leituras. Quem vai enviar ao provedor reconstrói o resumo na hora (e o guarda no cache)."""
    cache = request.app.state.summary_cache
    build = cache.get if cached else cache.refresh
    return build(
        session, username, time_class, theory,
        key_positions=request.app.state.settings.tips_key_positions,
        min_loss=request.app.state.puzzle_params.min_loss,
    )


@router.get("/status")
def status(request: Request, manager: ManagerDep, username: UsernameDep) -> TipsStatus:
    config, settings = manager.config, request.app.state.settings
    return TipsStatus(
        configured=config.configured,
        problem=config.problem,
        problem_message=config.problem_message,
        provider=config.provider,
        model=config.model or None,
        api_key_set=bool(config.api_key),
        destination=(
            Destination(host=config.host, local=config.local, via_proxy=config.via_proxy) if config.configured else None
        ),
        limits=TipsLimits(
            max_tips=settings.tips_max, key_positions=settings.tips_key_positions,
            timeout_seconds=config.timeout_seconds,
        ),
        prompt_version=dicas.PROMPT_VERSION,
        generation=manager.status(),
    )


@router.get("/summary")
def summary(
    request: Request,
    manager: ManagerDep,
    username: UsernameDep,
    session: SessionDep,
    theory: TheoryDep,
    time_class: TimeClass | None = None,
) -> TipsSummary:
    """Exatamente o que seria enviado. Não chama o provedor (serve também sem LLM configurado)."""
    build = make_summary(request, session, username, time_class, theory, cached=True)
    config, max_tips = manager.config, request.app.state.settings.tips_max
    return TipsSummary(
        hash=build.hash,
        estimated_tokens=build.estimated_tokens,
        empty=build.empty,
        reason="no_analyzed_games" if build.empty else None,
        summary=build.summary,
        prompt=SummaryPrompt(
            version=dicas.PROMPT_VERSION, system=dicas.system_prompt(max_tips),
            user_prefix=dicas.user_prefix(max_tips), max_tips=max_tips,
        ),
        destination=(
            SummaryDestination(
                provider=config.provider, model=config.model, host=config.host, local=config.local,
                via_proxy=config.via_proxy,
            )
            if config.configured
            else None
        ),
    )


@router.post("/generate", status_code=202)
def generate(
    request: Request,
    response: Response,
    manager: ManagerDep,
    username: UsernameDep,
    session: SessionDep,
    theory: TheoryDep,
    body: GenerateRequest | None = None,
) -> GenerateResponse:
    body = body or GenerateRequest()
    config = manager.config
    if not config.configured:
        raise ApiError(409, "llm_not_configured", config.problem_message)
    if manager.running:
        raise ApiError(409, "tips_in_progress", "Já existe uma geração de dicas em andamento.")

    build = make_summary(request, session, username, body.time_class, theory)
    if build.empty:
        raise ApiError(409, "summary_empty", "Nenhuma partida analisada: analise algumas partidas antes de pedir dicas.")
    if body.summary_hash is not None and body.summary_hash != build.hash:
        raise ApiError(
            409, "summary_changed", "O resumo mudou desde que você o conferiu. Confira o novo antes de enviar.",
            extra={"summary_hash": build.hash},  # o hash de agora: reconfira o resumo e envie com ele
        )

    if not body.force:
        reusable = dicas.find_reusable(session, username, build.hash, config.provider, config.model)
        if reusable is not None:  # nada mudou: as dicas que já existem valem, sem gastar chamada
            response.status_code = 200
            manager.forget_last_run()  # reaproveitar não é gerar: `generation` fica neutro, sem `result` antigo
            return GenerateResponse(reused=True, batch=reusable, generation=manager.status())

    if not config.local and not body.confirm_send:
        raise ApiError(
            409, "send_confirmation_required",
            f"Isto enviará o resumo para {config.host}"
            + (" (por um proxy do ambiente)" if config.via_proxy else "")
            + ". Confirme o envio (confirm_send) depois de conferir o resumo.",
        )
    if not manager.start(username, build, body.time_class):
        raise ApiError(409, "tips_in_progress", "Já existe uma geração de dicas em andamento.")
    return GenerateResponse(reused=False, batch=None, generation=manager.status())


@router.get("")
def list_tips(
    request: Request,
    manager: ManagerDep,
    username: UsernameDep,
    session: SessionDep,
    theory: TheoryDep,
    batch: Annotated[int | None, Query(ge=1, le=MAX_ID)] = None,
) -> TipList:
    number = batch if batch is not None else dicas.latest_batch(session, username)
    if number is None:
        return TipList(batch=None, tips=[], generation=manager.status())
    info = dicas.batch_summaries(session, username, 1, number)
    if not info:
        raise ApiError(404, "batch_not_found", "Lote de dicas não encontrado.")
    info = info[0]
    current = make_summary(request, session, username, info["time_class"], theory, cached=True)
    return TipList(
        batch=TipBatch(**{k: info[k] for k in TipBatch.model_fields if k != "outdated"}, outdated=current.hash != info["summary_hash"]),
        tips=[TipItem(**tip) for tip in dicas.batch_tips(session, username, number)],
        generation=manager.status(),
    )


@router.get("/batches")
def batches(
    username: UsernameDep,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> TipBatchList:
    return TipBatchList(batches=dicas.batch_summaries(session, username, limit))


@router.patch("/{tip_id}")
def patch_tip(
    tip_id: Annotated[int, Path(ge=1, le=MAX_ID)],
    body: FeedbackRequest,
    username: UsernameDep,
    session: SessionDep,
    clock: ClockDep,
) -> TipItem:
    tip = dicas.set_feedback(session, username, tip_id, body.feedback, clock())
    if tip is None:
        raise ApiError(404, "tip_not_found", "Dica não encontrada.")
    return TipItem(**tip)
