"""Etapa 10: contagem de classes guardada por partida (`classes` e `classes_index` em GET /api/games)."""

import json
import logging
import threading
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


def settle_everything(app) -> None:
    """Espera TODAS as threads de fundo da subida (índice de posições, puzzles e contagem de classes)."""
    for name in ("index_manager", "puzzle_manager", "class_count_manager"):
        getattr(app.state, name).wait(30)


def hold_recount(monkeypatch) -> threading.Event:
    """Faz a recontagem ficar `running` até o teste soltar (o `_fill` espera o evento)."""
    release = threading.Event()
    monkeypatch.setattr(ClassCountManager, "_fill", lambda self: release.wait(30) and 0)
    return release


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


def test_enquanto_a_recontagem_roda_a_lista_traz_nulo_e_pending_do_count(tmp_path, monkeypatch):
    app, _ = seeded(tmp_path, count=2)
    release = hold_recount(monkeypatch)
    with TestClient(app) as client:
        body = listing(client)
        assert [g["classes"] for g in body["games"]] == [None, None]
        assert body["classes_index"] == {"state": "running", "pending_games": 2}
        release.set()
        settle(app)


def test_parada_a_lista_nao_consulta_o_banco_e_diz_pending_zero(tmp_path):
    app, _ = seeded(tmp_path)  # lifespan não roda: a thread nunca começou, o estado é `idle`
    manager = app.state.class_count_manager
    with app.state.session_factory() as session:
        session.close = lambda: None  # o COUNT precisaria de uma conexão; `idle` não pode pedir nenhuma
        session.execute = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("consultou o banco"))
        session.scalar = session.execute
        index = manager.status(session, "alice")
    assert (index.state, index.pending_games) == ("idle", 0)
    body = listing(TestClient(app))  # a partida ainda não foi contada, e `idle` não promete esperar por ela
    assert body["games"][0]["classes"] is None
    assert body["classes_index"] == {"state": "idle", "pending_games": 0}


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
            assert errors["blunders"] >= user["blunder"]
            assert errors["blunders"] + errors["inaccuracies"] + errors["mistakes"] == (
                user["blunder"] + user["inaccuracy"] + user["mistake"] + user["missed_opportunity"]
            )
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


def test_chave_diferente_mostra_nulo_conta_pendente_e_a_recontagem_corrige(tmp_path, monkeypatch):
    app, [game_id] = seeded(tmp_path)
    with TestClient(app):
        settle(app)
    first_counts, first_key = stored(app, game_id)
    app2 = build_app(tmp_path, class_rules=ClassRules(excellent_loss=1.0))  # outro CLASS_EXCELLENT_LOSS
    with monkeypatch.context() as patch:
        release = hold_recount(patch)
        with TestClient(app2) as held:
            body = listing(held)
            assert body["games"][0]["classes"] is None
            assert body["classes_index"] == {"state": "running", "pending_games": 1}
            release.set()
            settle(app2)
    with TestClient(app2) as live:
        settle(app2)
        body = listing(live)
    assert body["classes_index"] == {"state": "idle", "pending_games": 0}
    assert body["games"][0]["classes"] is not None
    assert stored(app2, game_id)[1] != first_key and first_counts


def test_banco_contado_na_versao_anterior_do_codigo_e_recontado_na_atual(tmp_path, monkeypatch):
    import app.services.chave_classes as module

    app, [game_id] = seeded(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(module, "CLASSES_CODE_VERSION", 5)
        old_key = rules_key(RULES)
        with TestClient(app):
            settle(app)
    assert module.CLASSES_CODE_VERSION == 6 and stored(app, game_id)[1] == old_key != rules_key(RULES)
    with TestClient(app) as client:
        settle(app)
        body = listing(client)
    assert body["classes_index"] == {"state": "idle", "pending_games": 0}
    assert stored(app, game_id)[1] == rules_key(RULES) and body["games"][0]["classes"] is not None


def test_a_recontagem_so_grava_se_a_partida_continua_como_foi_lida(tmp_path):
    app, [game_id] = seeded(tmp_path)
    manager = ClassCountManager(app.state.session_factory, RULES)
    with app.state.session_factory() as session:
        seen_at = session.get(GameAnalysis, game_id).analyzed_at
    # (a) outra análise trocou `analyzed_at` enquanto contava: nada é gravado
    assert manager._count_one(game_id, datetime(2000, 1, 1)) == 0
    assert stored(app, game_id) == (None, None)
    # (b) versão 1 agora (reanálise rápida): as classes não são gravadas
    with app.state.session_factory.begin() as session:
        session.execute(update(GameAnalysis).values(analysis_version=1))
    assert manager._count_one(game_id, seen_at, accuracy=False) == 0
    assert stored(app, game_id) == (None, None)
    with app.state.session_factory.begin() as session:
        session.execute(update(GameAnalysis).values(analysis_version=2))
    # (c) tudo igual: grava; (d) a chave já é a atual: não grava de novo
    assert manager._count_one(game_id, seen_at, accuracy=False) == 1
    assert manager._count_one(game_id, seen_at, accuracy=False) == 0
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
    assert body["classes_index"] == {"state": "idle", "pending_games": 0}  # `idle` não espera a que falhou
    assert stored(app, ids[0]) == (None, None)  # continua pendente para a próxima subida


class CountingFactory:
    """Passa tudo para a fábrica de sessões de verdade e conta as transações de escrita (`begin`)."""

    def __init__(self, real):
        self.real = real
        self.writes = 0

    def __call__(self, *args, **kwargs):
        return self.real(*args, **kwargs)

    def begin(self):
        self.writes += 1
        return self.real.begin()


def test_a_recontagem_grava_um_lote_por_transacao(tmp_path, monkeypatch):
    import app.services.contagem_classes as module

    monkeypatch.setattr(module, "BATCH", 3)
    app, ids = seeded(tmp_path, count=7)
    manager = app.state.class_count_manager
    manager._session_factory = factory = CountingFactory(manager._session_factory)
    with TestClient(app):
        settle(app)
    assert factory.writes == 3  # 3 + 3 + 1 partidas: um commit (um fsync) por lote, não por partida
    assert all(stored(app, game_id)[1] == rules_key(RULES) for game_id in ids)


def test_lote_que_nao_cabe_e_gravado_partida_a_partida(tmp_path, monkeypatch):
    app, ids = seeded(tmp_path, count=3)
    real = ClassCountManager._write

    def fragile(self, session, game_id, seen_at, result):
        if game_id == ids[1]:
            raise RuntimeError("banco ocupado")
        return real(self, session, game_id, seen_at, result)

    monkeypatch.setattr(ClassCountManager, "_write", fragile)
    with TestClient(app):
        settle(app)
    assert stored(app, ids[1]) == (None, None)  # a que falhou continua pendente
    assert stored(app, ids[0])[1] == rules_key(RULES) and stored(app, ids[2])[1] == rules_key(RULES)


def test_recontagem_de_pgn_corrompido_nao_poe_fen_nem_nomes_no_log(tmp_path, caplog):
    from sqlalchemy import text

    app, [game_id] = seeded(tmp_path)
    corrupt = '[White "SegredoBranco"]\n[Black "SegredoPreto"]\n\n1. d4 d5 2. Qxx7 Nf6 *\n'
    with app.state.session_factory.begin() as session:
        session.execute(text("UPDATE games SET pgn = :pgn WHERE id = :id"), {"pgn": corrupt, "id": game_id})
    caplog.set_level(logging.DEBUG)
    with TestClient(app):
        settle(app)
    assert "illegal san" in caplog.text  # o python-chess reclamou do PGN durante a recontagem
    for secret in ("SegredoBranco", "SegredoPreto", "rnbqkbnr", "PPPP1PPP", "KQkq"):
        assert secret not in caplog.text


def test_estado_failed_quando_a_thread_toda_cai(tmp_path, monkeypatch):
    app, _ = seeded(tmp_path)
    monkeypatch.setattr(ClassCountManager, "_fill", lambda self: (_ for _ in ()).throw(RuntimeError("banco sumiu")))
    with TestClient(app) as client:
        settle(app)
        body = listing(client)
    assert body["classes_index"]["state"] == "failed" and body["classes_index"]["pending_games"] == 1


def count_statements(app, client, **params) -> int:
    engine = app.state.session_factory.kw["bind"]
    statements = []
    hook = lambda conn, cursor, statement, *rest: statements.append(statement)  # noqa: E731
    event.listen(engine, "before_cursor_execute", hook)
    try:
        assert client.get("/api/games", params=params).status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", hook)
    return len(statements)


def test_a_lista_parada_faz_tres_consultas_qualquer_que_seja_a_pagina(tmp_path):
    app, _ = seeded(tmp_path, count=6)
    with TestClient(app) as client:
        settle_everything(app)  # nenhuma thread de fundo consulta o banco durante a contagem
        counts = [count_statements(app, client, limit=limit) for limit in (1, 6)]
    assert counts == [3, 3]  # total, página e erros; `idle` não faz o COUNT do classes_index


def test_a_lista_com_a_recontagem_rodando_faz_quatro_consultas(tmp_path, monkeypatch):
    app, _ = seeded(tmp_path, count=6)
    release = hold_recount(monkeypatch)
    with TestClient(app) as client:
        app.state.index_manager.wait(30)
        app.state.puzzle_manager.wait(30)
        counts = [count_statements(app, client, limit=limit) for limit in (1, 6)]
        release.set()
        settle(app)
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
        patch.setattr(module, "CLASSES_CODE_VERSION", 7)
        assert rules_key(RULES) != base
    with monkeypatch.context() as patch:
        patch.setattr(module, "THRESHOLDS", {"inaccuracy": 6, "mistake": 10, "blunder": 20})
        assert rules_key(RULES) != base
    assert rules_key(RULES) == base


def test_capivarada_depois_de_erro_do_adversario_conta_como_oportunidade_perdida_na_lista_e_no_detalhe(tmp_path):
    app, ids = seeded(tmp_path, losses={**LOSSES, 5: 25.0})
    with TestClient(app) as client:
        settle(app)
        item = listing(client)["games"][0]
        detail = client.get(f"/api/games/{ids[0]}").json()
    assert item["color"] == "white"
    assert item["errors"]["blunders"] == 1
    assert item["classes"]["user"]["blunder"] == 0 and item["classes"]["user"]["missed_opportunity"] == 1
    assert item["classes"]["opponent"]["blunder"] == 1
    assert detail["moves"][4]["move_class"] == "missed_opportunity" and detail["moves"][4]["classification"] == "blunder"
