import threading
import time

import chess

from app.services.classificador import Evaluation
from app.services.stockfish import EngineCrashed, LineResult, PositionResult

UCIS = ["e2e4", "e7e5", "g1f3", "b8c6"]


class Controle:
    def __init__(self, livre=True):
        self.cond = threading.Condition()
        self.livre = livre
        self.permitidas = 0
        self.tipos = []

    def passar(self, tipo):
        with self.cond:
            self.tipos.append(tipo)
            numero = len(self.tipos)
            self.cond.notify_all()
            self.cond.wait_for(lambda: self.livre or numero <= self.permitidas, timeout=30)

    def liberar(self, quantas=1):
        with self.cond:
            self.permitidas += quantas
            self.cond.notify_all()

    def soltar(self):
        with self.cond:
            self.livre = True
            self.cond.notify_all()

    def esperar_parada(self, terminou=lambda: False, timeout=15):
        limite = time.monotonic() + timeout
        with self.cond:
            while len(self.tipos) <= self.permitidas and not terminou():
                assert time.monotonic() < limite, "o motor falso não parou nem a análise terminou"
                self.cond.wait(0.02)

    @property
    def avaliacoes_liberadas(self):
        return sum(1 for tipo in self.tipos[: self.permitidas] if tipo == "evaluate")

    @property
    def chamadas(self):
        return len(self.tipos)


class MotorPassoAPasso:
    name = "FakeStockfish 1.0"

    def __init__(self, controle, script=UCIS, cai_com=None):
        self.controle = controle
        self.script = list(script)
        self.cai_com = cai_com

    def new_game(self):
        pass

    def evaluate(self, board):
        self.controle.passar("evaluate")
        if self.cai_com is not None:
            raise EngineCrashed(self.cai_com)
        ply = len(board.move_stack)
        melhor = chess.Move.from_uci(self.script[ply]) if ply < len(self.script) else next(iter(board.legal_moves), None)
        return PositionResult(Evaluation(cp=20), melhor)

    def evaluate_moves(self, board, moves, depth):
        self.controle.passar("moves")
        return LineResult(Evaluation(cp=-20), [moves[0]])

    def evaluate_lines(self, board, count):
        self.controle.passar("lines")
        return [LineResult(Evaluation(cp=20), [next(iter(board.legal_moves))])]

    def evaluate_lines_at(self, board, count, depth):
        self.controle.passar("lines")
        return [LineResult(Evaluation(cp=20), [next(iter(board.legal_moves))], depth)]

    def close(self):
        pass

