import itertools
from datetime import datetime

import chess
from fastapi.testclient import TestClient

from app.db.models import Game, GameAnalysis, Move
from app.services.classificador import game_phase
from app.services.indice import INDEX_VERSION

CONTADOR = itertools.count(1)

QUIET = "4k3/8/8/8/8/8/8/R3K3 w - - 0 1"
BACK_RANK = "6k1/5ppp/8/8/8/8/8/R3K3 w - - 0 1"
LADDER = "7k/8/8/8/8/8/R7/1R2K3 w - - 0 1"
BISHOP = "4k3/8/8/3b4/8/8/8/3RK3 w - - 0 1"
GARFO_SEGURO = "3q2k1/2r5/8/8/3N4/8/8/4K3 w - - 0 1"
GARFO_FURADO = "3q2k1/2rp4/8/8/3N4/8/8/4K3 w - - 0 1"
GARFO_CRAVADO = "3k4/2rb4/8/6N1/8/8/8/3R2K1 w - - 0 1"
GARFO_SEGURO_PRETAS_JOGAM = "3q2k1/2r5/8/8/3N4/8/8/4K3 b - - 0 1"


def pgn_de(fen, ucis):
    board = chess.Board(fen) if fen else chess.Board()
    texto = board.variation_san([chess.Move.from_uci(uci) for uci in ucis])
    cabecalho = f'[SetUp "1"]\n[FEN "{fen}"]\n' if fen else ""
    return f'[Event "x"]\n{cabecalho}\n{texto} *'


def semear(app, fen, ucis, fatos=None, *, cor="white", versao=2, analise=True, teoria=0):
    fatos = fatos or {}
    numero = next(CONTADOR)
    board = chess.Board(fen) if fen else chess.Board()
    linhas = []
    for ply, uci in enumerate(ucis, start=1):
        lance = chess.Move.from_uci(uci)
        valores = {"best": None, "loss": 0.0, "mate": None, "sacrifice": None, "second": None, "depois": 0, "sloss": None, "sdepth": None, **fatos.get(ply, {})}
        melhor = valores["best"] or uci
        if melhor == "outro":
            melhor = next(m for m in board.legal_moves if m != lance).uci()
        linhas.append(
            Move(
                ply=ply, move_number=board.fullmove_number, color="white" if board.turn else "black",
                san=board.san(lance), uci=uci, fen_before=board.fen(), phase=game_phase(board),
                best_uci=melhor, best_san=board.san(chess.Move.from_uci(melhor)),
                eval_before_cp=None if valores["mate"] is not None else 0, eval_before_mate=valores["mate"],
                eval_after_cp=valores["depois"], win_chance_loss=valores["loss"],
                sacrifice_value=valores["sacrifice"], eval_second_cp=valores["second"],
                sacrifice_loss=valores["sloss"], sacrifice_depth=valores["sdepth"],
            )
        )
        board.push(lance)
    with app.state.session_factory.begin() as session:
        partida = Game(
            username="alice", uuid=f"badge-{numero}", url=f"https://www.chess.com/game/live/badge-{numero}",
            end_time=datetime(2026, 12, 1, 12, 0), color=cor, opponent="bob", user_rating=1500, opponent_rating=1500,
            result="win", result_detail="checkmated", rated=True, time_class="rapid", time_control="600", eco=None,
            eco_url=None, opening_name="Teste", opening_family="Teste", pgn=pgn_de(fen, ucis), raw_json="{}",
            index_version=INDEX_VERSION, theory_plies=teoria,
        )
        session.add(partida)
        session.flush()
        if analise:
            session.add(
                GameAnalysis(
                    game_id=partida.id, status="done", engine_version="FakeStockfish", depth=12,
                    analyzed_at=datetime(2026, 12, 2), puzzle_version="x", analysis_version=versao,
                )
            )
            for linha in linhas:
                linha.game_id = partida.id
            session.add_all(linhas)
        return partida.id


def detalhe(client: TestClient, game_id: int) -> dict:
    resposta = client.get(f"/api/games/{game_id}")
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def selos(client: TestClient, game_id: int) -> list:
    return [lance["badge"] for lance in detalhe(client, game_id)["moves"]]
