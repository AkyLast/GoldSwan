import pytest

from app.services.classes import ClassRules, MoveFacts, classify_move
from tests.rotulos_support import casos_de_rotulo

CASOS = casos_de_rotulo("casos_erro.json")
NAMES = {
    "missed_opportunity": "missed_opportunity", "blunder": "blunder", "mistake": "mistake", "inaccuracy": "inaccuracy",
}
DISAGREEMENTS_AT_50 = {10, 17, 31, 36, 48, 53, 57, 60}
DISAGREEMENTS_AT_45 = DISAGREEMENTS_AT_50 - {48, 57}

pytestmark = pytest.mark.skipif(CASOS is None, reason="sem GOLDFISH_ROTULOS_DIR com casos_erro.json")


def classes_do_app(rules):
    out = {}
    for caso in CASOS:
        facts = MoveFacts(
            loss=caso["loss"], chance_before=caso["chance_before"], chance_after=50.0, played_best=caso["played_best"],
            opponent_loss=caso["opponent_loss"],
        )
        out[caso["n"]] = classify_move(facts, rules)
    return out


def desacordos(rules):
    app = classes_do_app(rules)
    return {caso["n"] for caso in CASOS if app[caso["n"]] != NAMES[caso["chesscom"]]}


def test_vinte_e_dois_lances_de_erro_dao_catorze_de_acordo_no_padrao():
    assert len(CASOS) == 22
    assert desacordos(ClassRules()) == DISAGREEMENTS_AT_50
    assert len(CASOS) - len(desacordos(ClassRules())) == 14


def test_com_minimo_45_dois_a_mais_concordam():
    assert desacordos(ClassRules(missed_min_chance=45.0)) == DISAGREEMENTS_AT_45
    assert len(CASOS) - len(desacordos(ClassRules(missed_min_chance=45.0))) == 16
