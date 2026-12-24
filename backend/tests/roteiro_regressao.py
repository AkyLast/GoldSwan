import ast
import json
import re
from pathlib import Path

PARTIDAS = 40
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "regressao_main.json"
HOJE = "2026-12-09"

LEITURAS = [
    ("resumo", "/api/stats/summary", {}),
    ("resumo-rapid", "/api/stats/summary", {"time_class": "rapid"}),
    ("resumo-periodo", "/api/stats/summary", {"from": "2026-07-01", "to": "2026-09-01"}),
    ("aberturas", "/api/stats/openings", {}),
    ("aberturas-variacao", "/api/stats/openings", {"group_by": "variation", "color": "white", "min_games": 2}),
    ("erros", "/api/stats/errors", {}),
    ("erros-pretas", "/api/stats/errors", {"color": "black"}),
    ("piores", "/api/stats/worst-moves", {"limit": 5}),
    ("partidas", "/api/games", {}),
    ("partidas-pagina", "/api/games", {"limit": 7, "offset": 10}),
    ("partidas-filtradas", "/api/games", {"result": "win", "time_class": "blitz"}),
    ("partidas-oponente", "/api/games", {"opponent": "adv3"}),
    ("partida", "/api/games/7", {}),
    ("partida-outra", "/api/games/22", {}),
    ("indice", "/api/openings/index", {}),
    ("ranking-brancas", "/api/openings/ranking", {"color": "white"}),
    ("ranking-pretas", "/api/openings/ranking", {"color": "black", "min_games": 2}),
    ("posicao", "/api/openings/position", {"color": "white", "line": "e2e4"}),
    ("posicao-partidas", "/api/openings/position/games", {"color": "white", "line": "e2e4"}),
    ("repertorio", "/api/repertoire", {"color": "white"}),
    ("desvios", "/api/repertoire/deviations", {"color": "white"}),
    ("puzzles", "/api/puzzles", {"today": HOJE}),
    ("puzzles-fase", "/api/puzzles", {"today": HOJE, "phase": "middlegame", "sort": "recent"}),
    ("puzzle", "/api/puzzles/3", {"today": HOJE}),
    ("fila", "/api/training/queue", {"today": HOJE}),
    ("mapa", "/api/training/map", {"today": HOJE}),
    ("treino", "/api/training/stats", {"today": HOJE, "days": 30}),
    ("resumo-de-dicas", "/api/tips/summary", {}),
    ("estado-das-dicas", "/api/tips/status", {}),
    ("estado-da-analise", "/api/analysis", {}),
    ("estado-da-sincronizacao", "/api/sync", {}),
]

TENTATIVAS = [
    (1, {"move": "g7g6", "today": HOJE}),
    (2, {"move": "a7a6", "today": HOJE}),
    (3, {"give_up": True, "today": HOJE}),
    (1, {"move": "g7g6", "today": HOJE}),
]

DEPOIS = [
    ("fila-depois", "/api/training/queue", {"today": HOJE}),
    ("mapa-depois", "/api/training/map", {"today": HOJE}),
    ("treino-depois", "/api/training/stats", {"today": HOJE, "days": 30}),
    ("puzzles-depois", "/api/puzzles", {"today": HOJE}),
]


def ler(client, itens):
    saidas = {}
    for nome, caminho, parametros in itens:
        resposta = client.get(caminho, params=parametros)
        saidas[nome] = {"status": resposta.status_code, "corpo": resposta.json()}
    return saidas


def executar(client):
    saidas = ler(client, LEITURAS)
    for puzzle, corpo in TENTATIVAS:
        resposta = client.post(f"/api/puzzles/{puzzle}/attempts", json=corpo)
        saidas[f"tentativa-{puzzle}-{len(saidas)}"] = {"status": resposta.status_code, "corpo": resposta.json()}
    saidas.update(ler(client, DEPOIS))
    return saidas


def ausencias(esperado, obtido, caminho=""):
    if isinstance(esperado, dict):
        if not isinstance(obtido, dict):
            return [f"{caminho}: era objeto e agora é {type(obtido).__name__}"]
        achados = []
        for chave, valor in esperado.items():
            if chave not in obtido:
                achados.append(f"{caminho}.{chave}: sumiu")
            else:
                achados += ausencias(valor, obtido[chave], f"{caminho}.{chave}")
        return achados
    if isinstance(esperado, list):
        if not isinstance(obtido, list) or len(obtido) != len(esperado):
            return [f"{caminho}: lista de tamanho diferente ({len(esperado)} antes)"]
        achados = []
        for indice, (a, b) in enumerate(zip(esperado, obtido, strict=True)):
            achados += ausencias(a, b, f"{caminho}[{indice}]")
        return achados
    if esperado != obtido:
        return [f"{caminho}: era {esperado!r} e agora é {obtido!r}"]
    return []


MUDANCAS_DECLARADAS = (
    (r"\.class_rules\.brilliant_min_sacrifice", "igual", (3, 2), "etapa 5: o piso de entrega do Brilhante passa de 3 para 2"),
    (
        r"\.(games\[\d+\]|game)\.classes\.(user|opponent)\.blunder|\.review\.counts\.(user|opponent)\.blunder",
        "menor", None, "etapa 3: a capivarada que cumpre a regra da oportunidade perdida deixa de contar como capivarada",
    ),
    (
        r"\.(games\[\d+\]|game)\.classes\.(user|opponent)\.missed_opportunity|\.review\.counts\.(user|opponent)\.missed_opportunity",
        "maior", None, "etapa 3: a oportunidade perdida é decidida antes da capivarada",
    ),
    (
        r"\.moves\[\d+\]\.move_class", "igual", ("blunder", "missed_opportunity"),
        "etapa 3: o lance de capivarada que cumpre a regra vira oportunidade perdida",
    ),
)

PADRAO_ACHADO = re.compile(r"(?P<caminho>[^:]+): era (?P<antes>.+) e agora é (?P<depois>.+)")


def declarada(achado):
    achou = PADRAO_ACHADO.fullmatch(achado)
    if achou is None:
        return False
    try:
        antes, depois = ast.literal_eval(achou["antes"]), ast.literal_eval(achou["depois"])
    except (ValueError, SyntaxError):
        return False
    for caminho, regra, par, _ in MUDANCAS_DECLARADAS:
        if re.fullmatch(caminho, achou["caminho"]):
            if regra == "igual" and (antes, depois) == par:
                return True
            if regra == "menor" and depois < antes:
                return True
            if regra == "maior" and depois > antes:
                return True
    return False


def nao_declaradas(achados):
    return [achado for achado in achados if not declarada(achado)]


def sem_versao_do_motor(corpo):
    if isinstance(corpo, list):
        return [sem_versao_do_motor(item) for item in corpo]
    if not isinstance(corpo, dict):
        return corpo
    copia = {chave: sem_versao_do_motor(valor) for chave, valor in corpo.items()}
    motor = copia.get("engine")
    if isinstance(motor, dict) and str(motor.get("version", "")).startswith("Stockfish "):
        copia["engine"] = {**motor, "version": "Stockfish"}
    return copia


def carregar():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))
