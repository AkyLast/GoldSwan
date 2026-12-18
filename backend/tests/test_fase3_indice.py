import os
import sqlite3
import statistics
import time

import pytest
from sqlalchemy import create_engine, event, text, update

from app.config import Settings
from app.db.models import Game, GameAnalysis, Move
from app.main import create_app
from app.services.chave_classes import accuracy_key
from app.services.classes import ClassRules
from app.services.comparacao import StandingCache, measures_by_game
from app.services.consulta_partidas import get_game_detail
from tests.badge_support import semear
from tests.medida_support import banco_de_medida, copiar_pela_api_de_backup
from tests.migracao_ciclo_support import (
    banco_em_arquivo, cabecas, cadeia_de_revisoes, conferir_modelos, contar_linhas, descer, esquema_de, revisao_atual, subir,
)
from tests.test_migracao_0007 import seed_previous

REVISAO = "0010"
ANTERIOR = "0009"
INDICE = "ix_moves_game_id_color_phase_win_chance_loss"
COLUNAS = ("game_id", "color", "phase", "win_chance_loss")
META_MS = 250
EXECUCOES = 11
MAX_CONSULTAS = 7
PASSOS_POR_BLOCO = 100
ORCAMENTO_DE_BLOCOS = {"m900": 21_500, "m3000": 72_000}
IDA_E_VOLTA = ["g1f3", "g8f6", "f3g1", "f6g8"]


def indices_dos_lances(engine):
    with engine.connect() as connection:
        return {
            linha[1]: [coluna[2] for coluna in connection.execute(text(f"PRAGMA index_info({linha[1]})"))]
            for linha in connection.execute(text("PRAGMA index_list(moves)"))
        }


def banco_na_anterior_com_dados(tmp_path):
    _, engine = seed_previous(tmp_path)
    subir(engine, ANTERIOR)
    return engine


def test_a_0010_esta_na_cadeia_das_migracoes():
    assert REVISAO in cadeia_de_revisoes()


def test_modelo_declara_o_indice_composto_dos_lances():
    nomes = {indice.name: [coluna.name for coluna in indice.columns] for indice in Move.__table__.indexes}
    assert nomes.get(INDICE) == list(COLUNAS)


def test_subir_cria_o_indice_preserva_as_linhas_e_bate_com_os_modelos(tmp_path):
    engine = banco_na_anterior_com_dados(tmp_path)
    assert INDICE not in indices_dos_lances(engine)
    antes = contar_linhas(engine, ("games", "game_analyses", "moves"))
    subir(engine, REVISAO)
    assert revisao_atual(engine) == REVISAO
    assert indices_dos_lances(engine)[INDICE] == list(COLUNAS)
    assert contar_linhas(engine, ("games", "game_analyses", "moves")) == antes
    subir(engine)
    conferir_modelos(engine)


def test_descer_remove_so_o_indice_e_subir_de_novo_devolve_o_mesmo_esquema(tmp_path):
    engine = banco_na_anterior_com_dados(tmp_path)
    subir(engine, REVISAO)
    com_indice = esquema_de(engine)
    antes = contar_linhas(engine, ("games", "game_analyses", "moves"))
    descer(engine, ANTERIOR)
    assert revisao_atual(engine) == ANTERIOR
    assert INDICE not in indices_dos_lances(engine)
    assert "ix_moves_win_chance_loss" in indices_dos_lances(engine)
    assert contar_linhas(engine, ("games", "game_analyses", "moves")) == antes
    subir(engine, REVISAO)
    assert esquema_de(engine) == com_indice


def estatisticas_do_planejador(engine):
    with engine.connect() as connection:
        existe = connection.execute(text("SELECT count(*) FROM sqlite_master WHERE name = 'sqlite_stat1'")).scalar()
        if not existe:
            return None
        return [tuple(linha) for linha in connection.execute(text("SELECT tbl, idx FROM sqlite_stat1"))]


def test_subir_analisa_o_banco_inteiro_e_nao_so_a_tabela_dos_lances(tmp_path):
    engine = banco_na_anterior_com_dados(tmp_path)
    assert estatisticas_do_planejador(engine) is None
    subir(engine, REVISAO)
    estatisticas = estatisticas_do_planejador(engine)
    assert estatisticas is not None
    assert {tabela for tabela, _ in estatisticas} >= {"games", "moves"}
    assert ("moves", INDICE) in estatisticas


def test_aplicar_a_cabeca_duas_vezes_e_idempotente(tmp_path):
    _, engine = banco_em_arquivo(tmp_path)
    subir(engine)
    primeiro = esquema_de(engine)
    subir(engine)
    assert esquema_de(engine) == primeiro
    assert [revisao_atual(engine)] == cabecas()


def test_o_app_sobe_um_banco_da_anterior_e_cria_o_indice(tmp_path):
    engine = banco_na_anterior_com_dados(tmp_path)
    create_app(Settings(username="alice", database_url=str(engine.url)))
    assert indices_dos_lances(engine)[INDICE] == list(COLUNAS)


def planos_da_comparacao(app):
    consultas = []

    def capturar(connection, cursor, statement, parameters, context, executemany):
        texto = " ".join(statement.split())
        if " FROM games" in texto and " JOIN moves" in texto and "GROUP BY" in texto:
            consultas.append((statement, parameters))

    with app.state.session_factory() as session:
        event.listen(session.get_bind(), "before_cursor_execute", capturar)
        try:
            measures_by_game(session, "alice")
        finally:
            event.remove(session.get_bind(), "before_cursor_execute", capturar)
        assert consultas
        return [
            " | ".join(linha[3] for linha in session.connection().exec_driver_sql("EXPLAIN QUERY PLAN " + statement, parametros).all())
            for statement, parametros in consultas
        ]


def test_consulta_da_comparacao_usa_o_indice_composto(tmp_path):
    engine = banco_na_anterior_com_dados(tmp_path)
    app = create_app(Settings(username="alice", database_url=str(engine.url)))
    planos = planos_da_comparacao(app)
    assert any(INDICE in plano for plano in planos), planos


def preparar_copia(nome, destino, com_indice):
    origem = banco_de_medida(nome)
    if origem is None:
        pytest.skip("banco sintético de medida ausente")
    copia = copiar_pela_api_de_backup(origem, destino)
    app = create_app(Settings(username="alice", database_url=f"sqlite:///{copia}"))
    if com_indice:
        assert INDICE in indices_dos_lances(create_engine(f"sqlite:///{copia}"))
    if not com_indice:
        conexao = sqlite3.connect(copia)
        conexao.execute(f"DROP INDEX IF EXISTS {INDICE}")
        conexao.commit()
        conexao.close()
    return app


def detalhe_a_frio(app, game_id):
    regras = ClassRules()
    with app.state.session_factory() as session:
        game = session.get(Game, game_id)
        inicio = time.process_time()
        get_game_detail(session, game, {}, regras, {}, StandingCache())
        return (time.process_time() - inicio) * 1000


def primeira_partida_analisada(app):
    with app.state.session_factory() as session:
        return session.execute(text(
            "SELECT g.id FROM games g JOIN game_analyses a ON a.game_id = g.id WHERE a.status = 'done' ORDER BY g.id LIMIT 1 OFFSET 400"
        )).scalar_one()


def detalhe_contado(app, game_id):
    consultas, blocos = [], []

    def contar_consulta(*_):
        consultas.append(1)

    def contar_bloco():
        blocos.append(1)
        return 0

    with app.state.session_factory() as session:
        motor = session.get_bind()
        conexao = session.connection().connection.dbapi_connection
        event.listen(motor, "before_cursor_execute", contar_consulta)
        conexao.set_progress_handler(contar_bloco, PASSOS_POR_BLOCO)
        try:
            detalhe = get_game_detail(session, session.get(Game, game_id), {}, ClassRules(), {}, StandingCache())
        finally:
            conexao.set_progress_handler(None, 0)
            event.remove(motor, "before_cursor_execute", contar_consulta)
    return detalhe, len(consultas), len(blocos)


def detalhe_de_banco_pequeno(tmp_path, partidas, lances):
    app = create_app(Settings(username="alice", database_url=f"sqlite:///{tmp_path / f'{partidas}-{lances}.db'}"))
    ucis = (IDA_E_VOLTA * lances)[:lances]
    jogos = [semear(app, None, ucis) for _ in range(partidas)]
    with app.state.session_factory.begin() as session:
        session.execute(update(GameAnalysis).values(accuracy_user=80.0, accuracy_opponent=80.0, accuracy_key=accuracy_key()))
    with app.state.session_factory() as session:
        assert len(measures_by_game(session, "alice")) == partidas
    detalhe, consultas, _ = detalhe_contado(app, jogos[0])
    assert len(detalhe.moves) == lances and detalhe.review.available and detalhe.insights is not None
    return consultas


def test_consultas_do_detalhe_nao_crescem_com_os_lances_nem_com_o_historico(tmp_path):
    pequeno = detalhe_de_banco_pequeno(tmp_path, partidas=2, lances=8)
    grande = detalhe_de_banco_pequeno(tmp_path, partidas=40, lances=80)
    assert 0 < pequeno == grande <= MAX_CONSULTAS, f"consultas do detalhe: {pequeno} (8 lances, 2 partidas) e {grande} (80 lances, 40 partidas)"


@pytest.mark.desempenho
@pytest.mark.parametrize("nome", ["m900", "m3000"])
def test_detalhe_a_frio_nao_passa_das_consultas_nem_do_trabalho_do_sqlite_com_o_indice(tmp_path, nome):
    app = preparar_copia(nome, tmp_path / "com.db", True)
    _, consultas, blocos = detalhe_contado(app, primeira_partida_analisada(app))
    assert 0 < consultas <= MAX_CONSULTAS, f"{nome}: {consultas} consultas no detalhe (máximo {MAX_CONSULTAS})"
    assert 0 < blocos <= ORCAMENTO_DE_BLOCOS[nome], (
        f"{nome}: {blocos} blocos de {PASSOS_POR_BLOCO} passos do SQLite (máximo {ORCAMENTO_DE_BLOCOS[nome]})"
    )


@pytest.mark.desempenho
@pytest.mark.parametrize("nome", ["m900", "m3000"])
def test_detalhe_a_frio_cabe_na_meta_de_250_ms_com_o_indice(tmp_path, nome):
    com = preparar_copia(nome, tmp_path / "com.db", True)
    sem = preparar_copia(nome, tmp_path / "sem.db", False)
    jogo = primeira_partida_analisada(com)
    detalhe_a_frio(com, jogo), detalhe_a_frio(sem, jogo)
    nucleos = os.cpu_count() or 1
    medianas = []
    for _ in range(3):
        carga_antes = os.getloadavg()[0]
        tempos = {"com": [], "sem": []}
        for _ in range(EXECUCOES):
            tempos["com"].append(detalhe_a_frio(com, jogo))
            tempos["sem"].append(detalhe_a_frio(sem, jogo))
        carga = max(carga_antes, os.getloadavg()[0])
        medianas.append((statistics.median(tempos["com"]), statistics.median(tempos["sem"]), carga))
        if carga <= nucleos:
            break
    if all(item[2] > nucleos for item in medianas):
        pytest.skip(f"{nome}: carga acima dos {nucleos} núcleos, tempo não julgado; rodadas (com, sem, carga) {medianas}")
    com_indice = min(item[0] for item in medianas)
    assert com_indice <= META_MS, f"{nome}: mediana com índice {com_indice:.1f} ms (meta {META_MS} ms); rodadas (com, sem, carga) {medianas}"


def test_copia_de_medida_nao_altera_o_banco_de_origem_da_medida(tmp_path):
    origem = banco_de_medida("m900")
    if origem is None:
        pytest.skip("banco sintético de medida ausente")
    antes = (origem.stat().st_size, origem.stat().st_mtime_ns)
    preparar_copia("m900", tmp_path / "copia.db", False)
    assert (origem.stat().st_size, origem.stat().st_mtime_ns) == antes
    conexao = sqlite3.connect(f"file:{origem}?mode=ro", uri=True)
    assert INDICE not in {linha[1] for linha in conexao.execute("PRAGMA index_list(moves)")}
    conexao.close()
