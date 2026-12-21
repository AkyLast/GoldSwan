import io
import statistics
import threading
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta

import chess
import chess.pgn
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Game, GameAnalysis, Move, Puzzle, PuzzleAttempt
from app.schemas import BasedOn, Diagnosis, DiagnosisAction, DiagnosisItem, DiagnosisPractice, MissedTheme
from app.services.aberturas import UNKNOWN
from app.services.arvore import exit_by_user
from app.services.classificador import THRESHOLDS, Evaluation, win_chance
from app.services.comparacao import fingerprint
from app.services.estatisticas import Filters, score
from app.services.indice import INDEX_VERSION
from app.services.temas import THEMES, VALUES, detect_theme, is_fork

ERROR_LOSS = THRESHOLDS["mistake"]
HANGING_VALUE = 3
FORK_MIN_MISSED = 3
ENDGAME_MIN_GAMES = 5
ENDGAME_GAP = 0.05
LOW_TIME_SECONDS = 30
LOW_TIME_MIN_MOVES = 20
LOW_TIME_RATIO = 1.5
OPENING_MIN_GAMES = 3
OPENING_MAX_EXIT = 8
ADVANTAGE_CHANCE = 80.0
CONVERSION_MIN_GAMES = 5
CONVERSION_MAX_RATE = 0.75
PUZZLE_GOAL = 10
GAMES_GOAL = 3
HIGH_SEVERITY = 0.66
MEDIUM_SEVERITY = 0.33


@dataclass
class Window:
    games: list
    moves: dict[int, list]
    pgns: dict[int, str]


@dataclass
class Finding:
    occurrences: int
    out_of: int
    value: float
    applies: bool
    severity: float
    numbers: list[int] = field(default_factory=list)
    family: str | None = None
    color: str | None = None
    target: dict = field(default_factory=dict)


def analyzed_games(session: Session, filters: Filters) -> list[tuple]:
    query = (
        select(Game.id, Game.end_time)
        .join(GameAnalysis)
        .where(*Filters(filters.username, time_class=filters.time_class).conditions(), GameAnalysis.status == "done")
        .order_by(Game.end_time.desc(), Game.id.desc())
    )
    return [tuple(row) for row in session.execute(query)]


def split_windows(rows: list[tuple], size: int, date_from: date | None, date_to: date | None) -> tuple[list, list]:
    if date_from is None and date_to is None:
        current = rows[:size]
        start = 0
    else:
        inside = [
            index for index, (_, end) in enumerate(rows)
            if (date_from is None or end.date() >= date_from) and (date_to is None or end.date() <= date_to)
        ]
        current = [rows[index] for index in inside]
        start = inside[0] if inside else 0
    after = start + len(current)
    return current, rows[after : after + len(current)]


def load_window(session: Session, rows: list[tuple]) -> Window:
    ids = [game_id for game_id, _ in rows]
    games = session.execute(
        select(
            Game.id, Game.color, Game.result, Game.end_time, Game.time_class, Game.index_version,
            Game.opening_family, Game.theory_plies, Game.theory_exit_uci,
        )
        .where(Game.id.in_(ids))
        .order_by(Game.end_time.desc(), Game.id.desc())
    ).all()
    moves: dict[int, list] = {game_id: [] for game_id in ids}
    query = (
        select(
            Move.game_id, Move.ply, Move.move_number, Move.color, Move.phase, Move.win_chance_loss, Move.uci,
            Move.best_uci, Move.fen_before, Move.eval_before_cp, Move.eval_before_mate, Move.eval_after_cp,
            Move.eval_after_mate,
        )
        .where(Move.game_id.in_(ids))
        .order_by(Move.game_id, Move.ply)
    )
    for row in session.execute(query):
        moves[row.game_id].append(row)
    timed = [game.id for game in games if game.time_class != "daily"]
    pgns = dict(session.execute(select(Game.id, Game.pgn).where(Game.id.in_(timed))).all())
    return Window(games, moves, pgns)


def best_of(row) -> tuple[chess.Board, chess.Move] | None:
    if row.best_uci is None:
        return None
    board = chess.Board(row.fen_before)
    move = chess.Move.from_uci(row.best_uci)
    return (board, move) if move in board.legal_moves else None


def theme_of(row, best: tuple[chess.Board, chess.Move]) -> str:
    return detect_theme(*best, Evaluation(row.eval_before_cp, row.eval_before_mate))


def scan_tactics(window: Window) -> tuple[Finding, Finding, Counter, Counter]:
    missed, allowed = Counter(), Counter()
    hanging_games, hanging_numbers = set(), []
    found_forks, missed_numbers = 0, []
    for game in window.games:
        moves = window.moves[game.id]
        for index, row in enumerate(moves):
            if row.color != game.color:
                continue
            if row.win_chance_loss < ERROR_LOSS:
                if row.uci == row.best_uci and (best := best_of(row)):
                    board, move = best
                    after = board.copy(stack=False)
                    after.push(move)
                    if is_fork(after, move, not board.turn) and theme_of(row, best) == "fork":
                        found_forks += 1
                continue
            if best := best_of(row):
                theme = theme_of(row, best)
                missed[theme] += 1
                if theme == "fork":
                    missed_numbers.append(row.move_number)
            answer = moves[index + 1] if index + 1 < len(moves) else None
            if answer is None or (reply := best_of(answer)) is None:
                continue
            allowed[theme_of(answer, reply)] += 1
            board, move = reply
            captured = board.piece_at(move.to_square)
            if board.is_capture(move) and captured and VALUES.get(captured.piece_type, 0) >= HANGING_VALUE:
                hanging_games.add(game.id)
                hanging_numbers.append(row.move_number)

    total = len(window.games)
    affected = len(hanging_games)
    hanging = Finding(
        occurrences=affected, out_of=total, value=affected, applies=affected > 0,
        severity=affected / total if total else 0, numbers=hanging_numbers,
    )
    forks = found_forks + len(missed_numbers)
    fork = Finding(
        occurrences=len(missed_numbers), out_of=forks, value=found_forks / forks if forks else None,
        applies=len(missed_numbers) >= FORK_MIN_MISSED, severity=len(missed_numbers) / forks if forks else 0,
        numbers=missed_numbers,
    )
    return hanging, fork, missed, allowed


def scan_endgame(window: Window) -> Finding:
    overall = Counter(game.result for game in window.games)
    reached = Counter(
        game.result for game in window.games if any(row.phase == "endgame" for row in window.moves[game.id])
    )
    total = reached.total()
    value = score(reached)
    return Finding(
        occurrences=total - reached["win"], out_of=total, value=value,
        applies=total >= ENDGAME_MIN_GAMES and value <= score(overall) - ENDGAME_GAP,
        severity=1 - value if total else 0,
    )


def own_clocks(pgn: str) -> list[float | None]:
    game = chess.pgn.read_game(io.StringIO(pgn))
    return [node.clock() for node in game.mainline()] if game else []


def scan_low_time(window: Window) -> Finding:
    moves = errors = low_moves = low_errors = 0
    worst: list[tuple[int, int, int]] = []
    for game in window.games:
        if game.id not in window.pgns:
            continue
        clocks = own_clocks(window.pgns[game.id])
        errors_here: list[int] = []
        for row in window.moves[game.id]:
            before = row.ply - 3
            if row.color != game.color or not 0 <= before < len(clocks) or clocks[before] is None:
                continue
            error = row.win_chance_loss >= ERROR_LOSS
            moves += 1
            errors += error
            if clocks[before] < LOW_TIME_SECONDS:
                low_moves += 1
                low_errors += error
                if error:
                    errors_here.append(row.ply)
        if errors_here:
            worst.append((len(errors_here), game.id, errors_here[0]))
    low_rate = low_errors / low_moves if low_moves else None
    ratio = low_rate / (errors / moves) if low_moves and errors else 0
    target = {}
    if worst:
        _, game_id, ply = max(worst)
        target = {"game_id": game_id, "ply": ply}
    return Finding(
        occurrences=low_errors, out_of=low_moves, value=low_rate,
        applies=low_moves >= LOW_TIME_MIN_MOVES and ratio >= LOW_TIME_RATIO,
        severity=min(1.0, max(0.0, (ratio - 1) / 2)), target=target,
    )


def scan_openings(window: Window) -> dict[tuple[str, str], Finding]:
    games: Counter = Counter()
    exits: dict[tuple[str, str], list[int]] = {}
    for game in window.games:
        if game.index_version != INDEX_VERSION or game.opening_family == UNKNOWN:
            continue
        key = (game.opening_family, game.color)
        games[key] += 1
        if game.theory_exit_uci is not None and exit_by_user(game.theory_plies + 1, game.color):
            exits.setdefault(key, []).append((game.theory_plies + 2) // 2)
    findings = {}
    for key, numbers in exits.items():
        median = statistics.median(numbers)
        findings[key] = Finding(
            occurrences=len(numbers), out_of=games[key], value=median,
            applies=games[key] >= OPENING_MIN_GAMES and median <= OPENING_MAX_EXIT,
            severity=max(0.0, (10 - median) / 10), numbers=[round(median)], family=key[0], color=key[1],
            target={"family": key[0], "color": key[1]},
        )
    return findings


def scan_conversion(window: Window) -> Finding:
    reached = won = 0
    target: dict = {}
    for game in window.games:
        moves = window.moves[game.id]
        first = None
        for index, row in enumerate(moves):
            chance = win_chance(Evaluation(row.eval_after_cp, row.eval_after_mate), row.color)
            if (chance if row.color == game.color else 100 - chance) >= ADVANTAGE_CHANCE:
                first = index
                break
        if first is None:
            continue
        reached += 1
        if game.result == "win":
            won += 1
        elif not target:
            slipped = next(
                (r for r in moves[first + 1 :] if r.color == game.color and r.win_chance_loss >= ERROR_LOSS),
                moves[first],
            )
            target = {"game_id": game.id, "ply": slipped.ply}
    rate = won / reached if reached else None
    return Finding(
        occurrences=reached - won, out_of=reached, value=rate,
        applies=reached >= CONVERSION_MIN_GAMES and rate < CONVERSION_MAX_RATE,
        severity=1 - rate if reached else 0, target=target,
    )


def scan(window: Window) -> tuple[dict, dict, Counter, Counter]:
    hanging, fork, missed, allowed = scan_tactics(window)
    findings = {
        "hanging": hanging,
        "missed_fork": fork,
        "endgame": scan_endgame(window),
        "low_time": scan_low_time(window),
        "conversion": scan_conversion(window),
    }
    return findings, scan_openings(window), missed, allowed


def percent(value: float) -> str:
    return f"{round(value * 100)}%"


def texts(identifier: str, found: Finding) -> dict:
    n, total = found.occurrences, found.out_of
    if identifier == "hanging":
        return {
            "title": "Peças penduradas",
            "summary": f"Em {n} de {total} partidas um erro seu permitiu a captura de uma peça.",
            "what": f"{n} de {total} partidas analisadas tiveram peça entregue depois de um erro seu.",
            "why": "O lance saiu sem conferir o que o adversário poderia capturar em seguida.",
            "do": "Antes de cada lance, veja quais peças suas ficam atacadas e sem defesa.",
        }
    if identifier == "missed_fork":
        return {
            "title": "Garfos perdidos",
            "summary": f"{n} garfos perdidos; só {percent(found.value)} foram encontrados.",
            "what": f"Havia um garfo como melhor lance {total} vezes e ele passou em {n}.",
            "why": "O ataque duplo não foi procurado antes de escolher o lance.",
            "do": "Procure um lance que ataque duas peças ao mesmo tempo, começando pelos cavalos.",
        }
    if identifier == "endgame":
        return {
            "title": "Finais",
            "summary": f"{percent(found.value)} de aproveitamento nas partidas que chegaram ao final.",
            "what": f"Das {total} partidas com final, {n} não terminaram em vitória.",
            "why": "O aproveitamento cai quando a partida chega ao final, em comparação com o geral.",
            "do": "Treine finais: leve o rei ao centro e conte os lances dos peões.",
        }
    if identifier == "low_time":
        return {
            "title": "Tempo baixo",
            "summary": f"Erros mais frequentes com menos de {LOW_TIME_SECONDS} s no relógio.",
            "what": f"{n} erros em {total} lances jogados com menos de {LOW_TIME_SECONDS} s.",
            "why": "Com pouco tempo, o lance sai sem a checagem de xeques e capturas.",
            "do": "Guarde tempo para o fim e, com o relógio curto, confira pelo menos xeques e capturas.",
        }
    if identifier == "left_theory":
        move = round(found.value)
        return {
            "title": "Saída da teoria",
            "summary": f"Na {found.family} você sai da teoria por volta do lance {move}.",
            "what": f"Em {n} de {total} partidas dessa abertura, o primeiro lance fora da teoria foi seu.",
            "why": "A linha principal ainda não está firme nos primeiros lances.",
            "do": "Estude a linha principal até o lance 10 e tenha um plano para depois dela.",
        }
    return {
        "title": "Vantagem não convertida",
        "summary": f"Só {percent(found.value)} das vantagens grandes viraram vitória.",
        "what": f"Em {n} de {total} partidas com vantagem grande, a vitória escapou.",
        "why": "Com a partida ganha, a posição continuou complicada ou o cuidado diminuiu.",
        "do": "Com vantagem, troque peças, proteja o rei e elimine o contrajogo antes de atacar.",
    }


CATEGORIES = {
    "hanging": "middlegame", "missed_fork": "middlegame", "endgame": "endgame", "low_time": "time",
    "left_theory": "opening", "conversion": "middlegame",
}

PRACTICE = {
    "hanging": ("Resolver puzzles de peça pendurada", PUZZLE_GOAL),
    "missed_fork": ("Resolver puzzles de garfo", PUZZLE_GOAL),
    "endgame": ("Resolver puzzles de final", PUZZLE_GOAL),
    "low_time": ("Jogar partidas olhando o relógio", GAMES_GOAL),
    "left_theory": ("Estudar a abertura até o lance 10", None),
    "conversion": ("Revisar a partida em que a vantagem escapou", None),
}


def action_of(identifier: str, found: Finding) -> DiagnosisAction:
    if identifier == "hanging":
        return DiagnosisAction(type="puzzles", target={"theme": "hanging"})
    if identifier == "missed_fork":
        return DiagnosisAction(type="puzzles", target={"theme": "fork"})
    if identifier == "endgame":
        return DiagnosisAction(type="puzzles", target={"phase": "endgame"})
    return DiagnosisAction(type="opening" if identifier == "left_theory" else "game", target=found.target)


def priority_of(severity: float) -> str:
    if severity >= HIGH_SEVERITY:
        return "high"
    return "medium" if severity >= MEDIUM_SEVERITY else "low"


def quartile_range(numbers: list[int]) -> tuple[int | None, int | None]:
    if not numbers:
        return None, None
    ordered = sorted(numbers)
    last = len(ordered) - 1
    return ordered[round(last * 0.25)], ordered[round(last * 0.75)]


def previous_value(identifier: str, found: Finding, before: Finding | None, same_size: bool) -> float | None:
    if before is None or before.value is None or (identifier == "hanging" and not same_size):
        return None
    return round(before.value, 4)


def build_item(identifier: str, found: Finding, previous: float | None) -> DiagnosisItem:
    move_from, move_to = quartile_range(found.numbers)
    severity = round(found.severity, 2)
    return DiagnosisItem(
        id=identifier, category=CATEGORIES[identifier], priority=priority_of(severity), severity=severity,
        occurrences=found.occurrences, out_of=found.out_of, value=round(found.value, 4), previous=previous,
        move_from=move_from, move_to=move_to, opening_family=found.family, color=found.color,
        action=action_of(identifier, found),
        practice=DiagnosisPractice(label=PRACTICE[identifier][0], done=None, goal=PRACTICE[identifier][1]),
        **texts(identifier, found),
    )


def build_diagnosis(
    session: Session, filters: Filters, size: int, date_from: date | None, date_to: date | None
) -> Diagnosis:
    current_rows, previous_rows = split_windows(analyzed_games(session, filters), size, date_from, date_to)
    if not current_rows:
        based_on = BasedOn(games=0, analyzed=0, date_from=None, date_to=None)
        return Diagnosis(based_on=based_on, items=[], missed_themes=[])
    first, last = current_rows[-1][1], current_rows[0][1]
    conditions = Filters(filters.username, date_from, date_to, filters.time_class).conditions()
    if date_from is None and date_to is None:
        conditions.append(Game.end_time >= first)
    played = session.scalar(select(func.count()).select_from(Game).where(*conditions))

    findings, openings, missed, allowed = scan(load_window(session, current_rows))
    before, before_openings = {}, {}
    if previous_rows:
        before, before_openings, _, _ = scan(load_window(session, previous_rows))
    same_size = len(previous_rows) == len(current_rows)

    items = [
        build_item(identifier, found, previous_value(identifier, found, before.get(identifier), same_size))
        for identifier, found in findings.items()
        if found.applies
    ]
    late = [(key, found) for key, found in openings.items() if found.applies]
    if late:
        key, found = max(late, key=lambda pair: (pair[1].severity, pair[1].out_of, pair[0]))
        previous = previous_value("left_theory", found, before_openings.get(key), same_size)
        items.append(build_item("left_theory", found, previous))
    items.sort(key=lambda item: (-item.severity, item.id))

    themes = [
        MissedTheme(theme=theme, missed=missed[theme], allowed=allowed[theme])
        for theme in THEMES
        if missed[theme] or allowed[theme]
    ]
    themes.sort(key=lambda item: (item.theme == "other", -(item.missed + item.allowed)))
    based_on = BasedOn(games=played, analyzed=len(current_rows), date_from=first.date(), date_to=last.date())
    return Diagnosis(based_on=based_on, items=items, missed_themes=themes)


class DiagnosisCache:
    MAX_ENTRIES = 8

    def __init__(self) -> None:
        self._entries: dict[tuple, tuple[tuple, Diagnosis]] = {}
        self._lock = threading.Lock()

    def get(
        self, session: Session, filters: Filters, size: int, date_from: date | None, date_to: date | None
    ) -> Diagnosis:
        key = (filters.username, filters.time_class, size, date_from, date_to)
        indexed = session.execute(
            select(func.count(), func.sum(Game.index_version)).where(Game.username == filters.username.lower())
        ).one()
        seen = (fingerprint(session, filters.username.lower()), tuple(indexed))
        with self._lock:
            cached = self._entries.get(key)
        if cached is not None and cached[0] == seen:
            return cached[1]
        built = build_diagnosis(session, filters, size, date_from, date_to)
        with self._lock:
            if len(self._entries) >= self.MAX_ENTRIES:
                self._entries.pop(next(iter(self._entries)))
            self._entries[key] = (seen, built)
        return built


def with_practice(session: Session, username: str, today: date, diagnosis: Diagnosis) -> Diagnosis:
    since = today - timedelta(days=6)
    user = username.lower()

    def solved(column, value: str) -> int:
        return session.scalar(
            select(func.count())
            .select_from(PuzzleAttempt)
            .join(Puzzle, Puzzle.id == PuzzleAttempt.puzzle_id)
            .join(Game, Game.id == Puzzle.game_id)
            .where(
                Game.username == user, PuzzleAttempt.counted.is_(True), column == value,
                PuzzleAttempt.attempted_on.between(since, today),
            )
        )

    def played() -> int:
        filters = Filters(user, since, today)
        return session.scalar(select(func.count()).select_from(Game).where(*filters.conditions()))

    counters = {
        "hanging": lambda: solved(Puzzle.theme, "hanging"),
        "missed_fork": lambda: solved(Puzzle.theme, "fork"),
        "endgame": lambda: solved(Puzzle.phase, "endgame"),
        "low_time": played,
    }
    items = [
        item.model_copy(update={"practice": item.practice.model_copy(update={"done": counters[item.id]()})})
        if item.id in counters
        else item
        for item in diagnosis.items
    ]
    return diagnosis.model_copy(update={"items": items})
