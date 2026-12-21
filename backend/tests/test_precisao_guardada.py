import logging
import threading
from datetime import datetime

from fastapi.testclient import TestClient
from sqlalchemy import event, func, select, update

import app.services.contagem_classes as contagem
from app.db.models import GameAnalysis, Move
from app.reclassificar import reclassify
from app.services import chave_classes
from app.services.chave_classes import accuracy_key, rules_key
from app.services.classes import ClassRules, game_accuracy, move_accuracy
from app.services.contagem_classes import ClassCountManager, pending_condition
from app.services.fila_analise import AnalysisManager
from tests.puzzle_support import build_app, seed_game
from tests.test_classes_rotas import EVALS, EXTRAS, LOSSES, UCIS
from tests.test_completar import RecordingEngine, build, seed_old, wait_idle
from tests.test_contagem_classes import CountingFactory, hold_recount, listing, settle

RULES = ClassRules()
GOLDEN_KEY = "5e312204e96e0797"

SHAPES = {
    "v2": dict(ucis=UCIS, losses=LOSSES, evals=EVALS, extras=EXTRAS, analysis_version=2, best={3: "b1c3"}),
    "v1": dict(ucis=UCIS, losses={3: 3.0, 4: 12.0, 5: 0.37, 6: 7.77}),
    "preto": dict(ucis=UCIS, losses=LOSSES, color="black"),
    "mate": dict(ucis=UCIS, losses={2: 100.0, 4: 100.0, 5: 33.3}),
    "um_lance": dict(ucis=["e2e4"]),
    "um_lance_preto": dict(ucis=["e2e4"], color="black"),
    "sem_lances": dict(ucis=[]),
}


def seed(app, name: str, number: int, **overrides) -> int:
    options = {**SHAPES[name], **overrides}
    ucis = options.pop("ucis")
    return seed_game(app, ucis, uuid=f"g{number}", end_time=datetime(2026, 12, number + 1, 12), **options)


def seed_all(app) -> dict[str, int]:
    return {name: seed(app, name, number) for number, name in enumerate(SHAPES)}


def stored_accuracy(app, game_id):
    with app.state.session_factory() as session:
        row = session.get(GameAnalysis, game_id)
        return row.accuracy_user, row.accuracy_opponent, row.accuracy_key


def stored_classes(app, game_id):
    with app.state.session_factory() as session:
        row = session.get(GameAnalysis, game_id)
        return row.class_counts, row.class_counts_key


def set_columns(app, game_id=None, **values):
    statement = update(GameAnalysis).values(**values)
    if game_id is not None:
        statement = statement.where(GameAnalysis.game_id == game_id)
    with app.state.session_factory.begin() as session:
        session.execute(statement)


def accuracy_of_list(client) -> dict[int, dict | None]:
    return {item["id"]: item["accuracy"] for item in listing(client)["games"]}


def detail_accuracy(client, game_id):
    return client.get(f"/api/games/{game_id}").json()["game"]["accuracy"]


def pending_count(app, rules=RULES) -> int:
    with app.state.session_factory() as session:
        return session.scalar(select(func.count()).select_from(GameAnalysis).where(*pending_condition(rules)))


def copy_moves(app, game_id, loss) -> list[Move]:
    with app.state.session_factory() as session:
        rows = session.scalars(select(Move).where(Move.game_id == game_id).order_by(Move.ply)).all()
        columns = [c.name for c in Move.__table__.columns if c.name != "id"]
        return [Move(**{**{name: getattr(row, name) for name in columns}, "win_chance_loss": loss}) for row in rows]


def test_precisao_da_lista_igual_a_do_detalhe_em_todas_as_partidas(tmp_path):
    app = build_app(tmp_path)
    ids = seed_all(app)
    with TestClient(app) as client:
        settle(app)
        in_list = accuracy_of_list(client)
        assert len(in_list) == len(SHAPES)
        for game_id in ids.values():
            assert in_list[game_id] is not None
            assert in_list[game_id] == detail_accuracy(client, game_id)
    assert sum(1 for value in in_list.values() if value["user"] is not None) == 5
    assert in_list[ids["v1"]] == {"user": game_accuracy([0.0, 3.0, 0.37]), "opponent": game_accuracy([0.0, 12.0, 7.77])}


def test_precisao_nula_nos_tres_casos(tmp_path):
    app = build_app(tmp_path)
    pending = seed(app, "v2", 0, analysis=None)
    failed = seed(app, "v2", 1, analysis="failed")
    v1 = seed(app, "v1", 2)
    stale = seed(app, "v2", 3)
    with TestClient(app) as client:
        settle(app)
        set_columns(app, stale, accuracy_key="velha")
        in_list = accuracy_of_list(client)
        stale_detail = detail_accuracy(client, stale)
        v1_detail = detail_accuracy(client, v1)
    assert in_list[pending] is None and in_list[failed] is None
    assert in_list[v1] is not None and in_list[v1] == v1_detail
    assert in_list[stale] is None and stale_detail is not None


def test_partida_sem_lances_tem_precisao_com_dois_nulos_e_nao_fica_pendente(tmp_path):
    app = build_app(tmp_path)
    ids = {name: seed(app, name, number) for number, name in enumerate(("sem_lances", "um_lance", "um_lance_preto"))}
    with TestClient(app) as client:
        settle(app)
        in_list = accuracy_of_list(client)
        body = listing(client)
    assert in_list[ids["sem_lances"]] == {"user": None, "opponent": None}
    assert in_list[ids["um_lance"]] == {"user": 100.0, "opponent": None}
    assert in_list[ids["um_lance_preto"]] == {"user": None, "opponent": 100.0}
    assert all(stored_accuracy(app, game_id)[2] == accuracy_key() for game_id in ids.values())
    assert pending_count(app) == 0
    assert body["classes_index"] == {"state": "idle", "pending_games": 0}


def test_detalhe_calcula_ao_vivo_e_ignora_o_valor_guardado(tmp_path):
    app = build_app(tmp_path)
    game_id = seed(app, "v2", 0)
    with TestClient(app) as client:
        settle(app)
        live = detail_accuracy(client, game_id)
        set_columns(app, game_id, accuracy_user=1.5, accuracy_opponent=2.5)
        assert accuracy_of_list(client)[game_id] == {"user": 1.5, "opponent": 2.5}
        assert detail_accuracy(client, game_id) == live != {"user": 1.5, "opponent": 2.5}


def test_precisao_some_da_lista_e_do_detalhe_quando_a_fila_reanalisa_a_partida(tmp_path, monkeypatch):
    app = build_app(tmp_path)
    game_id = seed(app, "v2", 0)
    with TestClient(app) as client:
        settle(app)
        assert accuracy_of_list(client)[game_id] is not None
        monkeypatch.setattr(AnalysisManager, "queue_states", lambda self: {game_id: "queued"})
        item = listing(client)["games"][0]
        detail = client.get(f"/api/games/{game_id}").json()["game"]
    assert item["analysis_status"] == detail["analysis_status"] == "queued"
    assert item["accuracy"] is None and detail["accuracy"] is None


def test_chave_da_precisao_canario_da_conta():
    losses = [0.0, 3.5, 12.25, 100.0]
    message = "a conta da precisão mudou: suba ACCURACY_CODE_VERSION (chave_classes.py) e atualize os valores de ouro"
    assert [move_accuracy(loss) for loss in losses] == [100.0, 85.42, 57.35, 0.0], message
    assert game_accuracy(losses) == 60.7, message
    assert game_accuracy([0.37, 7.77]) == 84.4, message
    assert game_accuracy([]) is None, message
    assert accuracy_key() == GOLDEN_KEY, message


def test_chave_da_precisao_independe_dos_cortes_de_classe_e_muda_com_cada_fator_da_conta(monkeypatch):
    base = accuracy_key()
    assert rules_key(ClassRules(excellent_loss=1.0)) != rules_key(RULES)
    assert accuracy_key() == base
    with monkeypatch.context() as patch:
        patch.setattr(chave_classes, "THRESHOLDS", {"inaccuracy": 6, "mistake": 10, "blunder": 20})
        assert accuracy_key() == base
    for name, value in (
        ("ACCURACY_CODE_VERSION", 2), ("ACCURACY_SCALE", 100.0), ("ACCURACY_DECAY", 0.04), ("ACCURACY_OFFSET", 3.0),
        ("MOVE_ACCURACY_DIGITS", 3), ("GAME_ACCURACY_DIGITS", 2),
    ):
        with monkeypatch.context() as patch:
            patch.setattr(chave_classes, name, value)
            assert accuracy_key() != base, name


def test_mudar_o_corte_de_classe_nao_invalida_a_precisao(tmp_path, monkeypatch):
    app = build_app(tmp_path)
    game_id = seed(app, "v2", 0)
    with TestClient(app) as client:
        settle(app)
        before = accuracy_of_list(client)[game_id]
    other = build_app(tmp_path, class_rules=ClassRules(excellent_loss=1.0))
    release = hold_recount(monkeypatch)
    with TestClient(other) as client:
        body = listing(client)
        assert body["games"][0]["classes"] is None
        assert body["games"][0]["accuracy"] == before
        assert body["classes_index"] == {"state": "running", "pending_games": 1}
        release.set()
        settle(other)


def test_recontagem_preenche_a_precisao_das_partidas_antigas_sem_refazer_as_classes(tmp_path, monkeypatch):
    app = build_app(tmp_path)
    ids = seed_all(app)
    with TestClient(app):
        settle(app)
    classes_before = {game_id: stored_classes(app, game_id) for game_id in ids.values()}
    assert classes_before[ids["v2"]][1] == rules_key(RULES) and classes_before[ids["v1"]] == (None, None)
    set_columns(app, accuracy_user=None, accuracy_opponent=None, accuracy_key=None)

    calls = []
    real = contagem.count_game
    monkeypatch.setattr(contagem, "count_game", lambda *args: calls.append(args) or real(*args))
    again = build_app(tmp_path)
    with TestClient(again) as client:
        settle(again)
        body = listing(client)
        for game_id in ids.values():
            assert accuracy_of_list(client)[game_id] == detail_accuracy(client, game_id)
    assert calls == []
    assert body["classes_index"] == {"state": "idle", "pending_games": 0}
    assert all(stored_accuracy(again, game_id)[2] == accuracy_key() for game_id in ids.values())
    assert {game_id: stored_classes(again, game_id) for game_id in ids.values()} == classes_before


def test_recontagem_e_retomavel_e_grava_um_lote_por_transacao(tmp_path, monkeypatch):
    monkeypatch.setattr(contagem, "BATCH", 3)
    app = build_app(tmp_path)
    ids = [seed(app, "v1", number) for number in range(7)]
    manager = ClassCountManager(CountingFactory(app.state.session_factory), RULES)

    real = ClassCountManager._count_batch

    def stop_after_first(self, batch):
        done = real(self, batch)
        self._stop.set()
        return done

    monkeypatch.setattr(ClassCountManager, "_count_batch", stop_after_first)
    assert manager._fill() == 3
    assert pending_count(app) == 4
    monkeypatch.setattr(ClassCountManager, "_count_batch", real)
    manager._stop.clear()
    assert manager._fill() == 4
    assert manager._fill() == 0
    assert manager._session_factory.writes == 3
    assert pending_count(app) == 0
    assert all(stored_accuracy(app, game_id)[2] == accuracy_key() for game_id in ids)


def test_pending_games_e_a_uniao_de_classes_e_precisao_e_nao_conta_v1_com_precisao_atual(tmp_path, monkeypatch):
    app = build_app(tmp_path)
    names = ("v2", "v2", "v2", "v2", "v1")
    ids = [seed(app, name, number) for number, name in enumerate(names)]
    with TestClient(app):
        settle(app)
    nothing, only_classes, only_accuracy, both, v1_current = ids
    set_columns(app, only_classes, class_counts_key=None)
    set_columns(app, only_accuracy, accuracy_key=None)
    set_columns(app, both, class_counts_key=None, accuracy_key=None)
    assert stored_classes(app, v1_current) == (None, None) and stored_accuracy(app, v1_current)[2] == accuracy_key()
    failed = seed(app, "v2", len(names), analysis="failed")
    assert stored_accuracy(app, failed) == (None, None, None)

    again = build_app(tmp_path)
    release = hold_recount(monkeypatch)
    with TestClient(again) as client:
        assert listing(client)["classes_index"] == {"state": "running", "pending_games": 3}
        release.set()
        settle(again)
        assert listing(client)["classes_index"] == {"state": "idle", "pending_games": 0}


def test_mudar_a_versao_da_precisao_recalcula_as_partidas_com_a_chave_antiga(tmp_path, monkeypatch):
    app = build_app(tmp_path)
    ids = [seed(app, name, number) for number, name in enumerate(("v2", "v1"))]
    with TestClient(app):
        settle(app)
    old_key = accuracy_key()
    monkeypatch.setattr(chave_classes, "ACCURACY_CODE_VERSION", chave_classes.ACCURACY_CODE_VERSION + 1)
    assert all(stored_accuracy(app, game_id)[2] == old_key != accuracy_key() for game_id in ids)

    release, real_fill = threading.Event(), ClassCountManager._fill
    monkeypatch.setattr(ClassCountManager, "_fill", lambda self: release.wait(30) and real_fill(self))
    again = build_app(tmp_path)
    with TestClient(again) as client:
        body = listing(client)
        assert body["classes_index"] == {"state": "running", "pending_games": 2}
        assert all(item["accuracy"] is None for item in body["games"])
        release.set()
        settle(again)
        assert listing(client)["classes_index"] == {"state": "idle", "pending_games": 0}
        for game_id in ids:
            assert stored_accuracy(again, game_id)[2] == accuracy_key()
            assert accuracy_of_list(client)[game_id] == detail_accuracy(client, game_id) is not None


def test_failed_da_thread_nao_pede_nova_consulta(tmp_path, monkeypatch):
    app = build_app(tmp_path)
    game_id = seed(app, "v2", 0)
    monkeypatch.setattr(ClassCountManager, "_fill", lambda self: (_ for _ in ()).throw(RuntimeError("banco sumiu")))
    with TestClient(app) as client:
        settle(app)
        body = listing(client)
    assert body["classes_index"] == {"state": "failed", "pending_games": 1}
    assert body["games"][0]["accuracy"] is None and body["games"][0]["id"] == game_id


def test_falha_de_uma_parte_nao_impede_a_outra(tmp_path, monkeypatch):
    app = build_app(tmp_path)
    broken, healthy = seed(app, "v2", 0), seed(app, "v2", 1)
    real_count = contagem.count_game

    def failing_count(game, rows, rules):
        if game.id == broken:
            raise RuntimeError("partida estragada")
        return real_count(game, rows, rules)

    monkeypatch.setattr(contagem, "count_game", failing_count)
    with TestClient(app) as client:
        settle(app)
        in_list = accuracy_of_list(client)
    assert stored_classes(app, broken) == (None, None) and stored_accuracy(app, broken)[2] == accuracy_key()
    assert in_list[broken] is not None and in_list[healthy] is not None

    monkeypatch.setattr(contagem, "count_game", real_count)
    set_columns(app, class_counts=None, class_counts_key=None, accuracy_user=None, accuracy_opponent=None, accuracy_key=None)

    def flaky(game, rows):
        if game.id == healthy:
            raise RuntimeError("conta estragada")
        return real(game, rows)

    real = contagem.accuracy_values
    monkeypatch.setattr(contagem, "accuracy_values", flaky)
    again = build_app(tmp_path)
    with TestClient(again):
        settle(again)
    assert stored_accuracy(again, healthy) == (None, None, None)
    assert stored_classes(again, healthy)[1] == rules_key(RULES)


def test_recontagem_nao_sobrescreve_analise_nova_da_precisao(tmp_path):
    app = build_app(tmp_path)
    game_id = seed(app, "v2", 0)
    manager = ClassCountManager(app.state.session_factory, RULES)
    with app.state.session_factory() as session:
        seen_at = session.get(GameAnalysis, game_id).analyzed_at
    assert manager._count_one(game_id, datetime(2000, 1, 1), classes=False) == 0
    assert stored_accuracy(app, game_id) == (None, None, None)
    set_columns(app, game_id, status="failed")
    assert manager._count_one(game_id, seen_at, classes=False) == 0
    set_columns(app, game_id, status="done")
    assert manager._count_one(game_id, seen_at, classes=False) == 1
    assert manager._count_one(game_id, seen_at, classes=False) == 0
    assert stored_accuracy(app, game_id)[2] == accuracy_key()


def test_a_precisao_vale_na_v1_e_nao_herda_a_condicao_da_versao_2(tmp_path):
    app = build_app(tmp_path)
    game_id = seed(app, "v1", 0)
    manager = ClassCountManager(app.state.session_factory, RULES)
    with app.state.session_factory() as session:
        seen_at = session.get(GameAnalysis, game_id).analyzed_at
    assert manager._count_one(game_id, seen_at) == 1
    assert stored_accuracy(app, game_id)[2] == accuracy_key() and stored_classes(app, game_id) == (None, None)


def test_gravacao_unica_analise_v1_v2_complemento_e_failed(tmp_path, monkeypatch):
    calls = []
    real = contagem.accuracy_values
    monkeypatch.setattr(contagem, "accuracy_values", lambda game, rows: calls.append(game.id) or real(game, rows))
    RecordingEngine.reset()
    app = build(tmp_path)
    [old_id] = seed_old(app)
    with TestClient(app) as client:
        settle(app)
        calls.clear()
        set_columns(app, accuracy_user=None, accuracy_opponent=None, accuracy_key=None)
        client.post("/api/analysis/complete")
        wait_idle(app)
        assert calls == [old_id] and stored_accuracy(app, old_id)[2] == accuracy_key()

        manager = app.state.analysis_manager
        calls.clear()
        manager._save(old_id, "SF", copy_moves(app, old_id, 5.0), analysis_version=1)
        manager._save(old_id, "SF", copy_moves(app, old_id, 6.0), analysis_version=2)
        assert calls == [old_id, old_id]
        manager._save(old_id, "SF", [], error="falhou", analysis_version=2)
        assert calls == [old_id, old_id]
        assert stored_accuracy(app, old_id) == (None, None, None) and stored_classes(app, old_id) == (None, None)


def test_reanalise_rapida_e_completa_nao_deixam_precisao_antiga(tmp_path):
    app = build_app(tmp_path)
    game_id = seed(app, "v2", 0)
    with TestClient(app) as client:
        settle(app)
        before = accuracy_of_list(client)[game_id]
        manager = app.state.analysis_manager
        manager._save(game_id, "SF", copy_moves(app, game_id, 50.0), analysis_version=1)
        fast = accuracy_of_list(client)[game_id]
        assert fast == {"user": game_accuracy([50.0]), "opponent": game_accuracy([50.0])} != before
        assert fast == detail_accuracy(client, game_id)
        assert stored_classes(app, game_id) == (None, None)

        manager._save(game_id, "SF", copy_moves(app, game_id, 20.0), analysis_version=2)
        full = accuracy_of_list(client)[game_id]
        assert full == {"user": game_accuracy([20.0]), "opponent": game_accuracy([20.0])} and full == detail_accuracy(client, game_id)

        manager._save(game_id, "SF", [], error="falhou", analysis_version=2)
        assert stored_accuracy(app, game_id) == (None, None, None)
        assert accuracy_of_list(client)[game_id] is None


def test_reclassificar_zera_a_chave_da_precisao_e_a_recontagem_a_refaz(tmp_path):
    app = build_app(tmp_path)
    game_id = seed(app, "v2", 0)
    with TestClient(app) as client:
        settle(app)
        before = accuracy_of_list(client)[game_id]
    assert stored_accuracy(app, game_id)[2] == accuracy_key()
    reclassify(app.state.session_factory)
    user, opponent, key = stored_accuracy(app, game_id)
    assert key is None and user is not None
    assert listing(TestClient(app))["games"][0]["accuracy"] is None
    again = build_app(tmp_path)
    with TestClient(again) as client:
        settle(again)
        after = accuracy_of_list(client)[game_id]
        assert after == detail_accuracy(client, game_id)
    assert after != before
    assert stored_accuracy(again, game_id)[2] == accuracy_key()


def test_lista_nao_faz_consulta_nova_nem_le_moves_ou_pgn_por_causa_da_precisao(tmp_path, monkeypatch):
    app = build_app(tmp_path)
    seed_all(app)
    statements = []
    engine = app.state.session_factory.kw["bind"]

    def hook(conn, cursor, statement, *rest):
        statements.append(statement)

    with TestClient(app) as client:
        for name in ("index_manager", "puzzle_manager", "class_count_manager"):
            getattr(app.state, name).wait(30)
        event.listen(engine, "before_cursor_execute", hook)
        try:
            assert client.get("/api/games", params={"limit": 100}).status_code == 200
        finally:
            event.remove(engine, "before_cursor_execute", hook)
    assert len(statements) == 3
    assert sum("FROM moves" in statement for statement in statements) == 1
    without_tail = [statement.replace("substr(games.pgn", "substr(") for statement in statements]
    assert not any("games.pgn" in statement or "raw_json" in statement for statement in without_tail)


def test_precisao_nao_filtra_nem_ordena(tmp_path):
    app = build_app(tmp_path)
    seed_all(app)
    with TestClient(app) as client:
        settle(app)
        plain = client.get("/api/games", params={"limit": 100}).json()
        for params in ({"accuracy": 80}, {"order": "accuracy"}, {"sort": "accuracy"}):
            assert client.get("/api/games", params={"limit": 100, **params}).json() == plain


def test_precisao_nao_poe_fen_nem_nomes_no_log(tmp_path, caplog):
    app = build_app(tmp_path)
    seed_all(app)
    caplog.set_level(logging.DEBUG)
    with TestClient(app):
        settle(app)
    assert "rnbqkbnr" not in caplog.text and "KQkq" not in caplog.text
