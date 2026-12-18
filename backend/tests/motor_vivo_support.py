import threading
import time

import chess

from app.services.classificador import Evaluation
from app.services.stockfish import EngineCrashed, SearchLine
from tests.motor_support import FakeEngines


class PassoABusca:
    def __init__(self, fabrica):
        self.fabrica = fabrica
        self.name = fabrica.name
        self.closed = False

    def search(self, board, depth, multipv, time_limit, stop, root_moves=None, publish=None):
        fabrica = self.fabrica
        epd = board.epd()
        with fabrica.lock:
            fabrica.calls.append({"epd": epd, "depth": depth, "multipv": multipv, "root_moves": root_moves})
            fabrica.publicadores.append(publish is not None)
            numero = len(fabrica.calls)
        fabrica.started.set()
        if fabrica.crash_always or epd in fabrica.cair_em:
            raise EngineCrashed(fabrica.mensagem_queda)
        etapas = [fundo for fundo in fabrica.profundidades if fundo < depth] + [depth]
        linhas = []
        for indice, fundo in enumerate(etapas):
            if not fabrica.passar(stop):
                with fabrica.lock:
                    fabrica.paradas.append(epd)
                if fabrica.segurar_parada:
                    fabrica.largar.wait(10)
                return None
            if fabrica.pausa:
                time.sleep(fabrica.pausa)
            linhas = self.linhas(board, fundo, multipv, root_moves)
            if publish is not None:
                publish(list(linhas))
            if fabrica.cai_na_tentativa == numero and indice == 1:
                fabrica.queda.wait(10)
                raise EngineCrashed(fabrica.mensagem_queda)
        if fabrica.segurar_final:
            while not fabrica.liberou_final.is_set() and not stop.is_set():
                time.sleep(0.005)
        with fabrica.lock:
            fabrica.concluidas.append(epd)
        if fabrica.finais:
            linhas = [SearchLine(linha.evaluation, linha.pv, fundo) for linha, fundo in zip(linhas, fabrica.finais, strict=False)]
        return linhas

    def linhas(self, board, fundo, multipv, root_moves):
        lances = list(root_moves) if root_moves else list(board.legal_moves)
        resultado = []
        for indice, lance in enumerate(lances[: 1 if root_moves else multipv]):
            depois = chess.Board(board.fen())
            depois.push(lance)
            resposta = next(iter(depois.legal_moves), None)
            pv = [lance] + ([resposta] if resposta else [])
            resultado.append(SearchLine(Evaluation(cp=30 + fundo - 10 * indice), pv, fundo))
        return resultado

    def kill(self):
        pass

    def close(self):
        self.closed = True


class MotorAntigo:
    name = "FakeSF antigo 1.0"

    def __init__(self):
        self.chamadas = []

    def search(self, board, depth, multipv, time_limit, stop, root_moves=None):
        self.chamadas.append(board.epd())
        lances = list(root_moves) if root_moves else list(board.legal_moves)
        return [SearchLine(Evaluation(cp=20), [lances[0]], depth)]

    def close(self):
        pass


class FabricaEmPassos(FakeEngines):
    def __init__(self, profundidades=(8, 10, 12), livre=False):
        super().__init__()
        self.profundidades = list(profundidades)
        self.cond = threading.Condition()
        self.livre = livre
        self.permissoes = 0
        self.paradas = []
        self.concluidas = []
        self.publicadores = []
        self.segurar_final = False
        self.pausa = 0.0
        self.finais = None
        self.cair_em = set()
        self.segurar_parada = False
        self.largar = threading.Event()
        self.liberou_final = threading.Event()
        self.cai_na_tentativa = 0
        self.queda = threading.Event()
        self.mensagem_queda = "o processo morreu"

    def __call__(self):
        engine = PassoABusca(self)
        with self.lock:
            self.engines.append(engine)
        return engine

    def liberar(self, quantas=1):
        with self.cond:
            self.permissoes += quantas
            self.cond.notify_all()

    def soltar(self):
        with self.cond:
            self.livre = True
            self.cond.notify_all()
        self.liberou_final.set()
        self.queda.set()
        self.largar.set()

    def passar(self, stop):
        with self.cond:
            while not self.livre and self.permissoes <= 0:
                if stop.is_set():
                    return False
                self.cond.wait(0.005)
            if not self.livre:
                self.permissoes -= 1
        return not stop.is_set()

    def aguardar_nada_parado(self, segundos=0.15):
        time.sleep(segundos)
        with self.lock:
            return list(self.paradas)
