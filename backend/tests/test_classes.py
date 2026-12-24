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
    is_sacrifice,
    move_accuracy,
    sacrifice_allowed,
    second_margin,
)
from app.services.classificador import Evaluation

RULES = ClassRules()


def facts(
    loss=0.0, before=50.0, after=50.0, best=True, margin=None, sacrifice=0, obvious=False, opponent=None,
    legal=None, king=False, sloss=None, sdepth=None,
):
    return MoveFacts(
        loss=loss, chance_before=before, chance_after=after, played_best=best, second_margin=margin,
        sacrifice_value=sacrifice, obvious_capture=obvious, opponent_loss=opponent, legal_moves=legal, king_move=king,
        sacrifice_loss=sloss, sacrifice_depth=sdepth,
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
    ("capivarada depois de erro do adversário vira oportunidade perdida", facts(loss=25.0, before=80.0, best=False, opponent=40.0), "missed_opportunity"),
    ("capivarada depois de erro do adversário, mas com chance antes 49,9, continua capivarada", facts(loss=25.0, before=49.9, best=False, opponent=40.0), "blunder"),
    ("capivarada depois de lance do adversário que perdeu 9,9 continua capivarada", facts(loss=25.0, before=80.0, best=False, opponent=9.9), "blunder"),
    ("capivarada sem lance anterior continua capivarada", facts(loss=25.0, before=80.0, best=False, opponent=None), "blunder"),
    ("sem lance anterior não há oportunidade", facts(loss=12.0, before=80.0, best=False, opponent=None), "mistake"),
    ("sacrifício sem valor gravado", MoveFacts(0.0, 50.0, 60.0, True, None, None), "best"),
    ("sacrifício sem medida não é brilhante", facts(sacrifice=3, before=50.0, after=60.0), "best"),
    ("sacrifício que erra continua erro", facts(loss=15.0, best=False, sacrifice=9, after=60.0), "mistake"),
]


@pytest.mark.parametrize(("name", "case", "expected"), TABLE, ids=[row[0] for row in TABLE])
def test_tabela_de_classes(name, case, expected):
    assert classify_move(case, RULES) == expected


MEASURED = dict(sacrifice=2, before=50.0, after=60.0, sloss=1.0, sdepth=18)

BRILLIANT_TABLE = [
    ("sacrifício medido e aprovado", facts(**MEASURED), "brilliant"),
    ("entrega 1 não chega ao piso", facts(**{**MEASURED, "sacrifice": 1}), "best"),
    ("entrega 2 chega ao piso", facts(**{**MEASURED, "sacrifice": 2}), "brilliant"),
    ("perda medida 2,9 passa", facts(**{**MEASURED, "sloss": 2.9}), "brilliant"),
    ("perda medida 3,0 não passa", facts(**{**MEASURED, "sloss": 3.0}), "best"),
    ("perda medida 3,1 não passa", facts(**{**MEASURED, "sloss": 3.1}), "best"),
    ("fora das 4 linhas (perda nula, medido) não é brilhante", facts(**{**MEASURED, "sloss": None}), "best"),
    ("não medido (sem profundidade) não é brilhante", facts(**{**MEASURED, "sloss": None, "sdepth": None}), "best"),
    ("perda medida com profundidade 17 não vale", facts(**{**MEASURED, "sdepth": 17}), "best"),
    ("profundidade 18 vale", facts(**{**MEASURED, "sdepth": 18}), "brilliant"),
    ("profundidade 24 vale", facts(**{**MEASURED, "sdepth": 24}), "brilliant"),
    ("chance antes 4,9 não é brilhante", facts(**{**MEASURED, "before": 4.9}), "best"),
    ("chance antes 5,0 é brilhante", facts(**{**MEASURED, "before": 5.0}), "brilliant"),
    ("chance antes 90,0 é brilhante", facts(**{**MEASURED, "before": 90.0, "after": 95.0}), "brilliant"),
    ("chance antes 90,1 já está ganho", facts(**{**MEASURED, "before": 90.1, "after": 95.0}), "best"),
    ("chance depois 49,9 não é brilhante", facts(**{**MEASURED, "after": 49.9}), "best"),
    ("chance depois 50,0 é brilhante", facts(**{**MEASURED, "after": 50.0}), "brilliant"),
    ("chance depois 50,1 é brilhante", facts(**{**MEASURED, "after": 50.1}), "brilliant"),
    ("um só lance legal não é brilhante", facts(legal=1, **MEASURED), "best"),
    ("dois lances legais é brilhante", facts(legal=2, **MEASURED), "brilliant"),
    ("legais desconhecidos (None) não tira nada", facts(legal=None, **MEASURED), "brilliant"),
    ("lance de rei não é brilhante", facts(king=True, legal=20, **MEASURED), "best"),
    ("lance de rei e 2º lance 40 pontos pior vira ótimo", facts(king=True, margin=40.0, **MEASURED), "great"),
    ("lance único com margem alta e 2 legais pode ser brilhante", facts(legal=2, margin=50.0, **MEASURED), "brilliant"),
    ("brilhante vale mais que ótimo", facts(margin=50.0, **MEASURED), "brilliant"),
    ("perda guardada 8,6 e medida 1,7: brilhante (a guardada não vale)", facts(**{**MEASURED, "loss": 8.6, "best": False, "sloss": 1.7}), "brilliant"),
    ("perda guardada 25 e medida 1: brilhante (sem guarda)", facts(**{**MEASURED, "loss": 25.0, "best": False, "sloss": 1.0}), "brilliant"),
    ("brilhante vale mais que oportunidade perdida", facts(**{**MEASURED, "loss": 15.0, "best": False, "before": 70.0, "opponent": 30.0}), "brilliant"),
    ("perda guardada 0 mas medida 3,5 não é brilhante", facts(**{**MEASURED, "sloss": 3.5}), "best"),
    ("perda guardada 15 e perda medida fora do corte continua erro", facts(**{**MEASURED, "loss": 15.0, "best": False, "sloss": 4.0}), "mistake"),
]


@pytest.mark.parametrize(("name", "case", "expected"), BRILLIANT_TABLE, ids=[row[0] for row in BRILLIANT_TABLE])
def test_tabela_do_brilhante_medido(name, case, expected):
    assert classify_move(case, RULES) == expected


def test_os_cortes_do_brilhante_se_ajustam_sem_reanalise():
    forced = facts(legal=1, **MEASURED)
    assert classify_move(forced, ClassRules(brilliant_min_legal=1)) == "brilliant"
    assert classify_move(forced, ClassRules(brilliant_min_legal=2)) == "best"
    ahead = facts(**{**MEASURED, "before": 90.0, "after": 95.0})
    assert classify_move(ahead, ClassRules(brilliant_max_before=85.0)) == "best"
    assert classify_move(ahead, ClassRules(brilliant_max_before=90.0)) == "brilliant"
    assert classify_move(facts(**{**MEASURED, "sloss": 2.5}), ClassRules(brilliant_max_loss=2.0)) == "best"
    assert classify_move(facts(**{**MEASURED, "sloss": 2.5}), ClassRules(brilliant_max_loss=3.0)) == "brilliant"
    assert classify_move(facts(**MEASURED), ClassRules(sacrifice_depth=20)) == "best"
    assert classify_move(facts(**{**MEASURED, "sdepth": 12}), ClassRules(sacrifice_depth=12)) == "brilliant"
    assert classify_move(facts(**{**MEASURED, "sacrifice": 3}), ClassRules(brilliant_min_sacrifice=4)) == "best"
    assert classify_move(facts(**{**MEASURED, "sacrifice": 4}), ClassRules(brilliant_min_sacrifice=4)) == "brilliant"
    assert classify_move(facts(**{**MEASURED, "before": 10.0}), ClassRules(brilliant_band=20.0)) == "best"
    assert classify_move(facts(**{**MEASURED, "after": 55.0}), ClassRules(brilliant_min_after=60.0)) == "best"


SACRIFICE_TABLE = [
    ("sem valor gravado", facts(sacrifice=None), None),
    ("valor 1 não é sacrifício", facts(**{**MEASURED, "sacrifice": 1}), False),
    ("valor 2 medido e aprovado", facts(**MEASURED), True),
    ("valor 5 medido com perda 2,9", facts(**{**MEASURED, "sacrifice": 5, "sloss": 2.9}), True),
    ("valor 5 medido com perda 3,0 não é aprovado", facts(**{**MEASURED, "sacrifice": 5, "sloss": 3.0}), False),
    ("valor 5 fora das 4 linhas", facts(**{**MEASURED, "sacrifice": 5, "sloss": None}), False),
    ("valor 5 sem medida", facts(sacrifice=5), None),
    ("valor 5 com profundidade menor que a pedida", facts(**{**MEASURED, "sacrifice": 5, "sdepth": 17}), None),
    ("um só lance legal", facts(legal=1, **MEASURED), False),
    ("um só lance legal sem medida", facts(sacrifice=5, legal=1), False),
    ("dois lances legais", facts(legal=2, **MEASURED), True),
    ("legais desconhecidos", facts(legal=None, **MEASURED), True),
    ("lance de rei", facts(king=True, legal=20, **MEASURED), False),
    ("chance antes 90,0", facts(**{**MEASURED, "before": 90.0}), True),
    ("chance antes 90,1", facts(**{**MEASURED, "before": 90.1}), False),
    ("chance antes 4 (abaixo do piso do brilhante) continua sacrifício", facts(**{**MEASURED, "before": 4.0}), True),
    ("chance depois 10 continua sacrifício", facts(**{**MEASURED, "after": 10.0}), True),
]


@pytest.mark.parametrize(("name", "case", "expected"), SACRIFICE_TABLE, ids=[row[0] for row in SACRIFICE_TABLE])
def test_tabela_de_is_sacrifice(name, case, expected):
    assert is_sacrifice(case, RULES) is expected


def test_sacrifice_allowed_so_olha_lance_forcado_rei_e_teto():
    assert sacrifice_allowed(facts(), RULES) is True
    assert sacrifice_allowed(facts(legal=1), RULES) is False
    assert sacrifice_allowed(facts(king=True), RULES) is False
    assert sacrifice_allowed(facts(before=90.0), RULES) is True
    assert sacrifice_allowed(facts(before=90.1), RULES) is False
    assert sacrifice_allowed(facts(sacrifice=None, legal=1), RULES) is False


def test_a_ordem_das_classes_tem_as_nove():
    assert len(CLASS_ORDER) == 9 and len(set(CLASS_ORDER)) == 9


def test_cortes_trocados_mudam_a_classe_sem_reanalise():
    case = facts(margin=30.0)
    assert classify_move(case, ClassRules(great_margin=10.0)) == "great"
    assert classify_move(case, ClassRules(great_margin=50.0)) == "best"
    assert classify_move(facts(loss=3.0, best=False), ClassRules(excellent_loss=4.0)) == "excellent"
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


CL1B_LOSSES = (4.9, 5.0, 19.9, 20.0, 20.1)
CL1B_OPPONENT = (None, 9.9, 10.0, 40.0)
CL1B_BEFORE = (49.9, 50.0, 80.0)


def before_the_missed_opportunity_came_first(case, rules):
    if case.loss >= 20.0:
        return "blunder"
    if case.loss >= 5.0:
        gave = case.opponent_loss is not None and case.opponent_loss >= rules.missed_opponent_loss
        if gave and case.chance_before >= rules.missed_min_chance:
            return "missed_opportunity"
        return "mistake" if case.loss >= 10.0 else "inaccuracy"
    return "good"


@pytest.mark.parametrize("loss", CL1B_LOSSES)
@pytest.mark.parametrize("opponent", CL1B_OPPONENT)
@pytest.mark.parametrize("before", CL1B_BEFORE)
def test_so_a_capivarada_depois_de_erro_do_adversario_muda_para_oportunidade_perdida(loss, opponent, before):
    case = facts(loss=loss, before=before, best=False, opponent=opponent)
    old = before_the_missed_opportunity_came_first(case, RULES)
    now = classify_move(case, RULES)
    if loss >= 20.0 and opponent is not None and opponent >= 10.0 and before >= 50.0:
        assert (old, now) == ("blunder", "missed_opportunity")
    else:
        assert now == old


MISSED_AFTER_BLUNDER = [
    ("capivarada depois de erro do rival com chance folgada vira oportunidade perdida", facts(loss=27.0, before=63.0, best=False, opponent=18.0), "missed_opportunity"),
    ("capivarada enorme depois de erro do rival vira oportunidade perdida", facts(loss=35.5, before=58.0, best=False, opponent=13.0), "missed_opportunity"),
    ("perda de erro com chance antes abaixo de 50 fica erro", facts(loss=16.0, before=41.0, best=False, opponent=24.0), "mistake"),
    ("perda de imprecisão com chance antes abaixo de 50 fica imprecisão", facts(loss=8.0, before=33.0, best=False, opponent=19.0), "inaccuracy"),
    ("mate escapado com rival que quase não perdeu continua erro", facts(loss=12.0, before=100.0, best=False, opponent=1.5), "mistake"),
]


@pytest.mark.parametrize(("name", "case", "expected"), MISSED_AFTER_BLUNDER, ids=[row[0] for row in MISSED_AFTER_BLUNDER])
def test_casos_sinteticos_da_oportunidade_perdida_antes_da_capivarada(name, case, expected):
    assert classify_move(case, RULES) == expected


def test_o_minimo_de_chance_e_o_corte_de_5_valem_na_hora():
    case = facts(loss=15.0, before=47.0, best=False, opponent=14.0)
    assert classify_move(case, RULES) == "mistake"
    assert classify_move(case, ClassRules(missed_min_chance=45.0)) == "missed_opportunity"
    assert classify_move(facts(loss=4.9, before=80.0, best=False, opponent=40.0), RULES) == "good"
    assert classify_move(facts(loss=5.0, before=80.0, best=False, opponent=40.0), RULES) == "missed_opportunity"
