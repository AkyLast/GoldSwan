from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.db.models import PuzzleAttempt
from app.services.diagnostico import HIGH_SEVERITY, MEDIUM_SEVERITY, priority_of, quartile_range, split_windows
from tests.dicas_support import add_game
from tests.puzzle_support import MutableClock, TODAY, build_app, make_puzzle, seed_game
from tests.test_diagnostico import KNIGHT_FORK, QUEEN_EN_PRISE, clocked, game, row, scanned
from tests.test_regras_rating_treino import gravar
from tests.test_treino import CURRENT

HANGING_PGN = "1. e4 d5 2. Qg4 Bxg4"
PERDAS = {3: 40.0}


def linhas(quantidade, inicio=date(2026, 12, 1)):
    return [(n, datetime.combine(inicio - timedelta(days=n), datetime.min.time())) for n in range(quantidade)]


def ids(janela):
    return [numero for numero, _ in janela]


@pytest.mark.parametrize(
    "tamanho,atual,anterior",
    [
        (5, [0, 1, 2, 3, 4], [5, 6, 7, 8, 9]),
        (8, [0, 1, 2, 3, 4, 5, 6, 7], [8, 9]),
        (10, list(range(10)), []),
        (50, list(range(10)), []),
    ],
)
def test_janela_por_quantidade_e_a_anterior_logo_depois(tamanho, atual, anterior):
    corrente, anterior_obtida = split_windows(linhas(10), tamanho, None, None)
    assert (ids(corrente), ids(anterior_obtida)) == (atual, anterior)


def test_janela_sem_partida_analisada():
    assert split_windows([], 20, None, None) == ([], [])
    assert split_windows([], 20, date(2026, 1, 1), None) == ([], [])


def test_janela_por_datas_ignora_a_quantidade_e_inclui_as_pontas():
    rows = linhas(10)
    de, ate = date(2026, 11, 26), date(2026, 11, 28)
    corrente, anterior = split_windows(rows, 5, de, ate)
    assert ids(corrente) == [3, 4, 5]
    assert ids(anterior) == [6, 7, 8]
    so_de, so_de_anterior = split_windows(rows, 1, date(2026, 11, 28), None)
    assert ids(so_de) == [0, 1, 2, 3] and ids(so_de_anterior) == [4, 5, 6, 7]
    so_ate, so_ate_anterior = split_windows(rows, 1, None, date(2026, 11, 28))
    assert ids(so_ate) == [3, 4, 5, 6, 7, 8, 9] and so_ate_anterior == []


def test_janela_por_datas_sem_partida_no_periodo():
    assert split_windows(linhas(10), 5, date(2027, 1, 1), date(2027, 2, 1)) == ([], [])


def test_janela_com_o_mesmo_horario_mantem_a_ordem_recebida():
    mesmo = datetime(2026, 12, 1, 12)
    corrente, _ = split_windows([(3, mesmo), (2, mesmo), (1, mesmo)], 2, None, None)
    assert ids(corrente) == [3, 2]


@pytest.mark.parametrize(
    "severidade,prioridade",
    [(1.0, "high"), (HIGH_SEVERITY, "high"), (0.65, "medium"), (MEDIUM_SEVERITY, "medium"), (0.32, "low"), (0.0, "low")],
)
def test_prioridade_pela_severidade(severidade, prioridade):
    assert priority_of(severidade) == prioridade


def test_faixa_dos_lances_pelos_quartis():
    assert quartile_range([]) == (None, None)
    assert quartile_range([7]) == (7, 7)
    assert quartile_range([30, 10, 20]) == (10, 30)
    assert quartile_range(list(range(1, 11))) == (3, 8)


def erro_com_resposta(fen_resposta, loss=20.0, best="d1d5"):
    return [row(30, "black", loss), row(31, "white", best_uci=best, fen_before=fen_resposta)]


@pytest.mark.parametrize("perda,liga", [(9.99, False), (10.0, True), (10.01, True)])
def test_peca_pendurada_so_a_partir_da_perda_de_dez(perda, liga):
    achado = scanned([game(1, "black")], {1: erro_com_resposta(QUEEN_EN_PRISE, perda)})[0]["hanging"]
    assert achado.applies is liga


def test_peca_pendurada_sem_resposta_ou_com_melhor_lance_ilegal_nao_quebra_nem_conta():
    sem_resposta = scanned([game(1, "black")], {1: [row(30, "black", 20.0)]})[0]["hanging"]
    ilegal = scanned([game(1, "black")], {1: erro_com_resposta(QUEEN_EN_PRISE, best="h8h1")})[0]["hanging"]
    sem_melhor = scanned([game(1, "black")], {1: [row(30, "black", 20.0), row(31, "white", best_uci=None)]})[0]["hanging"]
    assert not sem_resposta.applies and not ilegal.applies and not sem_melhor.applies


def test_peca_pendurada_conta_a_partida_uma_vez_mesmo_com_dois_erros():
    dois_erros = [*erro_com_resposta(QUEEN_EN_PRISE), *[row(ply, outra, loss, best_uci=best, fen_before=fen)
                  for ply, outra, loss, best, fen in [(40, "black", 20.0, None, KNIGHT_FORK), (41, "white", 0.0, "d1d5", QUEEN_EN_PRISE)]]]
    achado = scanned([game(1, "black")], {1: dois_erros})[0]["hanging"]
    assert (achado.occurrences, achado.out_of, achado.severity) == (1, 1, 1.0)
    assert len(achado.numbers) == 2


def test_peca_pendurada_so_olha_os_erros_do_proprio_usuario():
    do_adversario = [row(30, "white", 20.0), row(31, "black", best_uci="d1d5", fen_before=QUEEN_EN_PRISE)]
    assert not scanned([game(1, "black")], {1: do_adversario})[0]["hanging"].applies


def test_temas_permitidos_contam_a_melhor_resposta_do_adversario():
    garfo_na_resposta = [row(30, "black", 20.0), row(31, "white", best_uci="d5c7")]
    _, _, perdidos, permitidos = scanned([game(1, "black")], {1: garfo_na_resposta})
    assert permitidos["fork"] == 1 and perdidos["other"] + perdidos["fork"] <= 1
    bom_lance = [row(30, "black", 0.0), row(31, "white", best_uci="d5c7")]
    _, _, perdidos, permitidos = scanned([game(1, "black")], {1: bom_lance})
    assert sum(permitidos.values()) == 0 and sum(perdidos.values()) == 0


def test_ultimo_lance_sem_resposta_nao_conta_tema_permitido():
    _, _, perdidos, permitidos = scanned([game(1)], {1: [row(1, "white", 20.0, best_uci="d5c7")]})
    assert perdidos["fork"] == 1 and sum(permitidos.values()) == 0


def test_garfo_achado_so_conta_com_o_melhor_lance_jogado_e_perda_de_dez_ja_e_perdido():
    achado = row(1, "white", uci="d5c7", best_uci="d5c7")
    quase = row(3, "white", 10.0, uci="d5c7", best_uci="d5c7")
    outro = row(5, "white", uci="a2a3", best_uci="d5c7")
    perdidos = [row(ply, "white", 20.0, best_uci="d5c7") for ply in (7, 9, 11)]
    fork = scanned([game(1)], {1: [achado, quase, outro, *perdidos]})[0]["missed_fork"]
    assert (fork.occurrences, fork.out_of, fork.value, fork.applies) == (4, 5, 0.2, True)
    assert fork.severity == 0.8


def test_vantagem_exatamente_no_limite_de_vitorias_nao_liga():
    ganhando = [row(1, "white", eval_after_cp=800), row(3, "white", 30.0, eval_after_cp=0)]

    def partidas(vitorias):
        return [game(n, result="win" if n <= vitorias else "loss") for n in range(1, 9)]

    no_limite = scanned(partidas(6), {n: ganhando for n in range(1, 9)})[0]["conversion"]
    abaixo = scanned(partidas(5), {n: ganhando for n in range(1, 9)})[0]["conversion"]
    assert (no_limite.value, no_limite.applies) == (0.75, False)
    assert (abaixo.value, abaixo.applies, abaixo.occurrences, abaixo.out_of) == (0.625, True, 3, 8)


def test_vantagem_com_menos_de_cinco_partidas_ou_sem_vantagem_nao_liga():
    ganhando = [row(1, "white", eval_after_cp=800)]
    quatro = scanned([game(n) for n in range(1, 5)], {n: ganhando for n in range(1, 5)})[0]["conversion"]
    nenhuma = scanned([game(n) for n in range(1, 8)], {})[0]["conversion"]
    assert not quatro.applies and nenhuma.out_of == 0 and nenhuma.value is None and not nenhuma.applies


def test_vantagem_do_adversario_nao_conta_para_o_usuario():
    contra = [row(1, "white", eval_after_cp=-800)]
    achado = scanned([game(n) for n in range(1, 7)], {n: contra for n in range(1, 7)})[0]["conversion"]
    assert achado.out_of == 0


def test_vantagem_de_quem_joga_de_pretas_usa_o_ponto_de_vista_do_usuario():
    pretas = [row(2, "black", eval_after_cp=-800)]
    achado = scanned([game(n, "black") for n in range(1, 7)], {n: pretas for n in range(1, 7)})[0]["conversion"]
    assert (achado.out_of, achado.occurrences, achado.applies) == (6, 6, True)


def test_final_com_quatro_partidas_nao_liga_e_com_cinco_liga():
    final = [row(1, "white", phase="endgame")]
    perdidas = [game(n) for n in range(1, 5)] + [game(n, result="win") for n in range(5, 12)]
    quatro = scanned(perdidas, {n: final for n in range(1, 5)})[0]["endgame"]
    cinco = scanned([game(5)] + perdidas, {n: final for n in range(1, 6)})[0]["endgame"]
    assert (quatro.out_of, quatro.applies) == (4, False) and cinco.applies is True


def test_final_sem_nenhuma_partida_com_final_nao_quebra():
    achado = scanned([game(1), game(2, result="win")], {})[0]["endgame"]
    assert (achado.out_of, achado.severity, achado.applies) == (0, 0, False)


def lances_com_relogio(erros_tarde, total=100, quantos_antes=0):
    return [row(ply, "white", 20.0 if ply in erros_tarde else 0.0) for ply in range(1, total, 2)]


def test_tempo_baixo_com_menos_de_vinte_lances_nao_liga():
    curto = scanned([game(1)], {1: lances_com_relogio({15, 17, 19}, total=40)}, {1: clocked(40)})[0]["low_time"]
    assert curto.applies is False and curto.out_of < 20


def test_tempo_baixo_nao_quebra_com_pgn_sem_partida_legivel():
    vazio = scanned([game(1)], {1: lances_com_relogio({81})}, {1: ""})[0]["low_time"]
    assert (vazio.out_of, vazio.applies) == (0, False)


def exits(plies, total=3, familia="Italian Game", cor="white", **extra):
    return [game(n, cor, theory_plies=plies, theory_exit_uci="a2a3", opening_family=familia, **extra) for n in range(1, total + 1)]


@pytest.mark.parametrize("plies,liga,mediana", [(14, True, 8), (16, False, 9), (4, True, 3)])
def test_saida_da_teoria_no_limite_da_mediana(plies, liga, mediana):
    achado = scanned(exits(plies))[1][("Italian Game", "white")]
    assert (achado.applies, achado.value) == (liga, mediana)


def test_saida_da_teoria_do_adversario_ou_de_familia_desconhecida_ou_indice_antigo_nao_conta():
    do_adversario = scanned(exits(3) + exits(17))[1]
    desconhecida = scanned(exits(4, familia="Desconhecida"))[1]
    antigo = scanned(exits(4, index_version=-1))[1]
    assert do_adversario == {} and desconhecida == {} and antigo == {}


def test_saida_da_teoria_separa_cores_da_mesma_familia():
    achados = scanned(exits(4) + [g for g in exits(5, cor="black")])[1]
    assert ("Italian Game", "white") in achados and ("Italian Game", "black") in achados


def test_saida_da_teoria_mediana_de_partidas_pares():
    jogos = [game(n, theory_plies=plies, theory_exit_uci="a2a3") for n, plies in enumerate([2, 4, 6, 8], start=1)]
    achado = scanned(jogos)[1][("Italian Game", "white")]
    assert achado.value == 3.5 and achado.occurrences == 4


def rota(client, **consulta):
    resposta = client.get("/api/stats/diagnosis", params=consulta)
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def app_com_clock(tmp_path):
    clock = MutableClock()
    return build_app(tmp_path, clock=clock), clock


def semear_pendurada(app, quantas, *, comeco=0, **extra):
    for n in range(quantas):
        add_game(app, HANGING_PGN, color="white", result="loss", losses=PERDAS,
                 end_time=datetime(2026, 12, 1, 12) - timedelta(days=comeco + n), **extra)


def test_diagnostico_sem_usuario_e_409_e_parametros_invalidos_422(tmp_path):
    app = build_app(tmp_path, username=None)
    with TestClient(app) as client:
        assert client.get("/api/stats/diagnosis").json()["error"]["code"] == "user_not_configured"
    app = build_app(tmp_path, name="outro.db")
    with TestClient(app) as client:
        for consulta in ({"games": 4}, {"games": 101}, {"games": "x"}, {"time_class": "x"}, {"from": "ontem"},
                         {"today": "2026-13-01"}, {"from": "2026-12-05", "to": "2026-12-01"}):
            resposta = client.get("/api/stats/diagnosis", params=consulta)
            assert resposta.status_code == 422, consulta
            assert resposta.json()["error"]["code"] == "invalid_parameter"
        assert client.get("/api/stats/diagnosis", params={"games": 5}).status_code == 200
        assert client.get("/api/stats/diagnosis", params={"games": 100}).status_code == 200


def test_um_unico_item_e_so_com_uma_partida_analisada(tmp_path):
    app, _ = app_com_clock(tmp_path)
    semear_pendurada(app, 1)
    with TestClient(app) as client:
        corpo = rota(client)
    assert corpo["based_on"] == {"games": 1, "analyzed": 1, "from": "2026-12-01", "to": "2026-12-01"}
    assert [item["id"] for item in corpo["items"]] == ["hanging"]
    assert corpo["items"][0]["severity"] == 1.0 and corpo["items"][0]["priority"] == "high"


def test_partida_nao_analisada_entra_em_games_mas_nao_em_analyzed(tmp_path):
    app, _ = app_com_clock(tmp_path)
    semear_pendurada(app, 2)
    add_game(app, "1. e4 e5", analysis=None, end_time=datetime(2026, 12, 1, 6))
    add_game(app, "1. e4 e5", analysis="failed", end_time=datetime(2026, 11, 30, 18))
    add_game(app, "1. e4 e5", analysis=None, end_time=datetime(2026, 11, 20, 12))
    with TestClient(app) as client:
        corpo = rota(client)
    assert corpo["based_on"]["analyzed"] == 2 and corpo["based_on"]["games"] == 4


def test_quantidade_pedida_corta_nas_mais_novas_e_games_conta_as_do_intervalo(tmp_path):
    app, _ = app_com_clock(tmp_path)
    semear_pendurada(app, 5)
    add_game(app, "1. e4 e5", analysis=None, end_time=datetime(2026, 11, 25, 12))
    semear_pendurada(app, 2, comeco=10)
    with TestClient(app) as client:
        cinco = rota(client, games=5)
        todas = rota(client, games=20)
    assert cinco["based_on"]["analyzed"] == 5 and cinco["based_on"]["games"] == 5
    assert (cinco["based_on"]["from"], cinco["based_on"]["to"]) == ("2026-11-27", "2026-12-01")
    assert todas["based_on"]["games"] == 8
    assert todas["based_on"]["analyzed"] == 7


def test_datas_substituem_a_quantidade(tmp_path):
    app, _ = app_com_clock(tmp_path)
    semear_pendurada(app, 8)
    with TestClient(app) as client:
        periodo = rota(client, games=5, **{"from": "2026-11-27", "to": "2026-11-29"})
    assert periodo["based_on"]["analyzed"] == 3 and periodo["based_on"]["games"] == 3
    assert periodo["based_on"]["from"] == "2026-11-27" and periodo["based_on"]["to"] == "2026-11-29"


def test_ritmo_filtra_as_partidas_da_janela(tmp_path):
    app, _ = app_com_clock(tmp_path)
    semear_pendurada(app, 3)
    semear_pendurada(app, 2, comeco=5, time_class="blitz")
    with TestClient(app) as client:
        rapid = rota(client, time_class="rapid")
        blitz = rota(client, time_class="blitz")
        bullet = rota(client, time_class="bullet")
    assert (rapid["based_on"]["analyzed"], blitz["based_on"]["analyzed"], bullet["based_on"]["analyzed"]) == (3, 2, 0)
    assert bullet["items"] == [] and bullet["missed_themes"] == []


def semear_limpa(app, quantas, comeco):
    for n in range(quantas):
        add_game(app, "1. e4 e5 2. Nf3 Nc6", color="white", result="win",
                 end_time=datetime(2026, 12, 1, 12) - timedelta(days=comeco + n))


def test_anterior_so_existe_quando_a_janela_anterior_tem_o_mesmo_tamanho(tmp_path):
    app, _ = app_com_clock(tmp_path)
    semear_pendurada(app, 5)
    semear_pendurada(app, 3, comeco=10)
    semear_limpa(app, 1, comeco=13)
    with TestClient(app) as client:
        menor = rota(client, games=5)["items"][0]
    semear_limpa(app, 1, comeco=14)
    with TestClient(app) as client:
        igual = rota(client, games=5)["items"][0]
    assert (menor["id"], menor["value"], menor["previous"]) == ("hanging", 5, None)
    assert (igual["id"], igual["value"], igual["previous"]) == ("hanging", 5, 3)


def test_diagnostico_e_deterministico_e_nao_depende_da_ordem_de_insercao(tmp_path):
    app_a, _ = app_com_clock(tmp_path)
    app_b = build_app(tmp_path, name="b.db", clock=MutableClock())
    for n in (0, 1, 2, 3, 4):
        semear_pendurada(app_a, 1, comeco=n)
    for n in (4, 2, 0, 3, 1):
        semear_pendurada(app_b, 1, comeco=n)
    with TestClient(app_a) as a, TestClient(app_b) as b:
        primeiro, segundo = rota(a), rota(a)
        outro = rota(b)
    assert primeiro == segundo == outro


def test_pratica_da_peca_pendurada_so_conta_tentativas_contadas_dos_ultimos_sete_dias(tmp_path):
    app, clock = app_com_clock(tmp_path)
    semear_pendurada(app, 1)
    jogo = seed_game(app, ["e2e4", "e7e5"], uuid="treino", color="black", puzzle_version=CURRENT)
    with app.state.session_factory.begin() as session:
        pendurada = make_puzzle(session, jogo, ply=10, theme="hanging").id
        garfo = make_puzzle(session, jogo, ply=11, theme="fork").id
    gravar(app, pendurada, TODAY - timedelta(days=7), "correct")
    gravar(app, pendurada, TODAY - timedelta(days=6), "wrong")
    gravar(app, pendurada, TODAY, "correct")
    gravar(app, pendurada, TODAY, "correct", counted=False, minute=3)
    gravar(app, garfo, TODAY - timedelta(days=1), "correct")
    with TestClient(app) as client:
        item = rota(client, today=TODAY.isoformat())["items"][0]
        mais_tarde = rota(client, today=(TODAY + timedelta(days=1)).isoformat())["items"][0]
    assert item["id"] == "hanging" and item["practice"]["done"] == 2 and item["practice"]["goal"] == 10
    assert mais_tarde["practice"]["done"] == 1 and clock.today == TODAY


def test_pratica_nao_conta_tentativa_de_puzzle_de_outro_usuario(tmp_path):
    app, _ = app_com_clock(tmp_path)
    semear_pendurada(app, 1)
    alheio = seed_game(app, ["e2e4", "e7e5"], uuid="alheio", username="bob", color="black", puzzle_version=CURRENT)
    with app.state.session_factory.begin() as session:
        puzzle = make_puzzle(session, alheio, ply=10, theme="hanging").id
    gravar(app, puzzle, TODAY, "correct")
    with TestClient(app) as client:
        assert rota(client, today=TODAY.isoformat())["items"][0]["practice"]["done"] == 0
    with app.state.session_factory() as session:
        assert session.query(PuzzleAttempt).count() == 1


def com_relogio(app, **opcoes):
    texto = clocked(100).split("\n\n", 1)[1].removesuffix(" *")
    return add_game(app, texto, losses={ply: 20.0 for ply in (81, 83, 85, 87)}, **opcoes)


def test_tempo_baixo_na_rota_so_em_partida_com_relogio_e_fora_do_diario(tmp_path):
    app, _ = app_com_clock(tmp_path)
    com_relogio(app)
    with TestClient(app) as client:
        rapida = rota(client)
    app = build_app(tmp_path, name="diaria.db", clock=MutableClock())
    com_relogio(app, time_class="daily")
    with TestClient(app) as client:
        diaria = rota(client)
    item = next(item for item in rapida["items"] if item["id"] == "low_time")
    assert item["occurrences"] == 4 and item["out_of"] >= 20 and item["action"]["type"] == "game"
    assert item["action"]["target"]["ply"] == 81 and item["category"] == "time"
    assert all(item["id"] != "low_time" for item in diaria["items"])


def test_pratica_do_tempo_baixo_conta_partidas_dos_ultimos_sete_dias(tmp_path):
    app, _ = app_com_clock(tmp_path)
    com_relogio(app, end_time=datetime(2026, 12, 9, 10))
    com_relogio(app, end_time=datetime(2026, 12, 3, 10))
    com_relogio(app, end_time=datetime(2026, 12, 2, 10))
    with TestClient(app) as client:
        item = next(i for i in rota(client, today="2026-12-09")["items"] if i["id"] == "low_time")
    assert item["practice"] == {"label": "Jogar partidas olhando o relógio", "done": 2, "goal": 3}


def test_itens_ordenados_por_severidade_e_depois_pelo_nome(tmp_path):
    app, _ = app_com_clock(tmp_path)
    com_relogio(app)
    semear_pendurada(app, 1, comeco=1)
    with TestClient(app) as client:
        itens = rota(client)["items"]
    assert [item["id"] for item in itens] == sorted([item["id"] for item in itens], key=lambda nome: (-next(i["severity"] for i in itens if i["id"] == nome), nome))
    assert len(itens) >= 2
