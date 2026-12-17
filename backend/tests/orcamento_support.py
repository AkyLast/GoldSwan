import random
import statistics
import time
from datetime import datetime, timedelta

import chess
from sqlalchemy import insert

from app.db.models import Game, GameAnalysis, Move, Puzzle, PuzzleAttempt, TrainingProgress
from app.services.classificador import game_phase
from app.services.indice import INDEX_VERSION
from tests.puzzle_support import MATE_FEN, MATE_LINE

PLIES = 40
COMECO = datetime(2026, 6, 1, 12)


def medir_ms(funcao, repeticoes=7, aquecimento=1):
    for _ in range(aquecimento):
        funcao()
    tempos = []
    for _ in range(repeticoes):
        inicio = time.perf_counter()
        funcao()
        tempos.append((time.perf_counter() - inicio) * 1000)
    return statistics.median(tempos), min(tempos), max(tempos)


def dentro_do_orcamento(nome, funcao, limite_ms, repeticoes=7, aquecimento=1):
    mediana, minimo, maximo = medir_ms(funcao, repeticoes, aquecimento)
    assert mediana <= limite_ms, f"{nome}: mediana {mediana:.1f} ms acima do orçamento de {limite_ms} ms (min {minimo:.1f}, max {maximo:.1f})"
    return mediana


def caminhada(semente):
    dados = random.Random(semente)
    tabuleiro = chess.Board()
    lances = []
    for ply in range(1, PLIES + 1):
        legais = list(tabuleiro.legal_moves)
        if not legais or tabuleiro.is_game_over():
            break
        lance = dados.choice(legais)
        lances.append((ply, tabuleiro.fullmove_number, "white" if tabuleiro.turn else "black", tabuleiro.san(lance), lance.uci(), tabuleiro.fen(), game_phase(tabuleiro)))
        tabuleiro.push(lance)
    return lances


def semear_em_massa(app, partidas, *, usuario="alice", puzzles_por_partida=0, tentativas=0, versao_puzzles=""):
    familias = ["Italian Game", "Sicilian Defense", "London System", "Caro-Kann Defense", "French Defense"]
    resultados = ["win", "loss", "draw"]
    classes_de_tempo = ["rapid", "blitz", "bullet", "daily"]
    jogos, analises, lances, puzzles = [], [], [], []
    for numero in range(1, partidas + 1):
        dados = random.Random(numero)
        passos = caminhada(numero)
        jogos.append(dict(
            id=numero, username=usuario, uuid=f"massa-{numero}", url=f"https://exemplo.invalid/{numero}",
            end_time=COMECO + timedelta(hours=numero * 7), color="white" if numero % 2 else "black",
            opponent=f"adv{numero % 17}", user_rating=1400 + numero % 90, opponent_rating=1400 + numero % 70,
            result=resultados[numero % 3], result_detail="x", rated=True, time_class=classes_de_tempo[numero % 4],
            time_control="600", eco="C20", eco_url=None, opening_name=familias[numero % 5],
            opening_family=familias[numero % 5], pgn='[Event "x"]\n\n' + " ".join(f"{p[3]}" for p in passos) + " *",
            raw_json="{}", index_version=INDEX_VERSION, family_line="e2e4", theory_plies=dados.randint(0, 14),
            theory_exit_epd=None, theory_exit_uci=None, theory_exit_san=None,
        ))
        analises.append(dict(
            game_id=numero, status="done", error=None, engine_version="Falso", depth=12,
            analyzed_at=COMECO + timedelta(days=200), puzzle_version=versao_puzzles, analysis_version=2,
            class_counts=None, class_counts_key=None, accuracy_user=None, accuracy_opponent=None, accuracy_key=None,
        ))
        for ply, numero_lance, cor, san, uci, fen, fase in passos:
            perda = dados.choice([0.0, 0.0, 0.0, 1.5, 4.0, 8.0, 12.0, 25.0])
            lances.append(dict(
                game_id=numero, ply=ply, move_number=numero_lance, color=cor, san=san, uci=uci, fen_before=fen,
                eval_before_cp=dados.randint(-150, 150), eval_before_mate=None, eval_after_cp=dados.randint(-150, 150),
                eval_after_mate=None, best_uci=uci, best_san=san, phase=fase, win_chance_loss=perda,
                eval_second_cp=None, eval_second_mate=None, sacrifice_value=0,
            ))
        for indice in range(puzzles_por_partida):
            puzzles.append(dict(
                kind="own_mistake", game_id=numero, ply=10 + indice, status="ready", discard_reason=None, fen=MATE_FEN,
                epd=" ".join(MATE_FEN.split()[:4]), color="black", phase=["opening", "middlegame", "endgame"][indice % 3],
                theme=["mate", "fork", "pin", "hanging", "skewer", "other"][(numero + indice) % 6], loss=30.0,
                mistake_uci="g8f6", mistake_san="Nf6", last_move_uci="d1h5", last_move_san="Qh5", solution_uci="g7g6",
                line_uci=MATE_LINE, eval_best_cp=-20, eval_best_mate=None, eval_second_cp=400, eval_second_mate=None,
                opening_line="e2e4", engine_version="Falso", depth=18, generation="1:x",
                generated_at=datetime(2026, 5, 1),
            ))
    with app.state.session_factory.begin() as sessao:
        sessao.execute(insert(Game), jogos)
        sessao.execute(insert(GameAnalysis), analises)
        sessao.execute(insert(Move), lances)
        if puzzles:
            sessao.execute(insert(Puzzle), puzzles)
    if puzzles and tentativas:
        with app.state.session_factory.begin() as sessao:
            total = len(puzzles)
            sessao.execute(insert(PuzzleAttempt), [
                dict(
                    puzzle_id=1 + n % total, attempted_at=datetime(2026, 12, 1) - timedelta(days=n // total * 0 + n % 60),
                    attempted_on=(datetime(2026, 12, 1) - timedelta(days=n % 60)).date(), move_uci="g7g6",
                    result="correct" if n % 3 else "wrong", counted=True,
                )
                for n in range(tentativas)
            ])
            progresso = {}
            for n in range(tentativas):
                progresso[1 + n % total] = dict(
                    puzzle_id=1 + n % total, box=1 + n % 5, due_on=datetime(2026, 12, 3).date(), attempts=1, hits=1 if n % 3 else 0,
                    first_seen_on=datetime(2026, 11, 1).date(), last_counted_on=datetime(2026, 12, 1).date(),
                    updated_at=datetime(2026, 12, 1),
                )
            sessao.execute(insert(TrainingProgress), list(progresso.values()))
    return len(jogos), len(lances)
