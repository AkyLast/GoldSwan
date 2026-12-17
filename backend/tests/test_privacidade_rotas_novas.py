import chess
import pytest

from app.db.models import PositionEval, Puzzle
from app.services.avaliacoes import NewLine
from app.services.classificador import Evaluation
from tests.motor_support import FakeEngines
from tests.test_privacidade_rotas import (
    FEN, FEN_INVALIDA, QUALQUER_FEN, USUARIO, cliente, conferir_logs, conferir_resposta, montar, sem_rede, semear,
)

__all__ = ["sem_rede"]

PARTIDA_DE_ROBO = ["e2e4", "e7e5"]


def corpo_do_robo(**mudancas):
    return {"moves": PARTIDA_DE_ROBO, "level": 500, "color": "white", "seed": 3} | mudancas


def montar_com_robo(tmp_path, caplog, motores=None):
    return montar(tmp_path, caplog, bot_engine_factory=motores or FakeEngines())


def puzzle_de(app):
    with app.state.session_factory() as session:
        return session.query(Puzzle).one().id


def test_dica_do_puzzle_so_traz_a_casa_de_origem(tmp_path, caplog):
    app = montar(tmp_path, caplog)
    semear(app)
    with cliente(app, caplog) as client:
        resposta = client.get(f"/api/puzzles/{puzzle_de(app)}/hint")
        conferir_resposta(resposta, 200)
        corpo = resposta.json()
        assert set(corpo) == {"puzzle_id", "square"}
        assert chess.parse_square(corpo["square"]) == chess.G7
        assert "g7g6" not in resposta.text and "g6" not in corpo["square"]


def test_dica_de_puzzle_inexistente_nao_espelha_a_entrada(tmp_path, caplog):
    app = montar(tmp_path, caplog)
    semear(app)
    with cliente(app, caplog) as client:
        conferir_resposta(client.get("/api/puzzles/999999/hint"), 404, "puzzle_not_found")
        conferir_resposta(client.get("/api/puzzles/abc/hint"), 422, "invalid_parameter")


def test_tentativa_com_dica_nao_registra_a_posicao(tmp_path, caplog):
    app = montar(tmp_path, caplog)
    semear(app)
    with cliente(app, caplog) as client:
        conferir_resposta(
            client.post(f"/api/puzzles/{puzzle_de(app)}/attempts", json={"move": "g7g6", "hinted": True}), 200
        )
        conferir_resposta(
            client.post(f"/api/puzzles/{puzzle_de(app)}/attempts", json={"move": "a1a1", "hinted": True}), 422,
            "illegal_move",
        )


ERROS_DO_ROBO = {
    "fen-invalida": (corpo_do_robo(start_fen=FEN_INVALIDA, moves=[]), 422, "invalid_position"),
    "fen-longa": (corpo_do_robo(start_fen=FEN + " " * 100), 422, "invalid_parameter"),
    "lance-ilegal": (corpo_do_robo(moves=["e2e5"]), 422, "invalid_position"),
    "lance-malformado": (corpo_do_robo(moves=[FEN[:5]]), 422, "invalid_position"),
    "fora-da-vez": (corpo_do_robo(color="black"), 409, "not_bot_turn"),
    "nivel-invalido": (corpo_do_robo(level=7), 422, "bot_level_invalid"),
    "nivel-texto": (corpo_do_robo(level=FEN), 422, "bot_level_invalid"),
    "corpo-sem-cor": ({"moves": [], "level": 500}, 422, "invalid_parameter"),
    "fim-de-jogo": (
        corpo_do_robo(moves=["f2f3", "e7e5", "g2g4", "d8h4"], color="white"), 409, "game_over",
    ),
}


@pytest.mark.parametrize("nome", ERROS_DO_ROBO)
def test_erros_do_robo_nao_espelham_a_posicao(tmp_path, caplog, nome):
    corpo, status, codigo = ERROS_DO_ROBO[nome]
    app = montar_com_robo(tmp_path, caplog)
    with cliente(app, caplog) as client:
        resposta = client.post("/api/bot/move", json=corpo)
        conferir_resposta(resposta, status, codigo)
        assert FEN not in resposta.text and USUARIO not in resposta.text


@pytest.mark.parametrize("nivel", [500, "max"])
def test_robo_com_posicao_inicial_propria_nao_registra_a_fen(tmp_path, caplog, nivel):
    app = montar_com_robo(tmp_path, caplog)
    with cliente(app, caplog) as client:
        resposta = client.post("/api/bot/move", json=corpo_do_robo(start_fen=FEN, moves=[], level=nivel))
        conferir_resposta(resposta, 200)
        assert set(resposta.json()) == {"uci", "thinking_ms"}
        assert chess.Move.from_uci(resposta.json()["uci"]) in chess.Board(FEN).legal_moves


@pytest.mark.parametrize("falha,codigo", [("missing", "engine_not_found"), ("crash_always", "engine_failed")])
def test_falha_do_motor_do_robo_nao_vaza(tmp_path, caplog, falha, codigo):
    motores = FakeEngines()
    setattr(motores, falha, True)
    app = montar_com_robo(tmp_path, caplog, motores)
    with cliente(app, caplog) as client:
        conferir_resposta(client.post("/api/bot/move", json=corpo_do_robo(start_fen=FEN, moves=[])), 503, codigo)


def test_limpar_cache_nao_expoe_posicoes_nem_registra_fen(tmp_path, caplog):
    app = montar(tmp_path, caplog)
    semear(app)
    app.state.eval_cache.store(chess.Board(FEN).epd(), "Falso", 10, [NewLine(Evaluation(cp=10), [chess.Move.from_uci("d2d3")])])
    with cliente(app, caplog) as client:
        recusado = client.delete("/api/engine/cache", headers={"Origin": "http://evil.example"})
        conferir_resposta(recusado, 403, "forbidden_origin")
        resposta = client.delete("/api/engine/cache")
        conferir_resposta(resposta, 200)
        assert resposta.json() == {"removed": 1}
        assert not QUALQUER_FEN.search(resposta.text)
        with app.state.session_factory() as session:
            assert session.query(PositionEval).count() == 0


@pytest.mark.parametrize("caminho", ["/api/training/journey", "/api/stats/diagnosis", "/api/stats/timeline"])
def test_data_invalida_nas_rotas_novas_nao_e_espelhada(tmp_path, caplog, caminho):
    app = montar(tmp_path, caplog)
    semear(app)
    com_data = "weeks" if "timeline" in caminho else "today"
    with cliente(app, caplog) as client:
        resposta = client.get(caminho, params={com_data: FEN})
        conferir_resposta(resposta, 422, "invalid_parameter")

