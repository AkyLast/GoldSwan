"""Testes da etapa 3: rotas de partidas e fila de análise.

Sem rede: monta o app com MockTransport e motor falso (FakeEngine); as partidas
são inseridas direto no banco SQLite temporário (modelo de
test_stats_errors_and_worst_moves.py). Nada de produção é alterado.
"""

from datetime import datetime, timezone
import threading

import pytest

import httpx
import chess
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.config import Settings
from app.db.models import Game, GameAnalysis, Move
from app.main import create_app
from app.services.chesscom import ChessComClient
from app.services.classificador import Evaluation
from app.services.indice import INDEX_VERSION
from app.services.stockfish import PositionResult
from tests.conftest import make_pgn
from tests.classificacao_support import FullModeMixin

MAX_ID = 2**63 - 1
FEN_INICIAL = chess.STARTING_FEN
AGORA = datetime(2026, 12, 8, 12, 0)


class FakeEngine(FullModeMixin):
    name = "FakeStockfish 1.0"

    def __init__(self, evaluator=None):
        self._evaluator = evaluator
        self.closed = False
        self.new_game_calls = 0

    def new_game(self) -> None:
        self.new_game_calls += 1

    def evaluate(self, board: chess.Board) -> PositionResult:
        if self._evaluator is not None:
            return self._evaluator(board)
        return PositionResult(Evaluation(cp=20), next(iter(board.legal_moves)))

    def close(self) -> None:
        self.closed = True


def _build_app(tmp_path, *, engine_factory=None, username="alice", workers=2, clock=None):
    db_path = tmp_path / f"{username}.db"
    return create_app(
        Settings(username=username, database_url=f"sqlite:///{db_path}", analysis_workers=workers),
        client_factory=lambda: ChessComClient(
            transport=httpx.MockTransport(lambda _: httpx.Response(404)), sleep=lambda _: None
        ),
        clock=clock or (lambda: AGORA),
        engine_factory=engine_factory,
    )


def _ts(mes: int, dia: int, hora: int = 12) -> datetime:
    return datetime(2026, mes, dia, hora, 0)


def _game(
    *,
    uuid: str,
    end_time: datetime,
    username: str = "alice",
    color: str = "white",
    opponent: str = "bob",
    result: str = "loss",
    time_class: str = "rapid",
    opening_name: str = "Italian Game",
    opening_family: str = "Italian Game",
    eco: str | None = "C50",
    pgn: str | None = None,
) -> dict:
    return dict(
        username=username,
        uuid=uuid,
        url=f"https://www.chess.com/game/live/{uuid}",
        end_time=end_time,
        color=color,
        opponent=opponent,
        user_rating=1500,
        opponent_rating=1500,
        result=result,
        result_detail="checkmated" if result == "loss" else "win",
        rated=True,
        time_class=time_class,
        time_control="600",
        eco=eco,
        eco_url=None,
        opening_name=opening_name,
        opening_family=opening_family,
        pgn=pgn or make_pgn(),
        raw_json="{}",
        index_version=INDEX_VERSION,  # nomes semeados à mão: o preenchimento não os refaz
    )


def _move(
    game_id: int,
    ply: int,
    *,
    color: str,
    san: str,
    uci: str,
    phase: str,
    win_chance_loss: float,
    best_uci: str | None = "d2d4",
    best_san: str | None = "d4",
) -> Move:
    return Move(
        game_id=game_id,
        ply=ply,
        move_number=(ply + 1) // 2,
        color=color,
        san=san,
        uci=uci,
        fen_before=FEN_INICIAL,
        phase=phase,
        eval_before_cp=20,
        eval_before_mate=None,
        eval_after_cp=10,
        eval_after_mate=None,
        best_uci=best_uci,
        best_san=best_san,
        win_chance_loss=win_chance_loss,
    )


def _seed(app, rows, analyses=(), moves=()):
    with app.state.session_factory.begin() as session:
        objs = [Game(**row) for row in rows]
        session.add_all(objs)
        session.flush()
        ids = [o.id for o in objs]
        for game_id, status in analyses:
            session.add(
                GameAnalysis(
                    game_id=game_id,
                    status=status,
                    error=None,
                    engine_version="FakeStockfish 1.0",
                    depth=8,
                    analyzed_at=AGORA.replace(tzinfo=None),
                )
            )
        session.add_all(moves)
        session.flush()
    return ids


# ---------------------------------------------------------------- GET /api/games


def test_listagem_banco_vazio(tmp_path):
    app = _build_app(tmp_path)
    with TestClient(app) as client:
        app.state.class_count_manager.wait(10)  # a recontagem em segundo plano (etapa 10) termina logo
        res = client.get("/api/games")
        assert res.status_code == 200
        assert res.json() == {
            "total": 0, "limit": 20, "offset": 0, "games": [],
            "classes_index": {"state": "idle", "pending_games": 0},
        }

        det = client.get("/api/games/1")
        assert det.status_code == 404
        assert det.json()["error"]["code"] == "game_not_found"

        post = client.post("/api/games/1/analysis")
        assert post.status_code == 404
        assert post.json()["error"]["code"] == "game_not_found"


def test_listagem_ordenada_mais_recente_primeiro(tmp_path):
    app = _build_app(tmp_path)
    rows = [
        _game(uuid=f"g{i}", end_time=_ts(12, i), opponent=f"adv{i}", result=r)
        for i, r in enumerate(("win", "draw", "loss", "win", "draw"), start=1)
    ]
    ids = _seed(app, rows)
    with TestClient(app) as client:
        data = client.get("/api/games").json()
        assert data["total"] == 5
        assert [g["id"] for g in data["games"]] == list(reversed(ids))
        item = data["games"][0]
        assert item == {
            "id": ids[-1],
            "url": f"https://www.chess.com/game/live/g5",
            "end_time": "2026-12-05T12:00:00Z",
            "color": "white",
            "opponent": "adv5",
            "user_rating": 1500,
            "opponent_rating": 1500,
            "result": "draw",
            "time_class": "rapid",
            "time_control": "600",
            "rated": True,
            "eco": "C50",
            "opening_name": "Italian Game",
            "opening_family": "Italian Game",
            "move_count": 2,
            "analysis_status": "pending",
            "errors": None,
            "analysis_version": None,
            "reanalysis": None,
            "classes": None,
            "accuracy": None,
        }


def test_paginacao(tmp_path):
    app = _build_app(tmp_path)
    rows = [_game(uuid=f"g{i}", end_time=_ts(12, i)) for i in range(1, 8)]
    _seed(app, rows)
    with TestClient(app) as client:
        p1 = client.get("/api/games?limit=3").json()
        assert p1["total"] == 7
        assert p1["limit"] == 3
        assert p1["offset"] == 0
        assert [g["id"] for g in p1["games"]] == [7, 6, 5]

        p2 = client.get("/api/games?limit=3&offset=3").json()
        assert [g["id"] for g in p2["games"]] == [4, 3, 2]

        p3 = client.get("/api/games?limit=3&offset=6").json()
        assert [g["id"] for g in p3["games"]] == [1]

        vazio = client.get("/api/games?offset=9").json()
        assert vazio["total"] == 7 and vazio["games"] == []


def test_filtros_combinados(tmp_path):
    app = _build_app(tmp_path)
    rows = [
        _game(uuid="a", end_time=_ts(12, 1), color="white", result="win", time_class="rapid",
              opening_name="Italian Game", opening_family="Italian Game", opponent="bob"),
        _game(uuid="b", end_time=_ts(12, 2), color="black", result="loss", time_class="blitz",
              opening_name="Sicilian Defense", opening_family="Sicilian Defense", opponent="Bob"),
        _game(uuid="c", end_time=_ts(12, 3), color="black", result="draw", time_class="rapid",
              opening_name="French Defense Winawer Variation", opening_family="French Defense",
              opponent="carol"),
        _game(uuid="d", end_time=_ts(12, 4), color="white", result="loss", time_class="rapid",
              opening_name="Italian Game", opening_family="Italian Game", opponent="BOB"),
        _game(uuid="e", end_time=_ts(12, 5), color="white", result="win", time_class="bullet",
              opening_name="Desconhecida", opening_family="Desconhecida", eco=None, opponent="b%"),
        _game(uuid="f", end_time=_ts(12, 6), color="white", result="win", time_class="rapid",
              opening_name="Italian Game", opening_family="Italian Game", opponent="carol_"),
    ]
    _seed(app, rows)
    with TestClient(app) as client:
        # combina color + result + time_class + opening + opening_group
        res = client.get(
            "/api/games?color=black&result=loss&time_class=blitz&opening=Sicilian Defense"
            "&opening_group=family"
        ).json()
        assert [g["opponent"] for g in res["games"]] == ["Bob"]

        # opening_group=family pega família; variation pega o nome exato
        fam = client.get("/api/games?opening=French Defense&opening_group=family").json()
        assert [g["id"] for g in fam["games"]] == [3]
        var = client.get("/api/games?opening=French Defense&opening_group=variation").json()
        assert var["games"] == []
        var2 = client.get(
            "/api/games?opening=French Defense Winawer Variation&opening_group=variation"
        ).json()
        assert [g["id"] for g in var2["games"]] == [3]

        # dois jogos com opening_name igual em variation; família agrupa os dois
        it_var = client.get("/api/games?opening=Italian Game&opening_group=variation").json()
        assert sorted(g["opponent"] for g in it_var["games"]) == ["BOB", "bob", "carol_"]

        # busca por adversário: maiúsculas são texto (case-insensitive)
        assert sorted(
            g["opponent"] for g in client.get("/api/games?opponent=BOB").json()["games"]
        ) == ["BOB", "Bob", "bob"]
        assert sorted(
            g["opponent"] for g in client.get("/api/games?opponent=bob").json()["games"]
        ) == ["BOB", "Bob", "bob"]
        # % e _ digitados são texto (não curingas do LIKE), conforme o serviço:
        # "roberto%" não casa com nada; "carol_" casa com o underline literal
        assert client.get("/api/games?opponent=roberto%").json()["games"] == []
        assert [g["opponent"] for g in client.get("/api/games?opponent=carol_").json()["games"]] == [
            "carol_",
        ]
        # "%" e "_" digitados são texto (não curingas do LIKE), envolvidos pelos
        # curingas automáticos do icontains: "b%" casa só com o adversário literal
        # "b%"; "carol" casa com "carol" e com "carol_" (contém "carol").
        assert [g["opponent"] for g in client.get("/api/games?opponent=b%").json()["games"]] == [
            "b%",
        ]
        assert sorted(
            g["opponent"] for g in client.get("/api/games?opponent=carol").json()["games"]
        ) == ["carol", "carol_"]

        # filtro analyzed: partidas sem linha na tabela de análise
        pend = client.get("/api/games?analyzed=false").json()
        assert sorted(g["opponent"] for g in pend["games"]) == ["BOB", "Bob", "b%", "bob", "carol", "carol_"]
        assert client.get("/api/games?analyzed=true").json()["games"] == []


def test_contagem_de_erros_na_listagem(tmp_path):
    app = _build_app(tmp_path)
    g_analisada, g_pendente = _seed(
        app,
        [
            _game(uuid="g1", end_time=_ts(12, 1), color="white", opponent="bob"),
            _game(uuid="g2", end_time=_ts(12, 2), color="black", opponent="carol"),
        ],
    )
    # g_analisada é analisada e tem lances do usuário com erro; o lance do
    # oponente (blunder 40) não conta nos erros dela.
    with app.state.session_factory.begin() as session:
        session.add(
            GameAnalysis(
                game_id=g_analisada,
                status="done",
                error=None,
                engine_version="FakeStockfish 1.0",
                depth=12,
                analyzed_at=AGORA.replace(tzinfo=None),
            )
        )
        session.add_all(
            [
                _move(g_analisada, 1, color="white", san="e4", uci="e2e4", phase="opening",
                      win_chance_loss=12.4),
                _move(g_analisada, 2, color="black", san="c5", uci="c7c5", phase="opening",
                      win_chance_loss=40.0),
                _move(g_analisada, 3, color="white", san="Nf3", uci="g1f3", phase="opening",
                      win_chance_loss=25.0),
            ]
        )
    with TestClient(app) as client:
        data = client.get("/api/games").json()
        assert data["total"] == 2
        by_id = {g["id"]: g for g in data["games"]}
        assert by_id[g_analisada]["analysis_status"] == "done"
        assert by_id[g_analisada]["errors"] == {
            "inaccuracies": 0,
            "mistakes": 1,
            "blunders": 1,
        }
        assert by_id[g_pendente]["analysis_status"] == "pending"
        assert by_id[g_pendente]["errors"] is None

        det = client.get(f"/api/games/{g_analisada}").json()
        assert det["game"]["errors"] == {"inaccuracies": 0, "mistakes": 1, "blunders": 1}

        apenas_analisadas = client.get("/api/games?analyzed=true").json()
        assert [g["id"] for g in apenas_analisadas["games"]] == [g_analisada]
        so_pendentes = client.get("/api/games?analyzed=false").json()
        assert [g["id"] for g in so_pendentes["games"]] == [g_pendente]


@pytest.mark.parametrize(
    "url",
    [
        "/api/games?limit=0",
        "/api/games?limit=101",
        "/api/games?offset=-1",
        "/api/games?offset=99999999999999999999",
        "/api/games?opponent=" + "x" * 51,
        "/api/games?color=xpto",
        "/api/games?result=xpto",
        "/api/games?time_class=xpto",
        "/api/games?opening_group=xpto",
        "/api/games?from=2026-12-10&to=2026-12-01",
        "/api/games?from=not-a-date",
    ],
)
def test_parametros_invalidos_422(tmp_path, url):
    app = _build_app(tmp_path)
    with TestClient(app) as client:
        res = client.get(url)
        assert res.status_code == 422, url
        assert res.json()["error"]["code"] == "invalid_parameter"


# ------------------------------------------------------------ GET /api/games/{id}


def test_detalhe_partida_de_outro_usuario_e_inexistente(tmp_path):
    app = _build_app(tmp_path)
    [alice_id] = _seed(app, [_game(uuid="alice-1", end_time=_ts(12, 1), username="alice")])
    [betty_id] = _seed(
        app, [_game(uuid="betty-1", end_time=_ts(12, 1), username="betty", opponent="x")]
    )
    with TestClient(app) as client:
        # partida de outro usuário responde igual a inexistente
        res = client.get(f"/api/games/{betty_id}")
        assert res.status_code == 404
        assert res.json()["error"] == {
            "code": "game_not_found",
            "message": "Partida não encontrada.",
        }

        res = client.get(f"/api/games/{alice_id + 1000}")
        assert res.status_code == 404
        assert res.json()["error"]["code"] == "game_not_found"


@pytest.mark.parametrize("url", ["/api/games/abc", f"/api/games/{MAX_ID + 1}"])
def test_detalhe_id_invalido(tmp_path, url):
    app = _build_app(tmp_path)
    with TestClient(app) as client:
        res = client.get(url)
        assert res.status_code == 422, url
        assert res.json()["error"]["code"] == "invalid_parameter"


def test_detalhe_id_zero_nao_tem_restricao_de_minimo(tmp_path):
    app = _build_app(tmp_path)
    with TestClient(app) as client:
        res = client.get("/api/games/0")
        assert res.status_code == 404
        assert res.json()["error"]["code"] == "game_not_found"


def test_detalhe_nao_analisada(tmp_path):
    app = _build_app(tmp_path)
    [gid] = _seed(app, [_game(uuid="nao-analisada", end_time=_ts(12, 1))])
    with TestClient(app) as client:
        det = client.get(f"/api/games/{gid}").json()
        assert det["game"]["analysis_status"] == "pending"
        assert det["engine"] is None
        assert det["game"]["errors"] is None
        moves = det["moves"]
        assert len(moves) == 4
        assert moves[0] == {
            "ply": 1,
            "move_number": 1,
            "color": "white",
            "by_user": True,
            "san": "e4",
            "uci": "e2e4",
            "fen_before": FEN_INICIAL,
            "fen_after": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
            "phase": "opening",
            "eval_before": None,
            "eval_after": None,
            "best": None,
            "win_chance_before": None,
            "win_chance_after": None,
            "win_chance_loss": None,
            "classification": None,
            "user_win_chance_after": None,
            "move_class": None,
            "is_sacrifice": None,
            "sacrifice_value": None,
            "sacrifice_loss": None,
            "sacrifice_depth": None,
            "eval_second": None,
            "second_margin": None,
            "only_move": None,
            "forced": False,
            "in_book": False,
            "comment": None,
            "effects": [],
            "badge": None,
        }
        assert moves[1]["by_user"] is False
        assert moves[2]["by_user"] is True
        assert moves[3]["by_user"] is False


def test_detalhe_pretas(tmp_path):
    app = _build_app(tmp_path)
    [gid] = _seed(
        app,
        [_game(uuid="pretas", end_time=_ts(12, 1), color="black", result="win", opponent="bob",
               pgn=make_pgn(result="0-1", moves="1. f3 e5 2. g4 Qh4# 0-1"))],
    )
    with TestClient(app) as client:
        det = client.get(f"/api/games/{gid}").json()
        assert det["game"]["color"] == "black"
        assert det["game"]["result"] == "win"
        by_user = [m["by_user"] for m in det["moves"]]
        # pretas joga nos meios-lances 2 e 4
        assert by_user == [False, True, False, True]
        assert det["moves"][3]["san"] == "Qh4#"


def test_detalhe_mate_sem_chamar_o_motor(tmp_path):
    app = _build_app(tmp_path, engine_factory=FakeEngine)
    [gid] = _seed(
        app,
        [_game(uuid="mate", end_time=_ts(12, 1), color="white", result="loss",
               pgn=make_pgn(result="0-1", moves="1. f3 e5 2. g4 Qh4# 0-1"))],
    )
    with TestClient(app) as client:
        client.post(f"/api/games/{gid}/analysis")
        app.state.analysis_manager.wait(timeout=5)
        det = client.get(f"/api/games/{gid}").json()
        assert det["game"]["analysis_status"] == "done"
        ultimo = det["moves"][-1]
        # xeque-mate: mate = 0 (brancas são mateadas), sem avaliação do motor
        # na posição terminal; as pretas não perderam chance (win_chance_loss 0)
        assert ultimo["eval_after"] == {"cp": None, "mate": 0}
        assert ultimo["win_chance_loss"] == 0.0
        assert ultimo["classification"] is None


def test_detalhe_sem_lances(tmp_path):
    app = _build_app(tmp_path, engine_factory=FakeEngine)
    [gid] = _seed(
        app,
        [_game(uuid="sem-lances", end_time=_ts(12, 1), pgn=make_pgn(moves="", result="*"))],
    )
    with TestClient(app) as client:
        client.post(f"/api/games/{gid}/analysis")
        app.state.analysis_manager.wait(timeout=5)
        det = client.get(f"/api/games/{gid}").json()
        assert det["game"]["analysis_status"] == "done"
        assert det["moves"] == []


def test_detalhe_pgn_fen_invalida(tmp_path):
    """PGN com FEN inválida no cabeçalho: leitura falha, análise fica failed."""
    app = _build_app(tmp_path, engine_factory=FakeEngine)
    [gid] = _seed(
        app,
        [_game(uuid="fen-invalida", end_time=_ts(12, 1), pgn='[FEN "invalid"]\n1. e4')],
    )
    with TestClient(app) as client:
        res = client.post(f"/api/games/{gid}/analysis")
        assert res.status_code == 202
        app.state.analysis_manager.wait(timeout=5)
        det = client.get(f"/api/games/{gid}").json()
        assert det["game"]["analysis_status"] == "failed"
        assert det["moves"] == []


def test_detalhe_pgn_lance_ilegal_no_meio(tmp_path):
    """PGN com lance ilegal no meio ("2. Ke3"): o detalhe traz os lances até
    onde a leitura chegou (e4, e5) e a análise da partida fica failed."""
    app = _build_app(tmp_path, engine_factory=FakeEngine)
    [gid] = _seed(
        app,
        [_game(uuid="ilegal-meio", end_time=_ts(12, 1), pgn="1. e4 e5 2. Ke3 *")],
    )
    with TestClient(app) as client:
        # Detalhe sem analisar: mostra os 2 lances lidos antes do ilegal
        det = client.get(f"/api/games/{gid}").json()
        assert det["game"]["analysis_status"] == "pending"
        assert [m["san"] for m in det["moves"]] == ["e4", "e5"]
        assert [m["uci"] for m in det["moves"]] == ["e2e4", "e7e5"]
        assert all(m["eval_before"] is None for m in det["moves"])

        # Tentar analisar: PGN ilegível -> failed
        res = client.post(f"/api/games/{gid}/analysis")
        assert res.status_code == 202
        app.state.analysis_manager.wait(timeout=5)
        det = client.get(f"/api/games/{gid}").json()
        assert det["game"]["analysis_status"] == "failed"


# ------------------------------------------------- POST /api/games/{id}/analysis


def test_analisar_partida_nao_analisada_202_e_depois_200(tmp_path):
    app = _build_app(tmp_path, engine_factory=FakeEngine)
    [gid] = _seed(app, [_game(uuid="nova", end_time=_ts(12, 1))])
    with TestClient(app) as client:
        res = client.post(f"/api/games/{gid}/analysis")
        assert res.status_code == 202
        body = res.json()
        assert body["game_id"] == gid
        assert body["analysis_status"] == "queued"
        app.state.analysis_manager.wait(timeout=5)

        det = client.get(f"/api/games/{gid}").json()
        assert det["game"]["analysis_status"] == "done"
        assert det["engine"] == {"version": "FakeStockfish 1.0", "depth": 12}

        # já analisada: nada a fazer, 200
        res2 = client.post(f"/api/games/{gid}/analysis")
        assert res2.status_code == 200
        assert res2.json()["analysis_status"] == "done"


def test_analisar_partida_preenche_cada_linha_da_tabela(tmp_path):
    app = _build_app(tmp_path, engine_factory=FakeEngine)
    [gid] = _seed(
        app,
        [_game(uuid="completa", end_time=_ts(12, 1),
               pgn=make_pgn(moves="1. e4 c5 2. Nf3 d6 1-0"))],
    )
    with TestClient(app) as client:
        client.post(f"/api/games/{gid}/analysis")
        app.state.analysis_manager.wait(timeout=5)
        det = client.get(f"/api/games/{gid}").json()
        assert det["game"]["analysis_status"] == "done"
        moves = det["moves"]
        assert [m["ply"] for m in moves] == [1, 2, 3, 4]
        assert [m["san"] for m in moves] == ["e4", "c5", "Nf3", "d6"]
        assert [m["uci"] for m in moves] == ["e2e4", "c7c5", "g1f3", "d7d6"]
        assert [m["move_number"] for m in moves] == [1, 1, 2, 2]
        assert [m["color"] for m in moves] == ["white", "black", "white", "black"]
        assert [m["by_user"] for m in moves] == [True, False, True, False]
        # o melhor lance do motor é um lance legal da posição (qualquer um)
        assert moves[0]["best"] is not None
        assert moves[0]["best"]["uci"] in {m.uci() for m in chess.Board().legal_moves}
        for m in moves:
            assert set(m) == {
                "ply", "move_number", "color", "by_user", "san", "uci", "fen_before",
                "fen_after", "phase", "eval_before", "eval_after", "best",
                "win_chance_before", "win_chance_after", "win_chance_loss",
                "classification", "user_win_chance_after", "move_class", "is_sacrifice", "sacrifice_value",
                "sacrifice_loss", "sacrifice_depth", "eval_second", "second_margin", "only_move",
                "forced", "in_book", "comment", "effects", "badge",
            }
            assert m["eval_before"] == {"cp": 20, "mate": None}
            assert m["eval_after"] == {"cp": 20, "mate": None}
            assert m["phase"] in ("opening", "middlegame", "endgame")
            assert isinstance(m["win_chance_before"], float)
            assert isinstance(m["win_chance_after"], float)
            assert isinstance(m["win_chance_loss"], float)
            assert m["classification"] in (None, "inaccuracy", "mistake", "blunder")
            assert isinstance(m["user_win_chance_after"], float)


def test_analisar_partida_de_outro_usuario_404(tmp_path):
    app = _build_app(tmp_path, engine_factory=FakeEngine)
    [gid] = _seed(app, [_game(uuid="alice-1", end_time=_ts(12, 1), username="alice")])
    [betty_id] = _seed(
        app, [_game(uuid="betty-1", end_time=_ts(12, 1), username="betty")]
    )
    with TestClient(app) as client:
        res = client.post(f"/api/games/{betty_id}/analysis")
        assert res.status_code == 404
        assert res.json()["error"]["code"] == "game_not_found"


@pytest.mark.parametrize("url", ["/api/games/abc/analysis", f"/api/games/{MAX_ID + 1}/analysis"])
def test_analisar_id_invalido_422(tmp_path, url):
    app = _build_app(tmp_path, engine_factory=FakeEngine)
    with TestClient(app) as client:
        res = client.post(url)
        assert res.status_code == 422, url
        assert res.json()["error"]["code"] == "invalid_parameter"


def test_analisar_partida_com_pgn_ruim_fica_failed_e_pode_ser_pedida_de_novo(tmp_path):
    app = _build_app(tmp_path, engine_factory=FakeEngine)
    [gid] = _seed(
        app,
        [_game(uuid="ruim", end_time=_ts(12, 1), pgn="1. Qh5#? lance-inexistente 1-0")],
    )
    with TestClient(app) as client:
        res = client.post(f"/api/games/{gid}/analysis")
        assert res.status_code == 202
        assert res.json()["analysis_status"] == "queued"
        app.state.analysis_manager.wait(timeout=5)
        det = client.get(f"/api/games/{gid}").json()
        assert det["game"]["analysis_status"] == "failed"

        # pedida de novo: volta para a fila e falha novamente (sem criar linha duplicada)
        res2 = client.post(f"/api/games/{gid}/analysis")
        assert res2.status_code == 202
        app.state.analysis_manager.wait(timeout=5)
        assert client.get(f"/api/games/{gid}").json()["game"]["analysis_status"] == "failed"

        with app.state.session_factory() as session:
            n_analises = session.scalar(
                select(func.count()).select_from(GameAnalysis).where(
                    GameAnalysis.game_id == gid
                )
            )
            assert n_analises == 1


# ------------------------------------------------------------- fila e concorrência


def test_fila_concorrencia_sem_duplicacao_contadores_coerentes(tmp_path):
    gate = threading.Event()

    def lento(tabuleiro: chess.Board) -> PositionResult:
        gate.wait(timeout=10)
        return PositionResult(Evaluation(cp=20), next(iter(tabuleiro.legal_moves)))

    app = _build_app(tmp_path, engine_factory=lambda: FakeEngine(lento), workers=2)
    ids = _seed(
        app,
        [
            _game(uuid=f"g{i}", end_time=_ts(12, i)) for i in range(1, 5)
        ]
        + [_game(uuid="bad", end_time=_ts(12, 5),
                 pgn="1. Qh5#? invalido 1-0")],
    )
    boas, ruim = ids[:4], ids[4]

    with TestClient(app) as client:
        assert client.post("/api/analysis?limit=10").status_code == 202

        # enquanto o motor trava na primeira posição, pede partidas da fila
        # (uma já pode estar em um motor: "analyzing"; outra na fila: "queued")
        respostas = []
        for gid in boas:
            r = client.post(f"/api/games/{gid}/analysis")
            assert r.status_code == 202
            respostas.append(r.json()["analysis_status"])
        assert set(respostas) <= {"queued", "analyzing"}

        # novo pedido de análise geral é rejeitado enquanto há execução
        conflito = client.post("/api/analysis")
        assert conflito.status_code == 409
        assert conflito.json()["error"]["code"] == "analysis_in_progress"

        gate.set()
        app.state.analysis_manager.wait(timeout=10)

        st = client.get("/api/analysis").json()
        assert st["state"] == "completed"
        assert st["progress"] == {"games_total": 5, "games_done": 4, "games_failed": 1}
        assert st["pending_games"] == 0

        # nenhuma partida analisada duas vezes: uma linha por partida, movimentos batem
        plies_esperados = {gid: 4 for gid in boas}
        plies_esperados[ruim] = 0
        with app.state.session_factory() as session:
            total_moves = 0
            for gid in ids:
                n_analises = session.scalar(
                    select(func.count()).select_from(GameAnalysis).where(
                        GameAnalysis.game_id == gid
                    )
                )
                assert n_analises == 1, gid
                n_moves = session.scalar(
                    select(func.count()).select_from(Move).where(Move.game_id == gid)
                )
                assert n_moves == plies_esperados[gid], gid
                total_moves += n_moves
            assert total_moves == 16

        # partida que falhou, pedida de novo: reprocessada, ainda uma única linha
        client.post(f"/api/games/{ruim}/analysis")
        app.state.analysis_manager.wait(timeout=10)
        assert client.get(f"/api/games/{ruim}").json()["game"]["analysis_status"] == "failed"
        with app.state.session_factory() as session:
            assert session.scalar(
                select(func.count()).select_from(GameAnalysis).where(
                    GameAnalysis.game_id == ruim
                )
            ) == 1


def test_stop_cancela_pedido_avulso(tmp_path):
    gate = threading.Event()

    def lento(tabuleiro: chess.Board) -> PositionResult:
        gate.wait(timeout=10)  # trava toda avaliação até o teste liberar
        return PositionResult(Evaluation(cp=20), next(iter(tabuleiro.legal_moves)))

    app = _build_app(tmp_path, engine_factory=lambda: FakeEngine(lento), workers=2)
    ids = _seed(
        app,
        [_game(uuid=f"g{i}", end_time=_ts(12, i)) for i in range(1, 4)],
    )
    g1, g2, g3 = ids  # a fila monta mais recente primeiro: g3 e g2 entram nos motores

    with TestClient(app) as client:
        assert client.post("/api/analysis?limit=10").status_code == 202
        assert client.get("/api/analysis").json()["state"] == "running"

        # g1 ainda está na fila: pedido avulso a coloca à frente
        res = client.post(f"/api/games/{g1}/analysis")
        assert res.status_code == 202
        assert res.json()["analysis_status"] == "queued"

        # g3 está no motor: pedido avulso dela mostra "analyzing"
        res = client.post(f"/api/games/{g3}/analysis")
        assert res.status_code == 202
        assert res.json()["analysis_status"] == "analyzing"

        # parada cancela a fila (g1 sai dela) e trava novas execuções
        parada = client.post("/api/analysis/stop")
        assert parada.status_code == 200
        assert parada.json()["state"] == "stopping"

        # pedido avulso enquanto parando -> 409 (o pedido se perderia)
        recusado = client.post(f"/api/games/{g1}/analysis")
        assert recusado.status_code == 409
        assert recusado.json()["error"] == {
            "code": "analysis_in_progress",
            "message": "A análise está parando; tente de novo em instantes.",
        }

        gate.set()
        app.state.analysis_manager.wait(timeout=10)

        st = client.get("/api/analysis").json()
        assert st["state"] == "stopped"
        assert st["progress"] == {"games_total": 3, "games_done": 0, "games_failed": 0}
        # nenhuma partida chegou a gravar: as 3 continuam pendentes
        assert st["pending_games"] == 3

        with app.state.session_factory() as session:
            for gid in (g1, g2, g3):
                assert session.scalar(
                    select(func.count()).select_from(GameAnalysis).where(
                        GameAnalysis.game_id == gid
                    )
                ) == 0


# ------------------------------------------------------------- prioridade da fila


def _relogio_incremental():
    """Clock que avança 1 segundo a cada chamada: revela a ordem de gravação."""
    instante = {"n": 0}

    def t():
        instante["n"] += 1
        return datetime(2026, 12, 8, 12, 0, instante["n"], tzinfo=timezone.utc)

    return t


def test_prioridade_mais_antiga_na_proxima_posicao(tmp_path):
    """1 worker, motor travado: pede a mais antiga (g1) com a fila rodando;
    ela salta à frente e é analisada antes da outra que estava na fila (g2)."""
    gate = threading.Event()

    def travado(_board: chess.Board) -> PositionResult:
        gate.wait(timeout=10)
        return PositionResult(Evaluation(cp=20), next(iter(_board.legal_moves)))

    app = _build_app(
        tmp_path,
        engine_factory=lambda: FakeEngine(travado),
        workers=1,
        clock=_relogio_incremental(),
    )
    # g1 mais antiga, g3 mais recente; ordem na fila inicial: [g3, g2, g1]
    ids = _seed(
        app,
        [
            _game(uuid="g1", end_time=_ts(12, 1)),
            _game(uuid="g2", end_time=_ts(12, 2)),
            _game(uuid="g3", end_time=_ts(12, 3)),
        ],
    )
    g1, g2, g3 = ids

    with TestClient(app) as client:
        # g3 entra no motor e trava; g2 espera no _pending (limit=2)
        assert client.post("/api/analysis?limit=2").status_code == 202
        assert client.get("/api/analysis").json()["state"] == "running"

        # Pede a mais antiga (g1): ela vai para a frente do _pending
        res = client.post(f"/api/games/{g1}/analysis")
        assert res.status_code == 202
        assert res.json()["analysis_status"] == "queued"

        gate.set()
        app.state.analysis_manager.wait(timeout=10)

        st = client.get("/api/analysis").json()
        assert st["state"] == "completed"
        assert st["progress"] == {"games_total": 3, "games_done": 3, "games_failed": 0}

        # Ordem de conclusão: g3 (já estava no motor), depois g1 (passou na frente),
        # depois g2. Assim g1 foi analisada antes de g2.
        with app.state.session_factory() as session:
            ordem = session.scalars(
                select(Game.uuid)
                .join(GameAnalysis)
                .order_by(GameAnalysis.analyzed_at, GameAnalysis.game_id)
            ).all()
        assert ordem == ["g3", "g1", "g2"], ordem


# ------------------------------------------------------------- fila rodando


def test_fila_rodando_inclui_fora_da_fila_e_reprocessa_failed(tmp_path):
    """Fila com limit=1 (apenas a mais recente). Pedir uma partida de fora da
    fila aumenta games_total em 1. Pedir uma failed com a fila rodando a
    reinsere na fila."""
    gate = threading.Event()

    def travado(_board: chess.Board) -> PositionResult:
        gate.wait(timeout=10)
        return PositionResult(Evaluation(cp=20), next(iter(_board.legal_moves)))

    app = _build_app(tmp_path, engine_factory=lambda: FakeEngine(travado), workers=1)
    ids = _seed(
        app,
        [
            _game(uuid="g-recente", end_time=_ts(12, 3)),
            _game(uuid="g-antiga", end_time=_ts(12, 2)),
            _game(uuid="g-falha", end_time=_ts(12, 1)),
        ],
    )
    recente, antiga, falha = ids

    # Marca g-falha como já processada com falha
    with app.state.session_factory.begin() as session:
        session.add(
            GameAnalysis(
                game_id=falha,
                status="failed",
                error="motor caiu",
                engine_version="FakeStockfish 1.0",
                depth=12,
                analyzed_at=AGORA.replace(tzinfo=None),
            )
        )

    with TestClient(app) as client:
        # Fila com limit=1: só a mais recente entra
        assert client.post("/api/analysis?limit=1").status_code == 202
        st = client.get("/api/analysis").json()
        assert st["state"] == "running"
        assert st["progress"]["games_total"] == 1

        # Pedido da partida de fora da fila (g-antiga): games_total sobe para 2
        res = client.post(f"/api/games/{antiga}/analysis")
        assert res.status_code == 202
        assert res.json()["analysis_status"] == "queued"
        st = client.get("/api/analysis").json()
        assert st["progress"]["games_total"] == 2

        # Pedido da partida failed com a fila rodando: reinserida, games_total sobe
        res = client.post(f"/api/games/{falha}/analysis")
        assert res.status_code == 202
        assert res.json()["analysis_status"] == "queued"
        st = client.get("/api/analysis").json()
        assert st["progress"]["games_total"] == 3

        gate.set()
        app.state.analysis_manager.wait(timeout=10)

        st = client.get("/api/analysis").json()
        assert st["state"] == "completed"
        assert st["progress"] == {"games_total": 3, "games_done": 3, "games_failed": 0}

        # Duas linhas para g-falha? Não: a request reutiliza a mesma partida,
        # gravar uma nova GameAnalysis sobre a antiga (merge por PK).
        with app.state.session_factory() as session:
            n = session.scalar(
                select(func.count()).select_from(GameAnalysis).where(
                    GameAnalysis.game_id == falha
                )
            )
            assert n == 1


# ------------------------------------------------------------- usuário de pretas


def test_usuario_pretas_user_win_chance_after_e_filtro_periodo(tmp_path):
    """Motor devolve cp favorável às brancas: user_win_chance_after reflete a
    chance das PRETAS (18.7) em lance meu e do adversário. Filtros from/to."""
    app = _build_app(
        tmp_path,
        engine_factory=lambda: FakeEngine(
            lambda _board: PositionResult(Evaluation(cp=400), next(iter(_board.legal_moves)))
        ),
    )
    [gid] = _seed(
        app,
        [
            _game(
                uuid="pretas",
                end_time=_ts(12, 3),
                color="black",
                opponent="brancas",
                result="loss",
                pgn=make_pgn(moves="1. e4 c5 2. Nf3 Nc6", result="1-0"),
            )
        ],
    )
    with TestClient(app) as client:
        client.post(f"/api/games/{gid}/analysis")
        app.state.analysis_manager.wait(timeout=5)
        det = client.get(f"/api/games/{gid}").json()
        assert det["game"]["analysis_status"] == "done"

        # 4 lances; em todos, user_win_chance_after = chance das pretas = 18.7
        assert [m["user_win_chance_after"] for m in det["moves"]] == [18.7, 18.7, 18.7, 18.7]
        # lance meu (pretas, by_user=True): win_chance_after = chance das pretas
        assert det["moves"][1]["by_user"] is True
        assert det["moves"][1]["win_chance_after"] == 18.7
        # lance do adversário (brancas, by_user=False): user_win_chance_after =
        # 100 - chance das brancas = chance das pretas
        assert det["moves"][0]["by_user"] is False
        assert det["moves"][0]["win_chance_after"] == 81.3
        assert det["moves"][0]["user_win_chance_after"] == 18.7

        # Filtros from/to válidos na lista
        lista = client.get("/api/games?from=2026-12-01&to=2026-12-05").json()
        assert lista["total"] == 1
        assert lista["games"][0]["id"] == gid

        vazio = client.get("/api/games?from=2026-12-10&to=2026-12-20").json()
        assert vazio["total"] == 0
