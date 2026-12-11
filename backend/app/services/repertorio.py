"""Repertório: um lance escolhido por posição e cor, e as partidas que desviaram dele.

Nada é gravado sobre desvios: saem de um cruzamento entre as marcas (`repertoire_moves`)
e as posições das partidas (`game_positions`), por isso mudar uma marca vale na hora.
"""

from collections import Counter
from datetime import UTC, datetime

import chess
from sqlalchemy import case, delete, func, select
from sqlalchemy.dialects.sqlite import insert  # tem o ON CONFLICT do SQLite
from sqlalchemy.orm import Session

from app.db.models import Game, GamePosition, RepertoireMove
from app.schemas import (
    Deviation,
    DeviationGame,
    DeviationList,
    FamilyRepertoire,
    IndexStatus,
    MoveRef,
    Repertoire,
    RepertoireEntry,
    RepertoireSaved,
)
from app.services.aberturas import Theory
from app.services.arvore import paths_before
from app.services.aberturas import UNKNOWN
from app.services.estatisticas import Filters
from app.services.indice import INDEX_VERSION
from app.services.linha import (
    InvalidLine,
    color_name,
    move_number,
    opening_info,
    parse_move,
    replay,
    split_line,
)

MAX_MARK_LINE = 39  # além disso não há posições indexadas


def move_ref(board: chess.Board, uci: str) -> MoveRef:
    return MoveRef(uci=uci, san=board.san(chess.Move.from_uci(uci)))


def save_mark(
    session: Session,
    username: str,
    color: str,
    ucis: list[str],
    move: str,
    theory: Theory,
    now: datetime,
) -> RepertoireSaved:
    """Salva ou troca a marca da posição no fim da linha."""
    line = replay(ucis, theory, MAX_MARK_LINE)
    if color_name(line.board.turn) != color:
        raise InvalidLine("nesta posição não é a sua vez")
    uci = parse_move(line.board, move).uci()
    # Uma instrução só (inserir ou trocar). "Consultar e depois inserir" falharia com dois
    # pedidos ao mesmo tempo: os dois não achariam a marca e o segundo INSERT daria erro.
    statement = insert(RepertoireMove).values(
        username=username.lower(),
        color=color,
        epd=line.epd,
        uci=uci,
        line=line.uci_text,
        updated_at=now.replace(tzinfo=None),
    )
    session.execute(
        statement.on_conflict_do_update(
            index_elements=["username", "color", "epd"],  # a chave da tabela
            set_={column: statement.excluded[column] for column in ("uci", "line", "updated_at")},
        )
    )
    session.commit()
    return RepertoireSaved(
        color=color,
        line=line.moves,
        fen=line.board.fen(),
        move=move_ref(line.board, uci),
        updated_at=now,
    )


def remove_mark(session: Session, username: str, color: str, epd: str) -> bool:
    result = session.execute(
        delete(RepertoireMove).where(
            RepertoireMove.username == username.lower(),
            RepertoireMove.color == color,
            RepertoireMove.epd == epd,
        )
    )
    session.commit()
    return result.rowcount > 0


def marked_positions(filters: Filters, *columns):
    """Consulta: partidas (nos filtros) em posições marcadas, só onde um lance foi feito."""
    return (
        select(*columns)
        .select_from(RepertoireMove)
        .join(GamePosition, GamePosition.epd == RepertoireMove.epd)
        .join(Game, Game.id == GamePosition.game_id)
        .where(
            RepertoireMove.username == filters.username.lower(),
            RepertoireMove.color == filters.color,
            GamePosition.uci.is_not(None),  # partida que terminou ali não segue nem desvia
            *filters.conditions(),
        )
    )


def family_progress(session: Session, filters: Filters, games_by_family: dict[str, int]) -> dict[str, FamilyRepertoire] | None:
    """Progresso do repertório por família, contado por PARTIDA (etapa 10). `None`: nenhuma marca nesta cor.

    Uma partida da família que passou por posição marcada (com o usuário na vez) e jogou o lance marcado em todas
    é `followed`; a que desviou em alguma, `deviated` (uma vez só, a regra do primeiro desvio); a que nunca passou
    por posição marcada, `not_reached`. Marcas encadeadas nunca contam a mesma partida duas vezes.
    `games_by_family`: as partidas de cada família no ranking (mesmos filtros).
    """
    has_marks = session.scalar(
        select(RepertoireMove.epd)
        .where(RepertoireMove.username == filters.username.lower(), RepertoireMove.color == filters.color)
        .limit(1)
    )
    if has_marks is None:
        return None

    scope = (Game.index_version == INDEX_VERSION, Game.opening_family != UNKNOWN)
    deviated_in_game = func.max(case((GamePosition.uci != RepertoireMove.uci, 1), else_=0))
    per_game = marked_positions(filters, Game.opening_family, Game.id, deviated_in_game).where(*scope).group_by(
        Game.opening_family, Game.id
    )
    followed: Counter = Counter()
    deviated: Counter = Counter()
    for family, _game_id, any_deviation in session.execute(per_game):
        (deviated if any_deviation else followed)[family] += 1
    marks_hit = dict(
        session.execute(
            marked_positions(filters, Game.opening_family, func.count(func.distinct(RepertoireMove.epd)))
            .where(*scope)
            .group_by(Game.opening_family)
        ).all()
    )
    return {
        family: FamilyRepertoire(
            marked_positions=marks_hit.get(family, 0),
            followed=followed[family],
            deviated=deviated[family],
            not_reached=games - followed[family] - deviated[family],
        )
        for family, games in games_by_family.items()
    }


def list_marks(
    session: Session, filters: Filters, theory: Theory, index: IndexStatus
) -> Repertoire:
    followed_move = GamePosition.uci == RepertoireMove.uci
    counts: Counter = Counter()  # (epd, seguiu?) -> partidas
    query = marked_positions(filters, RepertoireMove.epd, followed_move, func.count()).group_by(
        RepertoireMove.epd, followed_move
    )
    for epd, followed, count in session.execute(query):
        counts[epd, bool(followed)] += count

    marks = session.scalars(
        select(RepertoireMove)
        .where(
            RepertoireMove.username == filters.username.lower(),
            RepertoireMove.color == filters.color,
        )
        .order_by(RepertoireMove.line, RepertoireMove.epd)
    )
    entries = []
    for mark in marks:
        line = replay(split_line(mark.line), theory, MAX_MARK_LINE)
        entries.append(
            RepertoireEntry(
                line=line.moves,
                fen=line.board.fen(),
                move=move_ref(line.board, mark.uci),
                opening=opening_info(line.opening),
                followed=counts[mark.epd, True],
                deviated=counts[mark.epd, False],
                updated_at=mark.updated_at.replace(tzinfo=UTC),
            )
        )
    return Repertoire(color=filters.color, entries=entries, index=index)


def get_deviations(
    session: Session, filters: Filters, limit: int, offset: int, index: IndexStatus
) -> DeviationList:
    marks = session.scalar(
        select(func.count())
        .select_from(RepertoireMove)
        .where(
            RepertoireMove.username == filters.username.lower(),
            RepertoireMove.color == filters.color,
        )
    )
    games_reached = session.scalar(
        marked_positions(filters, func.count(func.distinct(GamePosition.game_id)))
    )

    # O PRIMEIRO desvio de cada partida: o menor ply com um lance diferente do marcado.
    first = (
        marked_positions(
            filters, GamePosition.game_id.label("game_id"), func.min(GamePosition.ply).label("ply")
        )
        .where(GamePosition.uci != RepertoireMove.uci)
        .group_by(GamePosition.game_id)
        .subquery()
    )
    total = session.scalar(select(func.count()).select_from(first))
    rows = session.execute(
        select(
            Game.id,
            Game.end_time,
            Game.opponent,
            Game.result,
            Game.time_class,
            first.c.ply,
            GamePosition.epd,
            GamePosition.uci,
            GamePosition.san,
            RepertoireMove.uci.label("expected_uci"),
        )
        .select_from(first)
        .join(Game, Game.id == first.c.game_id)
        .join(GamePosition, (GamePosition.game_id == first.c.game_id) & (GamePosition.ply == first.c.ply))
        .join(
            RepertoireMove,
            (RepertoireMove.epd == GamePosition.epd)
            & (RepertoireMove.username == filters.username.lower())
            & (RepertoireMove.color == filters.color),
        )
        .order_by(Game.end_time.desc(), Game.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    paths = paths_before(session, {row.id: row.ply for row in rows})
    return DeviationList(
        color=filters.color,
        marked_positions=marks,
        games_reached=games_reached,
        total=total,
        limit=limit,
        offset=offset,
        deviations=[to_deviation(row, paths[row.id]) for row in rows],
        index=index,
    )


def to_deviation(row, path: list[MoveRef]) -> Deviation:
    board, _operations = chess.Board.from_epd(row.epd)  # a posição em que desviou
    return Deviation(
        game=DeviationGame(
            id=row.id,
            end_time=row.end_time.replace(tzinfo=UTC),
            opponent=row.opponent,
            result=row.result,
            time_class=row.time_class,
        ),
        ply=row.ply,
        move_number=move_number(row.ply),
        line=path,
        played=MoveRef(uci=row.uci, san=row.san),
        expected=move_ref(board, row.expected_uci),
    )
