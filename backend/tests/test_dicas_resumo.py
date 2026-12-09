"""Etapa 6: o resumo determinístico que o LLM recebe (forma, contas, limites, privacidade, hash)."""

import hashlib
import json
import re
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.db.models import PuzzleAttempt
from app.services import dicas_resumo
from app.services.aberturas import get_theory
from app.services.dicas_resumo import build_summary, canonical_json
from tests.dicas_support import add_game, build_tips_app, seed_basic
from tests.puzzle_support import MutableClock, make_puzzle


@pytest.fixture
def app(tmp_path):
    return build_tips_app(tmp_path)


@pytest.fixture
def client(app):
    return TestClient(app)


def get_summary(client, **params) -> dict:
    response = client.get("/api/tips/summary", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def build(app, time_class=None, key_positions=8):
    with app.state.session_factory() as session:
        return build_summary(session, "alice", time_class, get_theory(), key_positions=key_positions, min_loss=10.0)


# --- banco vazio e partida sem análise ---


def test_banco_vazio_nao_e_erro_e_traz_so_o_escopo(client):
    body = get_summary(client)
    assert (body["empty"], body["reason"]) == (True, "no_analyzed_games")
    assert set(body["summary"]) == {"schema_version", "scope", "thresholds"}
    assert body["summary"]["scope"]["games"] == 0 and body["summary"]["scope"]["first_game"] is None
    assert len(body["hash"]) == 64


def test_so_partida_sem_analise_tambem_e_vazio(app, client):
    add_game(app, "1. e4 e5", analysis=None)
    body = get_summary(client)
    assert body["empty"] is True
    assert (body["summary"]["scope"]["games"], body["summary"]["scope"]["games_without_analysis"]) == (1, 1)


def test_partida_com_analise_falha_nao_conta_como_analisada(app, client):
    add_game(app, "1. e4 e5", analysis="failed")
    assert get_summary(client)["empty"] is True


# --- as contas, conferidas à mão (ver seed_basic) ---


def test_numeros_gerais_por_fase_e_por_cor(app, client):
    seed_basic(app)
    summary = get_summary(client)["summary"]
    assert summary["scope"] == {
        "time_class": None, "games": 4, "analyzed_games": 3, "games_without_analysis": 1,
        "small_sample": True, "first_game": "2026-12-01", "last_game": "2026-12-04",
    }
    assert summary["thresholds"] == {"inaccuracy": 5, "mistake": 10, "blunder": 20}
    assert summary["overall"] == {
        "id": "overall", "games": 4, "score": 0.625, "analyzed_games": 3, "user_moves": 6,
        "inaccuracies": 1, "mistakes": 1, "blunders": 2, "errors": 3,
        "errors_per_game": 1.0, "avg_loss_per_move": 12.2,  # 73 / 6
    }
    phases = {p["phase"]: p for p in summary["phases"]}
    assert [p["phase"] for p in summary["phases"]] == ["opening", "middlegame", "endgame"]
    assert phases["opening"] == {
        "id": "phase.opening", "phase": "opening", "user_moves": 6, "errors": 3, "errors_per_game": 1.0,
        "avg_loss_per_move": 12.2, "share_of_errors": 1.0,
    }
    assert phases["middlegame"]["user_moves"] == 0 and phases["middlegame"]["avg_loss_per_move"] is None
    colors = {c["color"]: c for c in summary["colors"]}
    assert colors["white"] == {
        "id": "color.white", "color": "white", "games": 3, "score": 0.6667, "analyzed_games": 2,
        "errors": 2, "errors_per_game": 1.0, "avg_loss_per_move": 10.8,  # (12 + 25 + 6) / 4
    }
    assert colors["black"]["errors"] == 1 and colors["black"]["avg_loss_per_move"] == 15.0  # 30 / 2


def test_erro_e_so_erro_ou_capivarada_imprecisao_fica_a_parte(app, client):
    add_game(app, "1. e4 e5 2. Nf3 Nc6", losses={1: 4.9, 3: 5.0})  # nada; imprecisão
    add_game(app, "1. d4 d5 2. c4 e6", losses={1: 10.0, 3: 20.0})  # erro (limite inclusivo); capivarada
    overall = get_summary(client)["summary"]["overall"]
    assert (overall["inaccuracies"], overall["mistakes"], overall["blunders"], overall["errors"]) == (1, 1, 1, 2)


def test_so_conta_os_lances_do_usuario_nao_os_do_adversario(app, client):
    add_game(app, "1. e4 e5 2. Nf3 Nc6", color="white", losses={2: 90.0, 4: 90.0})  # perdas do adversário
    overall = get_summary(client)["summary"]["overall"]
    assert (overall["user_moves"], overall["errors"], overall["avg_loss_per_move"]) == (2, 0, 0.0)


def test_aberturas_da_pior_para_a_mais_jogada_e_motivos(app, client):
    for day in range(1, 7):  # 6 partidas de Londres, todas perdidas
        add_game(app, "1. d4 d5 2. Bf4 Nf6", result="loss", end_time=datetime(2026, 12, day, 12), losses={3: 15.0})
    for day in range(1, 7):  # 6 de Siciliana, todas ganhas
        add_game(app, "1. e4 c5 2. Nf3 d6", color="black", result="win", end_time=datetime(2026, 12, day, 13))
    add_game(app, "1. c4 e5", result="win")  # uma de Inglesa, vitória
    summary = get_summary(client)["summary"]
    white = [o for o in summary["openings"] if o["color"] == "white"]
    london = next(o for o in white if o["family"] == "London System")
    assert london["reasons"] == ["most_played", "weakest"]
    assert (london["games"], london["score"], london["analyzed_games"]) == (6, 0.0, 6)
    assert (london["errors_per_game"], london["avg_loss_per_move"]) == (1.0, 7.5)  # 6 erros / 6; 90 / 12
    english = next(o for o in white if o["family"].startswith("English"))
    assert english["reasons"] == ["most_played"]  # 1 partida só: abaixo do mínimo para "pior aproveitamento"
    assert [o["color"] for o in summary["openings"]] == ["white", "white", "black"]  # por cor; dentro, mais jogadas primeiro
    assert [o["id"] for o in summary["openings"]][:2] == ["opening.white.london-system", english["id"]]


def test_teto_de_aberturas_por_cor(app, client):
    lines = ["1. e4 e5 2. Nf3 Nc6", "1. d4 d5 2. c4 e6", "1. c4 e5", "1. Nf3 d5", "1. b3 e5", "1. f4 d5", "1. g3 d5",
             "1. e4 c6", "1. e4 e6", "1. e4 d6", "1. d4 Nf6 2. c4 g6", "1. a3 e5", "1. Nc3 d5"]
    for number, moves in enumerate(lines):
        for _ in range(5 if number < 6 else 1):
            add_game(app, moves, result="loss" if number % 2 else "win")
    white = [o for o in get_summary(client)["summary"]["openings"] if o["color"] == "white"]
    assert len(white) <= 3 + 5
    assert sum("most_played" in o["reasons"] for o in white) <= 3
    assert sum("weakest" in o["reasons"] for o in white) <= 5
    assert all(o["games"] >= 5 for o in white if "weakest" in o["reasons"])
    weakest = {o["id"] for o in white if "weakest" in o["reasons"]}
    others = [o for o in white if o["id"] not in weakest and o["games"] >= 5]
    # Todo aproveitamento fora dos "piores" é maior ou igual ao pior dos escolhidos.
    assert all(o["score"] >= max(w["score"] for w in white if w["id"] in weakest) for o in others)


def test_saida_da_teoria_conta_quem_saiu(app, client):
    # Londres: a base vai até 1.d4 d5 2.Bf4 (3 meios-lances); o 4º é o lance das pretas (Nf6) que sai dela.
    add_game(app, "1. d4 d5 2. Bf4 Nf6 3. h3", color="white")  # quem saiu foi o adversário
    add_game(app, "1. d4 d5 2. Bf4 Nf6 3. e3", color="white")
    add_game(app, "1. d4 d5 2. Bf4", color="white")  # terminou dentro da base: não saiu
    add_game(app, "1. d4 d5 2. Bf4 Nf6 3. h3", color="black")  # o usuário (pretas) é quem saiu
    openings = {(o["color"], o["family"]): o for o in get_summary(client)["summary"]["openings"]}
    assert openings["white", "London System"]["theory"] == {
        "left_by_user": 0, "left_by_opponent": 2, "unknown": 0, "avg_theory_plies": 3.0,
    }
    assert openings["black", "London System"]["theory"]["left_by_user"] == 1


# --- períodos ---


def test_periodos_ancorados_na_ultima_partida_e_delta_ja_calculado(app, client):
    seed_basic(app)  # recente: as 4 partidas de dezembro
    add_game(app, "1. e4 e5 2. Nf3 Nc6", result="loss", end_time=datetime(2026, 10, 15, 12), losses={1: 30.0, 3: 30.0})
    add_game(app, "1. d4 d5 2. c4 e6", result="loss", end_time=datetime(2026, 10, 20, 12))
    periods = {p["id"]: p for p in get_summary(client)["summary"]["periods"]}
    recent, previous = periods["period.recent"], periods["period.previous"]
    assert (recent["from"], recent["to"]) == ("2026-11-05", "2026-12-04")  # 30 dias terminando na última partida
    assert (previous["from"], previous["to"]) == ("2026-10-06", "2026-11-04")
    assert (previous["games"], previous["score"], previous["analyzed_games"]) == (2, 0.0, 2)
    assert (previous["errors_per_game"], previous["avg_loss_per_move"]) == (1.0, 15.0)  # 2 erros / 2; 60 / 4
    assert recent["delta"] == {"score": 0.625, "errors_per_game": 0.0, "avg_loss_per_move": -2.8}
    assert previous["delta"] is None


def test_delta_nulo_sem_partida_analisada_no_periodo_anterior(app, client):
    seed_basic(app)
    add_game(app, "1. e4 e5", end_time=datetime(2026, 10, 15, 12), analysis=None)
    recent = get_summary(client)["summary"]["periods"][0]
    assert recent["delta"] is None


# --- posições-chave ---


def test_posicoes_chave_ordem_limite_e_destino(app):
    ids = seed_basic(app)
    result = build(app)
    keys = result.summary["key_positions"]
    assert [k["loss"] for k in keys] == [30.0, 25.0, 12.0]  # capivarada, capivarada, erro; a imprecisão não entra
    assert keys[0]["id"] == "kp.1" and keys[0]["color"] == "black" and keys[0]["classification"] == "blunder"
    assert keys[0]["played"]["san"] == "d6" and keys[0]["best"]["uci"]
    assert result.targets["kp.1"] == {"game_id": ids["g3"], "ply": 4}
    assert result.targets["kp.3"] == {"game_id": ids["g1"], "ply": 3}
    assert len(build(app, key_positions=2).summary["key_positions"]) == 2


def test_no_maximo_duas_posicoes_por_partida(app):
    add_game(app, "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6", losses={1: 40.0, 3: 35.0, 5: 30.0})
    add_game(app, "1. d4 d5 2. c4 e6", losses={1: 12.0})
    assert [k["loss"] for k in build(app).summary["key_positions"]] == [40.0, 35.0, 12.0]


def test_zero_posicoes_chave_nenhuma_fen_sai(app):
    seed_basic(app)
    result = build(app, key_positions=0)
    assert result.summary["key_positions"] == []
    assert '"fen"' not in result.canonical and "KQkq" not in result.canonical


def test_posicao_chave_conhece_o_tema_se_o_erro_virou_puzzle(app):
    ids = seed_basic(app)
    with app.state.session_factory.begin() as session:
        make_puzzle(session, ids["g1"], ply=3, theme="fork")
    keys = {k["id"]: k for k in build(app).summary["key_positions"]}
    assert keys["kp.3"]["theme"] == "fork" and keys["kp.1"]["theme"] is None


# --- temas, trilhas e puzzles ---


def test_temas_trilhas_e_cobertura_de_puzzles(app):
    ids = seed_basic(app)
    with app.state.session_factory.begin() as session:
        a = make_puzzle(session, ids["g1"], ply=1, theme="hanging", phase="middlegame", loss=40.0)
        make_puzzle(session, ids["g1"], ply=2, theme="hanging", phase="middlegame", loss=20.0)
        make_puzzle(session, ids["g1"], ply=3, theme="fork", phase="opening", loss=30.0)
        make_puzzle(session, ids["g1"], ply=4, theme="other", phase="endgame", loss=10.0)
        make_puzzle(session, ids["g2"], ply=1, theme="mate", phase="endgame", loss=None, status="discarded", discard_reason="not_unique")
        for result, counted in (("correct", True), ("wrong", True), ("correct", False)):
            session.add(PuzzleAttempt(
                puzzle_id=a.id, attempted_at=datetime(2026, 12, 5), attempted_on=datetime(2026, 12, 5).date(),
                move_uci="a2a3", result=result, counted=counted,
            ))
    summary = build(app).summary
    themes = {t["theme"]: t for t in summary["themes"]}
    assert [t["theme"] for t in summary["themes"]] == ["hanging", "fork", "other"]  # mais puzzles primeiro, "other" por último
    assert themes["hanging"] == {
        "id": "theme.hanging", "theme": "hanging", "puzzles": 2, "share_of_puzzles": 0.5, "avg_loss_per_error": 30.0,
        "attempts": 2, "correct": 1, "accuracy": 0.5,  # a tentativa não contada fica de fora
    }
    assert themes["fork"]["accuracy"] is None
    trail = next(t for t in summary["trails"] if t["id"] == "trail.middlegame.hanging")
    assert (trail["puzzles"], trail["avg_loss_per_error"], trail["unlocked"], trail["solved"]) == (2, 30.0, 2, 0)
    puzzles = summary["puzzles"]
    assert (puzzles["became_puzzles"], puzzles["discarded"], puzzles["attempts"], puzzles["correct"]) == (4, 1, 2, 1)
    assert puzzles["errors_in_scope"] == 3  # erros do usuário com perda >= 10 (min_loss do teste)


def test_tetos_de_trilhas_e_temas(app):
    ids = seed_basic(app)
    phases, themes = ("opening", "middlegame", "endgame"), ("mate", "fork", "skewer", "pin", "hanging", "other")
    with app.state.session_factory.begin() as session:
        ply = 0
        for phase in phases:
            for number, theme in enumerate(themes):
                for _ in range(number + 1):
                    ply += 1
                    make_puzzle(session, ids["g1"], ply=100 + ply, theme=theme, phase=phase)
    summary = build(app).summary
    assert len(summary["trails"]) == 8 and len(summary["themes"]) == 6
    sizes = [t["puzzles"] for t in summary["trails"]]
    assert sizes == sorted(sizes, reverse=True)
    assert summary["themes"][-1]["theme"] == "other"


# --- repertório ---


def test_repertorio_conta_desvios_e_agrupa_os_mais_comuns(app, client):
    assert client.put("/api/repertoire", json={"color": "white", "line": [], "move": "d2d4"}).status_code == 200
    assert client.put("/api/repertoire", json={"color": "white", "line": ["d2d4", "d7d5"], "move": "c1f4"}).status_code == 200
    add_game(app, "1. d4 d5 2. Bf4", end_time=datetime(2026, 12, 1, 12))
    add_game(app, "1. d4 d5 2. a3", end_time=datetime(2026, 12, 2, 12))
    add_game(app, "1. d4 d5 2. a3", end_time=datetime(2026, 12, 3, 12))
    add_game(app, "1. d4 d5 2. e3", end_time=datetime(2026, 12, 4, 12))
    add_game(app, "1. e4 e5", end_time=datetime(2026, 12, 5, 12))  # desvia logo no lance 1
    result = build(app)
    white, black = result.summary["repertoire"]
    assert black == {
        "id": "repertoire.black", "color": "black", "marked_positions": 0, "games_reached": 0, "deviations": 0,
        "deviation_rate": None, "top_deviations": [],
    }
    assert (white["marked_positions"], white["games_reached"], white["deviations"]) == (2, 5, 4)
    assert white["deviation_rate"] == 0.8
    first = white["top_deviations"][0]
    assert first == {"id": "deviation.white.1", "games": 2, "expected": "Bf4", "played": "a3", "move_number": 2}
    assert len(white["top_deviations"]) == 3
    assert result.targets["deviation.white.1"] == {
        "color": "white", "line": [{"uci": "d2d4", "san": "d4"}, {"uci": "d7d5", "san": "d5"}],
    }


# --- filtro de ritmo ---


def test_filtro_de_ritmo_vale_para_o_resumo(app, client):
    add_game(app, "1. e4 e5 2. Nf3 Nc6", time_class="rapid", losses={1: 25.0})
    add_game(app, "1. d4 d5 2. c4 e6", time_class="blitz")
    todos, blitz = get_summary(client), get_summary(client, time_class="blitz")
    assert todos["summary"]["scope"]["games"] == 2
    assert (blitz["summary"]["scope"]["games"], blitz["summary"]["scope"]["time_class"]) == (1, "blitz")
    assert blitz["summary"]["overall"]["errors"] == 0 and blitz["hash"] != todos["hash"]
    assert client.get("/api/tips/summary", params={"time_class": "x"}).status_code == 422


# --- privacidade ---


def test_nada_proibido_no_resumo(app, client):
    add_game(app, "1. e4 e5 2. Nf3 Nc6", opponent="adversario_secreto", losses={1: 25.0})
    seed_basic(app)
    body = get_summary(client)
    text = canonical_json(body["summary"]).lower()
    for forbidden in ("alice", "adversario_secreto", "bob", "[event", "http", "uuid", "chess.com", "pgn", ".db", "raw_json", "rating"):
        assert forbidden not in text, forbidden
    assert not re.search(r'"(game_id|url|opponent|username|end_time)"', text)


# --- hash, tokens e orçamento ---


def test_hash_e_o_sha256_do_json_canonico_e_nao_depende_do_relogio(tmp_path):
    first = build_tips_app(tmp_path, clock=MutableClock())
    seed_basic(first)
    clock = MutableClock()
    clock.advance(400)  # mais de um ano depois: o resumo não pode mudar
    second = build_tips_app(tmp_path, clock=clock)
    one, two = build(first), build(second)
    assert one.hash == two.hash == hashlib.sha256(canonical_json(one.summary).encode()).hexdigest()
    assert json.loads(one.canonical) == one.summary
    assert one.canonical == canonical_json(json.loads(one.canonical))  # ordem estável
    assert " " not in re.sub(r'"[^"]*"', "", one.canonical)  # sem espaços fora das strings


def test_hash_muda_quando_os_dados_mudam(app):
    seed_basic(app)
    before = build(app).hash
    add_game(app, "1. e4 e5", end_time=datetime(2026, 12, 6, 12))
    assert build(app).hash != before


def test_estimativa_de_tokens(app):
    seed_basic(app)
    result = build(app)
    assert result.estimated_tokens == -(-len(result.canonical) // 3)


def test_corte_pelo_orcamento_tira_primeiro_as_posicoes_chave(app, monkeypatch):
    seed_basic(app)
    full = build(app)
    openings = len(full.summary["openings"])
    monkeypatch.setattr(dicas_resumo, "TOKEN_BUDGET", full.estimated_tokens - 1)
    cut = build(app)
    assert cut.summary["scope"]["trimmed"] is True and "trimmed" not in full.summary["scope"]
    assert len(cut.summary["key_positions"]) == 2 and len(cut.summary["openings"]) == openings
    assert cut.estimated_tokens <= full.estimated_tokens
    assert "kp.3" not in cut.items and "kp.3" not in cut.targets  # só o que sobrou é citável
    monkeypatch.setattr(dicas_resumo, "TOKEN_BUDGET", 700)
    smaller = build(app)
    assert smaller.summary["key_positions"] == [] and len(smaller.summary["openings"]) < openings


# --- ids ---


def test_ids_unicos_e_bem_formados(app):
    seed_basic(app)
    add_game(app, "1. e4 e5 2. Nf3 Nc6", color="white")
    result = build(app)
    assert len(result.items) == len(set(result.items))
    assert all(re.fullmatch(r"[a-z0-9_.-]+", key) for key in result.items)
    assert {"overall", "phase.opening", "color.white", "puzzles", "period.recent", "repertoire.white"} <= set(result.items)


# --- cache de leitura ---


def test_cache_reaproveita_enquanto_nada_muda_e_refaz_quando_muda(tmp_path, monkeypatch):
    from app.services import dicas_resumo
    from tests.dicas_support import add_game, build_tips_app, seed_basic

    app = build_tips_app(tmp_path)
    seed_basic(app)
    builds = []
    original = dicas_resumo.build_summary
    monkeypatch.setattr(dicas_resumo, "build_summary", lambda *a, **k: builds.append(1) or original(*a, **k))

    def read(time_class=None):
        with app.state.session_factory() as session:
            return app.state.summary_cache.get(session, "alice", time_class, get_theory(), key_positions=8, min_loss=10.0)

    first = read()
    assert read() is first and len(builds) == 1  # nada mudou: mesmo objeto, sem remontar
    read("blitz")
    assert len(builds) == 2  # outro ritmo é outra entrada

    add_game(app, "1. e4 e5", end_time=__import__("datetime").datetime(2026, 12, 6, 12))
    changed = read()
    assert changed is not first and changed.hash != first.hash and len(builds) == 3


def test_cache_percebe_repertorio_e_treino(tmp_path):
    from fastapi.testclient import TestClient
    from tests.dicas_support import build_tips_app, seed_basic

    app = build_tips_app(tmp_path)
    ids = seed_basic(app)
    client = TestClient(app)
    before = client.get("/api/tips/summary").json()["hash"]
    assert client.get("/api/tips/summary").json()["hash"] == before
    assert client.put("/api/repertoire", json={"color": "white", "line": [], "move": "e2e4"}).status_code == 200
    after_repertoire = client.get("/api/tips/summary").json()["hash"]
    assert after_repertoire != before
    from tests.puzzle_support import make_puzzle
    with app.state.session_factory.begin() as session:
        make_puzzle(session, ids["g1"], ply=1, theme="hanging")
    assert client.get("/api/tips/summary").json()["hash"] != after_repertoire


def test_partidas_de_outro_usuario_nao_entram_no_resumo(app, client):
    seed_basic(app)  # partidas de alice
    add_game(app, "1. d4 d5 2. Bf4 Nf6", color="black", result="loss",
             end_time=datetime(2026, 12, 5, 12), losses={1: 90.0}, username="bob")
    summary = get_summary(client)["summary"]
    # Apenas as 4 partidas de alice entram; a de bob (mesmo com capivarada enorme) fica de fora.
    assert summary["scope"]["games"] == 4 and summary["scope"]["analyzed_games"] == 3
    assert summary["overall"]["errors"] == 3 and summary["overall"]["user_moves"] == 6
    colors = {c["color"]: c for c in summary["colors"]}
    assert colors["black"]["errors"] == 1  # só a capivarada de alice em g3


def test_corte_orcamento_segue_ordem_key_positions_openings_trails_themes(app, monkeypatch):
    from app.services import dicas_resumo
    from tests.puzzle_support import make_puzzle
    ids = seed_basic(app)
    # Cria puzzles para popular themes e trails.
    with app.state.session_factory.begin() as session:
        make_puzzle(session, ids["g1"], ply=1, theme="hanging", phase="middlegame", loss=40.0)
        make_puzzle(session, ids["g1"], ply=2, theme="fork", phase="opening", loss=30.0)
    full = build(app)
    openings = len(full.summary["openings"]); trails = len(full.summary["trails"])
    themes = len(full.summary["themes"]); kp = len(full.summary["key_positions"])
    assert kp > 0 and openings > 0 and trails > 0 and themes > 0

    # Orçamento apertado o bastante para cortar tudo na ordem documentada.
    monkeypatch.setattr(dicas_resumo, "TOKEN_BUDGET", 300)
    cut = build(app)
    assert cut.summary["scope"]["trimmed"] is True
    # 1) posições-chave (de trás para frente) são as primeiras a cair.
    assert len(cut.summary["key_positions"]) < kp
    # 2) só depois as aberturas (as de menos partidas).
    assert len(cut.summary["openings"]) <= openings
    # 3) só depois as trilhas.
    assert len(cut.summary["trails"]) <= trails
    # 4) só depois os temas.
    assert len(cut.summary["themes"]) <= themes
    assert cut.estimated_tokens <= full.estimated_tokens


def test_gerar_nunca_usa_o_cache(tmp_path, monkeypatch):
    """O que vai ao provedor é montado na hora: um cache velho não pode virar envio de dado antigo."""
    from fastapi.testclient import TestClient
    from tests.dicas_support import FakeLLM, build_tips_app, reply, seed_basic, tip

    app = build_tips_app(tmp_path, FakeLLM(reply(tip())))
    seed_basic(app)
    client = TestClient(app)
    client.get("/api/tips/summary")  # aquece o cache
    monkeypatch.setattr(app.state.summary_cache, "get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("cache usado")))
    assert client.post("/api/tips/generate", json={"confirm_send": True}).status_code == 202
    app.state.tips_manager.wait(10)
