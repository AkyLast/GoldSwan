"""Consultas da árvore de aberturas: ranking, uma posição e as partidas que passaram por ela.

Não há tabela de totais: tudo é somado na hora a partir de `game_positions`, para os
filtros de ritmo e período funcionarem. O banco devolve uma linha por partida e a soma
é feita aqui, em um só passo.

`filters.color` (a cor do usuário) é sempre preenchida nestas consultas.
"""

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from datetime import UTC

import chess
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Game, GamePosition, Move, RepertoireMove
from app.schemas import (
    FamilyRepertoire,
    IndexStatus,
    MoveRef,
    PositionDetail,
    PositionGame,
    PositionGameList,
    PositionStats,
    RankedOpening,
    Ranking,
    RankingTheory,
    TheoryExit,
    TheoryExitExample,
    TheoryExitRow,
    TheoryExits,
    TreeMove,
)
from app.services.aberturas import UNKNOWN, Theory
from app.services.analise import read_pgn
from app.services.classificador import Evaluation, win_chance
from app.services.estatisticas import (
    Filters,
    OpeningQuality,
    most_common_code,
    opening_quality,
    record_fields,
    score,
)
from app.services.indice import INDEX_VERSION
from app.services.linha import Line, color_name, move_number, opening_info, replay, split_line

TOP_EXITS = 10


# --- caminho de uma partida até um lance ---


def paths_before(session: Session, plies: dict[int, int]) -> dict[int, list[MoveRef]]:
    """Para cada partida {id: ply}, os lances anteriores ao `ply`.

    Normalmente vêm de game_positions, com uma consulta para a página toda. Se a partida
    repetiu uma posição antes, falta uma linha lá: aí o caminho é lido do PGN (mais lento).
    """
    paths: dict[int, list[MoveRef]] = {game_id: [] for game_id in plies}
    query = (
        select(GamePosition.game_id, GamePosition.ply, GamePosition.uci, GamePosition.san)
        .where(GamePosition.game_id.in_(plies), GamePosition.ply < max(plies.values(), default=0))
        .order_by(GamePosition.game_id, GamePosition.ply)
    )
    for game_id, ply, uci, san in session.execute(query):
        if ply < plies[game_id]:
            paths[game_id].append(MoveRef(uci=uci, san=san))

    incomplete = [game_id for game_id, path in paths.items() if len(path) != plies[game_id] - 1]
    if incomplete:
        for game_id, pgn in session.execute(select(Game.id, Game.pgn).where(Game.id.in_(incomplete))):
            board, moves, _readable = read_pgn(pgn)
            path = []
            for move in moves[: plies[game_id] - 1]:
                path.append(MoveRef(uci=move.uci(), san=board.san(move)))
                board.push(move)
            paths[game_id] = path
    return paths


# --- ranking ---


def get_ranking(
    session: Session,
    filters: Filters,
    theory: Theory,
    min_games: int,
    limit: int,
    index: IndexStatus,
    progress_of: Callable[[dict[str, int]], dict[str, FamilyRepertoire] | None] | None = None,
) -> Ranking:
    """`progress_of(partidas por família)` devolve o progresso do repertório (ou None sem marcas)."""
    query = (
        select(Game.opening_family, Game.eco, Game.family_line, Game.result, func.count())
        .where(
            *filters.conditions(),
            Game.index_version == INDEX_VERSION,  # pendentes ainda têm o nome antigo
            Game.opening_family != UNKNOWN,
        )
        .group_by(Game.opening_family, Game.eco, Game.family_line, Game.result)
    )
    results: dict[str, Counter] = defaultdict(Counter)
    codes: dict[str, Counter] = defaultdict(Counter)
    lines: dict[str, Counter] = defaultdict(Counter)
    for family, eco, family_line, result, count in session.execute(query):
        results[family][result] += count
        codes[family][eco] += count
        lines[family][family_line] += count

    ranked = sorted(
        (item for item in results.items() if item[1].total() >= min_games),
        key=lambda item: (-item[1].total(), item[0]),
    )[:limit]

    progress = progress_of({family: count.total() for family, count in ranked}) if progress_of and ranked else None
    quality = opening_quality(
        session,
        [Game.opening_family],
        [*filters.conditions(), Game.index_version == INDEX_VERSION, Game.opening_family != UNKNOWN],
    )
    openings = []
    for family, result_count in ranked:
        # O caminho mais frequente; empate: ordem alfabética, para não variar a cada chamada.
        common = min(lines[family].items(), key=lambda item: (-item[1], item[0]))[0]
        main_line = replay(split_line(common), theory, max_length=100)
        openings.append(
            RankedOpening(
                family=family,
                eco=most_common_code(codes[family]),
                games=result_count.total(),
                **record_fields(result_count),
                line=main_line.moves,
                fen=main_line.board.fen(),
                repertoire=progress[family] if progress else None,
                accuracy=quality[family,].accuracy,
                theory_until_move=quality[family,].theory_until_move,
            )
        )
    return Ranking(color=filters.color, openings=openings, index=index, theory=ranking_theory(quality.values()))


def ranking_theory(families: Iterable[OpeningQuality]) -> RankingTheory:
    games = plies = early = 0
    for family in families:
        games += family.indexed_games
        plies += family.theory_plies
        early += family.early_exits
    return RankingTheory(
        games=games, avg_moves=round(plies / games / 2, 1) if games else None, left_before_move_6=early
    )


# --- uma posição ---


def get_position(
    session: Session, filters: Filters, line: Line, theory: Theory, index: IndexStatus
) -> PositionDetail:
    # Uma linha por partida que passou pela posição (só a primeira passagem é indexada).
    rows = session.execute(
        select(
            GamePosition.game_id,
            GamePosition.ply,
            GamePosition.uci,
            GamePosition.san,
            Game.result,
            Game.end_time,
            Game.theory_plies,
            Game.theory_exit_epd,
            Game.theory_exit_uci,
            Game.theory_exit_san,
        )
        .join(Game, Game.id == GamePosition.game_id)
        .where(GamePosition.epd == line.epd, *filters.conditions())
    ).all()

    user_to_move = color_name(line.board.turn) == filters.color
    total: Counter = Counter()
    by_move: dict[str, Counter] = defaultdict(Counter)
    sans: dict[str, str] = {}
    ended_here = 0
    for row in rows:
        total[row.result] += 1
        if row.uci is None:
            ended_here += 1
        else:
            by_move[row.uci][row.result] += 1
            sans[row.uci] = row.san

    mark = session.get(RepertoireMove, (filters.username.lower(), filters.color, line.epd))
    marked_uci = mark.uci if mark else None

    return PositionDetail(
        color=filters.color,
        line=line.moves,
        fen=line.board.fen(),
        user_to_move=user_to_move,
        in_theory=line.epd in theory.positions,
        opening=opening_info(line.opening),
        stats=PositionStats(games=total.total(), ended_here=ended_here, **record_fields(total)),
        repertoire_move=(
            MoveRef(uci=marked_uci, san=line.board.san(chess.Move.from_uci(marked_uci)))
            if marked_uci
            else None
        ),
        moves=tree_moves(
            line, theory, by_move, sans, average_win_chances(session, filters, line.epd), marked_uci
        ),
        theory_exits=theory_exits(session, rows, filters.color),
        index=index,
    )


def average_win_chances(
    session: Session, filters: Filters, epd: str
) -> dict[str, tuple[float, int]]:
    """Por lance: (chance média do usuário depois dele, quantas partidas analisadas)."""
    query = (
        select(GamePosition.uci, Move.color, Move.eval_after_cp, Move.eval_after_mate)
        .join(Game, Game.id == GamePosition.game_id)
        # Só partida analisada tem linhas em `moves`; o ply é o mesmo nas duas tabelas.
        .join(Move, (Move.game_id == GamePosition.game_id) & (Move.ply == GamePosition.ply))
        .where(GamePosition.epd == epd, *filters.conditions())
    )
    sums: dict[str, float] = defaultdict(float)
    counts: Counter = Counter()
    for uci, mover, cp, mate in session.execute(query):
        chance = win_chance(Evaluation(cp, mate), mover)  # de quem fez o lance
        sums[uci] += chance if mover == filters.color else 100 - chance  # do usuário
        counts[uci] += 1
    return {uci: (round(sums[uci] / counts[uci], 1), counts[uci]) for uci in counts}


def tree_moves(
    line: Line,
    theory: Theory,
    by_move: dict[str, Counter],
    sans: dict[str, str],
    averages: dict[str, tuple[float, int]],
    marked_uci: str | None,
) -> list[TreeMove]:
    """Os lances jogados mais as continuações da teoria que nunca foram jogadas."""
    board = line.board.copy(stack=False)
    moves = []
    for move in list(board.legal_moves):
        uci = move.uci()
        results = by_move.get(uci, Counter())
        san = sans.get(uci) or board.san(move)

        board.push(move)
        child = board.epd()
        board.pop()

        in_theory = child in theory.positions  # inclui transposições para uma posição da base
        if not results and not in_theory:
            continue
        average, analyzed = averages.get(uci, (None, 0))
        moves.append(
            TreeMove(
                uci=uci,
                san=san,
                games=results.total(),
                **record_fields(results),
                avg_win_chance=average,
                analyzed_games=analyzed,
                in_theory=in_theory,
                in_repertoire=uci == marked_uci,
                opening=opening_info(theory.named.get(child, line.opening)),
            )
        )
    moves.sort(key=lambda item: (-item.games, item.san))
    return moves


def exit_by_user(exit_ply: int, user_color: str) -> bool:
    return ("white" if exit_ply % 2 == 1 else "black") == user_color  # ímpar: brancas


def theory_exit_of(row, user_color: str) -> TheoryExit | None:
    """`row` precisa das colunas theory_*. None: não saiu da base, ou não se sabe."""
    if row.theory_exit_uci is None:
        return None
    ply = row.theory_plies + 1
    return TheoryExit(
        ply=ply,
        move_number=move_number(ply),
        by_user=exit_by_user(ply, user_color),
        uci=row.theory_exit_uci,
        san=row.theory_exit_san,
    )


def theory_exits(session: Session, rows: list, user_color: str) -> TheoryExits:
    by_user = by_opponent = none = 0
    # Chave: (posição de onde saiu, lance). A mesma saída pode vir em plies diferentes.
    groups: dict[tuple[str, str], list] = defaultdict(list)
    for row in rows:
        if row.theory_exit_uci is None:
            # Sem posição: terminou ainda na base. Com posição: a leitura parou ali e a
            # saída é desconhecida, então a partida não entra em nenhuma das três contagens.
            if row.theory_exit_epd is None:
                none += 1
            continue
        if exit_by_user(row.theory_plies + 1, user_color):
            by_user += 1
        else:
            by_opponent += 1
        groups[row.theory_exit_epd, row.theory_exit_uci].append(row)

    ordered = sorted(
        groups.values(), key=lambda games: (-len(games), games[0].theory_exit_san, games[0].theory_exit_epd)
    )
    # De cada saída, a partida mais recente serve de exemplo (e dá o caminho até ali).
    chosen = []
    for games in ordered[:TOP_EXITS]:
        latest = max(games, key=lambda row: (row.end_time, row.game_id))
        chosen.append((games, latest, theory_exit_of(latest, user_color)))
    paths = paths_before(session, {latest.game_id: exit_.ply for _, latest, exit_ in chosen})

    top = [
        TheoryExitRow(
            **exit_.model_dump(),
            line=paths[latest.game_id],  # sem o lance de saída
            games=len(games),
            score=score(Counter(row.result for row in games)),
            example=TheoryExitExample(game_id=latest.game_id, ply=exit_.ply),
        )
        for games, latest, exit_ in chosen
    ]
    return TheoryExits(by_user=by_user, by_opponent=by_opponent, none=none, top=top)


# --- partidas que passaram pela posição ---


def get_position_games(
    session: Session,
    filters: Filters,
    epd: str,
    move: str | None,
    limit: int,
    offset: int,
    index: IndexStatus,
) -> PositionGameList:
    conditions = [GamePosition.epd == epd, *filters.conditions()]
    if move:
        conditions.append(GamePosition.uci == move)

    total = session.scalar(
        select(func.count())
        .select_from(GamePosition)
        .join(Game, Game.id == GamePosition.game_id)
        .where(*conditions)
    )
    rows = session.execute(
        select(
            Game.id,
            Game.end_time,
            Game.opponent,
            Game.opponent_rating,
            Game.result,
            Game.time_class,
            Game.opening_name,
            Game.theory_plies,
            Game.theory_exit_uci,
            Game.theory_exit_san,
            GamePosition.ply,
            GamePosition.uci,
            GamePosition.san,
        )
        .join(Game, Game.id == GamePosition.game_id)
        .where(*conditions)
        .order_by(Game.end_time.desc(), Game.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    games = [
        PositionGame(
            id=row.id,
            end_time=row.end_time.replace(tzinfo=UTC),
            opponent=row.opponent,
            opponent_rating=row.opponent_rating,
            result=row.result,
            time_class=row.time_class,
            opening_name=row.opening_name,
            ply=row.ply,
            move=MoveRef(uci=row.uci, san=row.san) if row.uci else None,
            theory_exit=theory_exit_of(row, filters.color),
        )
        for row in rows
    ]
    return PositionGameList(total=total, limit=limit, offset=offset, games=games, index=index)
