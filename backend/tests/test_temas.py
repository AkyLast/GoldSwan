"""Etapa 5: cada heurística de tema, com posições reais montadas à mão."""

import chess
import pytest

from app.services.classificador import Evaluation
from app.services.temas import detect_theme

CP = Evaluation(cp=100)


def theme(fen: str, uci: str, best: Evaluation = CP) -> str:
    return detect_theme(chess.Board(fen), chess.Move.from_uci(uci), best)


# --- mate ---


def test_mate_forcado_a_favor_das_brancas():
    assert theme("6k1/5ppp/8/8/8/8/8/R3K3 w - - 0 1", "a1a8", Evaluation(mate=1)) == "mate"


def test_mate_forcado_a_favor_das_pretas_usa_sinal_negativo():
    # As avaliações são das brancas: mate=-2 é mate das PRETAS, que são quem joga.
    assert theme("4k3/8/8/8/8/8/5PPP/r5K1 b - - 0 1", "a1a2", Evaluation(mate=-2)) == "mate"


def test_mate_do_adversario_nao_e_tema_mate():
    # Quem joga é branco, mas o mate é das pretas (mate < 0): não é "dar mate".
    assert theme("4k3/8/8/8/8/8/5PPP/R5K1 w - - 0 1", "a1a8", Evaluation(mate=-3)) != "mate"


MATE_THREAT = "r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3"


def test_ameaca_de_mate_parada_pelo_lance():
    assert theme(MATE_THREAT, "g7g6") == "mate"  # g6 expulsa a dama: acaba com Qxf7#


def test_lance_que_nao_para_a_ameaca_de_mate_nao_conta():
    assert theme(MATE_THREAT, "a7a6") != "mate"  # Qxf7# continua valendo


def test_ameaca_de_mate_nao_vale_em_xeque():
    # Em xeque não há "passar a vez": só a regra (a) olharia, e ela não casa.
    assert theme("4k3/8/8/8/8/8/4q3/4K3 w - - 0 1", "e1e2") != "mate"


# --- garfo ---


def test_garfo_de_cavalo_em_rei_e_torre():
    assert theme("r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1", "d5c7") == "fork"


def test_garfo_de_dama_em_duas_pecas_sem_defesa():
    # Qd5 ataca o bispo de b7 e o cavalo de g8; nenhum dos dois tem defesa.
    assert theme("4k1n1/1b6/8/8/8/8/8/3QK3 w - - 0 1", "d1d5") == "fork"


def test_um_alvo_so_nao_e_garfo():
    assert theme("4k3/8/8/3N4/8/8/8/4K3 w - - 0 1", "d5c7") != "fork"  # só o rei: xeque simples


def test_peao_nao_conta_como_alvo_sem_defesa():
    # O cavalo ataca dois peões sem defesa: não é garfo (peões valem menos que o mínimo).
    assert theme("4k3/8/8/8/2p1p3/8/8/3NK3 w - - 0 1", "d1c3") != "fork"


# --- raio-x ---


def test_raio_x_torre_no_rei_com_dama_atras():
    assert theme("q3k3/8/8/8/8/8/8/4K2R w - - 0 1", "h1h8") == "skewer"


def test_raio_x_nao_vale_se_a_de_tras_e_o_rei():
    # Torre em xeque no rei (a frente) sem nada valioso atrás: não é raio-x.
    assert theme("4k3/8/8/8/8/8/8/4K2R w - - 0 1", "h1h8") != "skewer"


def test_raio_x_nao_vale_se_capturar_a_de_tras_perde_material():
    # O cavalo de a8 (valor 3) é defendido pelo bispo de b7: capturá-lo com a torre (valor 5) perde material.
    assert theme("n3k3/1b6/8/8/8/8/8/4K2R w - - 0 1", "h1h8") != "skewer"


# --- cravada ---


def test_cravada_de_bispo_no_cavalo_diante_do_rei():
    assert theme("4k3/3n4/8/8/8/8/8/3BK3 w - - 0 1", "d1a4") == "pin"


def test_cravada_que_ja_existia_nao_conta():
    # O cavalo já estava cravado pela torre; o lance de rei não cria cravada nova.
    assert theme("4k3/4n3/8/8/8/8/4R3/4K3 w - - 0 1", "e1d1") != "pin"


def test_cravada_so_conta_se_a_peca_movida_e_quem_crava():
    # A torre em e2 já crava; mover a torre de a1 para a2 não cria cravada.
    assert theme("4k3/4n3/8/8/8/8/R3R3/4K3 w - - 0 1", "a2a3") != "pin"


# --- peça pendurada ---


def test_captura_de_peca_sem_defesa():
    assert theme("4k3/8/8/3b4/8/8/8/3RK3 w - - 0 1", "d1d5") == "hanging"


def test_captura_de_peca_defendida_nao_e_pendurada():
    # O bispo em d5 é defendido pelo peão de c6; capturar é troca, não "pendurada".
    assert theme("4k3/8/2p5/3b4/8/8/8/3RK3 w - - 0 1", "d1d5") != "hanging"


def test_minha_peca_atacada_por_peao_e_movida():
    assert theme("4k3/8/8/1p6/2B5/8/8/4K3 w - - 0 1", "c4b3") == "hanging"


def test_minha_peca_atacada_mas_bem_defendida_e_ignorada():
    # O bispo é atacado por um bispo de valor igual e defendido pelo rei... aqui: defendido por torre.
    assert theme("4k3/8/8/8/2B5/8/8/R3K3 w - - 0 1", "a1a2") != "hanging"


# --- sem tema e prioridade ---


def test_nenhuma_regra_casa_e_outro():
    assert theme(chess.STARTING_FEN, "e2e4", Evaluation(cp=30)) == "other"


def test_mate_vence_garfo():
    assert theme("r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1", "d5c7", Evaluation(mate=3)) == "mate"


@pytest.mark.parametrize("white_mate", [1, 7])
def test_mate_a_favor_com_qualquer_distancia(white_mate):
    assert theme("6k1/5ppp/8/8/8/8/8/R3K3 w - - 0 1", "a1a8", Evaluation(mate=white_mate)) == "mate"


def test_captura_recapturada_so_depois_nao_e_pendurada():
    # O bispo e5 tapa a diagonal da dama b2 até f6. Antes da captura o cavalo parece sem defesa;
    # depois de Bxf6 a diagonal abre e a dama recaptura: não é peça pendurada.
    assert theme("4k3/8/5n2/4B3/5P2/8/1q6/4K3 w - - 0 1", "e5f6") != "hanging"


def test_captura_sem_recaptura_depois_continua_pendurada():
    assert theme("4k3/8/5n2/4B3/5P2/8/8/4K3 w - - 0 1", "e5f6") == "hanging"
