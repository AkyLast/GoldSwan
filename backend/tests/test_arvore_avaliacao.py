"""Etapa 10: avaliação do motor na árvore (`eval` em /position e GET /api/openings/position/evals).

Contrato: docs/API.md, "Etapa 10". Motor falso com valores combinados (das BRANCAS, como o motor de verdade):
nada de Stockfish de verdade aqui; a medição com o motor real fica em scripts/medir_arvore.py.
"""

import logging
import math

import chess
import pytest
from fastapi.testclient import TestClient

from app.services.classificador import Evaluation
from app.services.stockfish import SearchLine
from tests.conftest import build_test_app
from tests.motor_support import FakeEngines, wait_until

LINE = "d2d4,d7d5"  # as brancas jogam; o usuário dos exemplos é o das brancas
RULES = {"best_loss": 0.5, "notable_loss": 2.0}


def board_after(*ucis: str) -> chess.Board:
    board = chess.Board()
    for uci in ucis:
        board.push_uci(uci)
    return board


def child_epd(line: str, uci: str) -> str:
    board = board_after(*[m for m in line.split(",") if m])
    board.push_uci(uci)
    return board.epd()


def chance(cp: float, mover_white: bool = True) -> float:
    """Fórmula da etapa 2, escrita de novo aqui para o teste não depender do código que testa."""
    return 100 / (1 + math.exp(-0.00368208 * (cp if mover_white else -cp)))


def strength(ev: Evaluation) -> int:
    """Ordem das linhas do motor (das brancas): mate das brancas vale mais que qualquer cp."""
    if ev.mate is not None:
        return 100000 - ev.mate if ev.mate > 0 else -100000 - ev.mate
    return ev.cp


def make_script(line: str, parent: dict[str, Evaluation], children: dict[str, dict[int, Evaluation]] | None = None):
    """Valores do motor falso. `parent`: lance -> avaliação (das brancas) das linhas da posição `line`;
    `children`: epd depois do lance -> {profundidade: avaliação} das buscas do filho (padrão: 0 cp)."""
    parent_epd = board_after(*[m for m in line.split(",") if m]).epd()
    children = children or {}

    def script(board, depth, multipv):
        if board.epd() == parent_epd:
            ordered = sorted(parent.items(), key=lambda item: strength(item[1]), reverse=board.turn)
            return [SearchLine(ev, [chess.Move.from_uci(uci)], depth) for uci, ev in ordered[:multipv]]
        ev = children.get(board.epd(), {}).get(depth, Evaluation(cp=0))
        return [SearchLine(ev, [next(iter(board.legal_moves))], depth)]

    return script


class Tree:
    def __init__(self, app, client: TestClient, engines: FakeEngines):
        self.app, self.client, self.engines = app, client, engines

    def position(self, line=LINE, color="white", **params):
        return self.client.get("/api/openings/position", params={"color": color, "line": line, **params})

    def evals(self, moves="", line=LINE, color="white", wait_ms=0, **params):
        return self.client.get(
            "/api/openings/position/evals",
            params={"color": color, "line": line, "moves": moves, "wait_ms": wait_ms, **params},
        )

    def settle(self, moves="", line=LINE, color="white") -> dict:
        """Repete a chamada como o front (polling) até `complete`."""
        body = {}

        def done() -> bool:
            nonlocal body
            response = self.evals(moves, line, color, wait_ms=200)
            assert response.status_code == 200, response.text
            body = response.json()
            return body["complete"]

        wait_until(done, 10, "a árvore não terminou de avaliar")
        return body

    def prime(self, line=LINE, depth=14, multipv=3, uci: str | None = None) -> None:
        """Põe a posição (ou o filho depois de `uci`) no cache, como se alguém a tivesse aberto."""
        board = board_after(*[m for m in line.split(",") if m])
        if uci:
            board.push_uci(uci)
        response = self.client.get("/api/engine/eval", params={"fen": board.fen(), "depth": depth, "multipv": multipv, "wait_ms": 5000})
        assert response.json()["status"] == "ready"
        self.engines.calls.clear()


@pytest.fixture
def tree(tmp_path):
    engines = FakeEngines()
    app = build_test_app(tmp_path, interactive_engine_factory=engines)
    with TestClient(app) as client:
        wait_until(lambda: app.state.puzzle_manager.state() == "idle" and app.state.analysis_manager.state() == "idle")
        yield Tree(app, client, engines)


# Os números do exemplo do contrato: linhas da posição (das brancas) e buscas de filho em profundidade 12.
EXAMPLE_LINES = {"c2c4": Evaluation(cp=22), "g1f3": Evaluation(cp=18), "c1f4": Evaluation(cp=10), "a2a3": Evaluation(cp=-60)}
EXAMPLE_CHILDREN = {
    child_epd(LINE, "c2c4"): {12: Evaluation(cp=20), 14: Evaluation(cp=700)},  # a referência: outro método que a linha (22)
    child_epd(LINE, "a2a3"): {12: Evaluation(cp=-5), 14: Evaluation(cp=-300)},
    child_epd(LINE, "c1f4"): {12: Evaluation(cp=999)},  # nunca deve ser usado: c1f4 está em best_moves
}


@pytest.fixture
def example(tree):
    tree.engines.script = make_script(LINE, EXAMPLE_LINES, EXAMPLE_CHILDREN)
    return tree


# --- a posição ---


def test_eval_da_posicao_pending_na_hora_e_depois_ready(tree):
    tree.engines.script = make_script(LINE, EXAMPLE_LINES, EXAMPLE_CHILDREN)
    tree.engines.block()  # o motor não responde ainda
    body = tree.position().json()
    assert body["eval"]["status"] == "pending" and body["eval"]["retry_after_ms"] == 500 and body["eval"]["rules"] == RULES
    assert body["eval"]["job"]["state"] in ("queued", "running")
    assert set(body["eval"]) == {"status", "pov", "job", "retry_after_ms", "rules"}  # nada de avaliação em pending
    tree.engines.release()

    wait_until(lambda: tree.position().json()["eval"]["status"] == "ready")
    ready = tree.position().json()["eval"]
    assert ready == {
        "status": "ready", "pov": "white", "cp": 22, "mate": None, "win_pct": 52.0, "depth": 14, "truncated": False,
        "source": "cache", "terminal": None, "rules": RULES,
        "best_moves": [
            {"rank": 1, "uci": "c2c4", "san": "c4", "cp": 22, "mate": None, "win_pct": 52.0, "loss": 0.0, "best": True},
            {"rank": 2, "uci": "g1f3", "san": "Nf3", "cp": 18, "mate": None, "win_pct": 51.7, "loss": 0.4, "best": True},
            {"rank": 3, "uci": "c1f4", "san": "Bf4", "cp": 10, "mate": None, "win_pct": 50.9, "loss": 1.1, "best": False},
        ],
    }
    # o resto da resposta da etapa 4 continua lá
    assert tree.position().json()["fen"] == board_after("d2d4", "d7d5").fen()


def test_eval_off_nao_traz_o_campo_nem_toca_o_motor(tree):
    body = tree.position(eval="off").json()
    assert "eval" not in body and "moves" in body and body["color"] == "white"
    assert tree.engines.calls == [] and tree.engines.engines == []
    assert tree.position(eval="on").json()["eval"]["status"] in ("pending", "ready")


def test_eval_com_valor_invalido_da_422(tree):
    response = tree.position(eval="talvez")
    assert response.status_code == 422 and response.json()["error"]["code"] == "invalid_parameter"


def test_sem_motor_a_rota_continua_200_e_eval_unavailable(tree):
    tree.engines.missing = True
    response = tree.position()
    assert response.status_code == 200
    body = response.json()
    assert body["eval"] == {
        "status": "unavailable", "pov": "white", "reason": "engine_not_found",
        "message": "Stockfish não encontrado. A árvore continua funcionando, sem a avaliação do motor.",
    }
    assert body["moves"]  # a árvore inteira segue funcionando


def test_motor_que_cai_duas_vezes_vira_engine_failed(tree):
    tree.engines.crash_always = True
    first = tree.position().json()["eval"]
    assert first["status"] in ("pending", "unavailable")
    wait_until(lambda: tree.position().json()["eval"]["status"] == "unavailable")
    eval_ = tree.position().json()["eval"]
    assert eval_["reason"] == "engine_failed" and "message" in eval_ and "rules" not in eval_


# --- ponto de vista do usuário e mate ---


@pytest.mark.parametrize("color", ["white", "black"])
def test_o_ponto_de_vista_depende_so_da_cor_do_usuario(tree, color):
    tree.engines.script = make_script(LINE, EXAMPLE_LINES)
    tree.prime()
    eval_ = tree.position(color=color).json()["eval"]
    sign = 1 if color == "white" else -1
    assert eval_["pov"] == color
    assert eval_["cp"] == 22 * sign
    assert eval_["win_pct"] == round(chance(22 * sign), 1)
    # best_moves vêm na ordem do motor (de quem joga: as brancas); win_pct e cp são do usuário
    assert [m["cp"] for m in eval_["best_moves"]] == [22 * sign, 18 * sign, 10 * sign]
    assert [m["win_pct"] for m in eval_["best_moves"]] == [round(chance(v * sign), 1) for v in (22, 18, 10)]
    # a perda é de quem joga (as brancas), qualquer que seja a cor do usuário
    assert [m["loss"] for m in eval_["best_moves"]] == [0.0, 0.4, 1.1]


@pytest.mark.parametrize(
    ("color", "user_mate", "child_mate", "win"),
    [("white", 3, 2, 100.0), ("black", -3, -2, 0.0)],
)
def test_mate_conta_a_partir_da_posicao_mostrada_e_depois_do_lance(tree, color, user_mate, child_mate, win):
    # as brancas jogam e têm mate em 3 pela linha Qh5 (qualquer lance): depois do lance faltam 2
    tree.engines.script = make_script(LINE, {"c2c4": Evaluation(mate=3), "g1f3": Evaluation(cp=18), "c1f4": Evaluation(cp=10)})
    tree.prime()
    eval_ = tree.position(color=color).json()["eval"]
    assert (eval_["mate"], eval_["cp"], eval_["win_pct"]) == (user_mate, None, win)
    first = eval_["best_moves"][0]
    assert (first["mate"], first["cp"], first["win_pct"]) == (child_mate, None, win)
    # o mesmo lance, na rota dos filhos (vem de parent_lines): o MESMO número
    child = tree.settle("c2c4", color=color)["moves"][0]["eval"]
    assert (child["mate"], child["win_pct"], child["source"]) == (child_mate, win, "parent_lines")


@pytest.mark.parametrize(("color", "expected"), [("white", 2), ("black", -2)])
def test_quem_leva_mate_continua_precisando_dos_mesmos_lances(tree, color, expected):
    # pretas jogam (depois de 1.e4); as brancas têm mate em 2 por qualquer lance: faltam os mesmos 2 depois do lance
    line = "e2e4"
    tree.engines.script = make_script(
        line, {"e7e5": Evaluation(mate=2), "c7c5": Evaluation(mate=2), "e7e6": Evaluation(mate=2)}
    )
    tree.prime(line)
    eval_ = tree.position(line=line, color=color).json()["eval"]
    assert eval_["mate"] == expected  # contado da posição mostrada
    assert [m["mate"] for m in eval_["best_moves"]] == [expected] * 3  # contado depois do lance (as pretas levam mate)


SCHOLAR = "e2e4,e7e5,f1c4,b8c6,d1h5,g8f6"  # as brancas dão mate em 1 com Qxf7


@pytest.mark.parametrize(("color", "win", "mate"), [("white", 100.0, 1), ("black", 0.0, -1)])
def test_lance_que_da_xeque_mate_sai_terminal_sem_gastar_o_motor(tree, color, win, mate):
    tree.engines.script = make_script(SCHOLAR, {"h5f7": Evaluation(mate=1), "h5h4": Evaluation(cp=-100), "d2d3": Evaluation(cp=-150)})
    tree.prime(SCHOLAR)
    eval_ = tree.position(line=SCHOLAR, color=color).json()["eval"]
    assert eval_["mate"] == mate and eval_["win_pct"] == win
    assert (eval_["best_moves"][0]["mate"], eval_["best_moves"][0]["cp"], eval_["best_moves"][0]["win_pct"]) == (0, None, win)
    body = tree.settle("h5f7", line=SCHOLAR, color=color)
    child = body["moves"][0]["eval"]
    assert child["terminal"] == "checkmate" and child["source"] == "rules" and child["mate"] == 0 and child["win_pct"] == win
    assert child["loss"] == 0.0 and child["best"] is True
    assert tree.engines.calls == []  # nem a referência nem o filho tocaram o motor


FOOLS_MATE = "f2f3,e7e5,g2g4,d8h4"  # as brancas estão em xeque-mate


@pytest.mark.parametrize(("color", "win"), [("white", 0.0), ("black", 100.0)])
def test_xeque_mate_no_tabuleiro_quem_esta_na_vez_foi_mateado(tree, color, win):
    eval_ = tree.position(line=FOOLS_MATE, color=color).json()["eval"]
    assert eval_ == {
        "status": "ready", "pov": color, "cp": None, "mate": 0, "win_pct": win, "depth": 0, "truncated": False,
        "source": "rules", "terminal": "checkmate", "best_moves": [], "rules": RULES,
    }
    assert tree.engines.calls == [] and tree.engines.engines == []


def test_afogamento_no_tabuleiro_vale_50(tree):
    line = ",".join(chess_uci(
        "e3 a5 Qh5 Ra6 Qxa5 h5 h4 Rah6 Qxc7 f6 Qxd7+ Kf7 Qxb7 Qd3 Qxb8 Qh7 Qxc8 Kg6 Qe6".split()
    ))
    for color in ("white", "black"):
        eval_ = tree.position(line=line, color=color).json()["eval"]
        assert (eval_["terminal"], eval_["cp"], eval_["mate"], eval_["win_pct"], eval_["source"]) == ("stalemate", 0, None, 50.0, "rules")
    assert tree.engines.calls == []


def chess_uci(sans: list[str]) -> list[str]:
    board = chess.Board()
    result = []
    for san in sans:
        move = board.parse_san(san)
        result.append(move.uci())
        board.push(move)
    return result


# --- os filhos: o exemplo do contrato, método do loss, profundidade ---


def expected_example() -> dict:
    return {
        "color": "white",
        "line": [{"uci": "d2d4", "san": "d4"}, {"uci": "d7d5", "san": "d5"}],
        "position": {
            "status": "ready", "pov": "white", "cp": 22, "mate": None, "win_pct": 52.0, "depth": 14,
            "truncated": False, "source": "cache", "terminal": None, "rules": RULES,
            "best_moves": [
                {"rank": 1, "uci": "c2c4", "san": "c4", "cp": 22, "mate": None, "win_pct": 52.0, "loss": 0.0, "best": True},
                {"rank": 2, "uci": "g1f3", "san": "Nf3", "cp": 18, "mate": None, "win_pct": 51.7, "loss": 0.4, "best": True},
                {"rank": 3, "uci": "c1f4", "san": "Bf4", "cp": 10, "mate": None, "win_pct": 50.9, "loss": 1.1, "best": False},
            ],
        },
        "moves": [
            {"uci": "c1f4", "san": "Bf4", "by_user": True,
             "eval": {"status": "ready", "pov": "white", "cp": 10, "mate": None, "win_pct": 50.9, "depth": 14, "truncated": False,
                      "source": "parent_lines", "terminal": None, "loss": 1.1, "best": False}},
            {"uci": "a2a3", "san": "a3", "by_user": True,
             "eval": {"status": "ready", "pov": "white", "cp": -5, "mate": None, "win_pct": 49.5, "depth": 12, "truncated": False,
                      "source": "cache", "terminal": None, "loss": 2.3, "best": False}},
            {"uci": "c2c4", "san": "c4", "by_user": True,
             "eval": {"status": "ready", "pov": "white", "cp": 22, "mate": None, "win_pct": 52.0, "depth": 14, "truncated": False,
                      "source": "parent_lines", "terminal": None, "loss": 0.0, "best": True}},
        ],
        "complete": True,
    }


def test_exemplo_do_contrato_sai_exatamente_assim(example):
    example.prime()
    assert example.settle("c1f4,a2a3,c2c4") == expected_example()
    searched = [(call["epd"], call["depth"], call["multipv"]) for call in example.engines.calls]
    # só o a3 e a referência (o filho do c4) foram buscados, a profundidade 12, MultiPV 1: Bf4 e c4 vêm das linhas
    assert sorted(searched) == sorted([(child_epd(LINE, "a2a3"), 12, 1), (child_epd(LINE, "c2c4"), 12, 1)])


def test_complete_true_nao_traz_retry_after_e_incompleto_traz(example):
    example.prime()
    example.engines.block()
    incomplete = example.evals("a2a3").json()
    assert incomplete["complete"] is False and incomplete["retry_after_ms"] == 500
    example.engines.release()
    assert "retry_after_ms" not in example.settle("a2a3")


def test_a_resposta_nao_pode_ser_guardada_pelo_navegador(example):
    assert example.evals("c1f4").headers["cache-control"] == "no-store"


def test_loss_de_lance_nas_linhas_so_depende_das_linhas(example):
    """(a) Em best_moves os dois termos vêm do MultiPV da posição: a busca do filho nem acontece nem altera o loss."""
    example.prime()
    child = example.settle("c1f4")["moves"][0]["eval"]  # a busca do filho de Bf4 diria 999 cp (e 14: nada)
    assert (child["loss"], child["win_pct"], child["source"], child["depth"]) == (1.1, 50.9, "parent_lines", 14)
    assert child_epd(LINE, "c1f4") not in [call["epd"] for call in example.engines.calls]


def test_loss_de_lance_fora_das_linhas_so_depende_de_buscas_de_filho(tmp_path):
    """(b) Fora de best_moves os dois termos vêm de buscas de filho: as linhas do pai não alteram o loss;
    a busca do filho do 1º lance (a referência) altera."""
    outcomes = {}
    for rank1_cp, reference_cp in ((22, 20), (150, 20), (22, 60)):
        directory = tmp_path / f"r{rank1_cp}_{reference_cp}"
        directory.mkdir()
        engines = FakeEngines()
        engines.script = make_script(
            LINE,
            {"c2c4": Evaluation(cp=rank1_cp), "g1f3": Evaluation(cp=18), "c1f4": Evaluation(cp=10), "a2a3": Evaluation(cp=-60)},
            {child_epd(LINE, "c2c4"): {12: Evaluation(cp=reference_cp)}, child_epd(LINE, "a2a3"): {12: Evaluation(cp=-5)}},
        )
        app = build_test_app(directory, interactive_engine_factory=engines)
        with TestClient(app) as client:
            helper = Tree(app, client, engines)
            helper.prime()
            outcomes[(rank1_cp, reference_cp)] = helper.settle("a2a3")["moves"][0]["eval"]["loss"]
    assert outcomes[(22, 20)] == outcomes[(150, 20)] == round(chance(20) - chance(-5), 1) == 2.3
    assert outcomes[(22, 60)] == round(chance(60) - chance(-5), 1) != outcomes[(22, 20)]


def test_filho_no_cache_em_14_e_referencia_em_12_nao_mistura_profundidades(example):
    """R1: o cache serve "profundidade ou mais"; para o loss dos filhos só vale a profundidade EXATA."""
    example.prime()
    example.prime(uci="a2a3", depth=14, multipv=3)  # o filho já está no cache, em 14 (valor muito diferente: -300)
    body = example.settle("a2a3")
    child = body["moves"][0]["eval"]
    assert child["depth"] == 12  # buscou de novo em 12 (e o resultado chega pelo cache, no polling seguinte)
    assert child["cp"] == -5 and child["loss"] == 2.3  # a mistura (-300 em 14 contra 20 em 12) daria 33
    assert (child_epd(LINE, "a2a3"), 12, 1) in [(c["epd"], c["depth"], c["multipv"]) for c in example.engines.calls]


def test_filho_ja_no_cache_na_profundidade_exata_nao_roda_o_motor(example):
    example.prime()
    example.prime(uci="a2a3", depth=12, multipv=1)
    example.prime(uci="c2c4", depth=12, multipv=1)
    body = example.settle("a2a3")
    assert body["moves"][0]["eval"]["source"] == "cache" and body["moves"][0]["eval"]["loss"] == 2.3
    assert example.engines.calls == []


def test_busca_truncada_nao_serve_de_termo_e_o_loss_fica_null(tree):
    tree.engines.script = make_script(
        LINE, EXAMPLE_LINES, {child_epd(LINE, "a2a3"): {12: Evaluation(cp=-5)}, child_epd(LINE, "c2c4"): {12: Evaluation(cp=20)}}
    )
    base = tree.engines.script

    def shallow(board, depth, multipv):  # o filho do a3 para antes da profundidade (a trava de tempo)
        lines = base(board, depth, multipv)
        if board.epd() == child_epd(LINE, "a2a3"):
            return [SearchLine(line.evaluation, line.pv, 9) for line in lines]
        return lines

    tree.engines.script = shallow
    tree.prime()
    child = tree.settle("a2a3")["moves"][0]["eval"]
    assert (child["depth"], child["truncated"], child["loss"], child["best"]) == (9, True, None, None)


def test_loss_espera_a_referencia_e_complete_continua_false(example):
    example.prime()
    example.prime(uci="a2a3", depth=12, multipv=1)  # o filho do a3 já tem valor; a referência não
    example.engines.block()
    body = example.evals("a2a3").json()
    child = body["moves"][0]["eval"]
    assert child["status"] == "ready" and child["loss"] is None and child["best"] is None
    assert body["complete"] is False  # o front precisa repetir para receber o loss
    example.engines.release()
    assert example.settle("a2a3")["moves"][0]["eval"]["loss"] == 2.3


def test_lance_do_adversario_tem_o_loss_dele(tree):
    # as pretas jogam (depois de 1.e4); o usuário é o das brancas. Das brancas: e5=20, c5=30, a6=120.
    line = "e2e4"
    tree.engines.script = make_script(
        line, {"e7e5": Evaluation(cp=20), "c7c5": Evaluation(cp=30), "e7e6": Evaluation(cp=40), "a7a6": Evaluation(cp=120)},
        {child_epd(line, "a7a6"): {12: Evaluation(cp=120)}, child_epd(line, "e7e5"): {12: Evaluation(cp=20)}},
    )
    tree.prime(line)
    body = tree.settle("e7e5,c7c5,a7a6", line=line)
    by = {move["uci"]: move for move in body["moves"]}
    assert [by[u]["by_user"] for u in ("e7e5", "c7c5", "a7a6")] == [False, False, False]
    assert by["e7e5"]["eval"]["loss"] == 0.0 and by["e7e5"]["eval"]["best"] is True
    # c5 está nas linhas (a 2ª das pretas): a perda é das PRETAS
    expected_c5 = round((100 - chance(20)) - (100 - chance(30)), 1)
    assert by["c7c5"]["eval"]["loss"] == expected_c5 and by["c7c5"]["eval"]["source"] == "parent_lines"
    # a6 fica fora das 3 linhas: busca de filho, mesma régua (chance de quem joga: as pretas)
    expected_a6 = round((100 - chance(20)) - (100 - chance(120)), 1)
    assert by["a7a6"]["eval"]["source"] != "parent_lines" and by["a7a6"]["eval"]["loss"] == expected_a6
    assert by["a7a6"]["eval"]["loss"] > 2 and by["a7a6"]["eval"]["best"] is False
    # win_pct é sempre do usuário (brancas): a6 é BOM para quem joga de brancas
    assert by["a7a6"]["eval"]["win_pct"] == round(chance(120), 1)


# --- a fila: ordem, uma busca só, privacidade ---


def test_enfileira_de_baixo_para_cima_em_toda_chamada_e_a_referencia_por_ultimo(example):
    moves = ["a2a3", "b2b3", "h2h3", "g2g3", "e2e3"]  # todos fora das linhas: precisam de busca de filho
    example.prime()
    example.engines.block()
    example.evals(",".join(moves))  # 1ª chamada
    example.evals(",".join(moves))  # o polling: a ordem não pode mudar
    example.engines.release()
    wait_until(lambda: example.evals(",".join(moves)).json()["complete"], 10)
    order = [call["epd"] for call in example.engines.calls]
    expected = [child_epd(LINE, "c2c4")] + [child_epd(LINE, uci) for uci in moves]  # a referência, depois de cima para baixo
    assert order == expected


def test_posicao_de_position_e_de_evals_sao_uma_busca_so(example):
    example.engines.block()
    example.position()  # enfileira a posição (depth 14, multipv 3)
    example.evals("c1f4")  # o polling pede a MESMA busca (mesmos depth, multipv e time_limit)
    example.engines.release()
    wait_until(lambda: example.evals("c1f4").json()["complete"], 10)
    parent = board_after("d2d4", "d7d5").epd()
    assert [call for call in example.engines.calls if call["epd"] == parent and call["depth"] == 14] == [
        c for c in example.engines.calls if c["epd"] == parent
    ]
    assert len([c for c in example.engines.calls if c["epd"] == parent]) == 1


def test_posicao_pendente_deixa_os_filhos_sem_job(example):
    example.engines.block()
    body = example.evals("c1f4,a2a3").json()
    assert body["position"]["status"] == "pending" and body["complete"] is False
    assert [m["eval"] for m in body["moves"]] == [
        {"status": "pending", "pov": "white", "job": None, "retry_after_ms": 500}
    ] * 2
    example.engines.release()


def test_sem_motor_todos_os_itens_ficam_unavailable_e_a_resposta_e_200(example):
    example.engines.missing = True
    body = example.evals("c1f4,a2a3").json()
    assert body["complete"] is True and "retry_after_ms" not in body
    assert body["position"]["status"] == "unavailable"
    assert all(m["eval"]["status"] == "unavailable" and m["eval"]["reason"] == "engine_not_found" for m in body["moves"])
    assert [m["san"] for m in body["moves"]] == ["Bf4", "a3"]


# --- validação, erros e privacidade ---


def test_evals_valida_moves_e_nao_poe_a_fen_na_mensagem(tree):
    line = "e2e4,e7e5,g1f3,b8c6,f1c4,g8f6"  # o roque das brancas é legal
    fen_pieces = "rnbqkb"

    def error(**kwargs):
        response = tree.evals(line=line, **kwargs)
        assert response.status_code == 422, response.text
        body = response.json()["error"]
        assert body["code"] == "invalid_parameter"
        assert fen_pieces not in response.text and "/" not in body["message"]  # nunca a FEN
        return body

    error(moves="a2a5")  # ilegal
    error(moves="zzzz")
    error(moves="e1g1,e1h1")  # repetido DEPOIS de padronizar o roque
    error(moves="d2d3,d2d3")
    error(moves="d2d3,,d2d4")
    error(moves=",".join(["a2a3", "b2b3", "c2c3", "d2d3", "e2e3", "f2f3", "g2g3", "h2h3", "a2a4", "b2b4", "c2c4", "d2d4", "g2g4"]))
    assert tree.evals(moves="e1h1", line=line).status_code == 200  # o roque padronizado vale (e1h1 vira e1g1)
    assert tree.evals(moves="e1g1", line=line, wait_ms=0).json()["moves"][0]["uci"] == "e1g1"


def test_evals_limites_e_erros_de_parametro(tree):
    assert tree.client.get("/api/openings/position/evals").status_code == 422  # falta color
    assert tree.evals(wait_ms=5001).status_code == 422
    assert tree.evals(color="verde").status_code == 422
    assert tree.evals(moves="a" * 81).status_code == 422  # mais de 80 caracteres
    assert tree.evals(moves="a2a3" + " " * 80, line="").status_code == 422  # curto de lances, mas longo demais: só o limite de texto pega
    assert tree.evals(line=",".join(["a2a3"] * 41)).status_code == 422
    twelve = ["a2a3", "b2b3", "c2c3", "d2d3", "e2e3", "f2f3", "g2g3", "h2h3", "a2a4", "b2b4", "c2c4", "d2d4"]
    assert tree.evals(moves=",".join(twelve), line="").status_code == 200  # 12 cabem
    assert tree.evals(moves=",".join(twelve + ["e2e4"]), line="").status_code == 422  # o 13º, legal e distinto, não


def test_sem_usuario_configurado_da_409(tmp_path):
    app = build_test_app(tmp_path, username=None, interactive_engine_factory=FakeEngines())
    with TestClient(app) as client:
        response = client.get("/api/openings/position/evals", params={"color": "white"})
    assert response.status_code == 409 and response.json()["error"]["code"] == "user_not_configured"


def test_nenhum_log_tem_fen_linha_ou_lances(example, caplog):
    caplog.set_level(logging.DEBUG)
    example.prime()
    example.settle("c1f4,a2a3")
    example.position()
    example.evals("zzzz")  # também o erro
    # O log do próprio cliente de teste (httpx) mostra as URLs que o TESTE pediu; o que vale é o do servidor.
    text = "\n".join(record.getMessage() for record in caplog.records if record.name != "httpx")
    for secret in ("rnbqkbnr", "RNBQKBNR", "d2d4,d7d5", "c1f4", "a2a3"):
        assert secret not in text, secret
