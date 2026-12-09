"""Valida a resposta do LLM contra o resumo que foi enviado (etapa 6, anti-alucinação).

O modelo só devolve **ids do resumo**. O servidor confere cada dica e descarta (com o motivo) a que:
cita um id que não existe, pede uma ação que não existe, usa número ou lance que o resumo não contém.
As outras continuam. Os links (partida, lance, linha) são montados depois pelo servidor a partir do id
(`dicas.resolve_action`): o modelo não tem como inventar um.
"""

import json
import re
from dataclasses import dataclass

TITLE_MAX = 80
EXPLANATION_MAX = 600
MAX_SOURCES = 3
PRIORITIES = ("high", "medium", "low")
PRIORITY_ORDER = {name: number for number, name in enumerate(PRIORITIES)}

# Ação -> prefixos de id aceitos como `ref`.
ACTION_REFS = {
    "open_trail": ("trail.", "phase.", "theme."),
    "open_opening": ("opening.", "deviation."),
    "open_position": ("kp.",),
}

FREE_INTEGER_MAX = 3  # "3 erros", "primeiro": inteiros de 0 a 3 sempre passam
NUMBER_TOLERANCE = 0.05

# Lance em notação algébrica com peça ou roque. Lance de peão ("e4") se confunde com casa e fica de fora.
# Aceita as duas notações: inglesa (Nf3, Qh5#, O-O) e portuguesa (Cf3 = cavalo, Dh5# = dama, Tf1 = torre,
# R = rei, B = bispo nas duas), além do roque com zeros (0-0, 0-0-0).
SAN = re.compile(
    r"(?<![A-Za-z0-9])(?:O-O(?:-O)?|0-0(?:-0)?|[KQRBNCDT][a-h]?[1-8]?x?[a-h][1-8])(?:=[QRBNCDT])?[+#]?(?![A-Za-z0-9])"
)
# Peça portuguesa -> inglesa. O "R" é ambíguo (rei em português, torre em inglês): `san_forms` tenta as duas.
PT_PIECES = {"C": "N", "D": "Q", "T": "R", "R": "K"}
FEN = re.compile(r"(?:[1-8pnbrqkPNBRQK]+/){7}[1-8pnbrqkPNBRQK]+")
SQUARE = re.compile(r"(?<![A-Za-z0-9])[a-h][1-8](?![A-Za-z0-9])")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


@dataclass(frozen=True)
class Tip:
    title: str
    explanation: str
    priority: str
    source_keys: list[str]
    action: dict | None  # {"type", "ref"} já conferido, ou None


@dataclass(frozen=True)
class Discard:
    reason: str
    title: str  # o que o modelo escreveu (ou "" se nem título havia)


class InvalidResponse(Exception):
    """O texto não é um JSON utilizável com `tips`."""


MAX_JSON_CANDIDATES = 50  # '{' do texto que vale tentar (texto sem fim de chaves não vira varredura quadrática)


def extract_json(text: str) -> dict:
    """O primeiro objeto JSON do texto que tem a lista `tips` (tolera cercas ```json e frases antes ou depois).

    Uma chave solta antes do JSON ("use {chaves} assim: {...}") não derruba a resposta: tenta cada `{` em ordem.
    """
    decoder = json.JSONDecoder()
    position = text.find("{")
    if position < 0:
        raise InvalidResponse("sem objeto JSON")
    for _ in range(MAX_JSON_CANDIDATES):
        try:
            data, _end = decoder.raw_decode(text, position)
        except ValueError:
            data = None
        if isinstance(data, dict) and isinstance(data.get("tips"), list):
            return data
        position = text.find("{", position + 1)
        if position < 0:
            break
    raise InvalidResponse("sem um JSON com a lista 'tips'")


# --- o que o resumo contém ---


def summary_numbers(summary) -> set[float]:
    """Todo valor numérico do resumo, nas formas em que o texto pode citá-lo (arredondado e como porcentagem)."""
    found: set[float] = set()

    def walk(node):
        if isinstance(node, bool):
            return
        if isinstance(node, (int, float)):
            # abs: a dica diz "perdeu 0,6", não "-0,6". O sinal é lido do contexto, o módulo é o que o texto cita.
            for value in (node, node * 100, abs(node), abs(node * 100)):
                for digits in (0, 1, 2):
                    found.add(round(value, digits))
                found.add(round(value, 6))
        elif isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(summary)
    return found


def san_forms(token: str) -> set[str]:
    """O lance como o resumo (em inglês, sem + nem #) o escreveria: "Cf3+" -> {"Nf3"}, "0-0" -> {"O-O"}.

    O "R" é ambíguo (rei em português, torre em inglês), então "Rg1" vale como "Rg1" e como "Kg1".
    """
    token = token.rstrip("+#")
    if token.startswith("0-0"):
        return {token.replace("0", "O")}
    body, _, promotion = token.partition("=")
    suffix = "=" + PT_PIECES.get(promotion, promotion) if promotion else ""
    piece, rest = body[0], body[1:]
    forms = {piece}
    if piece in PT_PIECES:  # C->N, D->Q, T->R, R->K
        forms.add(PT_PIECES[piece])
    if piece == "R":  # também pode ser a torre inglesa, que já está em `forms`
        forms.add("R")
    return {form + rest + suffix for form in forms}


def summary_moves(summary) -> set[str]:
    """Lances (SAN, sem + ou #) que aparecem em qualquer texto do resumo."""
    found: set[str] = set()

    def walk(node):
        if isinstance(node, str):
            if SAN.fullmatch(node):
                found.add(node.rstrip("+#"))
        elif isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(summary)
    return found


def number_candidates(token: str) -> list[float]:
    """Interpretações de "1.200", "27,4", "27.4": o ponto pode ser milhar ou decimal."""
    if "," in token and "." in token:  # 1.234,5
        return [float(token.replace(".", "").replace(",", "."))]
    if "," in token:
        return [float(token.replace(",", "."))]
    if "." in token:
        candidates = [float(token)]
        if re.fullmatch(r"\d{1,3}(\.\d{3})+", token):
            candidates.append(float(token.replace(".", "")))
        return candidates
    return [float(token)]


def is_known_number(value: float, known: set[float]) -> bool:
    if value == int(value) and value <= FREE_INTEGER_MAX:
        return True
    if round(value, 6) in known:
        return True
    return any(abs(value - other) <= NUMBER_TOLERANCE for other in known)


def check_text(text: str, known_numbers: set[float], known_moves: set[str]) -> str | None:
    """Motivo do descarte se o texto cita lance, FEN ou número que o resumo não tem."""
    if FEN.search(text):
        return "move_not_in_summary"
    for match in SAN.finditer(text):
        if not san_forms(match.group()) & known_moves:
            return "move_not_in_summary"
    # Tira lances e casas antes de olhar números: o "7" de "Bxf7" não é uma estatística.
    cleaned = SQUARE.sub(" ", SAN.sub(" ", text))
    for token in NUMBER.findall(cleaned):
        if not any(is_known_number(value, known_numbers) for value in number_candidates(token)):
            return "number_not_in_summary"
    return None


# --- conferência das dicas ---


def check_tip(raw, ids: set[str], known_numbers: set[float], known_moves: set[str]) -> Tip | str:
    """Uma `Tip` válida ou o motivo (string) do descarte."""
    if not isinstance(raw, dict):
        return "malformed"
    title, explanation, priority = raw.get("title"), raw.get("explanation"), raw.get("priority")
    keys, action = raw.get("source_keys"), raw.get("action")
    if not (isinstance(title, str) and 1 <= len(title.strip()) <= TITLE_MAX):
        return "malformed"
    if not (isinstance(explanation, str) and 1 <= len(explanation.strip()) <= EXPLANATION_MAX):
        return "malformed"
    if priority not in PRIORITIES:
        return "malformed"
    if not (isinstance(keys, list) and 1 <= len(keys) <= MAX_SOURCES and all(isinstance(k, str) for k in keys)):
        return "malformed"
    if action is not None and not isinstance(action, dict):
        return "malformed"

    if any(key not in ids for key in keys):
        return "unknown_source"
    clean_action = None
    if action is not None:
        kind, ref = action.get("type"), action.get("ref")
        prefixes = ACTION_REFS.get(kind) if isinstance(kind, str) else None
        if prefixes is None or not isinstance(ref, str) or ref not in ids or not ref.startswith(prefixes):
            return "unknown_action"
        clean_action = {"type": kind, "ref": ref}  # qualquer outro campo (fen, uci...) é ignorado

    for text in (title, explanation):
        reason = check_text(text, known_numbers, known_moves)
        if reason:
            return reason
    return Tip(title.strip(), explanation.strip(), priority, list(dict.fromkeys(keys)), clean_action)


def validate_response(text: str, summary: dict, ids: set[str], max_tips: int) -> tuple[list[Tip], list[Discard]]:
    """As dicas aprovadas (já ordenadas e limitadas a `max_tips`) e as descartadas com o motivo.

    Levanta `InvalidResponse` se o texto nem é um JSON com `tips`.
    """
    data = extract_json(text)
    known_numbers, known_moves = summary_numbers(summary), summary_moves(summary)
    approved: list[Tip] = []
    discarded: list[Discard] = []
    for raw in data["tips"]:
        result = check_tip(raw, ids, known_numbers, known_moves)
        if isinstance(result, Tip):
            approved.append(result)
        else:
            title = raw.get("title") if isinstance(raw, dict) and isinstance(raw.get("title"), str) else ""
            discarded.append(Discard(result, title[:TITLE_MAX]))

    approved.sort(key=lambda tip: PRIORITY_ORDER[tip.priority])  # estável: mantém a ordem do modelo
    for extra in approved[max_tips:]:
        discarded.append(Discard("over_limit", extra.title))
    return approved[:max_tips], discarded
