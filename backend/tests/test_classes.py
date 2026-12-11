"""Etapa 9: tabela numérica das nove classes, os cortes, a precedência, o filtro do `great` e a precisão."""

import chess
import pytest

from app.services.classes import (
    CLASS_ORDER,
    ClassRules,
    MoveFacts,
    classify_move,
    count_classes,
    game_accuracy,
    is_obvious_capture,
    move_accuracy,
    second_margin,
)
from app.services.classificador import Evaluation

RULES = ClassRules()


def facts(loss=0.0, before=50.0, after=50.0, best=True, margin=None, sacrifice=0, obvious=False, opponent=None):
    return MoveFacts(
        loss=loss, chance_before=before, chance_after=after, played_best=best, second_margin=margin,
        sacrifice_value=sacrifice, obvious_capture=obvious, opponent_loss=opponent,
    )


TABLE = [
    ("melhor lance simples", facts(), "best"),
    ("melhor lance sem 2º lance (forçado)", facts(margin=None), "best"),
    ("ótimo: margem 10", facts(margin=10.0), "great"),
    ("quase ótimo: margem 9,9", facts(margin=9.9), "best"),
    ("ótimo que é recaptura ou dama vira melhor", facts(margin=40.0, obvious=True), "best"),
    ("excelente 1,9", facts(loss=1.9, best=False), "excellent"),
    ("bom 2,0", facts(loss=2.0, best=False), "good"),
    ("bom 4,9", facts(loss=4.9, best=False), "good"),
    ("imprecisão 5,0", facts(loss=5.0, best=False), "inaccuracy"),
    ("imprecisão 9,9", facts(loss=9.9, best=False), "inaccuracy"),
    ("erro 10", facts(loss=10.0, best=False), "mistake"),
    ("erro 19,9", facts(loss=19.9, best=False), "mistake"),
    ("capivarada 20", facts(loss=20.0, best=False), "blunder"),
    ("oportunidade perdida: adversário perdeu 10 e eu estava com 50", facts(loss=12.0, before=50.0, best=False, opponent=10.0), "missed_opportunity"),
    ("oportunidade perdida com imprecisão", facts(loss=5.0, before=70.0, best=False, opponent=30.0), "missed_opportunity"),
    ("adversário perdeu 9,9: continua erro", facts(loss=12.0, before=60.0, best=False, opponent=9.9), "mistake"),
    ("eu estava com 49,9: continua erro", facts(loss=12.0, before=49.9, best=False, opponent=30.0), "mistake"),
    ("capivarada depois de erro do adversário continua capivarada", facts(loss=25.0, before=80.0, best=False, opponent=40.0), "blunder"),
    ("sem lance anterior não há oportunidade", facts(loss=12.0, before=80.0, best=False, opponent=None), "mistake"),
    ("brilhante", facts(sacrifice=3, before=50.0, after=60.0), "brilliant"),
    ("brilhante: chance antes 5", facts(sacrifice=3, before=5.0, after=60.0), "brilliant"),
    ("brilhante: chance antes 95", facts(sacrifice=3, before=95.0, after=96.0), "brilliant"),
    ("posição decidida 4,9 não é brilhante", facts(sacrifice=3, before=4.9, after=60.0), "best"),
    ("posição decidida 95,1 não é brilhante", facts(sacrifice=3, before=95.1, after=99.0), "best"),
    ("chance depois 50 ainda é brilhante", facts(sacrifice=3, before=50.0, after=50.0), "brilliant"),
    ("chance depois 49,9 não é brilhante", facts(sacrifice=3, before=50.0, after=49.9), "best"),
    ("troca de qualidade (valor 2) não é brilhante", facts(sacrifice=2, before=50.0, after=60.0, margin=40.0), "great"),
    ("sacrifício sem valor gravado", MoveFacts(0.0, 50.0, 60.0, True, None, None), "best"),
    ("brilhante sem ser o melhor lance (perda 1,9)", facts(loss=1.9, best=False, sacrifice=3, after=60.0), "brilliant"),
    ("sacrifício com perda 2,0 não é brilhante", facts(loss=2.0, best=False, sacrifice=3, after=60.0), "good"),
    ("brilhante vale mais que ótimo", facts(sacrifice=4, margin=50.0, after=60.0), "brilliant"),
    ("sacrifício que erra continua erro", facts(loss=15.0, best=False, sacrifice=9, after=60.0), "mistake"),
]


@pytest.mark.parametrize(("name", "case", "expected"), TABLE, ids=[row[0] for row in TABLE])
def test_tabela_de_classes(name, case, expected):
    assert classify_move(case, RULES) == expected


def test_a_ordem_das_classes_tem_as_nove():
    assert len(CLASS_ORDER) == 9 and len(set(CLASS_ORDER)) == 9


def test_cortes_trocados_mudam_a_classe_sem_reanalise():
    case = facts(margin=30.0)
    assert classify_move(case, ClassRules(great_margin=10.0)) == "great"
    assert classify_move(case, ClassRules(great_margin=50.0)) == "best"
    assert classify_move(facts(loss=3.0, best=False), ClassRules(excellent_loss=4.0)) == "excellent"
    assert classify_move(facts(sacrifice=2, after=60.0), ClassRules(brilliant_min_sacrifice=2)) == "brilliant"
    assert classify_move(facts(sacrifice=3, after=60.0), ClassRules(brilliant_min_sacrifice=4)) == "best"
    assert classify_move(facts(sacrifice=3, before=10.0, after=60.0), ClassRules(brilliant_band=20.0)) == "best"
    assert classify_move(facts(sacrifice=3, after=55.0), ClassRules(brilliant_min_after=60.0)) == "best"
    assert classify_move(facts(loss=12.0, best=False, opponent=15.0), ClassRules(missed_opponent_loss=20.0)) == "mistake"
    assert classify_move(facts(loss=12.0, before=55.0, best=False, opponent=15.0), ClassRules(missed_min_chance=60.0)) == "mistake"


def test_margem_do_segundo_lance_e_de_quem_jogou_e_nunca_negativa():
    before = Evaluation(cp=100)
    assert second_margin(before, Evaluation(cp=-100), "white") == pytest.approx(18.2, abs=0.1)
    assert second_margin(Evaluation(cp=-100), Evaluation(cp=100), "black") == pytest.approx(18.2, abs=0.1)
    assert second_margin(before, Evaluation(cp=300), "white") == 0.0
    assert second_margin(Evaluation(mate=2), Evaluation(cp=-50), "white") == pytest.approx(54.6, abs=0.1)
    assert second_margin(Evaluation(mate=2), Evaluation(mate=-3), "white") == 100.0


def obvious(fen, uci, previous=None):
    board = chess.Board(fen)
    return is_obvious_capture(board, chess.Move.from_uci(uci), chess.parse_square(previous) if previous else None)


def test_jogada_obvia_recaptura_ou_captura_de_dama_e_torre():
    assert obvious("rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2", "e4d5") is False
    assert obvious("rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2", "e4d5", "d5") is True
    assert obvious("3qk3/8/8/8/8/8/8/3QK3 w - - 0 1", "d1d8") is True
    assert obvious("r3k3/8/8/8/8/8/8/R3K3 w - - 0 1", "a1a8") is True
    assert obvious("4k3/8/8/8/8/8/8/4K3 w - - 0 1", "e1e2") is False
    assert obvious("rnbqkb1r/pppp1ppp/5n2/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 3", "f3e5") is False


def test_en_passant_e_captura_de_peao():
    assert obvious("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1", "e5d6") is False


def test_precisao_de_um_lance():
    assert move_accuracy(0) == 100.0
    assert move_accuracy(2) == pytest.approx(91.4, abs=0.05)
    assert move_accuracy(5) == pytest.approx(79.8, abs=0.05)
    assert move_accuracy(10) == pytest.approx(63.6, abs=0.05)
    assert move_accuracy(20) == pytest.approx(40.0, abs=0.05)
    assert move_accuracy(50) == pytest.approx(8.5, abs=0.05)
    assert move_accuracy(100) == 0.0


def test_precisao_do_jogador_e_media_simples_com_uma_casa():
    assert game_accuracy([0.0, 0.0]) == 100.0
    assert game_accuracy([0.0, 20.0]) == 70.0
    assert game_accuracy([100.0]) == 0.0
    assert game_accuracy([]) is None


def test_contagem_tem_sempre_as_nove_chaves():
    counts = count_classes(["best", "best", "blunder"])
    assert list(counts) == list(CLASS_ORDER)
    assert counts["best"] == 2 and counts["blunder"] == 1 and sum(counts.values()) == 3
    assert sum(count_classes([]).values()) == 0
