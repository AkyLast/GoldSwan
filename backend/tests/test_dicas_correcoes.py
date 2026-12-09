"""Etapa 6, correções da revisão: cache preso, delta negativo, lances em português, usuário, lista vazia, JSON solto."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.db.models import Move, Puzzle
from app.services import dicas
from app.services.dicas_validacao import InvalidResponse, check_text, extract_json, summary_numbers
from app.services.llm import LLMError
from tests.dicas_support import FakeLLM, add_game, build_tips_app, reply, seed_basic, tip
from tests.puzzle_support import make_puzzle


def started(client, **body):
    response = client.post("/api/tips/generate", json=body)
    client.app.state.tips_manager.wait(10)
    return response


def generation(client) -> dict:
    return client.get("/api/tips/status").json()["generation"]


def summary_hash(client) -> str:
    return client.get("/api/tips/summary").json()["hash"]


# --- 2) o cache de leitura não prende o usuário em summary_changed ---


def test_depois_de_um_409_o_proximo_post_com_o_hash_novo_passa(tmp_path):
    """Mudança que a impressão digital não enxerga (texto de um lance): o resumo muda, as contagens e somas não."""
    app = build_tips_app(tmp_path, FakeLLM(reply(tip())))
    seed_basic(app)
    client = TestClient(app)
    old = summary_hash(client)  # aquece o cache

    with app.state.session_factory.begin() as session:
        session.execute(update(Move).values(fen_before="8/8/8/8/8/8/8/K1k5 w - - 0 1"))
    assert summary_hash(client) == old  # a leitura ainda vê o cache: é o cenário da revisão

    stale = client.post("/api/tips/generate", json={"confirm_send": True, "summary_hash": old})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "summary_changed"
    new = stale.json()["error"]["summary_hash"]
    assert new != old and len(new) == 64  # o 409 devolve o hash de agora

    assert summary_hash(client) == new  # o POST corrigiu o cache: a tela vê o mesmo resumo que o servidor
    ok = started(client, confirm_send=True, summary_hash=new)
    assert ok.status_code == 202 and generation(client)["state"] == "idle"
    assert client.get("/api/tips").json()["batch"]["outdated"] is False


def test_somas_e_status_na_impressao_digital_pegam_reclassificacao_e_puzzle_descartado(tmp_path):
    app = build_tips_app(tmp_path)
    ids = seed_basic(app)
    with app.state.session_factory.begin() as session:
        make_puzzle(session, ids["g1"], ply=1, theme="hanging")
    client = TestClient(app)
    before = summary_hash(client)

    # `python -m app.reclassificar`: mesmas partidas e lances, perdas diferentes (a contagem não muda).
    with app.state.session_factory.begin() as session:
        session.execute(update(Move).where(Move.game_id == ids["g2"], Move.ply == 1).values(win_chance_loss=21.5))
    after_reclassify = summary_hash(client)
    assert after_reclassify != before

    # Puzzle descartado depois: o status muda, `generated_at` e a contagem total não.
    with app.state.session_factory.begin() as session:
        session.execute(update(Puzzle).values(status="discarded", discard_reason="not_unique_deep"))
    assert summary_hash(client) != after_reclassify


def test_o_cache_so_vale_para_leitura_e_o_post_o_atualiza(tmp_path):
    app = build_tips_app(tmp_path, FakeLLM(reply(tip())))
    seed_basic(app)
    client = TestClient(app)
    first = client.app.state.summary_cache.get  # leitura: reaproveita enquanto nada muda
    builds = []
    import app.services.dicas_resumo as module

    original = module.build_summary
    module.build_summary = lambda *a, **k: builds.append(1) or original(*a, **k)
    try:
        summary_hash(client), summary_hash(client)
        assert len(builds) == 1  # a 2ª leitura veio do cache
        started(client, confirm_send=True)
        assert len(builds) == 2  # o POST sempre monta de novo...
        summary_hash(client)
        assert len(builds) == 2  # ...e deixa o resultado no cache para a leitura seguinte
    finally:
        module.build_summary = original
    assert first is not None


# --- (a) reaproveitar não é gerar ---


def test_reaproveitamento_nao_deixa_resultado_de_geracao(tmp_path):
    app = build_tips_app(tmp_path, FakeLLM(reply(tip())))
    seed_basic(app)
    client = TestClient(app)
    started(client, confirm_send=True)
    assert generation(client)["result"]["batch"] == 1  # uma geração de verdade deixa o resultado

    reused = client.post("/api/tips/generate", json={})
    assert reused.status_code == 200 and reused.json()["reused"] is True and reused.json()["batch"] == 1
    neutral = {"state": "idle", "step": None, "started_at": None, "finished_at": None, "error": None,
               "message": None, "data_may_have_been_sent": None, "result": None}
    assert reused.json()["generation"] == neutral  # nada rodou, nada foi salvo agora
    assert generation(client) == neutral  # e a tela, ao recarregar, não mostra "dicas geradas"


def test_reaproveitamento_depois_de_reiniciar_tambem_nao_tem_resultado(tmp_path):
    llm = FakeLLM(reply(tip()))
    app = build_tips_app(tmp_path, llm)
    seed_basic(app)
    started(TestClient(app), confirm_send=True)
    reopened = TestClient(build_tips_app(tmp_path, FakeLLM()))  # outro processo: estado em memória zerado
    reused = reopened.post("/api/tips/generate", json={})
    assert reused.json()["reused"] is True and reused.json()["generation"]["result"] is None
    assert generation(reopened)["result"] is None


# --- 4) delta negativo é citável pelo módulo ---


def test_delta_negativo_pode_ser_citado_sem_o_sinal():
    summary = {"periods": [{"id": "period.recent", "delta": {"score": -0.0344, "avg_loss": -0.6}}]}
    numbers = summary_numbers(summary)
    for text in ("A perda média caiu 0,6.", "A perda média mudou -0,6.", "Seu aproveitamento caiu 3,44 pontos.",
                 "Seu aproveitamento caiu 3,4 pontos.", "Variação de 0.6"):
        assert check_text(text, numbers, set()) is None, text
    assert check_text("A perda média caiu 0,9.", numbers, set()) == "number_not_in_summary"
    assert check_text("Seu aproveitamento caiu 7,5 pontos.", numbers, set()) == "number_not_in_summary"


# --- 8) lances em português ---

MOVES = {"Nf3", "Qh5", "Rd1", "Kg1", "O-O", "O-O-O", "Nxe5=Q", "Bf4"}


@pytest.mark.parametrize("text", [
    "Jogue Cf3 cedo.", "Dh5 é arriscada.", "Torre em Td1.", "Rg1 deixa o rei seguro.", "Faça 0-0 logo.", "Prefira 0-0-0.",
    "Cxe5=D vira dama.", "Cf3+ dá xeque.",
    "Nf3 e Qh5", "Rd1", "Bf4", "O-O", "Bispo em Bf4",  # a notação inglesa continua valendo
])
def test_lances_conhecidos_valem_nas_duas_notacoes(text):
    assert check_text(text, set(), MOVES) is None


@pytest.mark.parametrize("text", [
    "Jogue Cg5 cedo.", "Dh7 ganha.", "Torre em Tf1.", "Rh1 é o lance.", "Faça 0-0 agora.", "Cxd4 vence.", "Nd5!", "Dxh7+",
])
def test_lances_fora_do_resumo_sao_descartados_nas_duas_notacoes(text):
    known = MOVES - {"O-O"} if "0-0 agora" in text else MOVES  # sem roque no resumo: "0-0" também cai
    assert check_text(text, set(), known) == "move_not_in_summary"


def test_palavras_comuns_nao_viram_lance():
    text = "Cada fase tem Dama e Torre, Cavalo e Rei; o Bispo vale mais que a Casa."
    assert check_text(text, set(), set()) is None


# --- 14) JSON depois de uma chave solta ---


@pytest.mark.parametrize("text", [
    'Use {chaves} assim: {"tips": []}',
    '{"nota": 1} e depois {"tips": [{"title": "x"}]}',
    '{ quebrado {"tips": []}',
    '```json\n{"tips": []}\n```',
    '{"outro": {"tips": 5}} {"tips": []}',
])
def test_extract_json_tenta_cada_chave(text):
    assert isinstance(extract_json(text)["tips"], list)


@pytest.mark.parametrize("text", ["sem json", "{", '{"tips": 5}', '{"outro": []}', "{" * 80 + '{"tips": []}'])
def test_extract_json_sem_a_lista_tips_falha(text):
    with pytest.raises(InvalidResponse):
        extract_json(text)


# --- 10) dicas de cada conta ---


def test_trocar_de_usuario_nao_mostra_nem_mexe_nas_dicas_do_outro(tmp_path):
    alice_app = build_tips_app(tmp_path, FakeLLM(reply(tip(title="Dica da Alice"))))
    seed_basic(alice_app)
    alice = TestClient(alice_app)
    started(alice, confirm_send=True)
    alice_tip = alice.get("/api/tips").json()["tips"][0]["id"]

    bob_llm = FakeLLM(reply(tip(title="Dica do Bob")))
    bob_app = build_tips_app(tmp_path, bob_llm, username="bob")  # mesmo banco, outro CHESSCOM_USERNAME
    bob = TestClient(bob_app)
    assert bob.get("/api/tips").json()["batch"] is None
    assert bob.get("/api/tips/batches").json() == {"batches": []}
    assert bob.get("/api/tips", params={"batch": 1}).json()["error"]["code"] == "batch_not_found"
    response = bob.patch(f"/api/tips/{alice_tip}", json={"feedback": "useful"})
    assert (response.status_code, response.json()["error"]["code"]) == (404, "tip_not_found")

    add_game(bob_app, "1. d4 d5 2. Bf4 Nf6", username="bob", result="win", losses={3: 12.0})
    assert started(bob, confirm_send=True).json()["reused"] is False  # não reaproveita o lote da Alice
    assert generation(bob)["result"]["batch"] == 2 and len(bob_llm.calls) == 1
    assert [t["title"] for t in bob.get("/api/tips").json()["tips"]] == ["Dica do Bob"]

    assert [t["title"] for t in alice.get("/api/tips").json()["tips"]] == ["Dica da Alice"]  # a dela segue igual
    assert [b["id"] for b in alice.get("/api/tips/batches").json()["batches"]] == [1]
    assert alice.patch(f"/api/tips/{alice_tip}", json={"feedback": "useful"}).status_code == 200


def test_reaproveitamento_e_por_usuario_mesmo_com_o_mesmo_hash(tmp_path):
    app = build_tips_app(tmp_path, FakeLLM(reply(tip())))
    seed_basic(app)
    started(TestClient(app), confirm_send=True)
    with app.state.session_factory() as session:
        h = session.scalar(__import__("sqlalchemy").select(__import__("app.db.models", fromlist=["Tip"]).Tip.summary_hash))
        assert dicas.find_reusable(session, "alice", h, "anthropic", "claude-teste") == 1
        assert dicas.find_reusable(session, "bob", h, "anthropic", "claude-teste") is None


# --- 1 e 7) o que o front vê: proxy, o que pode ter saído, http sem TLS ---


def test_status_e_resumo_avisam_do_proxy_so_para_destino_externo(tmp_path, monkeypatch):
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "all_proxy", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    remote = TestClient(build_tips_app(tmp_path))
    assert remote.get("/api/tips/status").json()["destination"]["via_proxy"] is False
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.interno:3128")
    status = remote.get("/api/tips/status").json()
    assert status["destination"] == {"host": "api.anthropic.com", "local": False, "via_proxy": True}
    assert "proxy.interno" not in remote.get("/api/tips/status").text  # a URL do proxy nunca sai
    assert remote.get("/api/tips/summary").json()["destination"]["via_proxy"] is True

    local = TestClient(build_tips_app(tmp_path, llm_provider="openai_compat", llm_base_url="http://localhost:11434/v1",
                                      llm_model="llama3", llm_api_key=""))
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.interno:3128")
    assert local.get("/api/tips/status").json()["destination"]["via_proxy"] is False


def test_confirmacao_de_envio_menciona_o_proxy(tmp_path, monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.interno:3128")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    app = build_tips_app(tmp_path)
    seed_basic(app)
    response = TestClient(app).post("/api/tips/generate", json={})
    assert response.json()["error"]["code"] == "send_confirmation_required"
    assert "proxy" in response.json()["error"]["message"] and "proxy.interno" not in response.text


@pytest.mark.parametrize("error,sent", [
    (LLMError("provider_unreachable", "Não foi possível conectar. Nada foi enviado.", data_may_have_been_sent=False), False),
    (LLMError("provider_unreachable", "A conexão caiu. O resumo pode ter chegado ao provedor."), True),
    (LLMError("provider_timeout", "Sem resposta."), True),
    (LLMError("provider_truncated", "Cortada pelo limite."), True),
    (LLMError("provider_refused", "Recusado."), True),
    (LLMError("provider_auth", "Chave recusada."), True),
])
def test_estado_da_geracao_diz_se_o_resumo_pode_ter_saido(tmp_path, error, sent):
    llm = FakeLLM(error)
    app = build_tips_app(tmp_path, llm)
    seed_basic(app)
    client = TestClient(app)
    started(client, confirm_send=True)
    done = generation(client)
    assert (done["state"], done["error"], done["data_may_have_been_sent"]) == ("failed", error.code, sent)
    assert len(llm.calls) == 1  # truncado e recusado: sem nova tentativa
    llm.responses = [reply(tip())]
    started(client, confirm_send=True)
    assert generation(client)["data_may_have_been_sent"] is None  # sucesso limpa o campo


def test_resposta_invalida_e_dado_enviado(tmp_path):
    app = build_tips_app(tmp_path, FakeLLM("lixo", "lixo"))
    seed_basic(app)
    client = TestClient(app)
    started(client, confirm_send=True)
    assert generation(client)["data_may_have_been_sent"] is True


def test_erro_interno_nao_afirma_nada_sobre_o_envio(tmp_path):
    app = build_tips_app(tmp_path, FakeLLM(RuntimeError("falhou")))
    seed_basic(app)
    client = TestClient(app)
    started(client, confirm_send=True)
    assert generation(client)["error"] == "internal_error"
    assert generation(client)["data_may_have_been_sent"] is True  # chamamos o provedor: o seguro é supor que saiu


def test_http_sem_tls_com_chave_fora_da_maquina_e_problema_de_configuracao(tmp_path):
    app = build_tips_app(tmp_path, llm_provider="openai_compat", llm_base_url="http://llm.empresa.com/v1",
                         llm_model="m", llm_api_key="sk-xyz-segredo")
    seed_basic(app)
    client = TestClient(app)
    status = client.get("/api/tips/status").json()
    assert (status["configured"], status["problem"], status["destination"]) == (False, "insecure_base_url", None)
    assert "https://" in status["problem_message"] and "sk-xyz-segredo" not in status["problem_message"]
    response = client.post("/api/tips/generate", json={"confirm_send": True})
    assert (response.status_code, response.json()["error"]["code"]) == (409, "llm_not_configured")


# --- 6) as únicas datas do resumo ---


def test_so_quatro_campos_do_resumo_levam_data(tmp_path):
    """O contrato promete: nenhuma data por partida; só first_game, last_game e from/to dos dois períodos."""
    import re

    app = build_tips_app(tmp_path)
    seed_basic(app)
    summary = TestClient(app).get("/api/tips/summary").json()["summary"]
    found = {}

    def walk(node, path):
        if isinstance(node, dict):
            for key, value in node.items():
                walk(value, f"{path}.{key}" if path else key)
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, f"{path}[{index}]")
        elif isinstance(node, str) and re.search(r"\d{4}-\d{2}-\d{2}", node):
            found[path] = node

    walk(summary, "")
    assert set(found) == {"scope.first_game", "scope.last_game", "periods[0].from", "periods[0].to",
                          "periods[1].from", "periods[1].to"}
    assert all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) for value in found.values())  # só o dia, sem hora
    assert (found["scope.first_game"], found["scope.last_game"]) == ("2026-12-01", "2026-12-04")
    assert (found["periods[0].from"], found["periods[0].to"]) == ("2026-11-05", "2026-12-04")  # 30 dias até last_game


# --- 9) posição-chave só mostra a abertura de partida com índice atual ---


def test_posicao_chave_de_partida_com_indice_velho_nao_traz_a_familia(tmp_path):
    from app.db.models import Game
    from app.services.indice import INDEX_VERSION

    app = build_tips_app(tmp_path)
    ids = seed_basic(app)
    client = TestClient(app)

    def families():
        positions = client.get("/api/tips/summary").json()["summary"]["key_positions"]
        return {kp["id"]: kp["opening_family"] for kp in positions}

    current = families()
    assert current and all(family is not None for family in current.values())  # índice atual: a família aparece

    with app.state.session_factory.begin() as session:  # a partida g2 ainda não foi reindexada na versão atual
        session.execute(update(Game).where(Game.id == ids["g2"]).values(index_version=INDEX_VERSION - 1))
    stale = families()
    assert set(stale) == set(current)
    assert sum(family is None for family in stale.values()) == 1  # o único erro (>= 10) da g2
    assert sum(family is not None for family in stale.values()) == len(current) - 1
