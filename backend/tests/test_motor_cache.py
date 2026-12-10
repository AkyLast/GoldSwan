"""Etapa 8: o cache `position_evals` (regras do contrato, "O cache position_evals")."""

import chess
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.db.models import PositionEval
from app.services.avaliacoes import PV_MAX_PLIES, TRIM_BATCH, EvalCache, NewLine
from app.services.classificador import Evaluation
from tests.motor_support import FIXED_NOW, START_EPD, make_session_factory

V = "Stockfish 16"
LEGAL = 20  # lances legais da posição inicial


def lines(count: int, base: int = 30) -> list[NewLine]:
    moves = list(chess.Board().legal_moves)
    return [NewLine(Evaluation(cp=base - 10 * i), [moves[i]]) for i in range(count)]


@pytest.fixture
def cache(tmp_path):
    return EvalCache(make_session_factory(tmp_path), 1000, lambda: FIXED_NOW)


def rows(cache) -> list[tuple]:
    with cache._session_factory() as session:
        return [tuple(r) for r in session.execute(
            select(PositionEval.depth, PositionEval.rank, PositionEval.cp, PositionEval.mate).order_by(
                PositionEval.depth, PositionEval.rank))]


def test_miss_em_cache_vazio(cache):
    assert cache.lookup(START_EPD, V, 12, 1, LEGAL) is None


def test_hit_na_mesma_profundidade_e_multipv(cache):
    assert cache.store(START_EPD, V, 12, lines(3))
    hit = cache.lookup(START_EPD, V, 12, 3, LEGAL)
    assert hit.depth == 12 and [(line.rank, line.evaluation.cp) for line in hit.lines] == [(1, 30), (2, 20), (3, 10)]


@pytest.mark.parametrize(
    ("stored_depth", "asked_depth", "hit"),
    [(14, 12, True), (12, 12, True), (12, 14, False), (20, 1, True), (11, 12, False)],
)
def test_profundidade_maior_ou_igual_serve(cache, stored_depth, asked_depth, hit):
    cache.store(START_EPD, V, stored_depth, lines(1))
    assert (cache.lookup(START_EPD, V, asked_depth, 1, LEGAL) is not None) is hit


def test_multipv_menor_serve_e_devolve_so_as_primeiras_linhas(cache):
    cache.store(START_EPD, V, 12, lines(3))
    hit = cache.lookup(START_EPD, V, 12, 2, LEGAL)
    assert [line.rank for line in hit.lines] == [1, 2]
    assert [line.rank for line in cache.lookup(START_EPD, V, 12, 1, LEGAL).lines] == [1]


def test_multipv_maior_que_o_guardado_erra(cache):
    cache.store(START_EPD, V, 12, lines(1))
    assert cache.lookup(START_EPD, V, 12, 3, LEGAL) is None


def test_multipv_acima_dos_lances_legais_basta_ter_todos_os_legais(cache):
    epd = "4k3/8/8/8/8/8/8/K7 w - -"  # o rei branco tem 3 lances; a busca só devolveu 2 linhas
    two = [NewLine(Evaluation(cp=0), [chess.Move.from_uci(uci)]) for uci in ("a1a2", "a1b1")]
    cache.store(epd, V, 10, two)
    assert cache.lookup(epd, V, 10, 5, legal_moves=2) is not None  # (a posição tem 2 lances legais, segundo quem chama)
    assert cache.lookup(epd, V, 10, 5, legal_moves=3) is None


def test_sem_lances_legais_nao_ha_o_que_buscar(cache):
    assert cache.lookup(START_EPD, V, 1, 1, 0) is None


def test_vale_o_maior_depth_que_tenha_todas_as_ranks(cache):
    cache.store(START_EPD, V, 14, lines(3, base=14))
    cache.store(START_EPD, V, 20, lines(1, base=20))  # profundo, mas só a 1ª linha
    hit = cache.lookup(START_EPD, V, 12, 3, LEGAL)
    assert hit.depth == 14  # o de 20 não tem 3 linhas
    hit = cache.lookup(START_EPD, V, 12, 1, LEGAL)
    assert hit.depth == 20 and hit.lines[0].evaluation.cp == 20  # o maior que serve


def test_outra_versao_do_motor_e_ignorada(cache):
    cache.store(START_EPD, "Stockfish 15", 12, lines(1))
    assert cache.lookup(START_EPD, V, 12, 1, LEGAL) is None
    assert cache.lookup(START_EPD, "Stockfish 15", 12, 1, LEGAL) is not None


def test_o_conjunto_de_um_epd_e_depth_vem_de_uma_busca_so(cache):
    cache.store(START_EPD, V, 12, lines(1, base=50))
    cache.store(START_EPD, V, 12, lines(3, base=30))  # busca maior no mesmo depth: troca TUDO
    assert rows(cache) == [(12, 1, 30, None), (12, 2, 20, None), (12, 3, 10, None)]


def test_busca_com_menos_linhas_nunca_encolhe_o_conjunto(cache):
    cache.store(START_EPD, V, 12, lines(3))
    assert cache.store(START_EPD, V, 12, lines(1, base=99)) is False
    assert rows(cache) == [(12, 1, 30, None), (12, 2, 20, None), (12, 3, 10, None)]


def test_busca_com_o_mesmo_numero_de_linhas_substitui(cache):
    cache.store(START_EPD, V, 12, lines(2, base=30))
    cache.store(START_EPD, V, 12, lines(2, base=44))
    assert rows(cache) == [(12, 1, 44, None), (12, 2, 34, None)]


def test_profundidades_diferentes_convivem(cache):
    cache.store(START_EPD, V, 12, lines(1))
    cache.store(START_EPD, V, 16, lines(2))
    assert [r[0] for r in rows(cache)] == [12, 16, 16]


def test_mate_fica_na_coluna_mate_com_sinal(cache):
    cache.store(START_EPD, V, 12, [NewLine(Evaluation(mate=-3), [chess.Move.from_uci("e2e4")])])
    hit = cache.lookup(START_EPD, V, 12, 1, LEGAL)
    assert hit.lines[0].evaluation == Evaluation(cp=None, mate=-3)
    assert rows(cache) == [(12, 1, None, -3)]


def test_variante_guardada_tem_no_maximo_16_meios_lances(cache):
    board, pv = chess.Board(), []
    for _ in range(40):  # 40 meios-lances legais: vai e volta com os cavalos
        for uci in ("g1f3", "g8f6", "f3g1", "f6g8"):
            move = chess.Move.from_uci(uci)
            if move in board.legal_moves and len(pv) < 40:
                pv.append(move)
                board.push(move)
    cache.store(START_EPD, V, 12, [NewLine(Evaluation(cp=1), pv)])
    assert len(cache.lookup(START_EPD, V, 12, 1, LEGAL).lines[0].pv) == PV_MAX_PLIES == 16


def test_o_banco_exige_exatamente_um_entre_cp_e_mate(cache):
    base = dict(epd="e", depth=1, rank=1, pv_uci="e2e4", engine_version=V, created_at=FIXED_NOW.replace(tzinfo=None))
    for bad in ({"cp": None, "mate": None}, {"cp": 1, "mate": 1}):
        with pytest.raises(IntegrityError), cache._session_factory.begin() as session:
            session.add(PositionEval(**base, **bad))


def test_o_banco_nao_aceita_a_mesma_chave_duas_vezes(cache):
    base = dict(epd="e", depth=1, rank=1, cp=1, mate=None, pv_uci="e2e4", engine_version=V,
                created_at=FIXED_NOW.replace(tzinfo=None))
    with pytest.raises(IntegrityError), cache._session_factory.begin() as session:
        session.add_all([PositionEval(**base), PositionEval(**base)])


def test_data_de_criacao_vem_do_relogio_em_utc_sem_fuso(cache):
    cache.store(START_EPD, V, 12, lines(1))
    with cache._session_factory() as session:
        assert session.scalar(select(PositionEval.created_at)) == FIXED_NOW.replace(tzinfo=None)


# --- teto de linhas: poda incremental ---


def small_cache(tmp_path, max_rows):
    return EvalCache(make_session_factory(tmp_path, "poda.db"), max_rows, lambda: FIXED_NOW)


def epd_n(number: int) -> str:
    return f"8/8/8/8/8/8/8/K{number % 8}k{number // 8 % 8} w - -"


def total(cache) -> int:
    with cache._session_factory() as session:
        return session.scalar(select(func.count()).select_from(PositionEval))


def test_passou_do_teto_apaga_as_mais_antigas(tmp_path):
    cache = small_cache(tmp_path, 10)
    for number in range(8):  # 8 posições x 2 linhas = 16 linhas, teto 10
        cache.store(epd_n(number), V, 5, lines(2))
    assert total(cache) == 10
    with cache._session_factory() as session:
        kept = set(session.scalars(select(PositionEval.epd)))
    assert epd_n(0) not in kept and epd_n(1) not in kept and epd_n(7) in kept  # as primeiras saíram


def test_a_poda_apaga_no_maximo_500_por_escrita(tmp_path):
    cache = small_cache(tmp_path, 1000)
    cache.store(epd_n(1), V, 5, lines(1))
    with cache._session_factory.begin() as session:  # banco com muito além do teto (ex.: teto reduzido no .env)
        session.add_all(
            PositionEval(epd=f"x{i}", depth=1, rank=1, cp=0, mate=None, pv_uci="e2e4", engine_version=V,
                         created_at=FIXED_NOW.replace(tzinfo=None))
            for i in range(2000)
        )
    cache.count()  # o contador interno vê as 2001 linhas
    cache.store(epd_n(2), V, 5, lines(1))
    assert total(cache) == 2002 - TRIM_BATCH  # 1502: o lote é de 500, não tudo de uma vez
    cache.store(epd_n(3), V, 5, lines(1))
    assert total(cache) == 1503 - TRIM_BATCH  # 1003: converge aos poucos
    cache.store(epd_n(4), V, 5, lines(1))
    assert total(cache) == 1000  # perto do teto, apaga só o excesso (1004 -> 1000)


def test_dentro_do_teto_nada_e_apagado(tmp_path):
    cache = small_cache(tmp_path, 100)
    for number in range(10):
        cache.store(epd_n(number), V, 5, lines(3))
    assert total(cache) == 30


def test_o_contador_interno_acompanha_substituicoes(tmp_path):
    cache = small_cache(tmp_path, 100)
    cache.store(epd_n(1), V, 5, lines(3))
    cache.store(epd_n(1), V, 5, lines(3))  # troca as mesmas 3 linhas: continuam 3
    assert cache._rows == 3 == total(cache)
    cache.store(epd_n(1), V, 5, lines(1))  # recusada (encolheria): nada muda
    assert cache._rows == 3 == total(cache)


def test_count_conta_a_tabela(tmp_path):
    cache = small_cache(tmp_path, 100)
    cache.store(epd_n(1), V, 5, lines(2))
    assert cache.count() == 2


def test_linhas_de_outra_versao_envelhecem_primeiro(tmp_path):
    cache = small_cache(tmp_path, 4)
    cache.store(epd_n(1), "Stockfish 15", 5, lines(2))
    cache.store(epd_n(2), V, 5, lines(2))
    cache.store(epd_n(3), V, 5, lines(2))  # 6 linhas, teto 4: saem as 2 mais antigas (a versão velha)
    with cache._session_factory() as session:
        assert set(session.scalars(select(PositionEval.engine_version))) == {V}


def test_store_sem_linhas_nao_faz_nada(cache):
    assert cache.store(START_EPD, V, 12, []) is False
    assert rows(cache) == []


def test_tabela_foi_criada_pela_migracao_sem_dados(tmp_path):
    factory = make_session_factory(tmp_path, "nova.db")
    with factory() as session:
        assert session.scalar(text("SELECT count(*) FROM position_evals")) == 0


# --- linha adulterada ou corrompida no banco (revisão da Lupa) ---


def tamper(cache, depth: int, rank: int, pv_uci: str) -> None:
    with cache._session_factory.begin() as session:
        session.execute(text("UPDATE position_evals SET pv_uci = :pv WHERE depth = :d AND rank = :r"),
                        {"pv": pv_uci, "d": depth, "r": rank})


@pytest.mark.parametrize("pv_uci", ["e2e5", "zzzz", "e2e4 e2e4", "", "   ", "e2e4 e7e5 e1e8", "💥"])
def test_pv_adulterado_vira_miss_com_aviso_sem_a_fen(cache, caplog, pv_uci):
    cache.store(START_EPD, V, 12, lines(2))
    tamper(cache, 12, 2, pv_uci)
    assert cache.lookup(START_EPD, V, 12, 2, LEGAL) is None  # o conjunto está incompleto/inválido: não é acerto
    text_logged = " ".join(r.getMessage() for r in caplog.records if r.levelname == "WARNING")
    assert "PV inválida" in text_logged and "rnbqkbnr" not in text_logged and "e2e5" not in text_logged


def test_so_a_linha_da_rank_pedida_importa_e_o_conjunto_bom_mais_raso_serve(cache):
    cache.store(START_EPD, V, 20, lines(2, base=20))
    cache.store(START_EPD, V, 14, lines(2, base=14))
    tamper(cache, 20, 1, "e2e5")  # o conjunto mais fundo foi adulterado
    hit = cache.lookup(START_EPD, V, 12, 2, LEGAL)
    assert hit is not None and hit.depth == 14  # pula o inválido e usa o bom
    tamper(cache, 20, 2, "e2e5")
    assert cache.lookup(START_EPD, V, 12, 1, LEGAL).depth == 14


def test_a_proxima_busca_regrava_o_conjunto_adulterado(cache):
    cache.store(START_EPD, V, 12, lines(2))
    tamper(cache, 12, 1, "e2e5")
    assert cache.lookup(START_EPD, V, 12, 2, LEGAL) is None
    cache.store(START_EPD, V, 12, lines(2, base=40))  # a busca nova substitui o conjunto
    assert cache.lookup(START_EPD, V, 12, 2, LEGAL) is not None


def test_pv_valido_continua_servindo_intacto(cache):
    pv = [chess.Move.from_uci(uci) for uci in ("e2e4", "e7e5", "g1f3")]
    cache.store(START_EPD, V, 12, [NewLine(Evaluation(cp=7), pv)])
    assert cache.lookup(START_EPD, V, 12, 1, LEGAL).lines[0].pv == pv


def test_contador_de_linhas_sem_esperar_o_lock_de_escrita(cache):
    import threading

    cache.store(START_EPD, V, 12, lines(3))
    done = []
    holding = threading.Event()
    release = threading.Event()

    def writer():
        with cache._rows_lock:
            holding.set()
            release.wait(5)

    thread = threading.Thread(target=writer)
    thread.start()
    holding.wait(2)
    try:
        worker = threading.Thread(target=lambda: done.append((cache.rows_snapshot(), cache.count())))
        worker.start()
        worker.join(1.5)
        assert not worker.is_alive() and done == [(3, 3)]
    finally:
        release.set()
        thread.join()
