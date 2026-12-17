import re
from typing import get_args

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.badge_support import (
    BACK_RANK, BISHOP, GARFO_CRAVADO, GARFO_FURADO, GARFO_SEGURO, GARFO_SEGURO_PRETAS_JOGAM, LADDER, QUIET,
    detalhe, selos, semear,
)
from tests.contrato_support import anulaveis_de, diferencas_de, esquema_da_resposta
from tests.puzzle_support import MutableClock, build_app
from tests.test_contrato_rotas_novas import ROTAS, exemplo_da_rota

FB = pytest.mark.xfail(strict=True, reason="FB: GameMove ainda não tem o campo badge")

GARFO_SEGURO_ESPELHO = "4k3/8/8/3n4/8/8/2R5/3Q2K1 b - - 0 1"
SQUARE = re.compile(r"^[a-h][1-8]$")
FEN_RE = re.compile(r"[prnbqkPRNBQK1-8]{1,8}(/[prnbqkPRNBQK1-8]{1,8}){7} [wb] ")
RUIM = {"inaccuracy": 6.0, "mistake": 12.0, "blunder": 25.0}
TODOS_OS_VALORES = {
    "brilliant", "great", "best", "excellent", "good", "inaccuracy", "missed_opportunity", "mistake", "blunder",
    "book", "mate", "fork", "skewer", "pin", "hanging", "queen_sacrifice", "rook_seventh",
}
ESPECIAIS = {"mate", "fork", "skewer", "pin", "hanging", "queen_sacrifice", "rook_seventh"}
VALORES_DO_RECUO = {
    "brilliant", "great", "best", "excellent", "good", "inaccuracy", "missed_opportunity", "mistake", "blunder", "book",
}
DESTAQUES = [
    ("mate", BACK_RANK, "a1a8", {"mate": 1}),
    ("fork", "r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1", "d5c7", {}),
    ("skewer", "q3k3/8/8/8/8/8/8/4K2R w - - 0 1", "h1h8", {}),
    ("pin", "4k3/3n4/8/8/8/8/8/3BK3 w - - 0 1", "d1a4", {}),
    ("hanging", BISHOP, "d1d5", {}),
    ("rook_seventh", QUIET, "a1a7", {}),
    ("queen_sacrifice", "4k3/8/8/8/8/8/8/3QK3 w - - 0 1", "d1d4", {"sacrifice": 9}),
]


@pytest.fixture(scope="module")
def mundo(tmp_path_factory):
    app = build_app(tmp_path_factory.mktemp("badge"), clock=MutableClock())
    with TestClient(app) as client:
        yield client, app


def selo_unico(mundo, fen, uci, fato=None, **opcoes):
    client, app = mundo
    return selos(client, semear(app, fen, [uci], {1: fato or {}}, **opcoes))[0]


def selo(kind, square, fallback=None):
    return {"kind": kind, "square": square, "fallback": fallback}


def sem_recuo(emblema):
    return {chave: emblema[chave] for chave in ("kind", "square")}


def destaques(mundo, game_id):
    client, _app = mundo
    return detalhe(client, game_id)["insights"]["highlights"]


@FB
@pytest.mark.parametrize(
    "classe,fato",
    [
        ("best", {}),
        ("excellent", {"loss": 1.0, "best": "outro"}),
        ("good", {"loss": 3.0, "best": "outro"}),
        ("inaccuracy", {"loss": 6.0, "best": "outro"}),
        ("mistake", {"loss": 12.0, "best": "outro"}),
        ("blunder", {"loss": 25.0, "best": "outro"}),
        ("great", {"second": -400}),
        ("brilliant", {"sacrifice": 3}),
    ],
)
def test_sem_especial_nem_livro_o_selo_e_a_classe_na_casa_de_destino(mundo, classe, fato):
    assert selo_unico(mundo, QUIET, "a1a2", fato) == selo(classe, "a2")


@FB
def test_chance_perdida_e_o_selo_do_lance_do_usuario_depois_de_um_erro_do_adversario(mundo):
    client, app = mundo
    game_id = semear(
        app, "4k3/8/8/8/8/8/8/R3K3 b - - 0 1", ["e8d8", "a1a2"],
        {1: {"loss": 15.0, "best": "outro"}, 2: {"loss": 6.0, "best": "outro"}},
    )
    assert selos(client, game_id) == [selo("mistake", "d8"), selo("missed_opportunity", "a2")]


@FB
def test_livro_vence_a_classe(mundo):
    assert selo_unico(mundo, QUIET, "a1a2", teoria=1) == selo("book", "a2")
    assert selo_unico(mundo, QUIET, "a1a2", teoria=0) == selo("best", "a2")


@FB
def test_so_vale_o_livro_dentro_do_trecho_da_teoria(mundo):
    client, app = mundo
    game_id = semear(app, QUIET, ["a1a2", "e8d8", "a2a3"], teoria=2)
    assert selos(client, game_id) == [selo("book", "a2"), selo("book", "d8"), selo("best", "a3")]


@FB
def test_lance_ruim_dentro_da_teoria_nao_e_livro_e_fica_com_a_classe(mundo):
    assert selo_unico(mundo, QUIET, "a1a2", {"loss": 12.0, "best": "outro"}, teoria=1) == selo("mistake", "a2")


@FB
def test_livro_em_partida_sem_analise_e_em_partida_de_analise_rapida(mundo):
    assert selo_unico(mundo, QUIET, "a1a2", teoria=1, analise=False) == selo("book", "a2")
    assert selo_unico(mundo, QUIET, "a1a2", teoria=1, versao=1) == selo("book", "a2")


@FB
def test_lance_sem_classe_sem_livro_e_sem_mate_fica_sem_selo(mundo):
    assert selo_unico(mundo, QUIET, "a1a2", analise=False) is None
    assert selo_unico(mundo, QUIET, "a1a2", versao=1) is None


@FB
def test_mate_dado_e_selo_especial_com_a_casa_do_xeque_mate(mundo):
    assert selo_unico(mundo, BACK_RANK, "a1a8", {"loss": 1.0, "best": "outro"}) == selo("mate", "a8", "excellent")


@FB
def test_mate_vale_sempre_mesmo_em_lance_ruim_em_livro_sem_analise_e_na_analise_rapida(mundo):
    assert selo_unico(mundo, BACK_RANK, "a1a8", {"loss": 25.0, "best": "outro"}) == selo("mate", "a8", "blunder")
    assert selo_unico(mundo, BACK_RANK, "a1a8", {"loss": 1.0, "best": "outro"}, teoria=1) == selo("mate", "a8", "book")
    assert selo_unico(mundo, BACK_RANK, "a1a8", analise=False) == selo("mate", "a8")
    assert selo_unico(mundo, BACK_RANK, "a1a8", versao=1) == selo("mate", "a8")


@FB
def test_mate_na_partida_do_mate_do_pastor_so_no_ultimo_lance(mundo):
    client, app = mundo
    ucis = ["e2e4", "e7e5", "f1c4", "b8c6", "d1h5", "g8f6", "h5f7"]
    for analise in (True, False):
        game_id = semear(app, None, ucis, {7: {"loss": 1.0, "best": "outro"}}, analise=analise)
        lista = selos(client, game_id)
        assert sem_recuo(lista[-1]) == sem_recuo(selo("mate", "f7"))
        assert all(item is None or item["kind"] != "mate" for item in lista[:-1])


@FB
def test_garfo_seguro_e_selo_especial_mesmo_fora_da_lista_de_destaques(mundo):
    client, app = mundo
    game_id = semear(app, GARFO_SEGURO, ["d4e6"], {1: {"loss": 1.0, "best": "outro"}})
    assert [sem_recuo(emblema) for emblema in selos(client, game_id)] == [sem_recuo(selo("fork", "e6"))]
    assert destaques(mundo, game_id) == []


@FB
def test_garfo_furado_pela_captura_de_um_peao_nao_e_especial(mundo):
    assert selo_unico(mundo, GARFO_FURADO, "d4e6", {"loss": 1.0, "best": "outro"}) == selo("excellent", "e6")


@FB
def test_garfo_com_o_unico_atacante_cravado_continua_seguro(mundo):
    assert selo_unico(mundo, GARFO_CRAVADO, "g5e6", {"loss": 1.0, "best": "outro"}) == selo("fork", "e6", "excellent")


@FB
@pytest.mark.parametrize("cor", ["white", "black"])
def test_garfo_vale_para_os_dois_lados_da_partida(mundo, cor):
    assert selo_unico(mundo, GARFO_SEGURO, "d4e6", {"loss": 1.0, "best": "outro"}, cor=cor) == selo("fork", "e6", "excellent")
    assert selo_unico(mundo, GARFO_SEGURO_ESPELHO, "d5e3", {"loss": 1.0, "best": "outro"}, cor=cor) == selo("fork", "e3", "excellent")


@FB
@pytest.mark.parametrize("perda,classe", [(1.0, "excellent"), (3.0, "good")], ids=["excelente", "bom"])
def test_especial_vale_em_lance_bom(mundo, perda, classe):
    assert selo_unico(mundo, GARFO_SEGURO, "d4e6", {"loss": perda, "best": "outro"}) == selo("fork", "e6", classe)


@FB
@pytest.mark.parametrize("classe", sorted(RUIM))
def test_especial_nunca_vale_em_lance_ruim_e_fica_a_classe(mundo, classe):
    assert selo_unico(mundo, GARFO_SEGURO, "d4e6", {"loss": RUIM[classe], "best": "outro"}) == selo(classe, "e6")


@FB
def test_garfo_em_chance_perdida_fica_chance_perdida(mundo):
    client, app = mundo
    game_id = semear(
        app, GARFO_SEGURO_PRETAS_JOGAM, ["g8h8", "d4e6"],
        {1: {"loss": 15.0, "best": "outro"}, 2: {"loss": 6.0, "best": "outro"}},
    )
    assert selos(client, game_id) == [selo("mistake", "h8"), selo("missed_opportunity", "e6")]


@FB
def test_sem_classe_garfo_seguro_nao_vira_especial(mundo):
    assert selo_unico(mundo, GARFO_SEGURO, "d4e6", analise=False) is None
    assert selo_unico(mundo, GARFO_SEGURO, "d4e6", {"loss": 1.0, "best": "outro"}, versao=1) is None


@FB
def test_garfo_vence_o_livro_e_o_livro_vence_a_classe(mundo):
    assert selo_unico(mundo, GARFO_SEGURO, "d4e6", {"loss": 1.0, "best": "outro"}, teoria=1) == selo("fork", "e6", "book")
    assert selo_unico(mundo, QUIET, "a1a2", {"loss": 1.0, "best": "outro"}, teoria=1) == selo("book", "a2")


@FB
def test_captura_comum_nao_vira_especial(mundo):
    assert selo_unico(mundo, "4k3/8/8/3p4/8/8/8/3RK3 w - - 0 1", "d1d5") == selo("best", "d5")
    assert selo_unico(mundo, "4k3/8/8/3p4/8/8/8/3RK3 w - - 0 1", "d1d5", {"loss": 3.0, "best": "outro"}) == selo("good", "d5")


@FB
@pytest.mark.parametrize(
    "fen,uci,casa",
    [
        ("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1", "e1g1", "g1"),
        ("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1", "e1c1", "c1"),
        ("r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 0 1", "e8g8", "g8"),
        ("r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 0 1", "e8c8", "c8"),
        ("4k3/P7/8/8/8/8/8/4K3 w - - 0 1", "a7a8q", "a8"),
        ("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1", "e5d6", "d6"),
    ],
    ids=["roque curto", "roque longo", "roque curto das pretas", "roque longo das pretas", "promocao", "en passant"],
)
def test_casa_do_selo_e_o_destino_do_lance_jogado(mundo, fen, uci, casa):
    assert selo_unico(mundo, fen, uci) == selo("best", casa)


@FB
def test_casa_do_selo_nunca_e_a_origem(mundo):
    assert selo_unico(mundo, BACK_RANK, "a1a8")["square"] == "a8"
    assert selo_unico(mundo, QUIET, "a1a2")["square"] != "a1"


@FB
@pytest.mark.parametrize("kind,fen,uci,fato", DESTAQUES, ids=[d[0] for d in DESTAQUES])
def test_coerencia_cada_destaque_tem_o_mesmo_selo_na_casa_de_destino(mundo, kind, fen, uci, fato):
    client, app = mundo
    game_id = semear(app, fen, [uci], {1: fato})
    lista = destaques(mundo, game_id)
    assert [item["kind"] for item in lista] == [kind]
    assert sem_recuo(selos(client, game_id)[lista[0]["ply"] - 1]) == sem_recuo(selo(kind, uci[2:4]))


@FB
def test_coerencia_mate_forcado_no_primeiro_lance_da_linha_vira_selo_de_mate(mundo):
    client, app = mundo
    game_id = semear(app, LADDER, ["a2a7"], {1: {"mate": 2}})
    assert [item["kind"] for item in destaques(mundo, game_id)] == ["mate"]
    assert [sem_recuo(emblema) for emblema in selos(client, game_id)] == [sem_recuo(selo("mate", "a7"))]


@FB
def test_coerencia_peca_solta_do_caso_b_salvar_a_propria_peca(mundo):
    client, app = mundo
    game_id = semear(app, "4k3/8/8/8/3p4/4B3/8/4K3 w - - 0 1", ["e3g5"])
    assert [item["kind"] for item in destaques(mundo, game_id)] == ["hanging"]
    assert [sem_recuo(emblema) for emblema in selos(client, game_id)] == [sem_recuo(selo("hanging", "g5"))]


@FB
def test_coerencia_destaque_em_lance_de_livro_mantem_o_tipo_do_destaque(mundo):
    client, app = mundo
    game_id = semear(app, QUIET, ["a1a7"], teoria=1)
    assert [item["kind"] for item in destaques(mundo, game_id)] == ["rook_seventh"]
    assert [sem_recuo(emblema) for emblema in selos(client, game_id)] == [sem_recuo(selo("rook_seventh", "a7"))]


@FB
def test_coerencia_vale_para_todo_destaque_de_uma_partida_com_varios(mundo):
    client, app = mundo
    ucis = ["a2a7", "e8d8", "a7a2", "d8e8", "a2a7", "e8d8", "a7a2", "d8e8", "a2a7"]
    game_id = semear(app, "4k3/8/8/8/8/8/R7/4K3 w - - 0 1", ucis)
    corpo = detalhe(client, game_id)
    assert len(corpo["insights"]["highlights"]) >= 3
    for item in corpo["insights"]["highlights"]:
        assert sem_recuo(corpo["moves"][item["ply"] - 1]["badge"]) == sem_recuo(selo(item["kind"], item["uci"][2:4]))


@FB
def test_efeitos_e_destaques_continuam_como_eram_e_o_selo_e_outro_campo(mundo):
    client, app = mundo
    game_id = semear(app, "3rk3/8/8/8/8/8/8/3QK3 w - - 0 1", ["d1d3", "d8d3"], {1: {"loss": 40.0, "best": "d1e2"}})
    lances = detalhe(client, game_id)["moves"]
    assert lances[0]["effects"] == [{"kind": "capture", "from": "d8", "to": "d3"}]
    assert lances[0]["comment"] == "Esse lance permite Rxd3, que captura a dama em d3."
    assert [lance["badge"] for lance in lances] == [selo("blunder", "d3"), selo("best", "d3")]
    game_id = semear(app, BISHOP, ["d1d5"])
    corpo = detalhe(client, game_id)
    assert corpo["insights"]["highlights"] == [
        {"ply": 1, "san": "Rxd5", "uci": "d1d5", "fen_before": BISHOP, "kind": "hanging"}
    ]


@FB
def test_so_kind_square_e_fallback_no_selo_e_nenhuma_fen_a_mais(mundo):
    client, app = mundo
    corpo = detalhe(client, semear(app, GARFO_SEGURO, ["d4e6"], {1: {"loss": 1.0, "best": "outro"}}))
    emblema = corpo["moves"][0]["badge"]
    assert set(emblema) == {"kind", "square", "fallback"} and SQUARE.match(emblema["square"])
    assert not FEN_RE.search(emblema["kind"] + emblema["square"] + str(emblema["fallback"]))
    campos_antigos = {
        "ply", "move_number", "color", "by_user", "san", "uci", "fen_before", "fen_after", "phase", "eval_before",
        "eval_after", "best", "win_chance_before", "win_chance_after", "win_chance_loss", "classification",
        "user_win_chance_after", "move_class", "is_sacrifice", "sacrifice_value", "eval_second", "second_margin",
        "only_move", "in_book", "comment", "effects",
    }
    assert set(corpo["moves"][0]) == campos_antigos | {"badge"}


def casos_por_tipo():
    casos = {
        "best": (QUIET, ["a1a2"], {}, {}, 0), "great": (QUIET, ["a1a2"], {1: {"second": -400}}, {}, 0),
        "brilliant": (QUIET, ["a1a2"], {1: {"sacrifice": 3}}, {}, 0),
        "excellent": (QUIET, ["a1a2"], {1: {"loss": 1.0, "best": "outro"}}, {}, 0),
        "good": (QUIET, ["a1a2"], {1: {"loss": 3.0, "best": "outro"}}, {}, 0),
        "inaccuracy": (QUIET, ["a1a2"], {1: {"loss": 6.0, "best": "outro"}}, {}, 0),
        "mistake": (QUIET, ["a1a2"], {1: {"loss": 12.0, "best": "outro"}}, {}, 0),
        "blunder": (QUIET, ["a1a2"], {1: {"loss": 25.0, "best": "outro"}}, {}, 0),
        "missed_opportunity": (
            "4k3/8/8/8/8/8/8/R3K3 b - - 0 1", ["e8d8", "a1a2"],
            {1: {"loss": 15.0, "best": "outro"}, 2: {"loss": 6.0, "best": "outro"}}, {}, 1,
        ),
        "book": (QUIET, ["a1a2"], {}, {"teoria": 1}, 0),
        "mate": (BACK_RANK, ["a1a8"], {1: {"loss": 1.0, "best": "outro"}}, {}, 0),
        "fork": (GARFO_SEGURO, ["d4e6"], {1: {"loss": 1.0, "best": "outro"}}, {}, 0),
    }
    for kind, fen, uci, fato in DESTAQUES:
        if kind not in casos:
            casos[kind] = (fen, [uci], {1: fato}, {}, 0)
    return casos


@FB
def test_todos_os_dezessete_valores_do_selo_aparecem_e_a_rota_responde_200(mundo):
    client, app = mundo
    casos = casos_por_tipo()
    assert set(casos) == TODOS_OS_VALORES
    for kind, (fen, ucis, fatos, opcoes, indice) in casos.items():
        game_id = semear(app, fen, ucis, fatos, **opcoes)
        resposta = client.get(f"/api/games/{game_id}")
        assert resposta.status_code == 200, kind
        assert resposta.json()["moves"][indice]["badge"]["kind"] == kind


@FB
def test_badgekind_e_composto_dos_enums_existentes_e_recusa_valor_fora():
    from pydantic import TypeAdapter, ValidationError

    from app.schemas import BadgeKind, HighlightKind, MoveClass

    valores = set(get_args(BadgeKind))
    assert valores == set(get_args(MoveClass)) | {"book"} | set(get_args(HighlightKind))
    assert valores == TODOS_OS_VALORES and len(get_args(BadgeKind)) == 17
    leitor = TypeAdapter(BadgeKind)
    for valor in valores:
        assert leitor.validate_python(valor) == valor
    for invalido in ("capture", "castle", "Mate", "", None):
        with pytest.raises(ValidationError):
            leitor.validate_python(invalido)


@pytest.fixture
def openapi(tmp_path):
    return create_app(Settings(username="alice", database_url=f"sqlite:///{tmp_path / 'c.db'}")).openapi()


def enums_de(openapi, esquema):
    achados = []
    componentes = openapi["components"]["schemas"]

    def andar(no):
        if isinstance(no, dict):
            if "$ref" in no:
                andar(componentes[no["$ref"].rsplit("/", 1)[1]])
            if "enum" in no:
                achados.append(set(no["enum"]))
            for valor in no.values():
                andar(valor)
        elif isinstance(no, list):
            for item in no:
                andar(item)

    andar(esquema)
    return achados


@FB
def test_contrato_do_detalhe_documenta_o_selo_nos_dois_sentidos_e_ele_e_anulavel(openapi):
    chave = ("get", "/api/games/{game_id}")
    exemplo = exemplo_da_rota(chave)
    assert exemplo["moves"][0]["badge"]["kind"] in TODOS_OS_VALORES
    esquema = esquema_da_resposta(openapi, "/api/games/{game_id}")
    assert not diferencas_de(openapi, esquema, exemplo)
    assert {"moves[].badge", "moves[].badge.fallback"} <= anulaveis_de(openapi, esquema)
    assert anulaveis_de(openapi, esquema) == ROTAS[chave]["anulaveis"] | {"moves[].badge", "moves[].badge.fallback"}


@FB
def test_contrato_do_selo_tem_kind_square_e_fallback_com_os_enums_de_dezessete_e_de_dez_valores(openapi):
    movimento = openapi["components"]["schemas"]["GameMove"]["properties"]["badge"]
    assert TODOS_OS_VALORES in enums_de(openapi, movimento)
    assert VALORES_DO_RECUO in enums_de(openapi, movimento)
    selo_schema = next(
        openapi["components"]["schemas"][opcao["$ref"].rsplit("/", 1)[1]]
        for opcao in movimento["anyOf"] if "$ref" in opcao
    )
    assert set(selo_schema["properties"]) == {"kind", "square", "fallback"}
    assert {"kind", "square"} <= set(selo_schema["required"])


@FB
def test_recuo_de_destaque_de_livro_com_cravada_e_o_proprio_livro(mundo):
    client, app = mundo
    fen, uci = "4k3/3n4/8/8/8/8/8/3BK3 w - - 0 1", "d1a4"
    game_id = semear(app, fen, [uci], {1: {}}, teoria=1)
    assert [item["kind"] for item in destaques(mundo, game_id)] == ["pin"]
    lance = detalhe(client, game_id)["moves"][0]
    assert lance["in_book"] is True and lance["badge"] == selo("pin", "a4", "book")


@FB
def test_recuo_de_destaque_fora_do_livro_e_a_classe_do_lance(mundo):
    client, app = mundo
    game_id = semear(app, BISHOP, ["d1d5"])
    lance = detalhe(client, game_id)["moves"][0]
    assert lance["move_class"] == "best" and lance["in_book"] is False
    assert lance["badge"] == selo("hanging", "d5", "best")


@FB
def test_garfo_de_livro_fora_da_lista_tem_kind_fork_e_recuo_livro(mundo):
    client, app = mundo
    game_id = semear(app, GARFO_SEGURO, ["d4e6"], {1: {"loss": 1.0, "best": "outro"}}, teoria=1)
    assert destaques(mundo, game_id) == []
    lance = detalhe(client, game_id)["moves"][0]
    assert lance["in_book"] is True and lance["move_class"] == "excellent"
    assert lance["badge"] == selo("fork", "e6", "book")


@FB
def test_garfo_fora_do_livro_e_da_lista_recua_para_a_classe(mundo):
    client, app = mundo
    game_id = semear(app, GARFO_SEGURO, ["d4e6"], {1: {"loss": 1.0, "best": "outro"}})
    assert detalhe(client, game_id)["moves"][0]["badge"] == selo("fork", "e6", "excellent")


@FB
def test_mate_sem_analise_e_fora_do_livro_nao_tem_recuo(mundo):
    client, app = mundo
    game_id = semear(app, BACK_RANK, ["a1a8"], analise=False)
    lance = detalhe(client, game_id)["moves"][0]
    assert lance["move_class"] is None and lance["in_book"] is False
    assert lance["badge"] == selo("mate", "a8", None)


@FB
def test_mate_sem_analise_dentro_do_livro_recua_para_o_livro(mundo):
    client, app = mundo
    game_id = semear(app, BACK_RANK, ["a1a8"], analise=False, teoria=1)
    assert detalhe(client, game_id)["moves"][0]["badge"] == selo("mate", "a8", "book")


@FB
def test_selo_que_ja_e_classe_ou_livro_nunca_tem_recuo(mundo):
    client, app = mundo
    casos = casos_por_tipo()
    finais = VALORES_DO_RECUO
    assert set(casos) - ESPECIAIS == finais
    for kind in sorted(finais):
        fen, ucis, fatos, opcoes, indice = casos[kind]
        resposta = client.get(f"/api/games/{semear(app, fen, ucis, fatos, **opcoes)}")
        assert resposta.status_code == 200, kind
        emblema = resposta.json()["moves"][indice]["badge"]
        assert emblema["kind"] == kind and emblema["fallback"] is None, kind


@FB
def test_todo_especial_recua_para_o_livro_ou_para_a_classe_e_a_rota_responde_200(mundo):
    client, app = mundo
    casos = casos_por_tipo()
    for kind in sorted(ESPECIAIS):
        fen, ucis, fatos, opcoes, indice = casos[kind]
        resposta = client.get(f"/api/games/{semear(app, fen, ucis, fatos, **opcoes)}")
        assert resposta.status_code == 200, kind
        lance = resposta.json()["moves"][indice]
        esperado = "book" if lance["in_book"] else lance["move_class"]
        assert lance["badge"]["kind"] == kind and lance["badge"]["fallback"] == esperado, kind
        assert lance["badge"]["fallback"] in VALORES_DO_RECUO | {None}


@FB
def test_badgefallback_e_composto_de_moveclass_e_livro_com_dez_valores_e_recusa_especial():
    from pydantic import TypeAdapter, ValidationError

    from app.schemas import BadgeFallback, MoveClass

    valores = set(get_args(BadgeFallback))
    assert valores == set(get_args(MoveClass)) | {"book"} == VALORES_DO_RECUO and len(get_args(BadgeFallback)) == 10
    leitor = TypeAdapter(BadgeFallback)
    for especial in ESPECIAIS | {"capture", ""}:
        with pytest.raises(ValidationError):
            leitor.validate_python(especial)
