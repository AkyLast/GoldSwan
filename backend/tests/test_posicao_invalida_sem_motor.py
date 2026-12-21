import logging

import pytest
from fastapi.testclient import TestClient

from app.logging_setup import FEN_PATTERN
from app.main import create_app
from tests.motor_support import FakeEngines, make_settings

INVALID_FENS = {
    "sem_rei_preto": "8/8/8/8/8/8/4P3/4K3 w - - 0 1",
    "dois_reis_brancos": "4k3/8/8/8/8/8/4P3/3KK3 w - - 0 1",
    "peao_na_primeira_fileira": "4k3/8/8/8/8/8/8/P3K3 w - - 0 1",
    "reis_adjacentes": "8/8/8/3kK3/8/8/8/8 w - - 0 1",
    "roque_sem_torre": "4k3/8/8/8/8/8/8/4K3 w KQkq - 0 1",
    "en_passant_impossivel": "4k3/8/8/8/8/8/4P3/4K3 w - e6 0 1",
    "lado_oposto_em_xeque": "4k3/4R3/8/8/8/8/8/4K3 w - - 0 1",
    "nove_damas": "4k3/8/8/QQQ5/QQQ5/QQQ5/8/4K3 w - - 0 1",
    "lixo": "isto nao e uma fen",
}
VALID_FENS = {
    "en_passant_sem_captura": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1",
    "contador_100": "4k3/8/8/8/8/8/4P3/4K3 w - - 100 80",
    "contador_gigante": "4k3/8/8/8/8/8/4P3/4K3 w - - 99999 99999",
    "lance_zero": "4k3/8/8/8/8/8/4P3/4K3 w - - 0 0",
}


class CountersEngines(FakeEngines):
    def __init__(self):
        super().__init__()
        self.counters = []

    def __call__(self):
        engine = super().__call__()
        original = engine.search

        def search(board, *args, **kwargs):
            self.counters.append((board.halfmove_clock, board.fullmove_number))
            return original(board, *args, **kwargs)

        engine.search = search
        return engine


@pytest.fixture
def api(tmp_path):
    engines = FakeEngines()
    app = create_app(
        make_settings(tmp_path), interactive_engine_factory=engines, deep_engine_factory=engines,
        bot_engine_factory=engines,
    )
    with TestClient(app) as client:
        yield client, engines


@pytest.mark.parametrize("fen", INVALID_FENS.values(), ids=INVALID_FENS)
def test_fen_invalida_da_422_nas_tres_rotas_sem_abrir_motor_nem_repetir_a_posicao(api, fen, caplog):
    client, engines = api
    with caplog.at_level(logging.DEBUG):
        responses = [
            client.get("/api/engine/eval", params={"fen": fen}),
            client.post("/api/analysis/deep", json={"fen": fen}),
            client.post("/api/bot/move", json={"start_fen": fen, "moves": [], "level": 1000, "color": "white"}),
        ]
    assert [response.status_code for response in responses] == [422, 422, 422]
    assert engines.engines == [] and engines.calls == []
    assert all(FEN_PATTERN.search(response.text) is None for response in responses)
    assert engines.running == 0 and client.get("/api/engine/status").json()["interactive"]["restarts"] == 0


@pytest.mark.parametrize("fen", VALID_FENS.values(), ids=VALID_FENS)
def test_fen_valida_com_contador_estranho_chega_ao_motor_com_os_contadores_recanonizados(tmp_path, fen):
    engines = CountersEngines()
    app = create_app(make_settings(tmp_path), interactive_engine_factory=engines)
    with TestClient(app) as client:
        response = client.get("/api/engine/eval", params={"fen": fen, "depth": 8})
    assert response.status_code == 200
    assert engines.counters and set(engines.counters) == {(0, 1)}
