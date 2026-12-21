import pytest
from sqlalchemy import text

from app.config import Settings
from app.main import create_app
from tests.migracao_ciclo_support import (
    banco_em_arquivo, cabecas, cadeia_de_revisoes, conferir_modelos, contar_linhas, descer, esquema_de, gatilhos_de,
    reaplicar, revisao_atual, subir,
)

REVISOES = cadeia_de_revisoes()


def test_ha_uma_unica_cabeca_e_uma_cadeia_linear_a_partir_da_0001():
    assert len(cabecas()) == 1
    assert REVISOES[0] == "0001" and REVISOES[-1] == cabecas()[0]
    assert REVISOES == sorted(REVISOES) and len(set(REVISOES)) == len(REVISOES)
    assert [int(revisao) for revisao in REVISOES] == list(range(1, len(REVISOES) + 1))


def test_subir_ate_a_cabeca_bate_com_os_modelos_e_registra_a_revisao(tmp_path):
    _, engine = banco_em_arquivo(tmp_path)
    assert revisao_atual(engine) is None
    subir(engine)
    assert revisao_atual(engine) == REVISOES[-1]
    conferir_modelos(engine)
    subir(engine)
    assert revisao_atual(engine) == REVISOES[-1]


def test_ciclo_completo_cabeca_base_cabeca_devolve_o_mesmo_esquema(tmp_path):
    _, engine = banco_em_arquivo(tmp_path)
    subir(engine)
    antes = esquema_de(engine)
    gatilhos = gatilhos_de(engine)
    descer(engine, "base")
    assert revisao_atual(engine) in (None, "")
    assert esquema_de(engine) == {}
    subir(engine)
    assert esquema_de(engine) == antes
    assert gatilhos_de(engine) == gatilhos
    conferir_modelos(engine)


@pytest.mark.parametrize("revisao", REVISOES[1:], ids=lambda r: f"ate-{r}")
def test_cada_migracao_desce_e_sobe_de_novo_sem_mudar_o_esquema(tmp_path, revisao):
    _, engine = banco_em_arquivo(tmp_path)
    anterior = REVISOES[REVISOES.index(revisao) - 1]
    subir(engine, revisao)
    esquema_da_revisao = esquema_de(engine)
    gatilhos = gatilhos_de(engine)
    descer(engine, anterior)
    assert revisao_atual(engine) == anterior
    esquema_anterior = esquema_de(engine)
    assert esquema_anterior != esquema_da_revisao
    subir(engine, revisao)
    assert esquema_de(engine) == esquema_da_revisao and gatilhos_de(engine) == gatilhos
    descer(engine, anterior)
    assert esquema_de(engine) == esquema_anterior


def test_banco_real_em_arquivo_sobe_com_dados_e_o_app_abre_sem_perder_nada(tmp_path):
    url, engine = banco_em_arquivo(tmp_path)
    subir(engine, REVISOES[0])
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO games (username, uuid, url, end_time, color, opponent, result, result_detail, rated,"
            " time_class, time_control, eco, opening_name, opening_family, pgn, raw_json)"
            " VALUES ('alice', 'g1', 'u', '2026-12-01 12:00:00.000000', 'white', 'bob', 'win', 'x', 1, 'rapid', '600',"
            " 'C20', 'Nome', 'Familia', '1. e4 e5 *', '{}')"
        ))
    create_app(Settings(username="alice", database_url=url))
    assert revisao_atual(engine) == REVISOES[-1]
    assert contar_linhas(engine, ["games"]) == {"games": 1}
    conferir_modelos(engine)
    create_app(Settings(username="alice", database_url=url))
    assert contar_linhas(engine, ["games"]) == {"games": 1}


def test_reaplicar_a_ultima_migracao_com_dados_preserva_as_linhas_das_tabelas_antigas(tmp_path):
    _, engine = banco_em_arquivo(tmp_path)
    subir(engine, REVISOES[0])
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO games (username, uuid, url, end_time, color, opponent, result, result_detail, rated,"
            " time_class, time_control, eco, opening_name, opening_family, pgn, raw_json)"
            " VALUES ('alice', 'g1', 'u', '2026-12-01 12:00:00.000000', 'white', 'bob', 'win', 'x', 1, 'rapid', '600',"
            " 'C20', 'Nome', 'Familia', '1. e4 e5 *', '{}')"
        ))
    subir(engine)
    antes, meio, depois = reaplicar(engine, REVISOES[-2])
    assert antes == depois and antes != meio
    assert contar_linhas(engine, ["games"]) == {"games": 1}
