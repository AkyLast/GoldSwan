from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from app.db.models import PuzzleAttempt
from tests.puzzle_support import TODAY, make_puzzle, seed_game
from tests.test_treino import CURRENT, add, attempt, make_client

DOCS = Path(__file__).resolve().parents[2] / "docs" / "API.md"
MOTIVOS = ("too_fast", "ignored_threat", "short_calc")
LENTO = 60_000
F4B = pytest.mark.xfail(strict=True, reason="F4b: training/stats ainda não devolve error_reasons e threat_ignored não é calculada na gravação")

AMEACA_DE_PECA = "4k3/8/8/4p3/3Q4/8/8/4K3 w - - 0 1"
SEM_AMEACA_PREVIA = "4k3/8/4p3/8/3Q4/8/8/4K3 w - - 0 1"
AMEACA_DE_MATE = "r5k1/5ppp/8/8/7N/8/5PPP/6K1 w - - 0 1"


def gravar(app, puzzle_id, result, duracao, ameaca=False, dia=TODAY, counted=True, minuto=0):
    with app.state.session_factory.begin() as session:
        session.add(PuzzleAttempt(
            puzzle_id=puzzle_id, attempted_at=datetime.combine(dia, datetime.min.time()) + timedelta(minutes=minuto),
            attempted_on=dia, move_uci=None if result == "gave_up" else "g8f6", result=result, counted=counted,
            duration_ms=duracao, threat_ignored=ameaca,
        ))


def motivos(client, **consulta):
    resposta = client.get("/api/training/stats", params={"today": TODAY.isoformat(), **consulta})
    assert resposta.status_code == 200, resposta.text
    return resposta.json()["error_reasons"]


def resumo(lista):
    return [(item["reason"], item["count"]) for item in lista]


def cenario(tmp_path, quantos=1):
    client, app, game_id, clock = make_client(tmp_path)
    return client, app, add(app, game_id, quantos), clock


def acertos(app, ids, duracoes, **opcoes):
    for puzzle, duracao in zip(ids, duracoes, strict=False):
        gravar(app, puzzle, "correct", duracao, **opcoes)


@F4B
def test_sem_nenhum_erro_com_duracao_a_lista_e_vazia(tmp_path):
    client, app, ids, _ = cenario(tmp_path)
    with client:
        assert motivos(client) == []
        gravar(app, ids[0], "correct", 9_000)
        gravar(app, ids[0], "wrong", None, minuto=1)
        assert motivos(client) == []


@F4B
def test_cada_item_traz_so_reason_count_e_share_com_motivo_do_conjunto_fixo(tmp_path):
    client, app, ids, _ = cenario(tmp_path)
    with client:
        gravar(app, ids[0], "wrong", LENTO)
        lista = motivos(client)
    assert all(set(item) == {"reason", "count", "share"} for item in lista)
    assert all(item["reason"] in MOTIVOS for item in lista)
    assert lista == [{"reason": "short_calc", "count": 1, "share": 1.0}]


@F4B
def test_erro_sem_ameaca_vira_calculo_curto_e_com_ameaca_vira_ignorou_a_ameaca(tmp_path):
    client, app, ids, _ = cenario(tmp_path, 3)
    with client:
        gravar(app, ids[0], "wrong", LENTO, ameaca=True)
        gravar(app, ids[1], "wrong", LENTO, ameaca=True)
        gravar(app, ids[2], "wrong", LENTO, ameaca=False)
        lista = motivos(client)
    assert lista == [
        {"reason": "ignored_threat", "count": 2, "share": 0.6667},
        {"reason": "short_calc", "count": 1, "share": 0.3333},
    ]
    assert sum(item["count"] for item in lista) == 3


@F4B
def test_so_entram_tentativa_errada_contada_com_duracao_da_janela_do_proprio_usuario(tmp_path):
    client, app, ids, _ = cenario(tmp_path, 8)
    outra = seed_game(app, ["e2e4", "e7e5"], uuid="o", username="bob", puzzle_version=CURRENT)
    with app.state.session_factory.begin() as session:
        alheio = make_puzzle(session, outra, ply=21).id
    with client:
        gravar(app, ids[0], "wrong", LENTO)
        gravar(app, ids[1], "wrong", LENTO, counted=False)
        gravar(app, ids[2], "gave_up", LENTO)
        gravar(app, ids[3], "hinted", LENTO)
        gravar(app, ids[4], "correct", LENTO)
        gravar(app, ids[5], "wrong", None)
        gravar(app, ids[6], "wrong", LENTO, dia=TODAY - timedelta(days=40))
        gravar(app, alheio, "wrong", LENTO)
        assert motivos(client, days=30) == [{"reason": "short_calc", "count": 1, "share": 1.0}]
        assert resumo(motivos(client, days=90)) == [("short_calc", 2)]


@F4B
def test_lance_rapido_demais_exige_cinco_acertos_com_duracao(tmp_path):
    client, app, ids, _ = cenario(tmp_path, 7)
    with client:
        acertos(app, ids, [20_000] * 4)
        gravar(app, ids[5], "wrong", 1_000)
        assert resumo(motivos(client)) == [("short_calc", 1)]
        gravar(app, ids[6], "correct", 20_000)
        assert resumo(motivos(client)) == [("too_fast", 1)]


@F4B
@pytest.mark.parametrize("duracao,esperado", [(9_999, "too_fast"), (10_000, "short_calc"), (10_001, "short_calc"), (0, "too_fast")])
def test_duracao_igual_a_metade_da_mediana_nao_e_lance_rapido(tmp_path, duracao, esperado):
    client, app, ids, _ = cenario(tmp_path, 6)
    with client:
        acertos(app, ids[:5], [20_000] * 5)
        gravar(app, ids[5], "wrong", duracao)
        assert resumo(motivos(client)) == [(esperado, 1)]


@F4B
@pytest.mark.parametrize("duracao,esperado", [(17_499, "too_fast"), (17_500, "short_calc"), (16_000, "too_fast"), (17_501, "short_calc")])
def test_mediana_com_quantidade_par_de_acertos_e_a_media_dos_dois_do_meio_sem_arredondar(tmp_path, duracao, esperado):
    client, app, ids, _ = cenario(tmp_path, 7)
    with client:
        acertos(app, ids, [10_000, 20_000, 30_000, 40_000, 50_000, 60_000])
        gravar(app, ids[6], "wrong", duracao)
        assert resumo(motivos(client)) == [(esperado, 1)]


@F4B
def test_mediana_com_quantidade_impar_e_o_valor_do_meio_e_ignora_acerto_fora_da_conta(tmp_path):
    client, app, ids, _ = cenario(tmp_path, 9)
    with client:
        acertos(app, ids[:5], [10_000, 20_000, 30_000, 40_000, 100_000])
        gravar(app, ids[5], "correct", 1, counted=False)
        gravar(app, ids[6], "correct", 2, counted=False)
        gravar(app, ids[7], "wrong", 14_999)
        gravar(app, ids[8], "wrong", 15_000)
        assert sorted(resumo(motivos(client, days=30))) == [("short_calc", 1), ("too_fast", 1)]


@F4B
def test_acertos_fora_da_janela_ou_sem_duracao_nao_ligam_o_lance_rapido(tmp_path):
    client, app, ids, _ = cenario(tmp_path, 7)
    with client:
        acertos(app, ids[:3], [20_000] * 3)
        acertos(app, ids[3:5], [20_000] * 2, dia=TODAY - timedelta(days=40))
        gravar(app, ids[5], "correct", None)
        gravar(app, ids[6], "wrong", 1_000)
        assert resumo(motivos(client, days=30)) == [("short_calc", 1)]


@F4B
@pytest.mark.parametrize("ameaca", [True, False])
def test_lance_rapido_vence_o_ignorou_a_ameaca_na_precedencia(tmp_path, ameaca):
    client, app, ids, _ = cenario(tmp_path, 6)
    with client:
        acertos(app, ids[:5], [20_000] * 5)
        gravar(app, ids[5], "wrong", 1_000, ameaca=ameaca)
        assert resumo(motivos(client)) == [("too_fast", 1)]


@F4B
def test_ordem_por_quantidade_e_empate_na_ordem_fixa_dos_motivos(tmp_path):
    client, app, ids, _ = cenario(tmp_path, 9)
    with client:
        acertos(app, ids[:5], [20_000] * 5)
        gravar(app, ids[5], "wrong", 1_000)
        gravar(app, ids[6], "wrong", LENTO, ameaca=True)
        gravar(app, ids[7], "wrong", LENTO)
        assert resumo(motivos(client)) == [("too_fast", 1), ("ignored_threat", 1), ("short_calc", 1)]
        gravar(app, ids[8], "wrong", LENTO)
        assert resumo(motivos(client)) == [("short_calc", 2), ("too_fast", 1), ("ignored_threat", 1)]


@F4B
def test_share_com_resto_exato_em_cinco_casas_sobe_e_soma_pode_passar_de_um(tmp_path):
    client, app, ids, _ = cenario(tmp_path, 32)
    with client:
        gravar(app, ids[0], "wrong", LENTO, ameaca=True)
        for puzzle in ids[1:]:
            gravar(app, puzzle, "wrong", LENTO)
        lista = motivos(client)
    assert lista == [
        {"reason": "short_calc", "count": 31, "share": 0.9688},
        {"reason": "ignored_threat", "count": 1, "share": 0.0313},
    ]
    assert sum(item["count"] for item in lista) == 32
    assert 0.9998 <= sum(item["share"] for item in lista) <= 1.0002


@F4B
def test_tres_motivos_iguais_somam_pouco_menos_de_um(tmp_path):
    client, app, ids, _ = cenario(tmp_path, 8)
    with client:
        acertos(app, ids[:5], [20_000] * 5)
        gravar(app, ids[5], "wrong", 1_000)
        gravar(app, ids[6], "wrong", LENTO, ameaca=True)
        gravar(app, ids[7], "wrong", LENTO)
        lista = motivos(client)
    assert [item["share"] for item in lista] == [0.3333, 0.3333, 0.3333]
    assert 0.9998 <= sum(item["share"] for item in lista) <= 1.0002


def puzzle_em(app, fen, solucao, ply):
    with app.state.session_factory.begin() as session:
        game_id = seed_game(app, ["e2e4", "e7e5"], uuid=f"g{ply}", color="white", puzzle_version=CURRENT)
        return make_puzzle(session, game_id, ply=ply, fen=fen, epd=" ".join(fen.split()[:4]), color="white", solution_uci=solucao, line_uci=solucao).id


def errar(client, app, fen, solucao, lance, ply):
    puzzle_id = puzzle_em(app, fen, solucao, ply)
    resposta = attempt(client, puzzle_id, move=lance, duration_ms=LENTO)
    assert resposta.status_code == 200 and resposta.json()["counted"] is True, resposta.text
    return puzzle_id


@F4B
@pytest.mark.parametrize(
    "fen,solucao,lance,esperado",
    [
        (AMEACA_DE_PECA, "d4e5", "e1e2", "ignored_threat"),
        (AMEACA_DE_PECA, "d4e5", "d4a4", "short_calc"),
        (SEM_AMEACA_PREVIA, "d4a4", "d4d5", "short_calc"),
        (SEM_AMEACA_PREVIA, "d4g4", "d4a4", "short_calc"),
        (AMEACA_DE_MATE, "f2f3", "h4f5", "ignored_threat"),
        (AMEACA_DE_MATE, "f2f3", "h2h3", "short_calc"),
    ],
    ids=["antes-e-depois", "so-antes", "so-depois", "nenhuma", "mate-antes-e-depois", "mate-so-antes"],
)
def test_ignorou_a_ameaca_so_se_ela_existia_antes_e_continua_depois_do_lance(tmp_path, fen, solucao, lance, esperado):
    client, app, _, _ = cenario(tmp_path)
    with client:
        puzzle_id = errar(client, app, fen, solucao, lance, 60)
        lista = motivos(client)
    assert resumo(lista) == [(esperado, 1)]
    with app.state.session_factory() as session:
        gravado = session.scalar(select(PuzzleAttempt.threat_ignored).where(PuzzleAttempt.puzzle_id == puzzle_id))
    assert gravado is (esperado == "ignored_threat")


@F4B
def test_ameaca_e_calculada_na_gravacao_e_a_leitura_usa_so_as_colunas(tmp_path):
    client, app, _, _ = cenario(tmp_path)
    with client:
        puzzle_id = errar(client, app, AMEACA_DE_PECA, "d4e5", "e1e2", 61)
        with app.state.session_factory.begin() as session:
            session.execute(PuzzleAttempt.__table__.update().where(PuzzleAttempt.puzzle_id == puzzle_id).values(threat_ignored=False))
        assert resumo(motivos(client)) == [("short_calc", 1)]


@F4B
def test_tentativa_errada_nao_contada_nao_vira_motivo_e_acerto_nao_grava_ameaca(tmp_path):
    client, app, _, _ = cenario(tmp_path)
    with client:
        puzzle_id = errar(client, app, AMEACA_DE_PECA, "d4e5", "e1e2", 62)
        repetida = attempt(client, puzzle_id, move="e1e2", duration_ms=LENTO).json()
        assert repetida["counted"] is False
        assert resumo(motivos(client)) == [("ignored_threat", 1)]
        outro = puzzle_em(app, AMEACA_DE_PECA, "d4e5", 63)
        assert attempt(client, outro, move="d4e5", duration_ms=LENTO).json()["correct"] is True
        assert resumo(motivos(client)) == [("ignored_threat", 1)]


@F4B
def test_contrato_declarado_e_documentado_para_error_reasons(tmp_path):
    client, _, _, _ = cenario(tmp_path)
    with client:
        esquemas = client.get("/openapi.json").json()["components"]["schemas"]
    assert esquemas["TrainingStats"]["properties"]["error_reasons"]["type"] == "array"
    texto = DOCS.read_text(encoding="utf-8")
    assert all(nome in texto for nome in ("error_reasons", "too_fast", "ignored_threat", "short_calc"))
