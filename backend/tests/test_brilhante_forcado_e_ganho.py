import dataclasses
import itertools

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.db.models import Game
from app.services import chave_classes
from app.services.chave_classes import rules_key
from app.services.classes import ClassRules, MoveFacts, classify_move, sacrifice_allowed
from tests.conftest import make_pgn
from tests.puzzle_support import build_app, seed_game
from tests.test_completar import FORCED_FEN
from tests.test_contagem_classes import listing, settle, stored

ONE_LEGAL_NOT_KING_FEN = "7k/8/8/8/8/8/3R2PP/r6K w - - 0 1"
TWENTY_LEGAL_FEN = "4k3/8/8/8/8/8/PPPPPPPP/1N2K3 w - - 0 1"
GIVEN = {1: {"sacrifice_value": 5, "eval_second_cp": -400, "sacrifice_loss": 1.0, "sacrifice_depth": 18}}


def detail_of(app, game_id):
    with TestClient(app) as client:
        return client.get(f"/api/games/{game_id}").json()


def sacrifice_game(tmp_path, fen, san, evals=None, **overrides):
    app = build_app(tmp_path)
    game_id = seed_game(app, ["e2e4"], analysis_version=2, extras=GIVEN, evals=evals, **overrides)
    with app.state.session_factory.begin() as session:
        session.get(Game, game_id).pgn = make_pgn(fen=fen, moves=f"1. {san} *", result="*")
    return app, game_id


def first_move(app, game_id):
    return detail_of(app, game_id)["moves"][0]


def test_com_tabuleiro_de_vinte_lances_a_peca_entregue_e_brilhante_e_sacrificio(tmp_path):
    app, game_id = sacrifice_game(tmp_path, TWENTY_LEGAL_FEN, "Nc3")
    move = first_move(app, game_id)
    assert move["move_class"] == "brilliant" and move["is_sacrifice"] is True and move["sacrifice_value"] == 5


def test_lance_com_um_so_lance_legal_nao_e_brilhante_nem_sacrificio(tmp_path):
    app, game_id = sacrifice_game(tmp_path, ONE_LEGAL_NOT_KING_FEN, "Rd1")
    move = first_move(app, game_id)
    assert move["sacrifice_value"] == 5
    assert move["move_class"] != "brilliant" and move["is_sacrifice"] is False


def test_lance_de_rei_em_posicao_forcada_nao_e_brilhante_nem_sacrificio(tmp_path):
    app, game_id = sacrifice_game(tmp_path, FORCED_FEN, "Kb2")
    move = first_move(app, game_id)
    assert move["sacrifice_value"] == 5
    assert move["move_class"] != "brilliant" and move["is_sacrifice"] is False


def test_lance_de_rei_em_posicao_de_vinte_lances_nao_e_brilhante_nem_sacrificio(tmp_path):
    app, game_id = sacrifice_game(tmp_path, TWENTY_LEGAL_FEN, "Kd1")
    move = first_move(app, game_id)
    assert move["sacrifice_value"] == 5
    assert move["move_class"] != "brilliant" and move["is_sacrifice"] is False


def test_o_corte_de_lances_legais_vale_na_hora(tmp_path):
    app, game_id = sacrifice_game(tmp_path, ONE_LEGAL_NOT_KING_FEN, "Rd1")
    app.state.settings = dataclasses.replace(app.state.settings, class_rules=ClassRules(brilliant_min_legal=1))
    move = first_move(app, game_id)
    assert move["move_class"] == "brilliant" and move["is_sacrifice"] is True


def test_lance_de_rei_continua_fora_mesmo_com_o_corte_de_legais_no_minimo(tmp_path):
    app, game_id = sacrifice_game(tmp_path, TWENTY_LEGAL_FEN, "Kd1")
    app.state.settings = dataclasses.replace(app.state.settings, class_rules=ClassRules(brilliant_min_legal=1))
    move = first_move(app, game_id)
    assert move["move_class"] != "brilliant" and move["is_sacrifice"] is False


def test_o_teto_de_ja_ganho_decide_pela_chance_antes_e_vale_na_hora(tmp_path):
    app, game_id = sacrifice_game(tmp_path, TWENTY_LEGAL_FEN, "Nc3", evals={1: (590, 590)})
    move = first_move(app, game_id)
    assert move["win_chance_before"] == 89.8
    assert move["move_class"] == "brilliant" and move["is_sacrifice"] is True
    app2, game_id2 = sacrifice_game(tmp_path / "ganho", TWENTY_LEGAL_FEN, "Nc3", evals={1: (600, 600)})
    won = first_move(app2, game_id2)
    assert won["win_chance_before"] == 90.1
    assert won["move_class"] != "brilliant" and won["is_sacrifice"] is False
    app2.state.settings = dataclasses.replace(app2.state.settings, class_rules=ClassRules(brilliant_max_before=95.0))
    again = first_move(app2, game_id2)
    assert again["move_class"] == "brilliant" and again["is_sacrifice"] is True


def test_a_contagem_do_detalhe_acompanha_a_regra(tmp_path):
    app, game_id = sacrifice_game(tmp_path, TWENTY_LEGAL_FEN, "Kd1")
    counts = detail_of(app, game_id)["review"]["counts"]["user"]
    assert counts["brilliant"] == 0 and sum(counts.values()) == 1


def test_class_rules_do_detalhe_traz_os_dois_campos_novos(tmp_path):
    app, game_id = sacrifice_game(tmp_path, TWENTY_LEGAL_FEN, "Nc3")
    rules = detail_of(app, game_id)["class_rules"]
    assert rules["brilliant_min_legal"] == 2 and rules["brilliant_max_before"] == 90.0
    assert rules["brilliant_band"] == 5.0
    app.state.settings = dataclasses.replace(
        app.state.settings, class_rules=ClassRules(brilliant_min_legal=4, brilliant_max_before=70.0)
    )
    rules = detail_of(app, game_id)["class_rules"]
    assert rules["brilliant_min_legal"] == 4 and rules["brilliant_max_before"] == 70.0


def test_a_recontagem_ve_a_regra_nova_e_a_contagem_guardada_do_codigo_antigo_e_refeita(tmp_path, monkeypatch):
    app, game_id = sacrifice_game(tmp_path, TWENTY_LEGAL_FEN, "Kd1")
    with monkeypatch.context() as old:
        old.setattr(chave_classes, "CLASSES_CODE_VERSION", 1)
        old_key = rules_key(ClassRules())
        with TestClient(app):
            settle(app)
        assert stored(app, game_id)[1] == old_key
    assert rules_key(ClassRules()) != old_key
    with TestClient(app) as client:
        settle(app)
        body = listing(client)
    assert stored(app, game_id)[1] == rules_key(ClassRules())
    assert body["classes_index"] == {"state": "idle", "pending_games": 0}
    assert body["games"][0]["classes"]["user"]["brilliant"] == 0


def test_a_chave_das_regras_muda_com_cada_um_dos_dois_cortes_novos():
    base = rules_key(ClassRules())
    assert rules_key(ClassRules(brilliant_min_legal=3)) != base
    assert rules_key(ClassRules(brilliant_max_before=85.0)) != base
    assert rules_key(ClassRules(brilliant_max_loss=2.0)) != base
    assert rules_key(ClassRules(sacrifice_depth=20)) != base


NAMES = ("CLASS_BRILLIANT_MIN_LEGAL", "CLASS_BRILLIANT_MAX_BEFORE")


@pytest.fixture
def clean_environment(monkeypatch):
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)


def settings(tmp_path, text):
    env = tmp_path / ".env"
    env.write_text(text)
    return load_settings(env)


def test_padroes_do_env(tmp_path, clean_environment):
    rules = settings(tmp_path, "").class_rules
    assert rules.brilliant_min_legal == 2 and rules.brilliant_max_before == 90.0


def test_valores_do_env(tmp_path, clean_environment):
    rules = settings(tmp_path, "CLASS_BRILLIANT_MIN_LEGAL=3\nCLASS_BRILLIANT_MAX_BEFORE=92,5\n").class_rules
    assert rules.brilliant_min_legal == 3 and rules.brilliant_max_before == 92.5
    edges = settings(tmp_path, "CLASS_BRILLIANT_MIN_LEGAL=10\nCLASS_BRILLIANT_MAX_BEFORE=50\n").class_rules
    assert edges.brilliant_min_legal == 10 and edges.brilliant_max_before == 50.0
    lows = settings(tmp_path, "CLASS_BRILLIANT_MIN_LEGAL=1\nCLASS_BRILLIANT_MAX_BEFORE=100\n").class_rules
    assert lows.brilliant_min_legal == 1 and lows.brilliant_max_before == 100.0


@pytest.mark.parametrize(
    "line",
    [
        "CLASS_BRILLIANT_MIN_LEGAL=0", "CLASS_BRILLIANT_MIN_LEGAL=11", "CLASS_BRILLIANT_MIN_LEGAL=1,5",
        "CLASS_BRILLIANT_MIN_LEGAL=-1", "CLASS_BRILLIANT_MIN_LEGAL=abc",
        "CLASS_BRILLIANT_MAX_BEFORE=49,9", "CLASS_BRILLIANT_MAX_BEFORE=100,1", "CLASS_BRILLIANT_MAX_BEFORE=abc",
        "CLASS_BRILLIANT_MAX_BEFORE=nan", "CLASS_BRILLIANT_MAX_BEFORE=0",
    ],
)
def test_valor_fora_da_faixa_derruba_a_subida_com_o_nome_da_variavel(tmp_path, clean_environment, line):
    with pytest.raises(ValueError, match=line.split("=")[0]):
        settings(tmp_path, line + "\n")


RULES = ClassRules()
LOSSES = (0.0, 1.9, 2.0, 4.9, 5.0, 12.0, 25.0)
CHANCES = (0.0, 4.9, 5.0, 40.0, 50.0, 85.0, 90.0, 90.1, 95.0, 95.1, 100.0)
AFTERS = (49.9, 50.0, 70.0)
SACRIFICES = (None, 0, 2, 3, 9)
MARGINS = (None, 9.9, 40.0)
LEGALS = (None, 1, 2, 20)
MEASURES = ((None, None), (1.0, 17), (1.0, 18), (2.9, 18), (3.0, 18), (None, 18), (8.0, 18))


def every_fact():
    for loss, before, after, sacrifice, margin, best in itertools.product(
        LOSSES, CHANCES, AFTERS, SACRIFICES, MARGINS, (True, False)
    ):
        for legal, king, (sloss, sdepth) in itertools.product(LEGALS, (False, True), MEASURES):
            yield MoveFacts(
                loss=loss, chance_before=before, chance_after=after, played_best=best, second_margin=margin,
                sacrifice_value=sacrifice, legal_moves=legal, king_move=king, sacrifice_loss=sloss, sacrifice_depth=sdepth,
            )


def stage_three_brilliant(facts, rules):
    undecided = rules.brilliant_band <= facts.chance_before <= 100 - rules.brilliant_band
    gave_enough = facts.sacrifice_value is not None and facts.sacrifice_value >= rules.brilliant_min_sacrifice
    return gave_enough and undecided and sacrifice_allowed(facts, rules) and facts.chance_after >= rules.brilliant_min_after


def stage_three_class(facts, rules):
    if facts.loss < rules.excellent_loss and stage_three_brilliant(facts, rules):
        return "brilliant"
    return classify_move(dataclasses.replace(facts, sacrifice_value=0), rules)


def test_so_o_brilhante_de_antes_ou_o_de_depois_muda_de_classe():
    changed = 0
    for facts in every_fact():
        before, now = stage_three_class(facts, RULES), classify_move(facts, RULES)
        if now != before:
            changed += 1
            assert "brilliant" in (before, now), (facts, before, now)
    assert changed > 0


def test_o_que_deixou_de_ser_brilhante_so_vira_a_classe_que_a_perda_guardada_manda():
    for facts in every_fact():
        if stage_three_class(facts, RULES) == "brilliant" and classify_move(facts, RULES) != "brilliant":
            assert classify_move(facts, RULES) == classify_move(dataclasses.replace(facts, sacrifice_value=0), RULES)


def test_piso_alto_continua_apertando_a_faixa_como_antes():
    rules = ClassRules(brilliant_band=30.0)
    inside = MoveFacts(
        loss=0.0, chance_before=70.0, chance_after=80.0, played_best=True, sacrifice_value=3, sacrifice_loss=1.0, sacrifice_depth=18
    )
    outside = dataclasses.replace(inside, chance_before=70.1)
    assert classify_move(inside, rules) == "brilliant"
    assert classify_move(outside, rules) != "brilliant"


def test_o_teto_efetivo_e_o_menor_entre_cem_menos_o_piso_e_o_maximo():
    open_rules = ClassRules(brilliant_band=5.0, brilliant_max_before=100.0)
    facts_92 = MoveFacts(
        loss=0.0, chance_before=92.0, chance_after=95.0, played_best=True, sacrifice_value=3, sacrifice_loss=1.0, sacrifice_depth=18
    )
    assert classify_move(facts_92, open_rules) == "brilliant"
    assert classify_move(facts_92, ClassRules(brilliant_band=5.0)) != "brilliant"
    facts_96 = dataclasses.replace(facts_92, chance_before=96.0)
    assert classify_move(facts_96, open_rules) != "brilliant"


def test_o_brilhante_promovido_devolve_a_perda_medida_e_nenhuma_classificacao_de_erro(tmp_path):
    app, game_id = sacrifice_game(tmp_path, TWENTY_LEGAL_FEN, "Nc3", losses={1: 8.6})
    move = first_move(app, game_id)
    assert move["move_class"] == "brilliant" and move["classification"] is None
    assert move["win_chance_loss"] == 1.0 and move["sacrifice_loss"] == 1.0 and move["sacrifice_depth"] == 18


def test_brilhante_com_perda_guardada_alta_conta_em_errors_e_na_classe_brilhante_e_a_soma_fecha_com_ele(tmp_path):
    app, _ = sacrifice_game(tmp_path, TWENTY_LEGAL_FEN, "Nc3", losses={1: 8.6})
    with TestClient(app) as client:
        settle(app)
        item = listing(client)["games"][0]
    user, errors = item["classes"]["user"], item["errors"]
    assert errors["inaccuracies"] == 1 and user["brilliant"] == 1 and user["inaccuracy"] == 0
    stored_high_brilliant = user["brilliant"]
    assert errors["blunders"] + errors["inaccuracies"] + errors["mistakes"] == (
        user["blunder"] + user["inaccuracy"] + user["mistake"] + user["missed_opportunity"] + stored_high_brilliant
    )


def test_sem_medida_o_lance_nao_e_brilhante_e_is_sacrifice_e_nulo(tmp_path):
    app = build_app(tmp_path)
    game_id = seed_game(app, ["e2e4"], analysis_version=2, extras={1: {"sacrifice_value": 5, "eval_second_cp": -400}})
    with app.state.session_factory.begin() as session:
        session.get(Game, game_id).pgn = make_pgn(fen=TWENTY_LEGAL_FEN, moves="1. Nc3 *", result="*")
    move = first_move(app, game_id)
    assert move["move_class"] != "brilliant" and move["is_sacrifice"] is None
    assert move["sacrifice_loss"] is None and move["sacrifice_depth"] is None


def test_lance_com_sacrificio_zero_numa_posicao_de_um_legal_continua_o_que_era(tmp_path):
    app = build_app(tmp_path)
    game_id = seed_game(app, ["e2e4"], analysis_version=2, extras={1: {"sacrifice_value": 0, "eval_second_cp": -400}})
    with app.state.session_factory.begin() as session:
        session.get(Game, game_id).pgn = make_pgn(fen=ONE_LEGAL_NOT_KING_FEN, moves="1. Rd1 *", result="*")
    move = first_move(app, game_id)
    assert move["sacrifice_value"] == 0 and move["is_sacrifice"] is False
    assert move["move_class"] in ("best", "great", "excellent", "good")


def minimum_sacrifice_game(tmp_path, fen, san):
    app = build_app(tmp_path)
    given = {"sacrifice_value": 2, "eval_second_cp": -400, "sacrifice_loss": 1.0, "sacrifice_depth": 18}
    game_id = seed_game(app, ["e2e4"], analysis_version=2, extras={1: given})
    with app.state.session_factory.begin() as session:
        session.get(Game, game_id).pgn = make_pgn(fen=fen, moves=f"1. {san} *", result="*")
    return first_move(app, game_id)


@pytest.mark.parametrize(
    "fen, san",
    [(ONE_LEGAL_NOT_KING_FEN, "Rd1"), (FORCED_FEN, "Kb2"), (TWENTY_LEGAL_FEN, "Kd1")],
    ids=["um_legal", "rei_forcado", "rei_livre"],
)
def test_sacrificio_de_valor_dois_no_corte_do_calculo_tambem_respeita_legais_e_rei(tmp_path, fen, san):
    move = minimum_sacrifice_game(tmp_path, fen, san)
    assert move["sacrifice_value"] == 2
    assert move["is_sacrifice"] is False
    assert move["move_class"] != "brilliant"


def test_sacrificio_de_valor_dois_com_vinte_lances_e_peca_comum_continua_sacrificio(tmp_path):
    move = minimum_sacrifice_game(tmp_path, TWENTY_LEGAL_FEN, "Nc3")
    assert move["sacrifice_value"] == 2
    assert move["is_sacrifice"] is True
    assert move["move_class"] == "brilliant"


def reply_after_first_move(tmp_path, given):
    app = build_app(tmp_path)
    game_id = seed_game(
        app, ["e2e4", "e7e5"], analysis_version=2, extras={1: given, 2: {"sacrifice_value": 0}}, losses={1: 25.0, 2: 8.0}
    )
    return detail_of(app, game_id)["moves"]


def test_resposta_ao_brilhante_de_perda_guardada_alta_nao_vira_chance_perdida(tmp_path):
    moves = reply_after_first_move(tmp_path, GIVEN[1])
    assert [move["move_class"] for move in moves] == ["brilliant", "inaccuracy"]


def test_resposta_a_um_lance_que_nao_e_brilhante_continua_chance_perdida(tmp_path):
    moves = reply_after_first_move(tmp_path, {"sacrifice_value": 0})
    assert [move["move_class"] for move in moves] == ["blunder", "missed_opportunity"]
