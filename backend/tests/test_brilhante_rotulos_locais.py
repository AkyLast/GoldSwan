import pytest

from app.services.classes import ClassRules, MoveFacts, classify_move
from tests.rotulos_support import casos_de_rotulo

CASOS = casos_de_rotulo("casos_brilhante.json")

pytestmark = pytest.mark.skipif(CASOS is None, reason="sem GOLDFISH_ROTULOS_DIR com casos_brilhante.json")


def facts_of(caso):
    return MoveFacts(
        loss=caso["perda_guardada"], chance_before=caso["chance_antes_guardada"], chance_after=caso["chance_depois_guardada"],
        played_best=False, sacrifice_value=caso["movida"], legal_moves=caso["legais"], king_move=caso["rei"],
        sacrifice_loss=caso["perda_medida"], sacrifice_depth=caso["profundidade_medida"],
    )


def marked(rules=ClassRules()):
    return {caso["n"] for caso in CASOS if classify_move(facts_of(caso), rules) == "brilliant"}


def test_o_conjunto_marcado_e_exatamente_o_esperado():
    assert len(CASOS) == 61
    assert marked() == {caso["n"] for caso in CASOS if caso["esperado_marcado"]}
    assert len(marked()) == 10


def test_sete_dos_nove_positivos_sao_pegos_e_os_tres_falsos_conhecidos_aparecem():
    positives = {caso["n"] for caso in CASOS if caso["brilhante_chesscom"]}
    falsos = {caso["n"] for caso in CASOS if caso["falso_conhecido"]}
    assert len(positives) == 9 and len(falsos) == 3
    assert len(marked() & positives) == 7
    assert marked() - positives == falsos


def test_sem_medida_a_profundidade_18_nenhum_caso_e_marcado():
    shallow = ClassRules(sacrifice_depth=24)
    assert marked(shallow) == set()


def test_o_corte_de_tolerancia_move_so_os_casos_no_platô():
    assert marked(ClassRules(brilliant_max_loss=2.0)) < marked()
    assert marked(ClassRules(brilliant_max_loss=5.0)) >= marked()
