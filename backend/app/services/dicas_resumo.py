"""O resumo JSON que o LLM recebe (etapa 6). Contrato: docs/API.md, "O resumo determinístico".

Regras que valem para tudo aqui:
- O resumo é função **só do banco e dos parâmetros**: o relógio não entra (por isso o hash é estável).
- Tudo que uma dica possa querer citar (diferenças, proporções, taxas) já vem calculado: o LLM não calcula.
- Todo item citável tem um `id`. Os destinos dos links (partida, lance, linha) ficam em `targets`,
  **fora** do JSON: o modelo nunca vê nem devolve FEN, UCI ou número de partida como referência.
- Nunca entram PGN, nomes (usuário, adversários), ratings, URLs, datas de partida nem ids do banco.
"""

import hashlib
import json
import math
import re
import threading
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

import chess
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.db.models import (
    Game, GameAnalysis, GamePosition, Move, Puzzle, PuzzleAttempt, RepertoireMove, TrainingProgress,
)
from app.services.aberturas import UNKNOWN, Theory
from app.services.arvore import exit_by_user, paths_before
from app.services.classificador import PHASES, THRESHOLDS, Evaluation, classify, win_chance
from app.services.estatisticas import Filters, score
from app.services.estatisticas_erros import loss_condition
from app.services.indice import INDEX_VERSION
from app.services.linha import move_number, replay, split_line
from app.services.repertorio import marked_positions, move_ref
from app.services.treino import coverage_of, load_overview

SCHEMA_VERSION = 1
TOKEN_BUDGET = 6000  # tokens estimados do resumo; passou disso, o servidor corta (ver `trim`)
CHARS_PER_TOKEN = 3  # estimativa conservadora, não é a contagem do modelo
SMALL_SAMPLE = 20  # partidas analisadas
PERIOD_DAYS = 30

MAX_THEMES = 6
MAX_TRAILS = 8
OPENINGS_MOST_PLAYED = 3
OPENINGS_WEAKEST = 5
OPENINGS_WEAKEST_MIN_GAMES = 5
MAX_DEVIATIONS = 3
KEY_POSITIONS_PER_GAME = 2
COLORS = ("white", "black")


@dataclass
class SummaryBuild:
    """O resumo, o hash dele e o que o servidor precisa para montar os links depois."""

    summary: dict
    hash: str
    estimated_tokens: int
    empty: bool
    items: dict[str, dict] = field(default_factory=dict)  # id -> item do resumo (retrato das fontes)
    targets: dict[str, dict] = field(default_factory=dict)  # id -> destino interno (nunca enviado)

    @property
    def canonical(self) -> str:
        return canonical_json(self.summary)


def canonical_json(data) -> str:
    """Chaves em ordem, sem espaços, UTF-8: o mesmo dado sempre dá o mesmo texto (e o mesmo hash)."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN)


def ratio(numerator: float, denominator: float, digits: int) -> float | None:
    return round(numerator / denominator, digits) if denominator else None


def slug(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-") or "x"


# --- consultas de contagem (o banco agrupa, aqui só somamos) ---


def game_counts(session: Session, conditions: list, *columns) -> Counter:
    """Partidas por (colunas..., resultado, situação da análise). Situação: "done", "failed" ou None."""
    query = (
        select(*columns, Game.result, GameAnalysis.status, func.count())
        .select_from(Game)
        .outerjoin(GameAnalysis, GameAnalysis.game_id == Game.id)
        .where(*conditions)
        .group_by(*columns, Game.result, GameAnalysis.status)
    )
    counts: Counter = Counter()
    for *key, count in session.execute(query):
        counts[tuple(key)] += count
    return counts


def move_counts(session: Session, conditions: list, *columns) -> dict[tuple, dict]:
    """Lances do usuário (partidas com análise `done`) por (colunas...): contagens e soma das perdas."""
    query = (
        select(
            *columns,
            func.count(),
            func.sum(Move.win_chance_loss),
            func.coalesce(func.sum(case((loss_condition("inaccuracy"), 1), else_=0)), 0),
            func.coalesce(func.sum(case((loss_condition("mistake"), 1), else_=0)), 0),
            func.coalesce(func.sum(case((loss_condition("blunder"), 1), else_=0)), 0),
        )
        .select_from(Move)
        .join(Game, Game.id == Move.game_id)
        .join(GameAnalysis, GameAnalysis.game_id == Game.id)
        .where(Move.color == Game.color, GameAnalysis.status == "done", *conditions)
        .group_by(*columns)
    )
    result = {}
    for *key, moves, loss, inaccuracies, mistakes, blunders in session.execute(query):
        result[tuple(key)] = {
            "user_moves": moves, "loss": loss or 0.0,
            "inaccuracies": inaccuracies, "mistakes": mistakes, "blunders": blunders,
        }
    return result


def add_totals(rows) -> dict:
    total = {"user_moves": 0, "loss": 0.0, "inaccuracies": 0, "mistakes": 0, "blunders": 0}
    for row in rows:
        for key in total:
            total[key] += row[key]
    return total


def record_of(counts: Counter, keep=lambda key: True) -> dict:
    """V/E/D, partidas e partidas analisadas dos grupos de `game_counts` que passam em `keep`."""
    results: Counter = Counter()
    analyzed = 0
    for key, count in counts.items():
        if keep(key):
            results[key[-2]] += count
            analyzed += count if key[-1] == "done" else 0
    return {"games": results.total(), "score": score(results), "analyzed_games": analyzed}


def error_fields(totals: dict, analyzed_games: int) -> dict:
    errors = totals["mistakes"] + totals["blunders"]
    return {
        "errors": errors,
        "errors_per_game": ratio(errors, analyzed_games, 2),
        "avg_loss_per_move": ratio(totals["loss"], totals["user_moves"], 1),
    }


# --- blocos ---


def build_scope(session: Session, filters: Filters, time_class: str | None) -> dict:
    conditions = filters.conditions()
    games, first, last = session.execute(
        select(func.count(), func.min(Game.end_time), func.max(Game.end_time)).where(*conditions)
    ).one()
    analyzed = session.scalar(
        select(func.count())
        .select_from(Game)
        .join(GameAnalysis, GameAnalysis.game_id == Game.id)
        .where(GameAnalysis.status == "done", *conditions)
    )
    return {
        "time_class": time_class,
        "games": games,
        "analyzed_games": analyzed,
        "games_without_analysis": games - analyzed,
        "small_sample": analyzed < SMALL_SAMPLE,
        "first_game": first.date().isoformat() if first else None,
        "last_game": last.date().isoformat() if last else None,
    }


def build_periods(session: Session, filters: Filters, last_game: str | None) -> list[dict]:
    """Os 30 dias que terminam na última partida e os 30 anteriores (âncora no dado, não no relógio)."""
    if last_game is None:
        return []
    end = date.fromisoformat(last_game)
    spans = {
        "period.recent": (end - timedelta(days=PERIOD_DAYS - 1), end),
        "period.previous": (end - timedelta(days=2 * PERIOD_DAYS - 1), end - timedelta(days=PERIOD_DAYS)),
    }
    periods = []
    for period_id, (start, finish) in spans.items():
        conditions = Filters(filters.username, start, finish, filters.time_class).conditions()
        record = record_of(game_counts(session, conditions))
        totals = add_totals(move_counts(session, conditions).values())
        periods.append(
            {
                "id": period_id, "from": start.isoformat(), "to": finish.isoformat(),
                **record, **{k: v for k, v in error_fields(totals, record["analyzed_games"]).items() if k != "errors"},
                "delta": None,
            }
        )
    recent, previous = periods
    if recent["analyzed_games"] and previous["analyzed_games"]:
        # Diferença entre os valores JÁ arredondados que o modelo vê: assim as contas fecham na tela.
        recent["delta"] = {
            key: None if recent[key] is None or previous[key] is None else round(recent[key] - previous[key], digits)
            for key, digits in (("score", 4), ("errors_per_game", 2), ("avg_loss_per_move", 1))
        }
    return periods


def build_training(session: Session, username: str, min_loss: float) -> tuple[list, list, dict]:
    """Temas, trilhas e cobertura de puzzles. Histórico inteiro e todos os ritmos: o treino é um só."""
    overview = load_overview(session, username)

    attempts: dict[str, list[int]] = defaultdict(lambda: [0, 0])  # tema -> [contadas, acertos]
    query = (
        select(Puzzle.theme, PuzzleAttempt.result)
        .join(Puzzle, Puzzle.id == PuzzleAttempt.puzzle_id)
        .join(Game, Game.id == Puzzle.game_id)
        .where(Game.username == username.lower(), PuzzleAttempt.counted.is_(True))
    )
    for theme, result in session.execute(query):
        attempts[theme][0] += 1
        attempts[theme][1] += 1 if result == "correct" else 0

    def mean_loss(rows) -> float | None:
        losses = [row.loss for row in rows if row.loss is not None]
        return ratio(sum(losses), len(losses), 1)

    by_theme: dict[str, list] = defaultdict(list)
    for row in overview.rows:
        by_theme[row.theme].append(row)
    themes = [
        {
            "id": f"theme.{theme}", "theme": theme, "puzzles": len(rows),
            "share_of_puzzles": ratio(len(rows), len(overview.rows), 4),
            "avg_loss_per_error": mean_loss(rows),
            "attempts": attempts[theme][0], "correct": attempts[theme][1],
            "accuracy": ratio(attempts[theme][1], attempts[theme][0], 4),
        }
        for theme, rows in by_theme.items()
    ]
    themes.sort(key=lambda item: (item["theme"] == "other", -item["puzzles"], item["theme"]))

    trails = [
        {
            "id": f"trail.{trail.phase}.{trail.theme}", "phase": trail.phase, "theme": trail.theme,
            "puzzles": len(trail.rows), "avg_loss_per_error": mean_loss(trail.rows),
            "unlocked": trail.unlocked, "solved": trail.solved,
        }
        for trail in overview.trails.values()
    ]
    trails.sort(key=lambda item: (-item["puzzles"], -(item["avg_loss_per_error"] or 0), item["phase"], item["theme"]))

    coverage = coverage_of(session, username, min_loss, len(overview.rows))
    done = sum(counted for counted, _ in attempts.values())
    right = sum(correct for _, correct in attempts.values())
    puzzles = {
        "id": "puzzles", "errors_in_scope": coverage.errors, "became_puzzles": coverage.puzzles,
        "discarded": coverage.discarded, "attempts": done, "correct": right, "accuracy": ratio(right, done, 4),
    }
    return themes[:MAX_THEMES], trails[:MAX_TRAILS], puzzles


def build_openings(
    session: Session, filters: Filters, theory: Theory, moves: dict[tuple, dict], targets: dict
) -> list[dict]:
    """Por cor: as mais jogadas e as de pior aproveitamento (com jogos suficientes).

    `moves`: lances por (cor, fase, família, versão do índice), já contados em `build_summary`."""
    conditions = [*filters.conditions(), Game.index_version == INDEX_VERSION, Game.opening_family != UNKNOWN]
    exit_missing = (Game.theory_exit_uci.is_(None), Game.theory_exit_epd.is_(None))
    counts = game_counts(
        session, conditions, Game.color, Game.opening_family, Game.theory_plies, *exit_missing, Game.family_line
    )

    # Lances do usuário por (cor, família): somados das contagens que `build_summary` já fez.
    by_family: dict[tuple, list[dict]] = defaultdict(list)
    for (color, _phase, family, version), row in moves.items():
        if version == INDEX_VERSION and family != UNKNOWN:
            by_family[color, family].append(row)

    # Junta os grupos por (cor, família): partidas, resultados, teoria e o caminho mais frequente.
    groups: dict[tuple, dict] = {}
    for (color, family, theory_plies, no_exit_move, no_exit_epd, family_line, result, status), count in counts.items():
        group = groups.setdefault(
            (color, family),
            {"results": Counter(), "analyzed": 0, "left_by_user": 0, "left_by_opponent": 0, "unknown": 0,
             "plies": 0, "lines": Counter()},
        )
        group["results"][result] += count
        group["analyzed"] += count if status == "done" else 0
        group["plies"] += theory_plies * count
        group["lines"][family_line] += count
        if not no_exit_move:  # saiu da base: quem fez o lance de saída?
            group["left_by_user" if exit_by_user(theory_plies + 1, color) else "left_by_opponent"] += count
        elif not no_exit_epd:  # a leitura parou ainda na base: saída desconhecida
            group["unknown"] += count

    used_ids: set[str] = set()
    items = []
    for color in COLORS:
        mine = {family: group for (c, family), group in groups.items() if c == color}
        ordered = sorted(mine, key=lambda family: (-mine[family]["results"].total(), family))
        most_played = ordered[:OPENINGS_MOST_PLAYED]
        eligible = [f for f in ordered if mine[f]["results"].total() >= OPENINGS_WEAKEST_MIN_GAMES]
        weakest = sorted(eligible, key=lambda f: (score(mine[f]["results"]), -mine[f]["results"].total(), f))
        weakest = weakest[:OPENINGS_WEAKEST]
        for family in ordered:
            reasons = [name for name, chosen in (("most_played", most_played), ("weakest", weakest)) if family in chosen]
            if not reasons:
                continue
            group = mine[family]
            totals = add_totals(by_family[color, family])
            games = group["results"].total()
            item_id = f"opening.{color}.{slug(family)}"
            while item_id in used_ids:  # dois nomes com o mesmo slug: improvável, mas o id tem de ser único
                item_id += "-2"
            used_ids.add(item_id)
            common_line = min(group["lines"].items(), key=lambda pair: (-pair[1], pair[0]))[0]
            targets[item_id] = {
                "color": color,
                "line": [{"uci": m.uci, "san": m.san} for m in replay(split_line(common_line), theory, 100).moves],
            }
            items.append(
                {
                    "id": item_id, "color": color, "family": family, "reasons": reasons, "games": games,
                    "score": score(group["results"]), "analyzed_games": group["analyzed"],
                    **{k: v for k, v in error_fields(totals, group["analyzed"]).items() if k != "errors"},
                    "theory": {
                        "left_by_user": group["left_by_user"], "left_by_opponent": group["left_by_opponent"],
                        "unknown": group["unknown"], "avg_theory_plies": ratio(group["plies"], games, 1),
                    },
                }
            )
    return items


def build_repertoire(session: Session, filters: Filters, targets: dict) -> list[dict]:
    items = []
    for color in COLORS:
        color_filters = Filters(filters.username, filters.date_from, filters.date_to, filters.time_class, color)
        marks = session.scalar(
            select(func.count())
            .select_from(RepertoireMove)
            .where(RepertoireMove.username == filters.username.lower(), RepertoireMove.color == color)
        )
        item = {
            "id": f"repertoire.{color}", "color": color, "marked_positions": marks,
            "games_reached": 0, "deviations": 0, "deviation_rate": None, "top_deviations": [],
        }
        items.append(item)
        if not marks:
            continue
        item["games_reached"] = session.scalar(
            marked_positions(color_filters, func.count(func.distinct(GamePosition.game_id)))
        )
        # O PRIMEIRO desvio de cada partida (como em /api/repertoire/deviations).
        first = (
            marked_positions(
                color_filters, GamePosition.game_id.label("game_id"), func.min(GamePosition.ply).label("ply")
            )
            .where(GamePosition.uci != RepertoireMove.uci)
            .group_by(GamePosition.game_id)
            .subquery()
        )
        item["deviations"] = session.scalar(select(func.count()).select_from(first))
        item["deviation_rate"] = ratio(item["deviations"], item["games_reached"], 4)
        if not item["deviations"]:
            continue
        groups = session.execute(
            select(
                GamePosition.epd, GamePosition.uci, GamePosition.san, RepertoireMove.uci.label("expected"),
                func.count().label("games"), func.max(first.c.game_id).label("example"),
            )
            .select_from(first)
            .join(GamePosition, (GamePosition.game_id == first.c.game_id) & (GamePosition.ply == first.c.ply))
            .join(
                RepertoireMove,
                (RepertoireMove.epd == GamePosition.epd)
                & (RepertoireMove.username == filters.username.lower())
                & (RepertoireMove.color == color),
            )
            .group_by(GamePosition.epd, GamePosition.uci, GamePosition.san, RepertoireMove.uci)
            .order_by(func.count().desc(), GamePosition.epd, GamePosition.uci)
            .limit(MAX_DEVIATIONS)
        ).all()
        example_ply = {g.example: session.scalar(select(first.c.ply).where(first.c.game_id == g.example)) for g in groups}
        paths = paths_before(session, example_ply)
        for number, group in enumerate(groups, start=1):
            board, _ = chess.Board.from_epd(group.epd)
            item_id = f"deviation.{color}.{number}"
            item["top_deviations"].append(
                {
                    "id": item_id, "games": group.games, "expected": move_ref(board, group.expected).san,
                    "played": group.san, "move_number": move_number(example_ply[group.example]),
                }
            )
            targets[item_id] = {
                "color": color, "line": [{"uci": m.uci, "san": m.san} for m in paths[group.example]],
            }
    return items


def build_key_positions(session: Session, filters: Filters, limit: int, targets: dict) -> list[dict]:
    if limit == 0:
        return []
    query = (
        # Partida ainda não reindexada na versão atual do índice: a família dela é velha, então vale "desconhecida"
        # (o mesmo filtro do bloco de aberturas).
        select(Move, Game.id, case((Game.index_version == INDEX_VERSION, Game.opening_family), else_=UNKNOWN))
        .join(Game, Game.id == Move.game_id)
        .join(GameAnalysis, GameAnalysis.game_id == Game.id)
        .where(
            Move.color == Game.color, GameAnalysis.status == "done",
            Move.win_chance_loss >= THRESHOLDS["mistake"], *filters.conditions(),
        )
        .order_by(Move.win_chance_loss.desc(), Game.end_time.desc(), Game.id.desc(), Move.ply)
        .limit(max(limit * 10, 40))
    )
    chosen = []
    per_game: Counter = Counter()
    for move, game_id, family in session.execute(query):
        if per_game[game_id] >= KEY_POSITIONS_PER_GAME:
            continue
        per_game[game_id] += 1
        chosen.append((move, game_id, family))
        if len(chosen) == limit:
            break

    themes = {}
    if chosen:  # o erro virou puzzle? então o tema é conhecido
        rows = session.execute(
            select(Puzzle.game_id, Puzzle.ply, Puzzle.theme).where(
                Puzzle.status == "ready", Puzzle.game_id.in_({game_id for _, game_id, _ in chosen})
            )
        )
        themes = {(game_id, ply): theme for game_id, ply, theme in rows}

    items = []
    for number, (move, game_id, family) in enumerate(chosen, start=1):
        item_id = f"kp.{number}"
        before = Evaluation(move.eval_before_cp, move.eval_before_mate)
        after = Evaluation(move.eval_after_cp, move.eval_after_mate)
        items.append(
            {
                "id": item_id, "color": move.color, "phase": move.phase, "move_number": move.move_number,
                "classification": classify(move.win_chance_loss), "fen": move.fen_before,
                "played": {"san": move.san, "uci": move.uci},
                "best": {"san": move.best_san, "uci": move.best_uci} if move.best_uci else None,
                "win_chance_before": round(win_chance(before, move.color), 1),
                "win_chance_after": round(win_chance(after, move.color), 1),
                "loss": round(move.win_chance_loss, 1),
                "theme": themes.get((game_id, move.ply)),
                "opening_family": family if family != UNKNOWN else None,
            }
        )
        targets[item_id] = {"game_id": game_id, "ply": move.ply}
    return items


# --- montagem ---


def build_summary(
    session: Session, username: str, time_class: str | None, theory: Theory, *, key_positions: int, min_loss: float
) -> SummaryBuild:
    filters = Filters(username, time_class=time_class)
    conditions = filters.conditions()
    scope = build_scope(session, filters, time_class)
    thresholds = dict(THRESHOLDS)

    if scope["analyzed_games"] == 0:  # banco vazio ou nada analisado: só o escopo
        return finish({"schema_version": SCHEMA_VERSION, "scope": scope, "thresholds": thresholds}, {}, empty=True)

    targets: dict[str, dict] = {}
    games = game_counts(session, conditions, Game.color)
    # UMA passada pelos lances (a parte cara): por cor, fase, abertura e versão do índice. Daqui saem
    # o geral, as fases, as cores e as aberturas.
    all_moves = move_counts(session, conditions, Game.color, Move.phase, Game.opening_family, Game.index_version)
    moves: dict[tuple, dict] = {}
    for (color, phase, _family, _version), row in all_moves.items():
        moves[color, phase] = add_totals([moves.get((color, phase), add_totals([])), row])

    overall_totals = add_totals(moves.values())
    overall = {
        "id": "overall", **record_of(games), "user_moves": overall_totals["user_moves"],
        "inaccuracies": overall_totals["inaccuracies"], "mistakes": overall_totals["mistakes"],
        "blunders": overall_totals["blunders"],
    }
    overall.update(error_fields(overall_totals, overall["analyzed_games"]))

    total_errors = overall["errors"]
    phases = []
    for phase in PHASES:
        totals = add_totals(row for (_, p), row in moves.items() if p == phase)
        fields = error_fields(totals, overall["analyzed_games"])  # divisor: todas as analisadas, como em /stats/errors
        phases.append(
            {
                "id": f"phase.{phase}", "phase": phase, "user_moves": totals["user_moves"], **fields,
                "share_of_errors": ratio(fields["errors"], total_errors, 4),
            }
        )

    colors = []
    for color in COLORS:
        record = record_of(games, lambda key, color=color: key[0] == color)
        totals = add_totals(row for (c, _), row in moves.items() if c == color)
        colors.append({"id": f"color.{color}", "color": color, **record, **error_fields(totals, record["analyzed_games"])})

    themes, trails, puzzles = build_training(session, username, min_loss)

    summary = {
        "schema_version": SCHEMA_VERSION,
        "scope": scope,
        "thresholds": thresholds,
        "overall": overall,
        "phases": phases,
        "colors": colors,
        "themes": themes,
        "trails": trails,
        "openings": build_openings(session, filters, theory, all_moves, targets),
        "repertoire": build_repertoire(session, filters, targets),
        "periods": build_periods(session, filters, scope["last_game"]),
        "puzzles": puzzles,
        "key_positions": build_key_positions(session, filters, key_positions, targets),
    }
    return finish(summary, targets, empty=False)


def trim(summary: dict) -> bool:
    """Tira um item do fim das listas, na ordem do contrato. False: não havia mais o que tirar."""
    for key in ("key_positions", "openings", "trails", "themes"):
        if summary.get(key):
            summary[key].pop()  # listas já vêm da mais importante para a menos importante
            return True
    return False


def finish(summary: dict, targets: dict, *, empty: bool) -> SummaryBuild:
    """Aplica o orçamento de tokens, calcula o hash e junta os itens citáveis."""
    trimmed = False
    while estimate_tokens(canonical_json(summary)) > TOKEN_BUDGET and trim(summary):
        trimmed = True
    if trimmed:
        summary["scope"]["trimmed"] = True
    text = canonical_json(summary)

    items: dict[str, dict] = {}

    def collect(node):
        if isinstance(node, dict):
            if "id" in node:
                items[node["id"]] = node
            for value in node.values():
                collect(value)
        elif isinstance(node, list):
            for value in node:
                collect(value)

    collect(summary)
    return SummaryBuild(
        summary=summary,
        hash=hashlib.sha256(text.encode()).hexdigest(),
        estimated_tokens=estimate_tokens(text),
        empty=empty,
        items=items,
        targets={key: value for key, value in targets.items() if key in items},
    )


# --- cache de leitura ---
#
# Montar o resumo agrupa centenas de milhares de lances (~2 s com 10 mil partidas analisadas). As rotas de
# LEITURA (GET /summary e GET /tips, que compara o hash para marcar "desatualizado") reaproveitam o resumo
# enquanto uma "impressão digital" barata do banco não muda. A geração NÃO lê o cache: reconstrói o resumo na
# hora (`refresh`), então o que é enviado ao provedor é sempre o dado atual, e GUARDA o que montou, para que a
# próxima leitura veja o mesmo resumo. Assim, mesmo uma mudança que a impressão digital não enxerga (ela só vê
# contagens, somas e datas) custa no máximo UM `409 summary_changed`: o POST corrige o cache e devolve o hash novo.


def fingerprint(session: Session) -> tuple:
    """Contagens, somas e datas de tudo de que o resumo depende. Cada consulta é uma varredura, mas sem agrupar lances."""

    def rows(query) -> tuple:
        return tuple(tuple(row) for row in session.execute(query))

    return (
        rows(select(func.count(), func.max(Game.id), func.sum(Game.index_version))),
        # Reanálise e `app.reclassificar` mudam `win_chance_loss` sem mudar contagem nem data: a soma pega.
        rows(select(func.count(), func.max(Move.game_id), func.sum(Move.win_chance_loss))),
        rows(select(GameAnalysis.status, func.count(), func.max(GameAnalysis.analyzed_at), func.max(GameAnalysis.puzzle_version)).group_by(GameAnalysis.status)),
        # Puzzle descartado depois (status muda, `generated_at` não): a contagem por status pega.
        rows(select(Puzzle.status, func.count(), func.max(Puzzle.id), func.max(Puzzle.generated_at)).group_by(Puzzle.status)),
        rows(select(func.count(), func.max(TrainingProgress.updated_at), func.sum(TrainingProgress.box))),
        rows(select(func.count(), func.max(PuzzleAttempt.id))),
        rows(select(func.count(), func.max(RepertoireMove.updated_at))),
    )


class SummaryCache:
    """Guarda o último resumo de cada (usuário, ritmo, parâmetros) enquanto a impressão digital não mudar."""

    MAX_ENTRIES = 8

    def __init__(self) -> None:
        self._entries: dict[tuple, tuple[tuple, SummaryBuild]] = {}
        self._lock = threading.Lock()

    def get(
        self, session: Session, username: str, time_class: str | None, theory: Theory, *, key_positions: int, min_loss: float
    ) -> SummaryBuild:
        """Leitura: o resumo guardado se o banco não mudou; senão, monta de novo e guarda."""
        current = fingerprint(session)
        with self._lock:
            cached = self._entries.get((username, time_class, key_positions, min_loss))
        if cached is not None and cached[0] == current:
            return cached[1]
        return self.refresh(session, username, time_class, theory, key_positions=key_positions, min_loss=min_loss, seen=current)

    def refresh(
        self, session: Session, username: str, time_class: str | None, theory: Theory, *, key_positions: int,
        min_loss: float, seen: tuple | None = None,
    ) -> SummaryBuild:
        """Monta SEM olhar o cache e guarda o resultado (a geração usa isto)."""
        # A impressão digital vem ANTES de montar: se o banco mudar no meio, a guardada já nasce velha e a
        # próxima leitura refaz, em vez de dar por boa uma montagem feita sobre outro estado.
        seen = seen if seen is not None else fingerprint(session)
        build = build_summary(session, username, time_class, theory, key_positions=key_positions, min_loss=min_loss)
        with self._lock:
            if len(self._entries) >= self.MAX_ENTRIES:
                self._entries.pop(next(iter(self._entries)))
            self._entries[(username, time_class, key_positions, min_loss)] = (seen, build)
        return build
