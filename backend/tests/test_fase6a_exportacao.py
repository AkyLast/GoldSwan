import contextlib
import csv
import io
import logging
from datetime import datetime

import chess.pgn
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text

from tests.dicas_support import add_game
from tests.puzzle_support import MutableClock, build_app
from tests.test_cache_f1 import assentar
from tests.test_privacidade_rotas import (
    QUALQUER_FEN, USUARIO, cliente, conferir_logs, montar, sem_segredos, semear,
)

CABECALHO = [
    "game_id", "end_time", "ply", "move_number", "color", "san", "best_san", "eval_before_cp", "eval_before_mate",
    "eval_after_cp", "eval_after_mate", "win_chance_loss", "phase",
]
COLUNAS_DE_TEXTO = ("san", "best_san")
COLUNAS_NUMERICAS = ("game_id", "ply", "move_number", "eval_before_cp", "eval_before_mate", "eval_after_cp", "eval_after_mate", "win_chance_loss")
PGN_DISPOSICAO = 'attachment; filename="goldfish-partidas.pgn"'
CSV_DISPOSICAO = 'attachment; filename="goldfish-analises.csv"'
CAMINHOS = ["/api/export/games.pgn", "/api/export/analyses.csv"]
LANCES = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6"


def montar_exportacao(tmp_path):
    app = build_app(tmp_path, clock=MutableClock())
    return TestClient(app), app


def partidas_em_desordem(app):
    return {
        "tarde": add_game(app, LANCES, end_time=datetime(2026, 12, 3, 12), time_class="blitz", color="black"),
        "cedo": add_game(app, "1. d4 d5 2. c4 e6", end_time=datetime(2026, 12, 1, 12), time_class="rapid", color="white"),
        "meio": add_game(app, "1. c4 e5 2. Nc3 Nf6", end_time=datetime(2026, 12, 2, 12), time_class="rapid", color="black"),
        "sem_analise": add_game(app, "1. e4 c5 2. Nf3 d6", end_time=datetime(2026, 12, 4, 12), analysis=None),
        "falhou": add_game(app, "1. e4 c6 2. d4 d5", end_time=datetime(2026, 12, 5, 12), analysis="failed"),
        "de_outro": add_game(app, "1. e4 e6 2. d4 d5", end_time=datetime(2026, 12, 2, 13), username="outra"),
    }


def ajustar_lances(app, game_id, **por_ply):
    with app.state.session_factory.begin() as session:
        for ply, valores in por_ply.items():
            atribuicoes = ", ".join(f"{coluna} = :{coluna}" for coluna in valores)
            session.execute(text(f"UPDATE moves SET {atribuicoes} WHERE game_id = :g AND ply = :p"), {**valores, "g": game_id, "p": int(ply[1:])})


def tabela(resposta):
    leitor = csv.reader(io.StringIO(resposta.text, newline=""))
    cabecalho = next(leitor)
    return cabecalho, [dict(zip(cabecalho, linha, strict=True)) for linha in leitor]


def pgn_reaberto(resposta):
    entrada = io.StringIO(resposta.text)
    jogos = []
    while (jogo := chess.pgn.read_game(entrada)) is not None:
        jogos.append(jogo)
    return jogos


def test_pgn_cabecalhos_http_e_corpo_do_usuario_sem_dados_da_conta(tmp_path):
    client, app = montar_exportacao(tmp_path)
    partidas_em_desordem(app)
    with client:
        resposta = client.get("/api/export/games.pgn")
    assert resposta.status_code == 200
    assert resposta.headers["content-type"].startswith("application/x-chess-pgn")
    assert resposta.headers["content-disposition"] == PGN_DISPOSICAO
    assert resposta.headers["cache-control"] == "no-store"
    assert "alice" not in str(resposta.headers).lower()


def test_pgn_reabre_no_python_chess_com_o_mesmo_numero_de_partidas_na_ordem_do_fim(tmp_path):
    client, app = montar_exportacao(tmp_path)
    partidas_em_desordem(app)
    with client:
        resposta = client.get("/api/export/games.pgn")
    jogos = pgn_reaberto(resposta)
    assert len(jogos) == 5
    primeiros_lances = [jogo.next().san() for jogo in jogos]
    assert primeiros_lances == ["d4", "c4", "e4", "e4", "e4"]
    assert [jogo.next().next().san() for jogo in jogos[:3]] == ["d5", "e5", "e5"]


def test_pgn_inclui_partidas_sem_analise_e_exclui_as_de_outro_usuario(tmp_path):
    client, app = montar_exportacao(tmp_path)
    partidas_em_desordem(app)
    with client:
        corpo = client.get("/api/export/games.pgn").text
    assert corpo.count('[Event "x"]') == 5
    assert "1. e4 e6 2. d4 d5" not in corpo
    assert "1. e4 c5 2. Nf3 d6" in corpo and "1. e4 c6 2. d4 d5" in corpo


def test_pgn_guardado_sai_sem_alteracao_com_partidas_separadas_por_linha_em_branco(tmp_path):
    client, app = montar_exportacao(tmp_path)
    partidas_em_desordem(app)
    guardados = [f'[Event "x"]\n\n{lances} *' for lances in ("1. d4 d5 2. c4 e6", "1. c4 e5 2. Nc3 Nf6", LANCES, "1. e4 c5 2. Nf3 d6", "1. e4 c6 2. d4 d5")]
    with client:
        corpo = client.get("/api/export/games.pgn").text
    assert corpo.strip() == "\n\n".join(guardados)


@pytest.mark.parametrize(
    "consulta,esperado",
    [
        ({}, 5),
        ({"time_class": "blitz"}, 1),
        ({"time_class": "rapid"}, 4),
        ({"color": "black"}, 2),
        ({"color": "white"}, 3),
        ({"from": "2026-12-02"}, 4),
        ({"to": "2026-12-02"}, 2),
        ({"from": "2026-12-02", "to": "2026-12-03"}, 2),
        ({"from": "2026-12-03", "to": "2026-12-03"}, 1),
        ({"time_class": "rapid", "color": "black"}, 1),
        ({"from": "2027-01-01"}, 0),
    ],
)
def test_filtros_reduzem_as_partidas_do_pgn(tmp_path, consulta, esperado):
    client, app = montar_exportacao(tmp_path)
    partidas_em_desordem(app)
    with client:
        resposta = client.get("/api/export/games.pgn", params=consulta)
    assert resposta.status_code == 200
    assert len(pgn_reaberto(resposta)) == esperado


def test_sem_partidas_o_pgn_e_vazio_e_o_csv_so_tem_o_cabecalho(tmp_path):
    client, _ = montar_exportacao(tmp_path)
    with client:
        pgn = client.get("/api/export/games.pgn")
        planilha = client.get("/api/export/analyses.csv")
    assert pgn.status_code == 200 and pgn.text == ""
    assert planilha.status_code == 200
    assert tabela(planilha) == (CABECALHO, [])
    assert planilha.text.splitlines() == [",".join(CABECALHO)]


def test_csv_cabecalhos_http_e_cabecalho_exato(tmp_path):
    client, app = montar_exportacao(tmp_path)
    partidas_em_desordem(app)
    with client:
        resposta = client.get("/api/export/analyses.csv")
    assert resposta.status_code == 200
    assert resposta.headers["content-type"] == "text/csv; charset=utf-8"
    assert resposta.headers["content-disposition"] == CSV_DISPOSICAO
    assert resposta.headers["cache-control"] == "no-store"
    assert tabela(resposta)[0] == CABECALHO


def test_csv_tem_uma_linha_por_lance_so_das_partidas_do_usuario_com_analise_concluida(tmp_path):
    client, app = montar_exportacao(tmp_path)
    ids = partidas_em_desordem(app)
    with client:
        _, linhas = tabela(client.get("/api/export/analyses.csv"))
    assert len(linhas) == 6 + 4 + 4
    assert {int(linha["game_id"]) for linha in linhas} == {ids["tarde"], ids["cedo"], ids["meio"]}
    por_partida = {}
    for linha in linhas:
        por_partida.setdefault(int(linha["game_id"]), []).append(int(linha["ply"]))
    assert all(plies == list(range(1, len(plies) + 1)) for plies in por_partida.values())
    ordem_das_partidas = list(dict.fromkeys(int(linha["game_id"]) for linha in linhas))
    assert ordem_das_partidas == [ids["cedo"], ids["meio"], ids["tarde"]]


def test_csv_traz_o_end_time_em_utc_com_t_e_z(tmp_path):
    client, app = montar_exportacao(tmp_path)
    add_game(app, LANCES, end_time=datetime(2026, 12, 8, 14, 30))
    with client:
        _, linhas = tabela(client.get("/api/export/analyses.csv"))
    assert {linha["end_time"] for linha in linhas} == {"2026-12-08T14:30:00Z"}


@pytest.mark.parametrize(
    "san,celula",
    [
        ("+Qxe5", "'+Qxe5"),
        ("=x", "'=x"),
        ("-x", "'-x"),
        ("@x", "'@x"),
        ("\tx", "'\tx"),
        ("\rx", "'\rx"),
        ("Qxe5", "Qxe5"),
        ("e4", "e4"),
        ("O-O", "O-O"),
        ("x=+", "x=+"),
        ("a,b", "a,b"),
        ('a"b', 'a"b'),
    ],
)
@pytest.mark.parametrize("coluna", COLUNAS_DE_TEXTO)
def test_csv_neutraliza_com_apostrofo_so_o_inicio_perigoso_das_colunas_de_texto(tmp_path, coluna, san, celula):
    client, app = montar_exportacao(tmp_path)
    game_id = add_game(app, LANCES)
    ajustar_lances(app, game_id, p1={coluna: san})
    with client:
        resposta = client.get("/api/export/analyses.csv")
    _, linhas = tabela(resposta)
    assert linhas[0][coluna] == celula
    assert linhas[1][coluna] == "e5"
    if san == "+Qxe5":
        assert ",'+Qxe5," in resposta.text.splitlines()[1]


def test_csv_nao_altera_coluna_numerica_nem_negativo_e_a_formatacao_e_a_do_modulo_csv(tmp_path):
    client, app = montar_exportacao(tmp_path)
    game_id = add_game(app, LANCES, losses={3: 12.5})
    ajustar_lances(app, game_id, p1={"eval_before_cp": -35, "eval_after_cp": -1}, p2={"eval_before_mate": -3, "eval_after_mate": 2, "eval_before_cp": None})
    with client:
        resposta = client.get("/api/export/analyses.csv")
    _, linhas = tabela(resposta)
    assert linhas[0]["eval_before_cp"] == "-35" and linhas[0]["eval_after_cp"] == "-1"
    assert linhas[1]["eval_before_mate"] == "-3" and linhas[1]["eval_after_mate"] == "2" and linhas[1]["eval_before_cp"] == ""
    assert linhas[2]["win_chance_loss"] == "12.5"
    for linha in linhas:
        for coluna in COLUNAS_NUMERICAS:
            assert not linha[coluna].startswith("'"), (coluna, linha[coluna])
    assert resposta.text.splitlines()[1].split(",")[7] == "-35"


def test_csv_nao_traz_fen_nem_adversario_nem_usuario(tmp_path):
    client, app = montar_exportacao(tmp_path)
    partidas_em_desordem(app)
    with client:
        resposta = client.get("/api/export/analyses.csv")
    assert resposta.status_code == 200
    assert not QUALQUER_FEN.search(resposta.text)
    assert "fen" not in resposta.text.lower().splitlines()[0]
    assert "bob" not in resposta.text.lower() and "alice" not in resposta.text.lower()
    assert "opponent" not in resposta.text.lower()


@pytest.mark.parametrize(
    "consulta,esperado",
    [
        ({}, 14),
        ({"time_class": "blitz"}, 6),
        ({"time_class": "rapid"}, 8),
        ({"color": "black"}, 10),
        ({"color": "white"}, 4),
        ({"from": "2026-12-02", "to": "2026-12-02"}, 4),
        ({"from": "2026-12-03"}, 6),
        ({"to": "2026-12-01"}, 4),
        ({"from": "2027-01-01"}, 0),
    ],
)
def test_filtros_reduzem_as_linhas_do_csv(tmp_path, consulta, esperado):
    client, app = montar_exportacao(tmp_path)
    partidas_em_desordem(app)
    with client:
        resposta = client.get("/api/export/analyses.csv", params=consulta)
    assert resposta.status_code == 200
    cabecalho, linhas = tabela(resposta)
    assert cabecalho == CABECALHO
    assert len(linhas) == esperado


@pytest.mark.parametrize("caminho", CAMINHOS)
def test_sem_usuario_configurado_e_409_antes_do_primeiro_byte(tmp_path, caminho):
    sem_usuario = TestClient(build_app(tmp_path, username=None, clock=MutableClock()))
    with sem_usuario:
        resposta = sem_usuario.get(caminho)
    assert resposta.status_code == 409 and resposta.json()["error"]["code"] == "user_not_configured"
    assert "content-disposition" not in resposta.headers


@pytest.mark.parametrize("caminho", CAMINHOS)
@pytest.mark.parametrize("consulta", [{"time_class": "x"}, {"color": "azul"}, {"from": "ontem"}, {"to": "2026-13-01"}])
def test_filtro_invalido_e_422_invalid_parameter_antes_do_primeiro_byte(tmp_path, caminho, consulta):
    client, _ = montar_exportacao(tmp_path)
    with client:
        erro = client.get(caminho, params=consulta)
    assert erro.status_code == 422, consulta
    assert erro.json()["error"]["code"] == "invalid_parameter"
    assert "content-disposition" not in erro.headers


@pytest.mark.parametrize("caminho", CAMINHOS)
def test_so_get_e_aceito_nas_rotas_de_exportacao(tmp_path, caminho):
    client, _ = montar_exportacao(tmp_path)
    with client:
        assert {client.post(caminho).status_code, client.put(caminho).status_code, client.delete(caminho).status_code} == {405}


@pytest.mark.parametrize("caminho", CAMINHOS)
def test_resposta_vai_em_fluxo_sem_tamanho_antecipado(tmp_path, caminho):
    client, app = montar_exportacao(tmp_path)
    partidas_em_desordem(app)
    with client:
        resposta = client.get(caminho)
    assert resposta.status_code == 200
    assert "content-length" not in resposta.headers


class SessoesRastreadas:
    def __init__(self, fabrica):
        self.fabrica = fabrica
        self.abertas = 0
        self.fechadas = 0

    def __call__(self, *args, **kwargs):
        sessao = self.fabrica(*args, **kwargs)
        original = sessao.close
        self.abertas += 1

        def fechar():
            self.fechadas += 1
            return original()

        sessao.close = fechar
        return sessao

    def __getattr__(self, nome):
        return getattr(self.fabrica, nome)


@pytest.mark.parametrize("caminho", CAMINHOS)
def test_sessao_do_fluxo_fecha_mesmo_com_erro_no_meio_e_o_log_so_leva_o_tipo(tmp_path, caplog, caminho):
    client, app = montar_exportacao(tmp_path)
    partidas_em_desordem(app)
    rastreio = SessoesRastreadas(app.state.session_factory)
    motor = app.state.session_factory.kw["bind"]
    app.state.session_factory = rastreio
    posicao = "8/8/4k3/8/8/4K3/8/7R w - - 12 34"
    consultas = []

    def falhar_na_consulta_da_exportacao(connection, cursor, statement, parameters, context, executemany):
        texto = " ".join(statement.split()).lower()
        if texto.startswith("select") and ("from games" in texto or "from moves" in texto):
            consultas.append(statement)
            raise RuntimeError(f"falha simulada em {posicao}")

    caplog.set_level(logging.DEBUG)
    with TestClient(app, raise_server_exceptions=False) as tolerante:
        assentar(app)
        caplog.clear()
        rastreio.abertas = rastreio.fechadas = 0
        event.listen(motor, "before_cursor_execute", falhar_na_consulta_da_exportacao)
        try:
            with contextlib.suppress(Exception):
                tolerante.get(caminho, params={"time_class": "rapid"})
        finally:
            event.remove(motor, "before_cursor_execute", falhar_na_consulta_da_exportacao)
    assert consultas
    assert rastreio.abertas >= 1
    assert rastreio.abertas == rastreio.fechadas
    textos = "\n".join(f"{item.name} {item.getMessage()} {item.exc_text or ''}" for item in caplog.records)
    assert posicao not in textos and not QUALQUER_FEN.search(textos)


@pytest.mark.parametrize("caminho", CAMINHOS)
def test_exportacao_nao_registra_fen_nem_usuario_em_log_e_cabecalhos(tmp_path, caplog, caminho):
    app = montar(tmp_path, caplog)
    semear(app)
    with cliente(app, caplog) as client:
        resposta = client.get(caminho)
    assert resposta.status_code == 200
    sem_segredos(str(resposta.headers))
    if caminho.endswith("csv"):
        sem_segredos(resposta.text)
        assert not QUALQUER_FEN.search(resposta.text)
    conferir_logs(caplog)
    assert USUARIO not in "".join(item.getMessage().lower() for item in caplog.records)
