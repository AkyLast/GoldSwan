import math

import chess
import pytest
from fastapi.testclient import TestClient

from app.services.classificador import Evaluation, win_chance
from app.services.robo import (
    CAREFUL_LEVEL, ENGINE_ELO_FROM, LEVELS, MAX_DEPTH, MAX_LEVEL, MIN_LEVEL, BotService, GameOver, IllegalGame,
    NotBotTurn, allows_mate, choose_move, humanized, replay_game, strength_of,
)
from app.services.stockfish import EngineCrashed, SearchLine
from tests.puzzle_support import build_app


class MotorEspiao:
    def __init__(self, ordem=None, falhas=0):
        self.buscas = []
        self.limitados = []
        self.fechado = False
        self.ordem = ordem
        self.falhas = falhas

    def search(self, board, depth, multipv, time_limit, stop, root_moves=None):
        self.buscas.append((depth, multipv, time_limit))
        if self.falhas:
            self.falhas -= 1
            raise EngineCrashed("caiu")
        legais = list(board.legal_moves)
        if self.ordem:
            legais.sort(key=lambda lance: self.ordem.index(lance.uci()) if lance.uci() in self.ordem else 99)
        return [SearchLine(Evaluation(cp=30 - 10 * posicao), [lance], depth) for posicao, lance in enumerate(legais[:multipv])]

    def play_limited(self, board, elo, time_limit):
        self.limitados.append((elo, time_limit))
        return next(iter(board.legal_moves))

    def close(self):
        self.fechado = True


class Dado:
    def __init__(self, sorteio=0.99, escolha=0):
        self.sorteio = sorteio
        self.escolha = escolha
        self.pesos = None
        self.candidatos = None

    def random(self):
        return self.sorteio

    def choices(self, candidatos, pesos):
        self.pesos, self.candidatos = pesos, candidatos
        return [candidatos[self.escolha]]


def linhas_de(tabuleiro, perdas):
    legais = list(tabuleiro.legal_moves)
    return [SearchLine(Evaluation(cp=-perda * 10), [legais[i]], 8) for i, perda in enumerate(perdas)]


@pytest.mark.parametrize("nivel,esperado", [(low, (depth, lines, temp, miss)) for low, depth, lines, temp, miss in LEVELS])
def test_forca_nos_pontos_de_controle_da_tabela(nivel, esperado):
    forca = strength_of(nivel)
    assert (forca.depth, forca.lines) == (esperado[0], esperado[1])
    assert forca.temperature == pytest.approx(esperado[2]) and forca.miss == pytest.approx(esperado[3])


def test_forca_interpola_linearmente_entre_pontos():
    meio = strength_of(600)
    assert (meio.depth, meio.lines) == (2, 7)
    assert meio.temperature == pytest.approx(22.0) and meio.miss == pytest.approx(0.4)


def test_forca_so_melhora_e_nunca_passa_do_ultimo_ponto():
    niveis = list(range(MIN_LEVEL, ENGINE_ELO_FROM))
    forcas = [strength_of(nivel) for nivel in niveis]
    assert all(a.depth <= b.depth and a.lines >= b.lines for a, b in zip(forcas, forcas[1:], strict=False))
    assert all(a.temperature >= b.temperature and a.miss >= b.miss for a, b in zip(forcas, forcas[1:], strict=False))
    ultimo = strength_of(LEVELS[-1][0])
    assert strength_of(2000) == strength_of(MAX_LEVEL) == ultimo


def test_nivel_alto_usa_o_limite_de_forca_do_motor_sem_buscar():
    for nivel in (ENGINE_ELO_FROM, 2000, MAX_LEVEL):
        motor = MotorEspiao()
        lance = choose_move(motor, chess.Board(), nivel, 1)
        assert lance in chess.Board().legal_moves
        assert motor.limitados == [(nivel, 0.5)] and motor.buscas == []


def test_nivel_max_busca_uma_linha_na_profundidade_maxima():
    motor = MotorEspiao(ordem=["d2d4"])
    lance = choose_move(motor, chess.Board(), "max", 5)
    assert lance.uci() == "d2d4" and motor.buscas == [(MAX_DEPTH, 1, 1.5)] and motor.limitados == []


def test_nivel_abaixo_de_1320_busca_com_a_profundidade_e_as_linhas_do_nivel():
    motor = MotorEspiao()
    choose_move(motor, chess.Board(), ENGINE_ELO_FROM - 1, 1)
    forca = strength_of(ENGINE_ELO_FROM - 1)
    assert motor.buscas == [(forca.depth, forca.lines, 1.5)] and motor.limitados == []


def test_semente_reproduz_o_lance_e_muda_com_o_numero_do_lance():
    tabuleiro = chess.Board()
    escolhas = {choose_move(MotorEspiao(), tabuleiro, 400, semente).uci() for semente in range(40)}
    assert len(escolhas) > 1
    for semente in (0, 1, 99):
        assert choose_move(MotorEspiao(), tabuleiro, 400, semente) == choose_move(MotorEspiao(), tabuleiro, 400, semente)


def test_sem_semente_o_sorteio_nao_e_fixo():
    tabuleiro = chess.Board()
    vistos = {choose_move(MotorEspiao(), tabuleiro, 400, None).uci() for _ in range(60)}
    assert len(vistos) > 1


def test_pesos_dos_candidatos_seguem_a_perda_de_chance_de_vitoria():
    tabuleiro = chess.Board()
    linhas = linhas_de(tabuleiro, [0, 5, 12])
    forca = strength_of(800)
    dado = Dado()
    humanized(tabuleiro, linhas, 800, forca, dado)
    melhor = win_chance(linhas[0].evaluation, "white")
    esperado = [math.exp(-max(0.0, melhor - win_chance(linha.evaluation, "white")) / forca.temperature) for linha in linhas]
    assert dado.pesos == pytest.approx(esperado) and dado.pesos[0] == 1.0
    assert dado.pesos[0] > dado.pesos[1] > dado.pesos[2]


def posicao_com_captura_e_quieto():
    tabuleiro = chess.Board("rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2")
    capturar = chess.Move.from_uci("e4d5")
    quieto = chess.Move.from_uci("g1f3")
    return tabuleiro, capturar, quieto


def test_descuido_tira_capturas_quando_o_sorteio_e_menor_que_a_chance_de_erro():
    tabuleiro, capturar, quieto = posicao_com_captura_e_quieto()
    linhas = [SearchLine(Evaluation(cp=50), [capturar], 5), SearchLine(Evaluation(cp=40), [quieto], 5)]
    forca = strength_of(400)
    descuidado = Dado(sorteio=0.0)
    humanized(tabuleiro, linhas, 400, forca, descuidado)
    assert [linha.pv[0] for linha in descuidado.candidatos] == [quieto]
    atento = Dado(sorteio=0.99)
    humanized(tabuleiro, linhas, 400, forca, atento)
    assert [linha.pv[0] for linha in atento.candidatos] == [capturar, quieto]


def test_se_todas_as_linhas_sao_capturas_o_filtro_nao_zera_os_candidatos():
    tabuleiro, capturar, _ = posicao_com_captura_e_quieto()
    linhas = [SearchLine(Evaluation(cp=50), [capturar], 5)]
    dado = Dado(sorteio=0.0)
    humanized(tabuleiro, linhas, 400, strength_of(400), dado)
    assert [linha.pv[0] for linha in dado.candidatos] == [capturar]


MATE_NO_FUNDO = "6k1/p4ppp/8/8/8/8/5PPP/3R2K1 b - - 0 1"


def test_permitir_mate_em_um_e_detectado():
    tabuleiro = chess.Board(MATE_NO_FUNDO)
    assert allows_mate(tabuleiro, chess.Move.from_uci("a7a6")) is True
    assert allows_mate(tabuleiro, chess.Move.from_uci("g7g6")) is False
    assert allows_mate(tabuleiro, chess.Move.from_uci("h7h6")) is False
    assert tabuleiro.fen() == MATE_NO_FUNDO


def linhas_do_mate():
    tabuleiro = chess.Board(MATE_NO_FUNDO)
    perigoso, seguro = chess.Move.from_uci("a7a6"), chess.Move.from_uci("g7g6")
    return tabuleiro, perigoso, seguro, [SearchLine(Evaluation(cp=0), [perigoso], 5), SearchLine(Evaluation(cp=-10), [seguro], 5)]


@pytest.mark.parametrize("nivel,sorteio,perigoso_fica", [(CAREFUL_LEVEL, 0.99, False), (CAREFUL_LEVEL + 500, 0.99, False), (400, 0.0, False), (400, 0.95, True)])
def test_lance_que_deixa_mate_em_um_so_fica_entre_os_candidatos_quando_o_robo_descuida(nivel, sorteio, perigoso_fica):
    tabuleiro, perigoso, seguro, linhas = linhas_do_mate()
    dado = Dado(sorteio=sorteio)
    humanized(tabuleiro, linhas, nivel, strength_of(min(nivel, 1319)), dado)
    escolhidos = [linha.pv[0] for linha in dado.candidatos]
    assert seguro in escolhidos and (perigoso in escolhidos) is perigoso_fica


def test_se_todo_lance_deixa_mate_o_filtro_mantem_os_candidatos():
    tabuleiro = chess.Board(MATE_NO_FUNDO)
    perigoso = chess.Move.from_uci("a7a6")
    dado = Dado()
    humanized(tabuleiro, [SearchLine(Evaluation(cp=0), [perigoso], 5)], CAREFUL_LEVEL, strength_of(1000), dado)
    assert [linha.pv[0] for linha in dado.candidatos] == [perigoso]


def test_motor_sem_linhas_e_falha_do_motor():
    class Mudo(MotorEspiao):
        def search(self, *args, **kwargs):
            return []

    with pytest.raises(EngineCrashed):
        choose_move(Mudo(), chess.Board(), 500, 1)
    with pytest.raises(EngineCrashed):
        choose_move(Mudo(), chess.Board(), "max", 1)


PROMOCAO = "8/4P3/8/8/8/8/k7/4K3 w - - 0 1"
ROQUE = "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1"
EN_PASSANT = "4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1"
AFOGADO = "7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"
SO_REIS = "8/8/8/8/8/8/k7/K7 w - - 0 1"
CINQUENTA = "4k3/8/8/8/8/8/8/R3K3 w - - 100 80"


@pytest.mark.parametrize(
    "fen,lances,cor",
    [
        (PROMOCAO, ["e7e8q"], "black"),
        (PROMOCAO, ["e7e8r"], "black"),
        (ROQUE, ["e1g1"], "black"),
        (ROQUE, ["e1c1", "e8g8"], "white"),
        (EN_PASSANT, ["e5d6"], "black"),
        (chess.STARTING_FEN, [], "white"),
    ],
)
def test_regras_especiais_sao_aceitas_na_repeticao(fen, lances, cor):
    tabuleiro = replay_game(chess.Board(fen), lances, cor)
    assert tabuleiro.turn == (cor == "white")


@pytest.mark.parametrize(
    "fen,lances",
    [
        (PROMOCAO, ["e7e8"]),
        (PROMOCAO, ["e7e8k"]),
        ("r3k2r/8/8/8/8/5q2/8/R3K2R w KQkq - 0 1", ["e1g1"]),
        (EN_PASSANT.replace("d6", "-"), ["e5d6"]),
        (chess.STARTING_FEN, ["E2E4"]),
        (chess.STARTING_FEN, ["e2e4", "e2e4"]),
        (chess.STARTING_FEN, ["e2e4e5"]),
        (chess.STARTING_FEN, [""]),
    ],
)
def test_lances_ilegais_ou_malformados_sao_recusados(fen, lances):
    with pytest.raises(IllegalGame):
        replay_game(chess.Board(fen), lances, "white")


@pytest.mark.parametrize("fen", [AFOGADO, SO_REIS, CINQUENTA])
def test_fim_de_jogo_por_afogamento_material_insuficiente_e_cinquenta_lances(fen):
    with pytest.raises(GameOver):
        replay_game(chess.Board(fen), [], "white" if chess.Board(fen).turn else "black")


def test_tres_repeticoes_encerram_mesmo_com_o_robo_na_vez():
    lances = ["g1f3", "g8f6", "f3g1", "f6g8"] * 2
    with pytest.raises(GameOver):
        replay_game(chess.Board(), lances, "white")
    ainda = replay_game(chess.Board(), lances[:4], "white")
    assert ainda.turn == chess.WHITE


def test_vez_errada_com_posicao_inicial_das_pretas():
    with pytest.raises(NotBotTurn):
        replay_game(chess.Board(EN_PASSANT), [], "black")
    assert replay_game(chess.Board("4k3/8/8/8/8/8/4P3/4K3 b - - 0 1"), [], "black").turn == chess.BLACK


def test_servico_cria_o_motor_uma_vez_e_o_reaproveita():
    criados = []

    def fabrica():
        motor = MotorEspiao()
        criados.append(motor)
        return motor

    servico = BotService(fabrica, idle_seconds=1000)
    try:
        primeiro, _ = servico.move(chess.Board(), 500, 1)
        segundo, _ = servico.move(chess.Board(), 500, 1)
    finally:
        servico.shutdown()
    assert len(criados) == 1 and primeiro == segundo and criados[0].fechado


def test_servico_reinicia_uma_vez_quando_o_motor_cai_e_desiste_na_segunda():
    criados = []

    def fabrica():
        motor = MotorEspiao(falhas=1 if not criados else 0)
        criados.append(motor)
        return motor

    servico = BotService(fabrica, idle_seconds=1000)
    try:
        lance, ms = servico.move(chess.Board(), 500, 1)
    finally:
        servico.shutdown()
    assert len(criados) == 2 and criados[0].fechado and lance in chess.Board().legal_moves and ms >= 0

    sempre = BotService(lambda: MotorEspiao(falhas=5), idle_seconds=1000)
    try:
        with pytest.raises(EngineCrashed):
            sempre.move(chess.Board(), 500, 1)
    finally:
        sempre.shutdown()


def test_servico_fecha_o_motor_parado_e_cria_outro_no_proximo_pedido():
    criados = []

    def fabrica():
        motor = MotorEspiao()
        criados.append(motor)
        return motor

    servico = BotService(fabrica, idle_seconds=1000)
    try:
        servico.move(chess.Board(), 500, 1)
        assert servico._timer is not None and servico._timer.daemon
        servico._close_idle()
        assert criados[0].fechado and servico._engine is None
        servico.move(chess.Board(), 500, 1)
    finally:
        servico.shutdown()
    assert len(criados) == 2


@pytest.fixture
def cliente(tmp_path):
    motor = MotorEspiao()
    app = build_app(tmp_path, bot_engine_factory=lambda: motor)
    with TestClient(app) as client:
        yield client, motor


def jogar(client, **mudancas):
    corpo = {"moves": [], "level": 800, "color": "white", "seed": 1} | mudancas
    return client.post("/api/bot/move", json=corpo)


@pytest.mark.parametrize("nivel,status", [(MIN_LEVEL - 1, 422), (MIN_LEVEL, 200), (ENGINE_ELO_FROM - 1, 200), (ENGINE_ELO_FROM, 200), (MAX_LEVEL, 200), (MAX_LEVEL + 1, 422), (0, 422), (-5, 422), ("max", 200)])
def test_limites_do_nivel_pela_rota(cliente, nivel, status):
    client, _ = cliente
    resposta = jogar(client, level=nivel)
    assert resposta.status_code == status, resposta.text
    if status == 422:
        assert resposta.json()["error"]["code"] == "bot_level_invalid"
    else:
        assert set(resposta.json()) == {"uci", "thinking_ms"} and resposta.json()["thinking_ms"] >= 0


@pytest.mark.parametrize("nivel", ["800", "MAX", "", None, 800.5, [800], True])
def test_nivel_que_nao_e_inteiro_nem_max_e_recusado(cliente, nivel):
    client, _ = cliente
    resposta = jogar(client, level=nivel)
    assert resposta.status_code == 422
    assert resposta.json()["error"]["code"] in {"bot_level_invalid", "invalid_parameter"}


def test_nivel_alto_pela_rota_chama_o_limite_de_forca_com_o_nivel_pedido(cliente):
    client, motor = cliente
    assert jogar(client, level=1850).status_code == 200
    assert motor.limitados == [(1850, 0.5)]


@pytest.mark.parametrize(
    "corpo,status,codigo",
    [
        ({"moves": ["e2e4"], "color": "white"}, 409, "not_bot_turn"),
        ({"moves": ["f2f3", "e7e5", "g2g4", "d8h4"], "color": "white"}, 409, "game_over"),
        ({"moves": ["e2e4"] * 2, "color": "black"}, 422, "invalid_position"),
        ({"moves": [], "start_fen": "8/8/8/8/8/8/8/8 w - - 0 1"}, 422, "invalid_position"),
        ({"moves": [], "start_fen": "x"}, 422, "invalid_position"),
        ({"moves": ["a1a1"]}, 422, "invalid_position"),
        ({"moves": ["e2e4e5"]}, 422, "invalid_parameter"),
        ({"moves": ["e2e4"] * 1001}, 422, "invalid_parameter"),
        ({"moves": [], "color": "azul"}, 422, "invalid_parameter"),
        ({"moves": [], "seed": "x"}, 422, "invalid_parameter"),
        ({"moves": None}, 422, "invalid_parameter"),
    ],
)
def test_erros_do_robo_pela_rota(cliente, corpo, status, codigo):
    client, motor = cliente
    resposta = jogar(client, **corpo)
    assert (resposta.status_code, resposta.json()["error"]["code"]) == (status, codigo)
    assert motor.buscas == [] and motor.limitados == []


def test_campos_a_mais_sao_ignorados_e_seed_e_opcional(cliente):
    client, _ = cliente
    corpo = {"moves": [], "level": 800, "color": "white", "clock": {"white": 10}}
    assert client.post("/api/bot/move", json=corpo).status_code == 200


def test_posicao_inicial_propria_e_lance_legal_do_robo(cliente):
    client, _ = cliente
    resposta = jogar(client, start_fen=PROMOCAO, color="white", level="max")
    assert chess.Move.from_uci(resposta.json()["uci"]) in chess.Board(PROMOCAO).legal_moves


def test_semente_so_reproduz_abaixo_de_1320_e_sem_semente_a_resposta_ainda_e_legal(cliente):
    client, _ = cliente
    primeiros = {jogar(client, level=500, seed=9).json()["uci"] for _ in range(5)}
    assert len(primeiros) == 1
    assert jogar(client, level=500, seed=None).status_code == 200
