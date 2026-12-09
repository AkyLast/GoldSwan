"""Etapa 6: anti-alucinação. Cada regra de descarte, a nova tentativa e o contrato do formato."""

import json
from pathlib import Path

import pytest

from app.services import dicas
from app.services.dicas_validacao import (
    ACTION_REFS,
    InvalidResponse,
    check_text,
    extract_json,
    summary_moves,
    summary_numbers,
    validate_response,
)
from tests.dicas_support import reply, tip

FIXTURES = Path(__file__).parent / "fixtures"

SUMMARY = {
    "overall": {"id": "overall", "errors": 330, "errors_per_game": 3.3, "score": 0.515, "games": 3200},
    "phases": [{"id": "phase.middlegame", "phase": "middlegame", "share_of_errors": 0.5606, "avg_loss_per_move": 5.4}],
    "themes": [{"id": "theme.hanging", "theme": "hanging", "puzzles": 22}],
    "trails": [{"id": "trail.middlegame.hanging", "phase": "middlegame", "theme": "hanging", "avg_loss_per_error": 27.4}],
    "openings": [{"id": "opening.white.london-system", "family": "London System", "score": 0.5714}],
    "repertoire": [{"id": "repertoire.white", "top_deviations": [
        {"id": "deviation.white.1", "games": 9, "expected": "Bf4", "played": "a3", "move_number": 2}]}],
    "periods": [{"id": "period.recent", "delta": {"score": 0.0344}}],
    "key_positions": [{"id": "kp.1", "move_number": 3, "played": {"san": "Nf6", "uci": "g8f6"},
                       "best": {"san": "g6", "uci": "g7g6"}, "fen": "r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3"}],
}


def collect_ids(node, found=None):
    found = set() if found is None else found
    if isinstance(node, dict):
        if "id" in node:
            found.add(node["id"])
        for value in node.values():
            collect_ids(value, found)
    elif isinstance(node, list):
        for value in node:
            collect_ids(value, found)
    return found


IDS = collect_ids(SUMMARY)


def run(text, max_tips=5):
    return validate_response(text, SUMMARY, IDS, max_tips)


def reasons(*tips, max_tips=5):
    approved, discarded = run(reply(*tips), max_tips)
    return [d.reason for d in discarded], approved


# --- contrato do formato ---


def test_resposta_de_exemplo_do_contrato_passa_inteira():
    text = (FIXTURES / "dicas_resposta_v1.json").read_text(encoding="utf-8")
    approved, discarded = run(text)
    assert discarded == [] and [t.priority for t in approved] == ["high", "medium", "low", "low"]
    assert approved[0].action == {"type": "open_trail", "ref": "trail.middlegame.hanging"}
    assert approved[3].action is None


def test_prompt_e_validador_falam_o_mesmo_formato():
    prompt = dicas.system_prompt(5)
    assert dicas.PROMPT_FILE.name == f"dicas_v{dicas.PROMPT_VERSION}.md" and "{max_tips}" not in prompt
    assert "no máximo 5 dicas" in prompt
    for field in ("tips", "title", "explanation", "priority", "source_keys", "action", "type", "ref", "high|medium|low"):
        assert f'"{field}"' in prompt or field in prompt, field
    for kind, prefixes in ACTION_REFS.items():
        assert kind in prompt
        assert all(prefix in prompt for prefix in prefixes), kind
    assert "{max_tips}" in dicas.PROMPT_FILE.read_text(encoding="utf-8")


# --- extração do JSON ---


@pytest.mark.parametrize("text", [
    '```json\n{"tips": []}\n```', 'Claro! Aqui está:\n{"tips": []}\nEspero ter ajudado.', '{"tips": []}',
])
def test_json_tolera_cercas_e_conversa(text):
    assert extract_json(text) == {"tips": []}


@pytest.mark.parametrize("text", ["", "sem json", '{"tips": ', '{"outra": []}', '{"tips": "x"}', "[1, 2]", '{"tips": {}}'])
def test_json_invalido(text):
    with pytest.raises(InvalidResponse):
        run(text)


def test_lista_vazia_e_json_valido_mas_sem_dicas():
    assert run('{"tips": []}') == ([], [])


# --- uma regra de descarte por teste ---


def test_dica_boa_passa_e_o_retrato_e_limpo():
    found, approved = reasons(tip(source_keys=["phase.middlegame", "phase.middlegame"]))
    assert found == [] and approved[0].source_keys == ["phase.middlegame"]  # repetição some


@pytest.mark.parametrize("override", [
    {"title": ""}, {"title": "x" * 81}, {"title": 5}, {"explanation": ""}, {"explanation": "x" * 601},
    {"priority": "urgent"}, {"priority": None}, {"source_keys": []}, {"source_keys": "overall"},
    {"source_keys": ["overall", "phase.middlegame", "theme.hanging", "puzzles"]}, {"source_keys": [1]},
    {"action": "open_trail"},
])
def test_malformada(override):
    assert reasons(tip(**override))[0] == ["malformed"]


def test_item_que_nem_e_objeto_e_malformado():
    assert [d.reason for d in run('{"tips": ["texto", 3, null]}')[1]] == ["malformed"] * 3


def test_fonte_inexistente():
    assert reasons(tip(source_keys=["phase.middlegame", "phase.inventada"]))[0] == ["unknown_source"]
    assert reasons(tip(source_keys=["trail.opening.fork"]))[0] == ["unknown_source"]


@pytest.mark.parametrize("action", [
    {"type": "open_trail", "ref": "trail.opening.fork"},        # trilha que não existe
    {"type": "open_trail", "ref": "kp.1"},                      # id existe, mas é de outro tipo
    {"type": "open_opening", "ref": "phase.middlegame"},
    {"type": "open_position", "ref": "opening.white.london-system"},
    {"type": "open_position", "ref": "kp.9"},
    {"type": "delete_everything", "ref": "overall"},
    {"type": "open_trail"},
    {"ref": "trail.middlegame.hanging"},
    {"type": "open_trail", "ref": 7},
])
def test_acao_inexistente(action):
    assert reasons(tip(action=action))[0] == ["unknown_action"]


def test_acao_valida_ignora_campos_extras_que_o_modelo_invente():
    action = {"type": "open_position", "ref": "kp.1", "game_id": 999, "fen": "x", "uci": "e2e4", "line": ["e2e4"]}
    approved = reasons(tip(action=action))[1]
    assert approved[0].action == {"type": "open_position", "ref": "kp.1"}  # nada do que o modelo inventou sobrevive


@pytest.mark.parametrize("text", [
    "Você jogou Qxf7 e perdeu.",          # lance que o resumo não tem
    "Prefira Nc3 aqui.",
    "Ataque com Bxf7+ no lance 3.",
    "Faça O-O cedo.",
    "Posição r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3 é crítica.",  # FEN, mesmo a do resumo
])
def test_lance_ou_fen_fora_do_resumo(text):
    assert reasons(tip(explanation=text))[0] == ["move_not_in_summary"]
    assert reasons(tip(title=text[:80]))[0] == ["move_not_in_summary"]


def test_lance_que_esta_no_resumo_passa():
    found, _ = reasons(tip(explanation="Aqui você jogou Nf6, mas Bf4 e a3 aparecem no repertório; g6 era melhor."))
    assert found == []


@pytest.mark.parametrize("text", [
    "Você erra 99 vezes por partida.", "A taxa é de 58% nas pretas.", "Você perde 27,6 pontos por erro.", "Foram 331 erros.",
    "São 1.234 partidas.",
])
def test_numero_fora_do_resumo(text):
    assert reasons(tip(explanation=text))[0] == ["number_not_in_summary"]


@pytest.mark.parametrize("text", [
    "Você perde 27,4 pontos por erro.", "Você perde 27.4 pontos por erro.", "Cerca de 27 pontos por erro.",
    "Em 56% dos erros.", "Em 56,1% dos erros.", "Em 56,06% dos erros.", "São 330 erros em 3.200 partidas.",
    "Foram 3200 partidas.", "Uma média de 3,3 erros.", "A nota é 51,5%.", "O aproveitamento é 0,515.",
    "Subiu 3,4 pontos (0,0344).", "Você deu 3 passos em 2 etapas, 0 dúvidas e 1 plano.", "No lance 3.", "27,43 está dentro da tolerância.",
    "Dentro dos 22 puzzles de peça pendurada.",
])
def test_numero_do_resumo_passa_em_varios_formatos(text):
    assert reasons(tip(explanation=text))[0] == []


def test_numero_de_casa_e_de_lance_nao_conta_como_estatistica():
    # "e4", "h7" e o "7" de "Bxf7" são casas/lances; só os números soltos são conferidos.
    assert check_text("O cavalo em e4 e a casa h7.", summary_numbers(SUMMARY), summary_moves(SUMMARY)) is None


def test_excesso_fica_com_as_de_maior_prioridade_e_a_ordem_do_modelo_dentro_dela():
    names = "ABCDEF"
    tips = [tip(title=f"Dica {names[n]}", priority=p) for n, p in enumerate(["low", "high", "medium", "high", "low", "medium"])]
    found, approved = reasons(*tips, max_tips=4)
    assert [t.title for t in approved] == ["Dica B", "Dica D", "Dica C", "Dica F"]  # high, high, medium, medium
    assert found == ["over_limit", "over_limit"]
    _, discarded = run(reply(*tips), 4)
    assert {d.title for d in discarded} == {"Dica A", "Dica E"}


def test_descartada_e_aprovada_na_mesma_resposta():
    approved, discarded = run(reply(tip(title="boa"), tip(title="ruim", source_keys=["nada"]), tip(title="outra")))
    assert [t.title for t in approved] == ["boa", "outra"]
    assert [(d.reason, d.title) for d in discarded] == [("unknown_source", "ruim")]


def test_resposta_so_com_dicas_descartadas_nao_levanta_mas_nao_aprova():
    approved, discarded = run(reply(tip(source_keys=["nada"])))
    assert approved == [] and len(discarded) == 1


def test_numeros_do_resumo_cobrem_formas_de_citacao():
    known = summary_numbers({"a": 0.5606, "b": 27.4, "c": True})
    assert {56.0, 56.1, 56.06, 27.4, 27.0}.issubset(known) and 2.0 not in known  # bool não é número


def test_html_markdown_no_texto_nao_gera_excecao_nem_passa_como_numero():
    # HTML e markdown no texto não quebram a validação; números neles só passam se estiverem no resumo.
    rejeitados, aprovados = reasons(tip(explanation="Veja <b>negrito</b> e *itálico* aqui, 330 erros."))
    assert rejeitados == [] and [t.title for t in aprovados] == ["Atenção ao meio-jogo"]
    rejeitados, aprovados = reasons(tip(explanation="Veja <b>negrito</b> e *itálico* aqui, 999 erros."))
    assert rejeitados == ["number_not_in_summary"] and aprovados == []
