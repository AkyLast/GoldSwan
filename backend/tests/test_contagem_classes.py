"""Etapa 10: contagem de classes guardada por partida (`classes` e `classes_index` em GET /api/games)."""

import json
from datetime import datetime

from fastapi.testclient import TestClient
from sqlalchemy import event, select, update

from app.db.models import GameAnalysis
from app.reclassificar import reclassify
from app.services.chave_classes import rules_key
from app.services.classes import CLASS_ORDER, ClassRules
from app.services.contagem_classes import ClassCountManager
from tests.puzzle_support import build_app, seed_game
from tests.test_classes_rotas import EVALS, EXTRAS, LOSSES, UCIS
from tests.test_completar import RecordingEngine, build, seed_old, wait_idle

RULES = ClassRules()


def seeded(tmp_path, count=1, **overrides):
    app = build_app(tmp_path)
    options = dict(losses=LOSSES, evals=EVALS, extras=EXTRAS, analysis_version=2, best={3: "b1c3"})
    options.update(overrides)
    ids = [seed_game(app, UCIS, uuid=f"g{n}", end_time=datetime(2026, 12, n + 1, 12), **options) for n in range(count)]
    return app, ids


def settle(app) -> None:
    app.state.class_count_manager.wait(30)


def stored(app, game_id):
    with app.state.session_factory() as session:
        row = session.get(GameAnalysis, game_id)
        return row.class_counts, row.class_counts_key


def listing(client, **params):
    return client.get("/api/games", params={"limit": 100, **params}).json()


def test_recontagem_na_subida_preenche_as_partidas_ja_analisadas_na_versao_2(tmp_path):
    app, [game_id] = seeded(tmp_path)
    assert stored(app, game_id) == (None, None)  # como um banco que acabou de migrar
    with TestClient(app) as client:
        settle(app)
        body = listing(client)
    assert body["classes_index"] == {"state": "idle", "pending_games": 0}
    assert stored(app, game_id)[1] == rules_key(RULES)
    assert list(body["games"][0]["classes"]) == ["user", "opponent"]
    assert list(body["games"][0]["classes"]["user"]) == list(CLASS_ORDER)


def test_a_lista_traz_nulo_e_pending_antes_da_recontagem(tmp_path):
    app, [game_id] = seeded(tmp_path)  # lifespan não roda: a thread não foi iniciada
    with app.state.session_factory() as session:
        index = app.state.class_count_manager.status(session, "alice")
    assert (index.state, index.pending_games) == ("idle", 1)
    client = TestClient(app)  # sem `with`: sem lifespan
    body = listing(client)
    assert body["games"][0]["classes"] is None
    assert body["classes_index"] == {"state": "idle", "pending_games": 1}
    assert game_id


def test_invariantes_entre_classes_erros_e_revisao(tmp_path):
    app, ids = seeded(tmp_path, count=3)
    with TestClient(app) as client:
        settle(app)
        body = listing(client)
        assert len(body["games"]) == 3
        for item in body["games"]:
            detail = client.get(f"/api/games/{item['id']}").json()
            counts, review = item["classes"], detail["review"]["counts"]
            assert counts == review  # igual à revisão do detalhe (a mesma função)
            assert detail["game"]["classes"] == counts
            assert "classes_index" not in detail and "classes_index" not in detail["game"]
            user, errors = counts["user"], item["errors"]
            assert errors["blunders"] == user["blunder"]
            assert errors["inaccuracies"] + errors["mistakes"] == user["inaccuracy"] + user["mistake"] + user["missed_opportunity"]
            for side, color in (("user", item["color"]), ("opponent", "black" if item["color"] == "white" else "white")):
                assert sum(counts[side].values()) == sum(1 for m in detail["moves"] if m["color"] == color)


def test_analise_antiga_e_falha_nao_tem_classes_nem_pendencia(tmp_path):
    app = build_app(tmp_path)
    seed_game(app, UCIS, uuid="v1", analysis_version=1, losses=LOSSES)
    seed_game(app, UCIS, uuid="falha", analysis="failed", analysis_version=2, end_time=datetime(2026, 12, 3))
    seed_game(app, UCIS, uuid="sem", analysis=None, end_time=datetime(2026, 12, 4))
    with TestClient(app) as client:
        settle(app)
        body = listing(client)
    assert [g["classes"] for g in body["games"]] == [None, None, None]
    assert body["classes_index"] == {"state": "idle", "pending_games": 0}  # v1 e failed nunca entram na conta


def test_chave_diferente_mostra_nulo_conta_pendente_e_a_recontagem_corrige(tmp_path):
    app, [game_id] = seeded(tmp_path)
    with TestClient(app):
        settle(app)
    first_counts, first_key = stored(app, game_id)
    app2 = build_app(tmp_path, class_rules=ClassRules(excellent_loss=1.0))  # outro CLASS_EXCELLENT_LOSS
    client = TestClient(app2)
    body = listing(client)
    assert body["games"][0]["classes"] is None and body["classes_index"]["pending_games"] == 1
    with TestClient(app2) as live:
        settle(app2)
        body = listing(live)
    assert body["classes_index"] == {"state": "idle", "pending_games": 0}
    assert body["games"][0]["classes"] is not None
    assert stored(app2, game_id)[1] != first_key and first_counts


def test_a_recontagem_so_grava_se_a_partida_continua_como_foi_lida(tmp_path):
    app, [game_id] = seeded(tmp_path)
    manager = ClassCountManager(app.state.session_factory, RULES)
    with app.state.session_factory() as session:
        seen_at = session.get(GameAnalysis, game_id).analyzed_at
    # (a) outra análise trocou `analyzed_at` enquanto contava: nada é gravado
    assert manager._count_one(game_id, datetime(2000, 1, 1), rules_key(RULES)) == 0
    assert stored(app, game_id) == (None, None)
    # (b) versão 1 agora (reanálise rápida): nada é gravado
    with app.state.session_factory.begin() as session:
        session.execute(update(GameAnalysis).values(analysis_version=1))
    assert manager._count_one(game_id, seen_at, rules_key(RULES)) == 0
    assert stored(app, game_id) == (None, None)
    with app.state.session_factory.begin() as session:
        session.execute(update(GameAnalysis).values(analysis_version=2))
    # (c) tudo igual: grava; (d) a chave já é a atual: não grava de novo
    assert manager._count_one(game_id, seen_at, rules_key(RULES)) == 1
    assert manager._count_one(game_id, seen_at, rules_key(RULES)) == 0
    assert stored(app, game_id)[1] == rules_key(RULES)


def test_uma_partida_que_falha_na_contagem_nao_para_as_outras(tmp_path, monkeypatch):
    app, ids = seeded(tmp_path, count=2)
    import app.services.contagem_classes as module

    real = module.count_game

    def flaky(game, rows, rules):
        if game.id == ids[0]:
            raise RuntimeError("partida estragada")
        return real(game, rows, rules)

    monkeypatch.setattr(module, "count_game", flaky)
    with TestClient(app) as client:
        settle(app)
        body = listing(client)
    by_id = {g["id"]: g["classes"] for g in body["games"]}
    assert by_id[ids[0]] is None and by_id[ids[1]] is not None
    assert body["classes_index"] == {"state": "idle", "pending_games": 1}


def test_estado_failed_quando_a_thread_toda_cai(tmp_path, monkeypatch):
    app, _ = seeded(tmp_path)
    monkeypatch.setattr(ClassCountManager, "_fill", lambda self: (_ for _ in ()).throw(RuntimeError("banco sumiu")))
    with TestClient(app) as client:
        settle(app)
        body = listing(client)
    assert body["classes_index"]["state"] == "failed" and body["classes_index"]["pending_games"] == 1


def test_a_lista_continua_com_quatro_consultas_qualquer_que_seja_a_pagina(tmp_path):
    app, _ = seeded(tmp_path, count=6)
    with TestClient(app) as client:
        settle(app)
        app.state.index_manager.wait(30)  # nenhuma thread de fundo consultando durante a contagem
        engine = app.state.session_factory.kw["bind"]
        counts = []
        for limit in (1, 6):
            statements = []
            hook = lambda conn, cursor, statement, *rest: statements.append(statement)  # noqa: E731
            event.listen(engine, "before_cursor_execute", hook)
            try:
                assert client.get("/api/games", params={"limit": limit}).status_code == 200
            finally:
                event.remove(engine, "before_cursor_execute", hook)
            counts.append(len(statements))
    assert counts == [4, 4]  # total, página, erros e o COUNT do classes_index


def test_reclassificar_zera_a_chave_na_mesma_transacao(tmp_path):
    app, [game_id] = seeded(tmp_path)
    with TestClient(app):
        settle(app)
    assert stored(app, game_id)[1] == rules_key(RULES)
    reclassify(app.state.session_factory)
    counts, key = stored(app, game_id)
    assert key is None and counts is not None  # a contagem antiga fica, mas não vale mais
    client = TestClient(app)
    assert listing(client)["games"][0]["classes"] is None


# --- quem grava a análise grava a contagem na mesma transação ---


def test_analise_completa_grava_a_contagem_junto_e_rapida_grava_nulo(tmp_path):
    RecordingEngine.reset()
    app = build(tmp_path)
    new_id = seed_game(app, RecordingEngine.script or ["e2e4", "e7e5", "g1f3", "b8c6"], uuid="nova", analysis=None)
    with TestClient(app) as client:
        settle(app)
        assert client.post(f"/api/games/{new_id}/analysis", params={"mode": "full"}).status_code == 202
        wait_idle(app)
        counts, key = stored(app, new_id)
        assert key == rules_key(RULES) and counts is not None
        item = listing(client)["games"][0]
        assert item["classes"] == json.loads(counts)
        detail = client.get(f"/api/games/{new_id}").json()
        assert detail["review"]["counts"] == item["classes"]

    # gravação de versão 1 sobre uma linha que já tinha contagem: o `merge` NÃO pode manter a antiga
    app.state.analysis_manager._save(new_id, "SF", [], analysis_version=1)
    assert stored(app, new_id) == (None, None)


def test_complemento_grava_a_contagem_junto_com_a_versao_2(tmp_path):
    RecordingEngine.reset()
    app = build(tmp_path)
    [game_id] = seed_old(app)
    with TestClient(app) as client:
        settle(app)
        assert stored(app, game_id) == (None, None)  # versão 1: nada de classes
        client.post("/api/analysis/complete")
        wait_idle(app)
        counts, key = stored(app, game_id)
        assert key == rules_key(RULES) and counts is not None
        assert listing(client)["games"][0]["classes"] == json.loads(counts)


def test_falha_da_analise_grava_nulo_explicito(tmp_path):
    RecordingEngine.reset()
    app = build(tmp_path)
    game_id = seed_game(app, UCIS_OF_FAILURE, uuid="g", analysis_version=2)
    with app.state.session_factory.begin() as session:
        session.execute(update(GameAnalysis).values(class_counts='{"x": 1}', class_counts_key="velha"))
    app.state.analysis_manager._save(game_id, "SF", [], error="falhou", analysis_version=2)
    assert stored(app, game_id) == (None, None)
    with app.state.session_factory() as session:
        assert session.scalar(select(GameAnalysis.status)) == "failed"


UCIS_OF_FAILURE = ["e2e4", "e7e5"]


def test_a_chave_muda_com_qualquer_corte_ou_com_a_versao_do_codigo(monkeypatch):
    import app.services.chave_classes as module

    base = rules_key(RULES)
    assert rules_key(ClassRules(excellent_loss=1.0)) != base and rules_key(ClassRules(great_margin=11.0)) != base
    with monkeypatch.context() as patch:  # cada fator sozinho, para um não esconder a falta do outro
        patch.setattr(module, "CLASSES_CODE_VERSION", 2)
        assert rules_key(RULES) != base
    with monkeypatch.context() as patch:
        patch.setattr(module, "THRESHOLDS", {"inaccuracy": 6, "mistake": 10, "blunder": 20})
        assert rules_key(RULES) != base
    assert rules_key(RULES) == base
