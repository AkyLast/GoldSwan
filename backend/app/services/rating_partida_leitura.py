import math
from collections import defaultdict, namedtuple
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, aliased

from app.db.models import Game, GameAnalysis, Move
from app.rating_partida_schemas import GameRatingItem, GameRatings, GameRatingSide, RatingBand
from app.services import rating_partida
from app.services.precisao_partida import MATE_ZERO_COMPAT_COLAB, precisao_da_partida, serie_de_cp

PUBLICACOES = ("off", "label", "full")
PUBLICACAO_PADRAO = "label"
VERSAO_MINIMA_PARA_FULL = (1, 1)
ANCORAS = ("gravado", "antes_reconstruido")
RATING_ANCORA = "gravado"
NOME_DA_ANCORA = {"gravado": "recorded", "antes_reconstruido": "before_reconstructed"}
PLATAFORMA_DAS_PARTIDAS = "chesscom"
RITMOS_FORA_DA_AMOSTRA = ("daily",)
MEIA_FAIXA = 250
VERSAO_DO_CODIGO = "rp1"
VERSAO_DA_PRECISAO = "p1"
CASAS_PRECISAO = 1


LanceLido = namedtuple(
    "LanceLido", "ply color eval_before_cp eval_before_mate eval_after_cp eval_after_mate"
)


@dataclass(frozen=True)
class PartidaPedida:
    id: int
    color: str
    user_rating: int | None
    opponent_rating: int | None
    time_class: str
    status: str | None
    depth: int | None
    user_rating_anterior: int | None


def publicacao_efetiva(configurada: str, curva: rating_partida.Curva | None) -> str:
    if configurada == "full" and (curva is None or rating_partida.versao_em_numeros(curva.versao) < VERSAO_MINIMA_PARA_FULL):
        return "label"
    return configurada


def outra_cor(cor: str) -> str:
    return "black" if cor == "white" else "white"


def carregar_partidas(session: Session, username: str, ids: Sequence[int], ancora: str) -> dict[int, PartidaPedida]:
    colunas = [
        Game.id, Game.color, Game.user_rating, Game.opponent_rating, Game.time_class,
        GameAnalysis.status, GameAnalysis.depth,
    ]
    if ancora == "antes_reconstruido":
        anterior = aliased(Game)
        colunas.append(
            select(anterior.user_rating)
            .where(
                anterior.username == Game.username,
                anterior.time_class == Game.time_class,
                or_(anterior.end_time < Game.end_time, and_(anterior.end_time == Game.end_time, anterior.id < Game.id)),
            )
            .order_by(anterior.end_time.desc(), anterior.id.desc())
            .limit(1)
            .correlate(Game)
            .scalar_subquery()
        )
    consulta = (
        select(*colunas)
        .outerjoin(GameAnalysis, GameAnalysis.game_id == Game.id)
        .where(Game.id.in_(set(ids)), Game.username == username.lower())
    )
    partidas = {}
    for linha in session.execute(consulta):
        anterior_rating = linha[7] if ancora == "antes_reconstruido" else None
        partidas[linha[0]] = PartidaPedida(*linha[:7], anterior_rating)
    return partidas


def carregar_lances(session: Session, ids: Sequence[int]) -> dict[int, list]:
    if not ids:
        return {}
    consulta = (
        select(
            Move.game_id, Move.ply, Move.color,
            Move.eval_before_cp, Move.eval_before_mate, Move.eval_after_cp, Move.eval_after_mate,
        )
        .where(Move.game_id.in_(ids))
        .order_by(Move.game_id, Move.ply)
    )
    lances = defaultdict(list)
    for game_id, *campos in session.execute(consulta).tuples():
        lances[game_id].append(LanceLido(*campos))
    return lances


def ratings_ancora(partida: PartidaPedida, ancora: str) -> tuple[int | None, int | None]:
    if ancora == "gravado":
        return partida.user_rating, partida.opponent_rating
    antes = partida.user_rating_anterior
    if antes is None or partida.user_rating is None:
        return None, None
    variacao = partida.user_rating - antes
    return antes, None if partida.opponent_rating is None else partida.opponent_rating - variacao


def precisao_finita(valor) -> bool:
    return isinstance(valor, (int, float)) and not isinstance(valor, bool) and math.isfinite(valor)


def faixa_tipica(rating: int) -> RatingBand:
    centro = rating_partida.arredondar_estimativa(rating)
    return RatingBand(low=max(rating_partida.PISO_ESTIMATIVA, centro - MEIA_FAIXA), high=centro + MEIA_FAIXA)


def montar_lado(
    partida: PartidaPedida,
    cor: str,
    ancora_rating: int | None,
    gravado: int | None,
    lances: list,
    curva: rating_partida.Curva,
    publicacao: str,
    ajuste_mediana: float,
    mate_zero_compat_colab: bool,
) -> GameRatingSide:
    curva_plataforma = curva.plataformas[PLATAFORMA_DAS_PARTIDAS]
    precisao = precisao_da_partida("done", lances, cor, mate_zero_compat_colab=mate_zero_compat_colab)
    abaixo_da_curva = partida.depth is not None and partida.depth < curva_plataforma.profundidade
    comum = dict(
        anchor_rating=ancora_rating,
        recorded_rating=gravado,
        accuracy=round(precisao.precisao, CASAS_PRECISAO) if precisao_finita(precisao.precisao) else None,
        curve_platform=PLATAFORMA_DAS_PARTIDAS,
        curve_depth=curva_plataforma.profundidade,
        analysis_depth=partida.depth,
        warnings=["depth_below_curve"] if abaixo_da_curva else [],
    )

    motivo = None
    estimativa = None
    if partida.time_class in RITMOS_FORA_DA_AMOSTRA:
        motivo = "daily_not_in_sample"
    elif precisao.motivo == "short_game":
        motivo = "short_game"
    elif ancora_rating is None:
        motivo = "no_rating"
    else:
        estimativa = rating_partida.estimar(
            PLATAFORMA_DAS_PARTIDAS, ancora_rating, precisao.precisao, curva=curva, ajuste_mediana=ajuste_mediana
        )
        motivo = estimativa.motivo

    if motivo is not None:
        return GameRatingSide(
            status="unavailable", reason=motivo, expected_accuracy=None, diff_pp=None,
            estimate=None, bound=None, floor_applied=False, band=None, **comum,
        )
    numero = publicacao == "full"
    return GameRatingSide(
        status="ok",
        reason=None,
        expected_accuracy=estimativa.precisao_esperada,
        diff_pp=estimativa.diferenca_pp,
        estimate=estimativa.estimativa if numero else None,
        bound=estimativa.limite if numero else None,
        floor_applied=estimativa.piso_aplicado if numero else False,
        band=faixa_tipica(ancora_rating) if numero else None,
        **comum,
    )


def item_indisponivel(game_id: int, motivo: str) -> GameRatingItem:
    return GameRatingItem(game_id=game_id, status="unavailable", reason=motivo, user=None, opponent=None)


def montar_item(
    game_id: int,
    partida: PartidaPedida | None,
    lances: list,
    curva: rating_partida.Curva,
    publicacao: str,
    ajuste_mediana: float,
    ancora: str,
    mate_zero_compat_colab: bool,
) -> GameRatingItem:
    if partida is None:
        return item_indisponivel(game_id, "not_found")
    if partida.status == "failed":
        return item_indisponivel(game_id, "analysis_failed")
    if partida.status != "done":
        return item_indisponivel(game_id, "not_analyzed")
    if serie_de_cp(lances, mate_zero_compat_colab) is None:
        return item_indisponivel(game_id, "incomplete_evaluations")

    ancora_usuario, ancora_adversario = ratings_ancora(partida, ancora)
    argumentos = (lances, curva, publicacao, ajuste_mediana, mate_zero_compat_colab)
    return GameRatingItem(
        game_id=game_id,
        status="ok",
        reason=None,
        user=montar_lado(partida, partida.color, ancora_usuario, partida.user_rating, *argumentos),
        opponent=montar_lado(partida, outra_cor(partida.color), ancora_adversario, partida.opponent_rating, *argumentos),
    )


def ratings_das_partidas(
    session: Session,
    username: str,
    ids: Sequence[int],
    publicacao_configurada: str = PUBLICACAO_PADRAO,
    ajuste_mediana: float = 0.0,
    ancora: str = RATING_ANCORA,
    mate_zero_compat_colab: bool | None = None,
) -> GameRatings:
    if publicacao_configurada not in PUBLICACOES:
        raise ValueError(f"publicação {publicacao_configurada!r} inválida (use {', '.join(PUBLICACOES)})")
    if ancora not in ANCORAS:
        raise ValueError(f"âncora {ancora!r} inválida (use {', '.join(ANCORAS)})")
    try:
        curva = rating_partida.carregar_curva()
    except (rating_partida.CurvaInvalida, OSError):
        curva = None
    publicacao = publicacao_efetiva(publicacao_configurada, curva)
    if mate_zero_compat_colab is None:
        mate_zero_compat_colab = (
            rating_partida.MATE_ZERO_COMPAT_POR_VERSAO.get(curva.versao, MATE_ZERO_COMPAT_COLAB)
            if curva is not None else MATE_ZERO_COMPAT_COLAB
        )

    if publicacao == "off":
        itens = [item_indisponivel(game_id, "publication_off") for game_id in ids]
    elif curva is None:
        itens = [item_indisponivel(game_id, "curve_invalid") for game_id in ids]
    else:
        partidas = carregar_partidas(session, username, ids, ancora)
        lances = carregar_lances(session, sorted(p.id for p in partidas.values() if p.status == "done"))
        itens = [
            montar_item(
                game_id, partidas.get(game_id), lances.get(game_id, []), curva,
                publicacao, ajuste_mediana, ancora, mate_zero_compat_colab,
            )
            for game_id in ids
        ]

    versao_da_curva = curva.versao if curva is not None else "invalid"
    return GameRatings(
        version=f"{VERSAO_DO_CODIGO}.{versao_da_curva}.{VERSAO_DA_PRECISAO}",
        publication=publicacao,
        publication_configured=publicacao_configurada,
        anchor=NOME_DA_ANCORA[ancora],
        median_adjust=ajuste_mediana,
        mate_zero_compat_colab=mate_zero_compat_colab,
        items=itens,
    )
