import pytest
from fastapi.testclient import TestClient

from tests.motor_support import FakeEngines
from tests.puzzle_support import MutableClock, build_app

CHAVE = "chave-ficticia-123456"
USUARIO = "usuarioficticio"


def pedir(app):
    with TestClient(app) as client:
        resposta = client.get("/api/settings")
    assert resposta.status_code == 200
    return resposta


@pytest.mark.parametrize("usuario,configurado", [(None, False), (USUARIO, True)])
def test_responde_200_com_ou_sem_usuario_e_nao_repete_nome_nem_coach(tmp_path, usuario, configurado):
    resposta = pedir(build_app(tmp_path, username=usuario, clock=MutableClock()))
    corpo = resposta.json()
    assert corpo["account"] == {"configured": configurado, "source": "env"}
    assert set(corpo) == {"account", "engine", "data"}
    assert USUARIO not in resposta.text


def test_valores_do_motor_vem_das_configuracoes_sem_o_caminho_do_binario(tmp_path):
    app = build_app(
        tmp_path, clock=MutableClock(), stockfish_path="/caminho/ficticio/stockfish", analysis_depth=9,
        analysis_workers=3, analysis_mode="fast", engine_deep_depth=22, engine_interactive_threads=2,
        engine_interactive_hash_mb=64,
    )
    resposta = pedir(app)
    assert resposta.json()["engine"] == {
        "version": None, "analysis_depth": 9, "analysis_workers": 3, "analysis_mode": "fast", "deep_depth": 22,
        "interactive_threads": 2, "interactive_hash_mb": 64,
    }
    assert "ficticio" not in resposta.text


def test_versao_e_a_do_motor(tmp_path):
    app = build_app(tmp_path, clock=MutableClock())
    motores = FakeEngines(name="FakeSF 9")
    app.state.engine_service._engine_factory = motores
    assert pedir(app).json()["engine"]["version"] == "FakeSF 9"


def test_nunca_contem_a_chave_nem_o_provedor(tmp_path):
    app = build_app(
        tmp_path, clock=MutableClock(), llm_provider="openai_compat", llm_model="modelo-ficticio",
        llm_base_url="http://127.0.0.1:1", llm_api_key=CHAVE,
    )
    texto = pedir(app).text
    assert CHAVE not in texto and "modelo-ficticio" not in texto


def test_tamanho_do_banco_em_arquivo_e_nulo_em_memoria(tmp_path):
    app = build_app(tmp_path, clock=MutableClock())
    assert pedir(app).json()["data"]["db_size_bytes"] >= (tmp_path / "test.db").stat().st_size > 0
    from app.api.app_settings import database_size
    from sqlalchemy.engine import make_url

    assert database_size(make_url("sqlite:///:memory:")) is None
    assert database_size(make_url("sqlite://")) is None
    assert database_size(make_url(f"sqlite:///{tmp_path / 'nao-existe.db'}")) is None


def test_tamanho_do_banco_soma_o_wal_quando_ele_existe(tmp_path):
    from app.api.app_settings import database_size
    from sqlalchemy.engine import make_url

    banco = tmp_path / "soma.db"
    banco.write_bytes(b"x" * 100)
    url = make_url(f"sqlite:///{banco}")
    assert database_size(url) == 100
    (tmp_path / "soma.db-wal").write_bytes(b"y" * 23)
    assert database_size(url) == 123
