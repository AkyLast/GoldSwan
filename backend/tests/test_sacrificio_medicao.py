import chess
import pytest

from app.services.analise import measure_sacrifice
from app.services.classes import ClassRules
from app.services.classificador import Evaluation, win_chance
from app.services.stockfish import LineResult

TWENTY_LEGAL_FEN = "4k3/8/8/8/8/8/PPPPPPPP/1N2K3 w - - 0 1"
ONE_LEGAL_FEN = "7k/8/8/8/8/8/3R2PP/r6K w - - 0 1"
KNIGHT = chess.Move.from_uci("b1c3")
OTHER = chess.Move.from_uci("a2a3")
THIRD = chess.Move.from_uci("g2g3")
RULES = ClassRules()
EVEN = Evaluation(cp=0)


class LineEngine:
    def __init__(self, lines):
        self.lines = lines
        self.calls = []

    def new_game(self):
        self.calls.append(("new_game",))

    def evaluate_lines_at(self, board, count, depth):
        self.calls.append(("lines_at", board.fen(), count, depth))
        return self.lines


def line(move, cp=0, depth=18, mate=None):
    return LineResult(Evaluation(cp=None if mate is not None else cp, mate=mate), [move], depth)


def measured(board_fen, move, lines, before=EVEN, after=EVEN, value=3, rules=RULES):
    engine = LineEngine(lines)
    result = measure_sacrifice(chess.Board(board_fen), move, value, before, after, engine, rules)
    return result, engine.calls


def test_o_lance_que_e_a_primeira_linha_nao_perde_nada_e_a_profundidade_e_a_alcancada():
    (loss, depth), calls = measured(TWENTY_LEGAL_FEN, KNIGHT, [line(KNIGHT, 30, 19), line(OTHER, 10, 18)])
    assert (loss, depth) == (0.0, 18)
    assert calls == [("new_game",), ("lines_at", TWENTY_LEGAL_FEN, 4, 18)]


def test_o_lance_na_segunda_linha_perde_a_diferenca_das_chances_de_quem_jogou():
    (loss, depth), _ = measured(TWENTY_LEGAL_FEN, KNIGHT, [line(OTHER, 100), line(KNIGHT, -50)])
    assert loss == pytest.approx(win_chance(Evaluation(cp=100), "white") - win_chance(Evaluation(cp=-50), "white"))
    assert depth == 18


def test_a_perda_das_pretas_usa_o_ponto_de_vista_delas():
    black = "4k3/pppppppp/1n6/8/8/8/8/4K3 b - - 0 1"
    move = chess.Move.from_uci("b6c4")
    lines = [line(chess.Move.from_uci("a7a6"), -100), line(move, 50)]
    (loss, _), _ = measured(black, move, lines)
    assert loss == pytest.approx(win_chance(Evaluation(cp=-100), "black") - win_chance(Evaluation(cp=50), "black"))


def test_lance_fora_das_quatro_linhas_tem_perda_nula_e_guarda_a_profundidade():
    (loss, depth), _ = measured(TWENTY_LEGAL_FEN, KNIGHT, [line(OTHER, 10, 18), line(THIRD, 5, 18)])
    assert loss is None and depth == 18


def test_a_profundidade_e_a_menor_entre_as_linhas_e_nula_sem_profundidade():
    (_, depth), _ = measured(TWENTY_LEGAL_FEN, KNIGHT, [line(KNIGHT, 0, 18), line(OTHER, 0, 16)])
    assert depth == 16
    (_, depth), _ = measured(TWENTY_LEGAL_FEN, KNIGHT, [line(KNIGHT, 0, None)])
    assert depth is None


def test_mate_na_primeira_linha_e_lance_que_nao_mata_perde_quase_tudo():
    (loss, _), _ = measured(TWENTY_LEGAL_FEN, KNIGHT, [line(OTHER, mate=3), line(KNIGHT, 0)])
    assert loss == pytest.approx(50.0)


def test_mate_em_ambas_as_linhas_nao_e_perda():
    (loss, _), _ = measured(TWENTY_LEGAL_FEN, KNIGHT, [line(OTHER, mate=2), line(KNIGHT, mate=4)])
    assert loss == 0.0


def test_linhas_vazias_deixam_o_lance_sem_medida():
    result, calls = measured(TWENTY_LEGAL_FEN, KNIGHT, [])
    assert result == (None, None) and len(calls) == 2


def candidate_calls(**overrides):
    options = dict(board_fen=TWENTY_LEGAL_FEN, move=KNIGHT, lines=[line(KNIGHT)])
    options.update(overrides)
    return measured(**options)[1]


@pytest.mark.parametrize(
    "overrides",
    [
        dict(before=Evaluation(cp=-1000)),
        dict(before=Evaluation(cp=700)),
        dict(after=Evaluation(cp=-100)),
        dict(value=1),
        dict(board_fen=ONE_LEGAL_FEN, move=chess.Move.from_uci("d2d1")),
        dict(move=chess.Move.from_uci("e1d1")),
        dict(rules=ClassRules(brilliant_min_sacrifice=4)),
    ],
    ids=["chance antes abaixo do piso", "chance antes acima do teto", "chance depois abaixo de 50", "valor abaixo do piso", "um lance legal", "lance de rei", "piso de entrega maior"],
)
def test_so_o_candidato_chega_ao_motor(overrides):
    assert candidate_calls(**overrides) == []


def test_a_busca_usa_a_profundidade_das_regras():
    calls = candidate_calls(rules=ClassRules(sacrifice_depth=14))
    assert calls[1] == ("lines_at", TWENTY_LEGAL_FEN, 4, 14)


def test_candidato_na_borda_das_chances_chega_ao_motor():
    assert len(candidate_calls(before=Evaluation(cp=-1)), ) == 2
    assert len(candidate_calls(after=Evaluation(cp=0))) == 2


def test_as_versoes_do_codigo_depois_da_medida_do_sacrificio():
    from app.services.analise import CURRENT_ANALYSIS_VERSION
    from app.services.chave_classes import CLASSES_CODE_VERSION

    assert CURRENT_ANALYSIS_VERSION == 3 and CLASSES_CODE_VERSION == 5
