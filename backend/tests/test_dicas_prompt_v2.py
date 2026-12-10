"""Etapa 6, prompt v2: o arquivo certo é o carregado, o texto cobre o glossário e as regras, e o validador não afrouxou.

O prompt é texto: o modelo pode ignorá-lo. O que se garante aqui é (1) qual arquivo vai ao provedor, (2) que cada campo que o
prompt cita existe no resumo (um glossário que descreve campo inexistente confunde o modelo), (3) que uma resposta que segue as
regras da v2 passa no validador e (4) que o validador, que é a defesa de verdade, segue descartando.
"""

import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.db.models import Tip
from app.services import dicas
from app.services.dicas_validacao import validate_response
from tests.dicas_support import FakeLLM, build_tips_app, reply, seed_basic, tip

PROMPTS = Path(dicas.__file__).resolve().parents[1] / "prompts"
FIXTURES = Path(__file__).parent / "fixtures"
SERVICES = Path(dicas.__file__).resolve().parent


# --- qual arquivo é o prompt atual ---


def test_o_arquivo_carregado_e_o_da_versao_atual():
    assert dicas.PROMPT_VERSION == 2
    assert dicas.PROMPT_FILE == PROMPTS / "dicas_v2.md"
    text = dicas.PROMPT_FILE.read_text(encoding="utf-8")
    assert dicas.system_prompt(5) == text.replace("{max_tips}", "5").strip()
    assert "no máximo 5 dicas" in dicas.system_prompt(5) and "{max_tips}" not in dicas.system_prompt(5)


def test_a_v1_continua_no_repositorio_para_o_historico():
    old = (PROMPTS / "dicas_v1.md").read_text(encoding="utf-8")
    assert old.strip() and old != dicas.PROMPT_FILE.read_text(encoding="utf-8")
    assert "Regras:" in old  # o texto da v1 não foi tocado


def test_prompt_endpoint_e_status_dizem_a_versao_e_o_texto_da_v2(tmp_path):
    app = build_tips_app(tmp_path, FakeLLM())
    seed_basic(app)
    client = TestClient(app)
    prompt = client.get("/api/tips/summary").json()["prompt"]
    assert prompt["version"] == 2 and prompt["system"] == dicas.system_prompt(prompt["max_tips"])
    assert client.get("/api/tips/status").json()["prompt_version"] == 2


# --- o conteúdo pedido ---

PROMPT = dicas.PROMPT_FILE.read_text(encoding="utf-8")


@pytest.mark.parametrize("term", [
    "puzzles", "trilha", "peça pendurada", "garfo", "raio-x", "cravada", "mate", "outros",
    "abertura", "meio-jogo", "final", "chance de vitória", "imprecisão", "erro grave", "family",
])
def test_glossario_tem_o_vocabulario_do_app(term):
    assert term in PROMPT, term


def test_prompt_proibe_o_vocabulario_errado_e_define_o_tema_mate():
    # os termos errados só aparecem para serem proibidos
    for wrong in ("quebra-cabeças", "peça pendente"):
        assert re.search(rf'nunca[^.]*{wrong}', PROMPT), wrong
    assert "NÃO quer dizer que o jogador levou mate" in PROMPT
    assert "ameaça de\n    mate" in PROMPT or "ameaça de mate" in PROMPT  # a definição cobre as duas formas do tema


def test_prompt_pede_diversidade_fonte_e_acao_coerentes():
    assert "No máximo UMA dica" in PROMPT and "pelo menos 3 áreas" in PROMPT
    assert "Não repita a fonte principal" in PROMPT
    assert "MESMA fase, tema, abertura, cor ou\n  posição da fonte principal" in PROMPT or "MESMA fase" in PROMPT
    assert "Dê uma ação sempre que existir um alvo" in PROMPT
    assert 'Se os dados não sustentarem nenhuma dica útil, devolva {"tips": []}' in PROMPT
    assert "Use SOMENTE números que estão no resumo" in PROMPT


def test_prompt_manda_copiar_o_nome_da_abertura_do_campo_family():
    assert 'campo "family" do resumo EXATAMENTE' in PROMPT


# --- o que o prompt cita existe no resumo ---

GLOSSARY = PROMPT.split("## O que cada parte do resumo quer dizer")[1].split("## Vocabulário")[0]


def summary_keys(node, found=None):
    found = set() if found is None else found
    if isinstance(node, dict):
        for key, value in node.items():
            found.add(key)
            summary_keys(value, found)
    elif isinstance(node, list):
        for value in node:
            summary_keys(value, found)
    return found


def test_todo_campo_citado_no_glossario_existe_no_resumo(tmp_path):
    app = build_tips_app(tmp_path, FakeLLM())
    seed_basic(app)
    summary = TestClient(app).get("/api/tips/summary").json()["summary"]
    keys = summary_keys(summary)
    builder = (SERVICES / "dicas_resumo.py").read_text(encoding="utf-8")  # campos que só existem com dados raros (desvios, teoria)
    ids = set(items_of(summary))  # "period.recent" é um id, não um campo
    cited = {part for token in re.findall(r'"([a-z_.]+)"', GLOSSARY) if token not in ids for part in token.split(".")}
    assert {"share_of_errors", "avg_loss_per_move", "marked_positions", "delta", "key_positions"} <= cited  # a extração achou o glossário
    missing = {name for name in cited if name not in keys and f'"{name}"' not in builder}
    # "most_played" e "weakest" são valores de "reasons": aparecem no código do construtor
    assert missing == set(), missing


def test_ids_citados_nas_regras_de_acao_tem_prefixo_aceito_pelo_validador():
    from app.services.dicas_validacao import ACTION_REFS

    for kind, prefixes in ACTION_REFS.items():
        assert kind in PROMPT and all(prefix in PROMPT for prefix in prefixes), kind


# --- a resposta que segue as regras da v2 passa; a que as quebra é descartada pelo validador de sempre ---

SUMMARY = {
    "overall": {"id": "overall", "errors": 3551, "errors_per_game": 4.14, "score": 0.4977, "games": 857},
    "phases": [{"id": "phase.middlegame", "phase": "middlegame", "share_of_errors": 0.4137, "avg_loss_per_move": 6.6}],
    "colors": [{"id": "color.white", "color": "white", "games": 419, "score": 0.5036}],
    "themes": [{"id": "theme.hanging", "theme": "hanging", "puzzles": 193}],
    "trails": [{"id": "trail.middlegame.hanging", "phase": "middlegame", "theme": "hanging", "avg_loss_per_error": 42.6}],
    "openings": [{"id": "opening.white.queen-s-gambit-accepted", "color": "white", "family": "Queen's Gambit Accepted",
                  "reasons": ["most_played", "weakest"], "games": 40, "score": 0.3875}],
    "repertoire": [{"id": "repertoire.white", "marked_positions": 3, "top_deviations": [
        {"id": "deviation.white.1", "games": 9, "expected": "Bf4", "played": "a3", "move_number": 2}]}],
    "periods": [{"id": "period.recent", "delta": {"score": 0.0344, "errors_per_game": -0.85, "avg_loss_per_move": -1.2}},
                {"id": "period.previous", "delta": None}],
    "key_positions": [{"id": "kp.1", "color": "black", "phase": "endgame", "move_number": 49, "theme": "mate",
                       "played": {"san": "f6", "uci": "f7f6"}, "best": {"san": "Qc2+", "uci": "c3c2"},
                       "win_chance_before": 100.0, "win_chance_after": 0.0}],
}


def items_of(node, found=None):
    found = {} if found is None else found
    if isinstance(node, dict):
        if "id" in node:
            found[node["id"]] = node
        for value in node.values():
            items_of(value, found)
    elif isinstance(node, list):
        for value in node:
            items_of(value, found)
    return found


ITEMS = items_of(SUMMARY)
AREAS = {
    "opening.": "aberturas", "phase.": "fases", "theme.": "temas", "trail.": "temas", "deviation.": "repertório",
    "repertoire.": "repertório", "period.": "evolução", "color.": "cores", "kp.": "posições", "overall": "geral",
}


def area_of(source_id: str) -> str:
    return next(name for prefix, name in AREAS.items() if source_id.startswith(prefix))


def action_matches_source(tip: dict) -> bool:
    """A regra "ação da mesma fase/tema/abertura/posição da fonte principal" (a primeira de `source_keys`)."""
    main, action = tip["source_keys"][0], tip["action"]
    if action is None:
        return True
    kind, ref = action["type"], action["ref"]
    item, target = ITEMS[main], ITEMS[ref]
    if main.startswith(("opening.", "deviation.")):
        return kind == "open_opening" and ref == main
    if main.startswith("trail."):
        return kind == "open_trail" and ref == main
    if main.startswith("phase."):
        return kind == "open_trail" and target.get("phase") == item["phase"]
    if main.startswith("theme."):
        return kind == "open_trail" and target.get("theme") == item["theme"]
    if main.startswith("kp."):
        if kind == "open_position":
            return ref == main
        return kind == "open_trail" and (target.get("phase"), target.get("theme")) == (item["phase"], item["theme"])
    return False


def example() -> list[dict]:
    return json.loads((FIXTURES / "dicas_resposta_v2.json").read_text(encoding="utf-8"))["tips"]


def run(text):
    return validate_response(text, SUMMARY, set(ITEMS), 5)


def test_resposta_de_exemplo_da_v2_passa_inteira_no_validador():
    approved, discarded = run((FIXTURES / "dicas_resposta_v2.json").read_text(encoding="utf-8"))
    assert discarded == [] and len(approved) == 5
    assert [t.priority for t in approved] == ["high", "high", "medium", "low", "low"]  # ordenadas por prioridade


def test_exemplo_cumpre_as_regras_de_diversidade_e_coerencia():
    tips = example()
    assert len({t["source_keys"][0] for t in tips}) == len(tips)  # nenhuma fonte principal repetida
    assert len({area_of(t["source_keys"][0]) for t in tips}) >= 3
    generic_training = [t for t in tips if t["action"] and t["action"]["type"] == "open_trail" and t["source_keys"][0].startswith(("trail.", "theme.", "phase."))]
    assert len(generic_training) <= 1
    assert all(action_matches_source(t) for t in tips)
    assert all(len(t["source_keys"]) <= 3 and 0 < len(t["title"]) <= 80 and len(t["explanation"]) <= 600 for t in tips)


def test_a_regra_de_coerencia_pega_o_erro_que_o_usuario_viu():
    """kp.1 é um final com tema mate; a ação levava à trilha de MEIO-JOGO. Isso tem de ser incoerente."""
    summary = {**SUMMARY}
    ITEMS["trail.middlegame.mate"] = {"id": "trail.middlegame.mate", "phase": "middlegame", "theme": "mate"}
    ITEMS["trail.endgame.mate"] = {"id": "trail.endgame.mate", "phase": "endgame", "theme": "mate"}
    try:
        bad = {"source_keys": ["kp.1"], "action": {"type": "open_trail", "ref": "trail.middlegame.mate"}}
        good_trail = {"source_keys": ["kp.1"], "action": {"type": "open_trail", "ref": "trail.endgame.mate"}}
        good_position = {"source_keys": ["kp.1"], "action": {"type": "open_position", "ref": "kp.1"}}
        assert not action_matches_source(bad) and action_matches_source(good_trail) and action_matches_source(good_position)
        wrong_opening = {"source_keys": ["opening.white.queen-s-gambit-accepted"], "action": {"type": "open_trail", "ref": "theme.hanging"}}
        assert not action_matches_source(wrong_opening)
    finally:
        ITEMS.pop("trail.middlegame.mate"), ITEMS.pop("trail.endgame.mate")
    assert summary == SUMMARY


def with_change(index: int, **fields) -> str:
    tips = example()
    tips[index].update(fields)
    return json.dumps({"tips": tips}, ensure_ascii=False)


@pytest.mark.parametrize("index,change,reason", [
    (0, {"explanation": "Com as brancas você jogou 87 partidas e foi mal."}, "number_not_in_summary"),
    (0, {"source_keys": ["opening.white.inventada"]}, "unknown_source"),
    (1, {"action": {"type": "open_trail", "ref": "trail.middlegame.inventada"}}, "unknown_action"),
    (1, {"action": {"type": "open_opening", "ref": "trail.middlegame.hanging"}}, "unknown_action"),
    (2, {"explanation": "Você devia ter jogado Qh5# naquela hora."}, "move_not_in_summary"),
    (3, {"title": ""}, "malformed"),
    (4, {"source_keys": ["a", "b", "c", "d"]}, "malformed"),
    (0, {"explanation": "x" * 601}, "malformed"),
])
def test_validador_continua_descartando_o_que_a_v2_nao_permite(index, change, reason):
    approved, discarded = run(with_change(index, **change))
    assert [d.reason for d in discarded] == [reason] and len(approved) == 4  # só a dica quebrada cai


def test_validador_nao_aceita_fen_nem_lance_inventado_mesmo_com_a_v2():
    fen = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
    approved, discarded = run(with_change(2, explanation=f"Veja a posição {fen} com calma."))
    assert [d.reason for d in discarded] == ["move_not_in_summary"] and len(approved) == 4


# --- versão do prompt nova = lote novo; o lote antigo fica como está ---


def batches(client) -> list[dict]:
    return client.get("/api/tips/batches").json()["batches"]


def test_lote_de_outra_versao_do_prompt_nao_e_reaproveitado_e_o_antigo_fica(tmp_path):
    llm = FakeLLM(reply(tip(title="Dica nova")))
    app = build_tips_app(tmp_path, llm)
    seed_basic(app)
    client = TestClient(app)
    started = client.post("/api/tips/generate", json={"confirm_send": True})
    app.state.tips_manager.wait(10)
    assert started.status_code == 202 and batches(client)[0]["prompt_version"] == 2

    with app.state.session_factory.begin() as session:  # o lote que o usuário já tinha: nasceu com a v1, mesmo resumo e modelo
        session.execute(update(Tip).values(prompt_version=1))
    old = client.get("/api/tips", params={"batch": 1}).json()
    assert old["batch"]["prompt_version"] == 1

    again = client.post("/api/tips/generate", json={"confirm_send": True})
    app.state.tips_manager.wait(10)
    assert again.status_code == 202 and again.json()["reused"] is False and len(llm.calls) == 2  # chamou o provedor de novo
    assert [(b["id"], b["prompt_version"]) for b in batches(client)] == [(2, 2), (1, 1)]  # o novo é v2; o antigo segue, v1
    assert client.get("/api/tips", params={"batch": 1}).json()["tips"] == old["tips"]  # nada foi apagado nem mudado
    assert client.get("/api/tips").json()["batch"]["prompt_version"] == 2  # o padrão é o lote mais novo

    third = client.post("/api/tips/generate", json={"confirm_send": True})  # mesma versão agora: reaproveita
    assert third.status_code == 200 and third.json()["reused"] is True and len(llm.calls) == 2
