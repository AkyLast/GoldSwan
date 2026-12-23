"""Etapa 9: as classes novas nas rotas de partida (detalhe e lista), compatibilidade e cortes do .env."""

import dataclasses

from fastapi.testclient import TestClient

from app.services.classes import CLASS_ORDER, ClassRules, move_accuracy
from tests.puzzle_support import build_app, seed_game

UCIS = ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "g8f6"]
LOSSES = {3: 3.0, 4: 12.0, 5: 12.0, 6: 25.0}
EVALS = {5: (100, 100), 6: (100, 100)}
EXTRAS = {
    1: {"eval_second_cp": -400, "sacrifice_value": 0},
    2: {"sacrifice_value": 0}, 3: {"sacrifice_value": 0}, 4: {"sacrifice_value": 0},
    5: {"sacrifice_value": 0}, 6: {"sacrifice_value": 0},
}
EXPECTED = ["great", "best", "good", "mistake", "missed_opportunity", "blunder"]


def seeded(tmp_path, **overrides):
    app = build_app(tmp_path)
    options = dict(losses=LOSSES, evals=EVALS, extras=EXTRAS, analysis_version=2, best={3: "b1c3"})
    options.update(overrides)
    return app, seed_game(app, UCIS, **options)


def detail(app, game_id):
    with TestClient(app) as client:
        return client.get(f"/api/games/{game_id}").json()


def test_versao_2_traz_as_classes_e_a_revisao(tmp_path):
    app, game_id = seeded(tmp_path)
    data = detail(app, game_id)
    assert [m["move_class"] for m in data["moves"]] == EXPECTED
    assert data["game"]["analysis_version"] == 2
    assert data["game"]["reanalysis"] is None
    assert data["review"]["available"] is True
    user, opponent = data["review"]["counts"]["user"], data["review"]["counts"]["opponent"]
    assert list(user) == list(CLASS_ORDER) == list(opponent)
    assert {k: v for k, v in user.items() if v} == {"great": 1, "good": 1, "missed_opportunity": 1}
    assert {k: v for k, v in opponent.items() if v} == {"best": 1, "mistake": 1, "blunder": 1}
    assert sum(user.values()) == 3 and sum(opponent.values()) == 3


def test_a_classificacao_antiga_nao_muda_com_a_versao_2(tmp_path):
    app, game_id = seeded(tmp_path)
    data = detail(app, game_id)
    assert [m["classification"] for m in data["moves"]] == [None, None, None, "mistake", "mistake", "blunder"]
    assert data["thresholds"] == {"inaccuracy": 5, "mistake": 10, "blunder": 20}


def test_campos_do_segundo_lance_e_do_sacrificio(tmp_path):
    app, game_id = seeded(tmp_path)
    first = detail(app, game_id)["moves"][0]
    assert first["eval_second"] == {"cp": -400, "mate": None}
    assert first["second_margin"] == 31.3
    assert first["only_move"] is True
    assert first["is_sacrifice"] is False and first["sacrifice_value"] == 0
    second = detail(app, game_id)["moves"][1]
    assert second["eval_second"] is None and second["second_margin"] is None and second["only_move"] is None


NO_BOOK = {"user": 0, "opponent": 0}


def test_versao_1_nao_tem_classe_e_a_revisao_fica_indisponivel(tmp_path):
    app, game_id = seeded(tmp_path, analysis_version=1, extras={})
    data = detail(app, game_id)
    assert data["review"] == {"available": False, "counts": None, "book": NO_BOOK, "counts_off_book": None}
    assert data["insights"] is None
    for move in data["moves"]:
        assert move["move_class"] is None and move["is_sacrifice"] is None and move["sacrifice_value"] is None
        assert move["eval_second"] is None and move["second_margin"] is None and move["only_move"] is None
    assert [m["classification"] for m in data["moves"]] == [None, None, None, "mistake", "mistake", "blunder"]
    assert data["game"]["analysis_version"] == 1
    assert data["game"]["accuracy"] is not None


def test_partida_sem_analise_nao_tem_nada_novo(tmp_path):
    app, game_id = seeded(tmp_path, analysis=None, extras={})
    data = detail(app, game_id)
    assert data["review"] == {"available": False, "counts": None, "book": NO_BOOK, "counts_off_book": None}
    assert data["insights"] is None
    assert data["game"]["analysis_version"] is None and data["game"]["accuracy"] is None
    assert all(m["move_class"] is None for m in data["moves"])


def test_class_rules_mostra_os_cortes_e_a_ordem(tmp_path):
    app, game_id = seeded(tmp_path)
    assert detail(app, game_id)["class_rules"] == {
        "order": list(CLASS_ORDER),
        "excellent_loss": 2.0,
        "great_margin": 10.0,
        "brilliant_band": 5.0,
        "brilliant_min_sacrifice": 2,
        "brilliant_min_after": 50.0,
        "missed_opponent_loss": 10.0,
        "missed_min_chance": 50.0,
        "brilliant_min_legal": 2,
        "brilliant_max_before": 90.0,
        "brilliant_max_loss": 3.0,
        "sacrifice_depth": 18,
    }


def test_mudar_um_corte_muda_as_classes_sem_tocar_no_banco(tmp_path):
    app, game_id = seeded(tmp_path)
    before = [m["move_class"] for m in detail(app, game_id)["moves"]]
    assert before[0] == "great"
    app.state.settings = dataclasses.replace(app.state.settings, class_rules=ClassRules(great_margin=50.0))
    data = detail(app, game_id)
    assert data["moves"][0]["move_class"] == "best"
    assert data["moves"][0]["only_move"] is False
    assert data["review"]["counts"]["user"]["great"] == 0 and data["review"]["counts"]["user"]["best"] == 1
    assert data["class_rules"]["great_margin"] == 50.0


def test_brilhante_pelo_valor_do_sacrificio_e_o_corte(tmp_path):
    extras = {**EXTRAS, 1: {"eval_second_cp": -400, "sacrifice_value": 3, "sacrifice_loss": 1.0, "sacrifice_depth": 18}}
    app, game_id = seeded(tmp_path, extras=extras)
    assert detail(app, game_id)["moves"][0]["move_class"] == "brilliant"
    assert detail(app, game_id)["moves"][0]["is_sacrifice"] is True
    app.state.settings = dataclasses.replace(app.state.settings, class_rules=ClassRules(brilliant_min_sacrifice=4))
    assert detail(app, game_id)["moves"][0]["move_class"] == "great"


def test_valor_dois_medido_e_brilhante_no_padrao_e_sacrificio_que_nao_chega_ao_piso_com_piso_tres(tmp_path):
    extras = {**EXTRAS, 1: {"eval_second_cp": -400, "sacrifice_value": 2, "sacrifice_loss": 1.0, "sacrifice_depth": 18}}
    app, game_id = seeded(tmp_path, extras=extras)
    move = detail(app, game_id)["moves"][0]
    assert move["is_sacrifice"] is True and move["move_class"] == "brilliant"
    app.state.settings = dataclasses.replace(app.state.settings, class_rules=ClassRules(brilliant_min_sacrifice=3))
    move = detail(app, game_id)["moves"][0]
    assert move["is_sacrifice"] is False and move["move_class"] == "great"


def test_recaptura_e_unico_lance_mas_vira_melhor(tmp_path):
    ucis = ["e2e4", "d7d5", "e4d5", "d8d5", "b1c3", "d5a5"]
    extras = {4: {"eval_second_cp": 400, "sacrifice_value": 0}}
    app = build_app(tmp_path)
    game_id = seed_game(app, ucis, extras=extras, analysis_version=2)
    move = detail(app, game_id)["moves"][3]
    assert move["only_move"] is True
    assert move["move_class"] == "best"


def test_precisao_da_partida_e_media_simples_do_ponto_de_vista_de_cada_um(tmp_path):
    app, game_id = seeded(tmp_path)
    expected_user = round((move_accuracy(0) + move_accuracy(3) + move_accuracy(12)) / 3, 1)
    expected_opponent = round((move_accuracy(0) + move_accuracy(12) + move_accuracy(25)) / 3, 1)
    assert detail(app, game_id)["game"]["accuracy"] == {"user": expected_user, "opponent": expected_opponent}


def test_precisao_das_pretas_usa_os_lances_delas(tmp_path):
    app, game_id = seeded(tmp_path, color="black")
    accuracy = detail(app, game_id)["game"]["accuracy"]
    assert accuracy["user"] == round((move_accuracy(0) + move_accuracy(12) + move_accuracy(25)) / 3, 1)


def test_lista_traz_versao_reanalise_e_a_precisao_guardada(tmp_path):
    app, game_id = seeded(tmp_path)
    with TestClient(app) as client:
        app.state.class_count_manager.wait(30)
        item = client.get("/api/games").json()["games"][0]
    assert item["analysis_version"] == 2 and item["reanalysis"] is None
    assert item["accuracy"] is not None
    assert item["accuracy"] == detail(app, game_id)["game"]["accuracy"]
    assert set(item["errors"]) == {"inaccuracies", "mistakes", "blunders"}


def test_lista_de_partida_nao_analisada(tmp_path):
    app, _ = seeded(tmp_path, analysis=None, extras={})
    with TestClient(app) as client:
        item = client.get("/api/games").json()["games"][0]
    assert item["analysis_version"] is None and item["accuracy"] is None and item["errors"] is None
    assert detail(app, _)["game"]["accuracy"] is None


def test_lance_unico_forcado_e_melhor_nao_otimo(tmp_path):
    ucis = ["e2e4", "e7e5"]
    app = build_app(tmp_path)
    game_id = seed_game(app, ucis, analysis_version=2, extras={1: {"sacrifice_value": 0}, 2: {"sacrifice_value": 0}})
    assert [m["move_class"] for m in detail(app, game_id)["moves"]] == ["best", "best"]


def test_a_perda_medida_decide_o_que_e_sacrificio_aprovado_e_o_corte_vale_na_hora(tmp_path):
    def given(loss, depth=18):
        return {"sacrifice_value": 3, "sacrifice_loss": loss, "sacrifice_depth": depth}

    extras = {**EXTRAS, 2: given(2.9), 3: given(3.0), 4: given(None), 5: given(1.0, 17)}
    app, game_id = seeded(tmp_path, extras=extras, losses={**LOSSES, 3: 0.0, 5: 25.0})
    moves = detail(app, game_id)["moves"]
    assert [m["is_sacrifice"] for m in moves[1:5]] == [True, False, False, None]
    assert moves[4]["move_class"] != "brilliant"
    app.state.settings = dataclasses.replace(app.state.settings, class_rules=ClassRules(brilliant_max_loss=3.5))
    assert detail(app, game_id)["moves"][2]["is_sacrifice"] is True
