"""Etapa 9: modos de análise (full e fast), complemento das partidas já analisadas e a corrida com a análise nova."""

import threading
from datetime import datetime

import chess
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.db.models import Game, GameAnalysis, Move
from app.main import create_app
from app.services.chesscom import ChessComClient
from app.services.analise import CURRENT_ANALYSIS_VERSION
from app.services.classes import ClassRules
from app.services.classificador import Evaluation
from app.services.stockfish import EngineCrashed, EngineNotFound, LineResult, PositionResult
from tests.conftest import make_pgn
from tests.puzzle_support import FakeLineEngine, seed_game

NOW = datetime(2026, 12, 9, 12, 0)
PUZZLE_VERSION = "1:mistake=10:3:10:14:18"
UCIS = ["e2e4", "e7e5", "g1f3", "b8c6"]
OLD_MOVE_COLUMNS = (
    "ply", "move_number", "color", "san", "uci", "fen_before", "eval_before_cp", "eval_before_mate",
    "eval_after_cp", "eval_after_mate", "best_uci", "best_san", "phase", "win_chance_loss",
)
RETI_FEN = "rnb1kb1r/pp3ppp/2p5/4q3/4n3/3Q4/PPPB1PPP/2KR1BNR w kq - 0 9"
RETI_PGN = make_pgn(fen=RETI_FEN, moves="9. Qd8+ Kxd8 10. Bg5+ Ke8 11. Rd8# 1-0", result="1-0")
RETI_SCRIPT = "d3d8 e8d8 d2g5 d8e8 d1d8".split()
RETI_LINE = [chess.Move.from_uci(u) for u in "e8d8 d2g5 d8e8 d1d8".split()]
FORCED_FEN = "7k/8/8/8/8/8/R7/K6r w - - 0 1"
FORCED_PGN = make_pgn(fen=FORCED_FEN, moves="1. Kb2 *", result="*")


class RecordingEngine:
    """Motor falso de análise: registra as chamadas e pode travar ou falhar nas buscas extras."""

    name = "FakeStockfish 1.0"
    calls: list[tuple] = []
    gate: threading.Event | None = None
    entered = threading.Event()
    crash = False
    second_cp = -20
    lines: dict[str, list[chess.Move]] = {}
    script: list[str] = []
    wrong_best: set[int] = set()
    eval_gate: threading.Event | None = None
    eval_entered = threading.Event()
    empty_lines = False
    crash_measure = False
    stack_sizes: list[int] = []
    measure_gate: threading.Event | None = None
    measure_entered = threading.Event()

    @classmethod
    def reset(cls) -> None:
        cls.calls = []
        cls.gate = None
        cls.entered = threading.Event()
        cls.crash = False
        cls.second_cp = -20
        cls.lines = {}
        cls.script = list(UCIS)
        cls.wrong_best = set()
        cls.eval_gate = None
        cls.eval_entered = threading.Event()
        cls.empty_lines = False
        cls.crash_measure = False
        cls.stack_sizes = []
        cls.measure_gate = None
        cls.measure_entered = threading.Event()

    def new_game(self) -> None:
        self.calls.append(("new_game",))

    def evaluate(self, board: chess.Board) -> PositionResult:
        self.calls.append(("evaluate", board.fen()))
        self.eval_entered.set()
        if self.eval_gate is not None:
            self.eval_gate.wait(30)
        ply = len(board.move_stack)
        if ply < len(self.script) and ply not in self.wrong_best:
            return PositionResult(Evaluation(cp=20), chess.Move.from_uci(self.script[ply]))
        return PositionResult(Evaluation(cp=20), next(m for m in board.legal_moves if m.uci() != (self.script[ply] if ply < len(self.script) else "")))

    def evaluate_moves(self, board: chess.Board, moves: list[chess.Move], depth: int) -> LineResult:
        self.calls.append(("moves", board.fen(), depth))
        self.entered.set()
        if self.gate is not None:
            self.gate.wait(30)
        if self.crash:
            raise EngineCrashed("caiu")
        return LineResult(Evaluation(cp=self.second_cp), [moves[0]])

    def evaluate_lines(self, board: chess.Board, count: int) -> list[LineResult]:
        self.calls.append(("lines", board.fen()))
        if self.empty_lines:
            return []
        pv = self.lines.get(board.fen()) or [next(iter(board.legal_moves))]
        return [LineResult(Evaluation(cp=20), pv)]

    def evaluate_lines_at(self, board: chess.Board, count: int, depth: int) -> list[LineResult]:
        self.calls.append(("lines_at", board.fen(), depth))
        self.stack_sizes.append(len(board.move_stack))
        self.measure_entered.set()
        if self.measure_gate is not None:
            self.measure_gate.wait(30)
        if self.crash_measure:
            raise EngineCrashed("caiu")
        if self.empty_lines:
            return []
        pv = self.lines.get(board.fen()) or [next(iter(board.legal_moves))]
        return [LineResult(Evaluation(cp=20), pv, depth)]

    def close(self) -> None:
        pass

    @classmethod
    def count(cls, kind: str) -> int:
        return sum(1 for call in cls.calls if call[0] == kind)


@pytest.fixture(autouse=True)
def fresh_engine():
    RecordingEngine.reset()


def build(tmp_path, engine_factory=RecordingEngine, workers=1, **settings):
    return create_app(
        Settings(username="alice", database_url=f"sqlite:///{tmp_path / 'c.db'}", analysis_workers=workers, **settings),
        client_factory=lambda: ChessComClient(transport=httpx.MockTransport(lambda _: httpx.Response(404)), sleep=lambda _: None),
        clock=lambda: NOW,
        engine_factory=engine_factory,
        puzzle_engine_factory=lambda: FakeLineEngine(),
    )


def seed_old(app, count=1, **options):
    options.setdefault("losses", {2: 7.5, 3: 12.25})
    return [
        seed_game(app, UCIS, uuid=f"g{n}", end_time=datetime(2026, 12, n + 1, 12, 0), puzzle_version=PUZZLE_VERSION, engine_version=RecordingEngine.name, **options)
        for n in range(count)
    ]


def snapshot(app, game_id):
    with app.state.session_factory() as session:
        moves = session.scalars(select(Move).where(Move.game_id == game_id).order_by(Move.ply)).all()
        analysis = session.get(GameAnalysis, game_id)
        return (
            [tuple(getattr(m, name) for name in OLD_MOVE_COLUMNS) for m in moves],
            (analysis.status, analysis.engine_version, analysis.depth, analysis.analyzed_at, analysis.puzzle_version),
        )


def new_columns(app, game_id):
    with app.state.session_factory() as session:
        moves = session.scalars(select(Move).where(Move.game_id == game_id).order_by(Move.ply)).all()
        version = session.get(GameAnalysis, game_id).analysis_version
        return version, [
            (m.eval_second_cp, m.eval_second_mate, m.sacrifice_value, m.sacrifice_loss, m.sacrifice_depth) for m in moves
        ]


def wait_idle(app):
    assert app.state.analysis_manager.wait(60), "a análise não terminou"


def test_completar_preenche_so_as_colunas_novas_e_nao_toca_no_resto(tmp_path):
    app = build(tmp_path)
    [game_id] = seed_old(app)
    before = snapshot(app, game_id)
    with TestClient(app) as client:
        response = client.post("/api/analysis/complete")
        assert response.status_code == 202
        assert response.json()["params"] == {
            "limit": 100, "time_class": None, "retry_failed": False, "mode": "full", "kind": "complete",
        }
        wait_idle(app)
        status = client.get("/api/analysis").json()
    assert status["state"] == "completed"
    assert status["progress"] == {"games_total": 1, "games_done": 1, "games_failed": 0}
    assert snapshot(app, game_id) == before
    version, columns = new_columns(app, game_id)
    assert version == CURRENT_ANALYSIS_VERSION
    assert columns == [(-20, None, 0, None, None)] * 4
    assert RecordingEngine.count("evaluate") == 0


def test_completar_nao_regera_puzzles_nem_avisa_a_geracao(tmp_path):
    app = build(tmp_path)
    [game_id] = seed_old(app)
    with TestClient(app) as client:
        client.post("/api/analysis/complete")
        wait_idle(app)
    with app.state.session_factory() as session:
        assert session.get(GameAnalysis, game_id).puzzle_version == PUZZLE_VERSION


def test_completar_nao_avisa_a_geracao_de_puzzles_mas_analise_nova_avisa(tmp_path):
    app = build(tmp_path)
    [old_id] = seed_old(app)
    new_id = seed_game(app, UCIS, uuid="nova", analysis=None)
    manager = app.state.analysis_manager
    notices = []
    manager._on_game_analyzed = lambda: notices.append(1)
    with TestClient(app) as client:
        client.post("/api/analysis/complete")
        wait_idle(app)
        assert notices == []
        client.post(f"/api/games/{new_id}/analysis")
        wait_idle(app)
    assert notices == [1]
    assert old_id


def test_completar_sem_pendencia_termina_na_hora(tmp_path):
    app = build(tmp_path)
    seed_old(app, analysis_version=CURRENT_ANALYSIS_VERSION)
    with TestClient(app) as client:
        response = client.post("/api/analysis/complete")
        wait_idle(app)
        body = client.get("/api/analysis").json()
    assert response.status_code == 202
    assert body["state"] == "completed" and body["progress"]["games_total"] == 0
    assert RecordingEngine.calls == []


def test_pending_review_conta_as_partidas_na_versao_1(tmp_path):
    app = build(tmp_path)
    seed_old(app, count=2)
    seed_game(app, UCIS, uuid="v2", analysis_version=2)
    seed_game(app, UCIS, uuid="nova", analysis=None)
    with TestClient(app) as client:
        body = client.get("/api/analysis").json()
        assert body["pending_review"] == 2 and body["pending_games"] == 1 and body["pending_sacrifice"] == 1
        client.post("/api/analysis/complete")
        wait_idle(app)
        body = client.get("/api/analysis").json()
        assert body["pending_review"] == 0 and body["pending_sacrifice"] == 0


def test_completar_respeita_limit_e_time_class_e_vai_dos_mais_recentes(tmp_path):
    app = build(tmp_path)
    ids = seed_old(app, count=3)
    with TestClient(app) as client:
        client.post("/api/analysis/complete?limit=1")
        wait_idle(app)
        assert client.post("/api/analysis/complete?time_class=bullet").status_code == 202
        wait_idle(app)
    versions = [new_columns(app, game_id)[0] for game_id in ids]
    assert versions == [1, 1, CURRENT_ANALYSIS_VERSION]


def test_complemento_retoma_de_onde_parou(tmp_path):
    app = build(tmp_path)
    ids = seed_old(app, count=3)
    RecordingEngine.gate = threading.Event()
    with TestClient(app) as client:
        client.post("/api/analysis/complete")
        assert RecordingEngine.entered.wait(10)
        client.post("/api/analysis/stop")
        RecordingEngine.gate.set()
        wait_idle(app)
        assert client.get("/api/analysis").json()["state"] == "stopped"
        assert [new_columns(app, g)[0] for g in ids] == [1, 1, 1]
        assert client.get("/api/analysis").json()["pending_review"] == 3
        RecordingEngine.gate = None
        client.post("/api/analysis/complete")
        wait_idle(app)
    assert [new_columns(app, g)[0] for g in ids] == [CURRENT_ANALYSIS_VERSION] * 3


def test_durante_o_complemento_a_partida_continua_done_e_com_os_lances(tmp_path):
    app = build(tmp_path)
    [game_id] = seed_old(app)
    RecordingEngine.gate = threading.Event()
    with TestClient(app) as client:
        client.post("/api/analysis/complete")
        assert RecordingEngine.entered.wait(10)
        detail = client.get(f"/api/games/{game_id}").json()
        listed = client.get("/api/games").json()["games"][0]
        assert detail["game"]["analysis_status"] == "done" and detail["game"]["reanalysis"] == "analyzing"
        assert listed["analysis_status"] == "done" and listed["reanalysis"] == "analyzing"
        assert detail["game"]["analysis_version"] == 1
        assert detail["review"]["available"] is False
        assert all(m["eval_after"] is not None for m in detail["moves"])
        RecordingEngine.gate.set()
        wait_idle(app)
        after = client.get(f"/api/games/{game_id}").json()
    assert after["game"]["reanalysis"] is None and after["game"]["analysis_version"] == CURRENT_ANALYSIS_VERSION
    assert after["review"]["available"] is True
    assert [m["move_class"] for m in after["moves"]] == ["best", "inaccuracy", "mistake", "best"]


def test_partida_esperando_na_fila_do_complemento_fica_queued_so_em_reanalysis(tmp_path):
    app = build(tmp_path)
    ids = seed_old(app, count=2)
    RecordingEngine.gate = threading.Event()
    with TestClient(app) as client:
        client.post("/api/analysis/complete")
        assert RecordingEngine.entered.wait(10)
        states = {g["id"]: (g["analysis_status"], g["reanalysis"]) for g in client.get("/api/games").json()["games"]}
        assert sorted(states.values()) == [("done", "analyzing"), ("done", "queued")]
        RecordingEngine.gate.set()
        wait_idle(app)
    assert ids


def test_falha_do_motor_deixa_a_partida_como_estava_e_conta_como_falha(tmp_path):
    app = build(tmp_path)
    [game_id] = seed_old(app)
    before = snapshot(app, game_id)
    RecordingEngine.crash = True
    with TestClient(app) as client:
        client.post("/api/analysis/complete")
        wait_idle(app)
        status = client.get("/api/analysis").json()
    assert status["progress"] == {"games_total": 1, "games_done": 0, "games_failed": 1}
    assert snapshot(app, game_id) == before
    assert new_columns(app, game_id) == (1, [(None, None, None, None, None)] * 4)
    with app.state.session_factory() as session:
        assert session.get(GameAnalysis, game_id).status == "done"
    RecordingEngine.crash = False
    with TestClient(app) as client:
        client.post("/api/analysis/complete")
        wait_idle(app)
    assert new_columns(app, game_id)[0] == CURRENT_ANALYSIS_VERSION


def test_pgn_diferente_dos_lances_gravados_falha_sem_gravar(tmp_path):
    app = build(tmp_path)
    [game_id] = seed_old(app)
    with app.state.session_factory.begin() as session:
        session.get(Game, game_id).pgn = make_pgn(moves="1. d4 d5 2. c4 e6 1-0")
    with TestClient(app) as client:
        client.post("/api/analysis/complete")
        wait_idle(app)
        assert client.get("/api/analysis").json()["progress"]["games_failed"] == 1
    assert new_columns(app, game_id)[0] == 1


def test_analise_nova_no_meio_descarta_o_resultado_do_complemento(tmp_path):
    app = build(tmp_path)
    [game_id] = seed_old(app)
    manager = app.state.analysis_manager
    with app.state.session_factory() as session:
        seen = session.get(GameAnalysis, game_id).analyzed_at
    manager._save(game_id, "SF novo", [], error=None, analysis_version=1)
    from app.services.analise import MoveExtras
    assert manager._save_completion(game_id, seen, {1: MoveExtras(Evaluation(cp=5), 3)}) is False
    with app.state.session_factory() as session:
        assert session.get(GameAnalysis, game_id).analysis_version == 1
        assert session.scalar(select(Move).where(Move.game_id == game_id)) is None


def test_completar_ja_completa_nao_regrava(tmp_path):
    app = build(tmp_path)
    [game_id] = seed_old(app)
    manager = app.state.analysis_manager
    with app.state.session_factory() as session:
        seen = session.get(GameAnalysis, game_id).analyzed_at
    from app.services.analise import MoveExtras
    assert manager._save_completion(game_id, seen, {1: MoveExtras(None, 0)}) is True
    assert manager._save_completion(game_id, seen, {1: MoveExtras(Evaluation(cp=9), 5)}) is False
    assert new_columns(app, game_id)[1][0] == (None, None, 0, None, None)


def test_completar_em_andamento_responde_409_e_sem_motor_503(tmp_path):
    app = build(tmp_path)
    seed_old(app)
    RecordingEngine.gate = threading.Event()
    with TestClient(app) as client:
        client.post("/api/analysis/complete")
        assert RecordingEngine.entered.wait(10)
        for path in ("/api/analysis/complete", "/api/analysis"):
            response = client.post(path)
            assert response.status_code == 409 and response.json()["error"]["code"] == "analysis_in_progress"
        RecordingEngine.gate.set()
        wait_idle(app)

    def missing():
        raise EngineNotFound("sem stockfish")

    other = build(tmp_path / "x" if (tmp_path / "x").mkdir() is None else tmp_path, engine_factory=missing)
    with TestClient(other) as client:
        response = client.post("/api/analysis/complete")
    assert response.status_code == 503 and response.json()["error"]["code"] == "engine_not_found"


def test_completar_sem_usuario_configurado_responde_409(tmp_path):
    app = create_app(
        Settings(username=None, database_url=f"sqlite:///{tmp_path / 'u.db'}"),
        engine_factory=RecordingEngine,
    )
    with TestClient(app) as client:
        response = client.post("/api/analysis/complete")
    assert response.status_code == 409 and response.json()["error"]["code"] == "user_not_configured"


def test_parametros_invalidos_dao_422(tmp_path):
    app = build(tmp_path)
    [game_id] = seed_old(app)
    with TestClient(app) as client:
        for path in (
            "/api/analysis?mode=turbo", "/api/analysis?mode=FULL", "/api/analysis/complete?limit=0", "/api/analysis/complete?limit=10001",
            "/api/analysis/complete?time_class=x", f"/api/games/{game_id}/analysis?mode=turbo", f"/api/games/{game_id}/analysis?mode=Fast",
        ):
            response = client.post(path)
            assert response.status_code == 422 and response.json()["error"]["code"] == "invalid_parameter", path


def test_uma_partida_na_versao_1_com_mode_full_e_completada_e_sem_mode_nao_faz_nada(tmp_path):
    app = build(tmp_path)
    [game_id] = seed_old(app)
    with TestClient(app) as client:
        nothing = client.post(f"/api/games/{game_id}/analysis")
        assert nothing.status_code == 200 and nothing.json()["analysis_status"] == "done"
        assert RecordingEngine.calls == []
        response = client.post(f"/api/games/{game_id}/analysis?mode=full")
        assert response.status_code == 202
        assert response.json()["analysis_status"] in ("queued", "analyzing", "done")
        wait_idle(app)
        again = client.post(f"/api/games/{game_id}/analysis?mode=full")
        assert again.status_code == 200
    assert new_columns(app, game_id)[0] == CURRENT_ANALYSIS_VERSION


def test_uma_partida_avulsa_entra_na_frente_de_um_complemento_em_andamento(tmp_path):
    app = build(tmp_path)
    ids = seed_old(app, count=3)
    RecordingEngine.gate = threading.Event()
    with TestClient(app) as client:
        client.post("/api/analysis/complete")
        assert RecordingEngine.entered.wait(10)
        queued = [g["id"] for g in client.get("/api/games").json()["games"] if g["reanalysis"] == "queued"]
        last = queued[-1]
        response = client.post(f"/api/games/{last}/analysis?mode=full")
        assert response.status_code == 202 and response.json()["analysis_status"] == "queued"
        assert client.get("/api/analysis").json()["progress"]["games_total"] == 3
        RecordingEngine.gate.set()
        wait_idle(app)
    assert [new_columns(app, g)[0] for g in ids] == [CURRENT_ANALYSIS_VERSION] * 3


def test_analise_nova_no_modo_full_grava_versao_2_e_as_colunas(tmp_path):
    app = build(tmp_path)
    game_id = seed_game(app, UCIS, analysis=None)
    with TestClient(app) as client:
        assert client.post(f"/api/games/{game_id}/analysis?mode=full").status_code == 202
        wait_idle(app)
    version, columns = new_columns(app, game_id)
    assert version == CURRENT_ANALYSIS_VERSION
    assert columns == [(-20, None, 0, None, None)] * 4
    assert RecordingEngine.count("moves") == 4


def test_analise_nova_no_modo_fast_nao_faz_buscas_extras_e_grava_versao_1(tmp_path):
    app = build(tmp_path)
    game_id = seed_game(app, UCIS, analysis=None)
    with TestClient(app) as client:
        client.post(f"/api/games/{game_id}/analysis?mode=fast")
        wait_idle(app)
    assert new_columns(app, game_id) == (1, [(None, None, None, None, None)] * 4)
    assert RecordingEngine.count("moves") == 0 and RecordingEngine.count("lines") == 0


def test_o_modo_padrao_vem_do_env_e_a_chamada_vale_mais(tmp_path):
    app = build(tmp_path, analysis_mode="fast")
    ids = [seed_game(app, UCIS, uuid=name, analysis=None) for name in ("a", "b")]
    with TestClient(app) as client:
        client.post(f"/api/games/{ids[0]}/analysis")
        wait_idle(app)
        client.post(f"/api/games/{ids[1]}/analysis?mode=full")
        wait_idle(app)
        started = client.post("/api/analysis?mode=full").json()
    assert new_columns(app, ids[0])[0] == 1 and new_columns(app, ids[1])[0] == CURRENT_ANALYSIS_VERSION
    assert started["params"]["mode"] == "full" and started["params"]["kind"] == "new"


def test_analise_em_lote_usa_o_modo_do_env(tmp_path):
    app = build(tmp_path, analysis_mode="fast")
    game_id = seed_game(app, UCIS, analysis=None)
    with TestClient(app) as client:
        body = client.post("/api/analysis").json()
        wait_idle(app)
    assert body["params"]["mode"] == "fast"
    assert new_columns(app, game_id)[0] == 1


def test_lance_forcado_nao_tem_segunda_linha(tmp_path):
    RecordingEngine.script = ["a1b2"]
    app = build(tmp_path)
    game_id = seed_game(app, ["e2e4"], analysis=None)
    with app.state.session_factory.begin() as session:
        session.get(Game, game_id).pgn = FORCED_PGN
    with TestClient(app) as client:
        client.post(f"/api/games/{game_id}/analysis?mode=full")
        wait_idle(app)
    assert new_columns(app, game_id) == (CURRENT_ANALYSIS_VERSION, [(None, None, 0, None, None)])
    assert RecordingEngine.count("moves") == 0


def test_so_busca_a_segunda_linha_onde_o_jogador_jogou_o_melhor_lance(tmp_path):
    RecordingEngine.wrong_best = {0, 2}
    app = build(tmp_path)
    game_id = seed_game(app, UCIS, analysis=None)
    with TestClient(app) as client:
        client.post(f"/api/games/{game_id}/analysis?mode=full")
        wait_idle(app)
    version, columns = new_columns(app, game_id)
    assert version == CURRENT_ANALYSIS_VERSION
    assert columns == [(None, None, 0, None, None), (-20, None, 0, None, None), (None, None, 0, None, None), (-20, None, 0, None, None)]


def reti_game(tmp_path, lines):
    RecordingEngine.lines = lines
    RecordingEngine.script = RETI_SCRIPT
    app = build(tmp_path)
    game_id = seed_game(app, ["e2e4"], analysis=None)
    with app.state.session_factory.begin() as session:
        session.get(Game, game_id).pgn = RETI_PGN
    with TestClient(app) as client:
        client.post(f"/api/games/{game_id}/analysis?mode=full")
        wait_idle(app)
        return client.get(f"/api/games/{game_id}").json()


QUEEN_TAKES = [chess.Move.from_uci("d3d8")]


def test_sacrificio_de_verdade_Reti_e_medido_a_profundidade_pedida_na_mesma_busca(tmp_path):
    detail = reti_game(tmp_path, {RETI_FEN: QUEEN_TAKES})
    first = detail["moves"][0]
    assert first["sacrifice_value"] == 9 and first["is_sacrifice"] is True and first["move_class"] == "brilliant"
    assert first["sacrifice_loss"] == 0.0 and first["sacrifice_depth"] == 18
    assert ("lines_at", RETI_FEN, 18) in RecordingEngine.calls
    assert all(m["sacrifice_value"] is not None for m in detail["moves"])


def test_so_os_candidatos_sao_medidos_e_o_motor_comeca_um_jogo_novo_antes_de_cada_medida(tmp_path):
    detail = reti_game(tmp_path, {RETI_FEN: QUEEN_TAKES})
    measured = [call for call in RecordingEngine.calls if call[0] == "lines_at"]
    candidates = {m["fen_before"] for m in detail["moves"] if m["sacrifice_value"]}
    assert measured and {call[1] for call in measured} <= candidates
    for index, call in enumerate(RecordingEngine.calls):
        if call[0] == "lines_at":
            assert RecordingEngine.calls[index - 1] == ("new_game",)


def test_material_que_volta_na_linha_nao_tira_o_sacrificio(tmp_path):
    detail = reti_game(tmp_path, {RETI_FEN: QUEEN_TAKES})
    assert detail["moves"][0]["sacrifice_value"] == 9
    assert RecordingEngine.count("lines") == 0


def test_lance_fora_das_quatro_linhas_grava_a_profundidade_e_perda_nula(tmp_path):
    other = [chess.Move.from_uci("d3a3")]
    detail = reti_game(tmp_path, {RETI_FEN: other})
    first = detail["moves"][0]
    assert first["sacrifice_value"] == 9 and first["sacrifice_loss"] is None and first["sacrifice_depth"] == 18
    assert first["is_sacrifice"] is False and first["move_class"] != "brilliant"


def test_partida_nova_sem_mode_usa_o_padrao_do_env_e_nao_o_da_execucao_em_andamento(tmp_path):
    app = build(tmp_path, analysis_mode="fast")
    [old_id] = seed_old(app)
    new_id = seed_game(app, UCIS, uuid="nova", analysis=None)
    RecordingEngine.gate = threading.Event()
    with TestClient(app) as client:
        client.post("/api/analysis/complete")
        assert RecordingEngine.entered.wait(10)
        assert client.post(f"/api/games/{new_id}/analysis").status_code == 202
        RecordingEngine.gate.set()
        wait_idle(app)
    assert new_columns(app, old_id)[0] == CURRENT_ANALYSIS_VERSION
    assert new_columns(app, new_id) == (1, [(None, None, None, None, None)] * 4)


def test_o_inverso_execucao_fast_com_padrao_full(tmp_path):
    app = build(tmp_path, analysis_mode="full")
    batch_id = seed_game(app, UCIS, uuid="lote", analysis=None)
    single_id = seed_game(app, UCIS, uuid="avulsa", analysis=None, end_time=datetime(2026, 11, 1, 12, 0))
    RecordingEngine.eval_gate = threading.Event()
    with TestClient(app) as client:
        started = client.post("/api/analysis?limit=1&mode=fast").json()
        assert started["params"]["mode"] == "fast"
        assert RecordingEngine.eval_entered.wait(10)
        assert client.post(f"/api/games/{single_id}/analysis").status_code == 202
        RecordingEngine.eval_gate.set()
        wait_idle(app)
    assert new_columns(app, batch_id)[0] == 1
    assert new_columns(app, single_id)[0] == CURRENT_ANALYSIS_VERSION


def test_linha_vazia_do_motor_deixa_o_lance_sem_medida_e_is_sacrifice_nulo(tmp_path):
    RecordingEngine.empty_lines = True
    detail = reti_game(tmp_path, {})
    first = detail["moves"][0]
    assert first["sacrifice_value"] == 9 and first["sacrifice_loss"] is None and first["sacrifice_depth"] is None
    assert first["is_sacrifice"] is None and first["move_class"] != "brilliant"
    assert RecordingEngine.count("lines_at") >= 1


QUEEN_SACRIFICE = "e2e4 d7d6 d1g4".split()


def test_completar_mede_so_o_candidato_com_as_avaliacoes_ja_guardadas(tmp_path):
    board = chess.Board()
    for uci in QUEEN_SACRIFICE[:-1]:
        board.push_uci(uci)
    before_fen = board.fen()
    RecordingEngine.lines = {before_fen: [chess.Move.from_uci("d1g4")]}
    app = build(tmp_path)
    game_id = seed_game(
        app, QUEEN_SACRIFICE, analysis_version=1, puzzle_version=PUZZLE_VERSION, engine_version=RecordingEngine.name
    )
    with TestClient(app) as client:
        client.post("/api/analysis/complete")
        wait_idle(app)
    version, columns = new_columns(app, game_id)
    assert version == CURRENT_ANALYSIS_VERSION
    assert columns[-1][2:] == (9, 0.0, 18)
    assert all(column[3:] == (None, None) for column in columns[:-1])
    assert [call for call in RecordingEngine.calls if call[0] == "lines_at"] == [("lines_at", before_fen, 18)]
    assert RecordingEngine.count("evaluate") == 0


QUEEN_LOST = QUEEN_SACRIFICE + ["c8g4"]


def seeded_queen_game(app):
    return seed_game(
        app, QUEEN_LOST, analysis_version=1, puzzle_version=PUZZLE_VERSION, engine_version=RecordingEngine.name
    )


def test_queda_do_motor_na_medida_deixa_a_partida_como_estava_e_conta_como_falha(tmp_path):
    RecordingEngine.crash_measure = True
    app = build(tmp_path)
    game_id = seeded_queen_game(app)
    before = snapshot(app, game_id)
    with TestClient(app) as client:
        client.post("/api/analysis/complete")
        wait_idle(app)
        status = client.get("/api/analysis").json()
    assert status["progress"] == {"games_total": 1, "games_done": 0, "games_failed": 1}
    assert snapshot(app, game_id) == before
    assert new_columns(app, game_id) == (1, [(None, None, None, None, None)] * 4)


def test_parar_no_meio_da_medida_descarta_a_partida(tmp_path):
    RecordingEngine.measure_gate = threading.Event()
    app = build(tmp_path)
    game_id = seeded_queen_game(app)
    before = snapshot(app, game_id)
    with TestClient(app) as client:
        client.post("/api/analysis/complete")
        assert RecordingEngine.measure_entered.wait(10)
        client.post("/api/analysis/stop")
        RecordingEngine.measure_gate.set()
        wait_idle(app)
    assert snapshot(app, game_id) == before
    assert new_columns(app, game_id) == (1, [(None, None, None, None, None)] * 4)


def test_a_medida_da_analise_nova_recebe_o_tabuleiro_com_a_pilha_de_lances(tmp_path):
    app = build(tmp_path)
    game_id = seed_game(app, QUEEN_LOST, analysis=None)
    with TestClient(app) as client:
        client.post(f"/api/games/{game_id}/analysis?mode=full")
        wait_idle(app)
    assert RecordingEngine.stack_sizes == [2]


CUSTOM_RULES = ClassRules(sacrifice_depth=14, brilliant_max_loss=2.0)


def measured_depths():
    return [call[2] for call in RecordingEngine.calls if call[0] == "lines_at"]


def test_analise_nova_mede_o_sacrificio_na_profundidade_do_env(tmp_path):
    app = build(tmp_path, class_rules=CUSTOM_RULES)
    game_id = seed_game(app, QUEEN_LOST, analysis=None)
    with TestClient(app) as client:
        client.post(f"/api/games/{game_id}/analysis?mode=full")
        wait_idle(app)
    assert measured_depths() == [14]
    assert new_columns(app, game_id)[1][2][4] == 14


def test_completar_a_versao_1_mede_o_sacrificio_na_profundidade_do_env(tmp_path):
    app = build(tmp_path, class_rules=CUSTOM_RULES)
    game_id = seeded_queen_game(app)
    with TestClient(app) as client:
        client.post("/api/analysis/complete")
        wait_idle(app)
    assert measured_depths() == [14]
    assert new_columns(app, game_id)[1][2][4] == 14
