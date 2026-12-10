"""Etapa 6: rotas, geração em segundo plano, reaproveitamento, confirmação de envio e erros."""

import threading
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services import dicas
from app.services.dicas_resumo import canonical_json, estimate_tokens
from app.services.llm import LLMError
from tests.dicas_support import FakeLLM, add_game, build_tips_app, reply, seed_basic, summary_of, tip
from tests.puzzle_support import MutableClock, build_app, make_puzzle

PHASE_TIP = tip(title="Abertura primeiro", source_keys=["phase.opening", "overall"],
                action={"type": "open_trail", "ref": "phase.opening"})


def started(client, **body):
    """POST /generate e espera a thread terminar. Devolve a resposta do POST."""
    response = client.post("/api/tips/generate", json=body)
    client.app.state.tips_manager.wait(10)
    return response


def generation(client) -> dict:
    return client.get("/api/tips/status").json()["generation"]


@pytest.fixture
def setup(tmp_path):
    llm = FakeLLM(reply(PHASE_TIP))
    app = build_tips_app(tmp_path, llm)
    seed_basic(app)
    return app, TestClient(app), llm


# --- sem LLM: recurso desligado, nunca erro 500 ---


def test_sem_configuracao_o_recurso_esta_desligado_e_nada_quebra(tmp_path):
    app = build_app(tmp_path)  # llm_provider padrão: none
    seed_basic(app)
    client = TestClient(app)
    status = client.get("/api/tips/status").json()
    assert status["configured"] is False and status["problem"] == "disabled" and status["provider"] == "none"
    assert status["problem_message"] and status["destination"] is None and status["api_key_set"] is False
    assert client.get("/api/tips").json() == {"batch": None, "tips": [], "generation": generation(client)}
    assert client.get("/api/tips/batches").json() == {"batches": []}
    summary = client.get("/api/tips/summary").json()  # o resumo serve de auditoria mesmo sem LLM
    assert summary["destination"] is None and summary["empty"] is False
    response = client.post("/api/tips/generate", json={})
    assert (response.status_code, response.json()["error"]["code"]) == (409, "llm_not_configured")


@pytest.mark.parametrize("settings,problem", [
    ({"llm_provider": "openai_compat", "llm_base_url": "http://localhost:11434/v1"}, "missing_model"),
    ({"llm_provider": "openai_compat", "llm_model": "m"}, "missing_base_url"),
    ({"llm_provider": "anthropic", "llm_api_key": ""}, "missing_api_key"),
])
def test_configuracao_incompleta_explica_o_que_falta(tmp_path, settings, problem):
    app = build_tips_app(tmp_path, **{"llm_model": "", "llm_api_key": "", **settings})
    seed_basic(app)
    client = TestClient(app)
    status = client.get("/api/tips/status").json()
    assert (status["configured"], status["problem"]) == (False, problem)
    response = client.post("/api/tips/generate", json={})
    assert response.status_code == 409 and response.json()["error"] == {"code": "llm_not_configured", "message": status["problem_message"]}


def test_status_configurado_nao_expoe_a_chave(setup):
    _, client, _ = setup
    status = client.get("/api/tips/status").json()
    assert status == {
        "configured": True, "problem": None, "problem_message": None, "provider": "anthropic",
        "model": "claude-teste", "api_key_set": True, "destination": {"host": "api.anthropic.com", "local": False, "via_proxy": False},
        "limits": {"max_tips": 5, "key_positions": 8, "timeout_seconds": 120}, "prompt_version": 2,
        "generation": {"state": "idle", "step": None, "started_at": None, "finished_at": None,
                       "error": None, "message": None, "data_may_have_been_sent": None, "result": None},
    }


def test_rotas_exigem_o_usuario_configurado(tmp_path):
    app = build_app(tmp_path, username=None)
    client = TestClient(app)
    for method, path in (("get", "/api/tips/status"), ("get", "/api/tips/summary"), ("post", "/api/tips/generate"),
                         ("get", "/api/tips"), ("get", "/api/tips/batches"), ("patch", "/api/tips/1")):
        response = getattr(client, method)(path)
        assert (response.status_code, response.json()["error"]["code"]) == (409, "user_not_configured"), path


# --- geração: caminho feliz ---


def test_gera_e_grava_as_dicas_com_fonte_acao_e_metadados(setup):
    app, client, llm = setup
    summary = client.get("/api/tips/summary").json()
    response = started(client, confirm_send=True, summary_hash=summary["hash"])
    assert response.status_code == 202
    assert response.json() == {"reused": False, "batch": None, "generation": {
        "state": "running", "step": "waiting_provider", "started_at": response.json()["generation"]["started_at"],
        "finished_at": None, "error": None, "message": None, "data_may_have_been_sent": None, "result": None}}

    done = generation(client)
    assert (done["state"], done["step"], done["error"]) == ("idle", None, None)
    assert done["result"] == {"outcome": "saved", "batch": 1, "tips": 1, "retried": False, "discarded": [], "discard_reasons": {}}

    body = client.get("/api/tips").json()
    assert body["batch"]["id"] == 1 and body["batch"]["outdated"] is False
    assert (body["batch"]["provider"], body["batch"]["model"], body["batch"]["prompt_version"]) == ("anthropic", "claude-teste", 2)
    assert (body["batch"]["summary_hash"], body["batch"]["time_class"]) == (summary["hash"], None)
    (saved,) = body["tips"]
    assert saved["title"] == "Abertura primeiro" and saved["priority"] == "high" and saved["feedback"] is None
    # O retrato das fontes é o item do resumo no momento da geração.
    by_key = {s["key"]: s["stat"] for s in saved["sources"]}
    assert by_key["overall"] == summary["summary"]["overall"]
    assert by_key["phase.opening"]["errors"] == 3
    assert saved["action"] == {"type": "open_trail", "label": "Treinar: abertura", "target": {"phase": "opening", "theme": None}}


def test_o_que_o_provedor_recebe_e_exatamente_o_que_o_resumo_mostrou(setup):
    _, client, llm = setup
    summary = client.get("/api/tips/summary").json()
    started(client, confirm_send=True)
    ((system, user),) = llm.calls
    assert system == summary["prompt"]["system"] == dicas.system_prompt(5)
    assert user == summary["prompt"]["user_prefix"] + "\n" + canonical_json(summary["summary"])
    assert estimate_tokens(canonical_json(summary_of(user))) == summary["estimated_tokens"]  # a estimativa é do resumo enviado
    assert summary_of(user) == summary["summary"]
    for private in ("alice", "bob", "[Event", "http"):
        assert private not in user and private not in system


def test_acoes_resolvidas_pelo_servidor(tmp_path):
    llm = FakeLLM(lambda user: reply(
        tip(title="Trilha", action={"type": "open_trail", "ref": "theme.hanging"}, source_keys=["overall"]),
        tip(title="Abertura", action={"type": "open_opening", "ref": "opening.white.london-system"}, source_keys=["overall"], priority="medium"),
        tip(title="Lance", action={"type": "open_position", "ref": "kp.1", "game_id": 999, "fen": "x"}, source_keys=["kp.1"], priority="low"),
    ))
    app = build_tips_app(tmp_path, llm)
    ids = seed_basic(app)
    with app.state.session_factory.begin() as session:
        make_puzzle(session, ids["g1"], ply=1, theme="hanging")
    client = TestClient(app)
    started(client, confirm_send=True)
    actions = {t["title"]: t["action"] for t in client.get("/api/tips").json()["tips"]}
    assert actions["Trilha"] == {"type": "open_trail", "label": "Treinar: peça pendurada", "target": {"phase": None, "theme": "hanging"}}
    assert actions["Abertura"]["label"] == "Ver na árvore: London System"
    assert actions["Abertura"]["target"] == {"color": "white", "line": [
        {"uci": "d2d4", "san": "d4"}, {"uci": "d7d5", "san": "d5"}, {"uci": "c1f4", "san": "Bf4"}]}
    assert actions["Lance"] == {"type": "open_position", "label": "Ver o lance 2 da partida",
                                "target": {"game_id": ids["g3"], "ply": 4}}  # o game_id 999 inventado não vale


# --- confirmação de envio e conferência do resumo ---


def test_destino_remoto_exige_confirm_send_e_nada_e_enviado_sem_ele(setup):
    _, client, llm = setup
    for body in ({}, {"confirm_send": False}):
        response = started(client, **body)
        assert (response.status_code, response.json()["error"]["code"]) == (409, "send_confirmation_required")
        assert "api.anthropic.com" in response.json()["error"]["message"]
    assert llm.calls == [] and client.get("/api/tips").json()["batch"] is None


def test_destino_local_dispensa_a_confirmacao(tmp_path):
    llm = FakeLLM(reply(PHASE_TIP), provider="openai_compat")
    app = build_tips_app(tmp_path, llm, llm_provider="openai_compat", llm_base_url="http://localhost:11434/v1",
                         llm_model="llama3", llm_api_key="")
    seed_basic(app)
    client = TestClient(app)
    assert started(client).status_code == 202 and len(llm.calls) == 1
    assert client.get("/api/tips/status").json()["destination"] == {"host": "localhost", "local": True, "via_proxy": False}


def test_resumo_diferente_do_conferido_e_recusado(setup):
    app, client, llm = setup
    stale = client.get("/api/tips/summary").json()["hash"]
    add_game(app, "1. e4 e5", end_time=datetime(2026, 12, 6, 12))
    response = started(client, confirm_send=True, summary_hash=stale)
    assert (response.status_code, response.json()["error"]["code"]) == (409, "summary_changed")
    assert llm.calls == []
    fresh = client.get("/api/tips/summary").json()["hash"]
    assert started(client, confirm_send=True, summary_hash=fresh).status_code == 202


def test_sem_partida_analisada_nao_gera(tmp_path):
    llm = FakeLLM(reply(PHASE_TIP))
    app = build_tips_app(tmp_path, llm)
    client = TestClient(app)
    for _ in range(2):  # banco vazio; depois só com partida sem análise
        response = started(client, confirm_send=True)
        assert (response.status_code, response.json()["error"]["code"]) == (409, "summary_empty")
        add_game(app, "1. e4 e5", analysis=None)
    assert llm.calls == []


def test_corpo_invalido_e_422(setup):
    _, client, _ = setup
    assert client.post("/api/tips/generate", json={"time_class": "x"}).status_code == 422
    assert client.post("/api/tips/generate", json={"force": "talvez"}).status_code == 422


# --- reaproveitamento ---


def test_mesmo_resumo_reaproveita_sem_chamar_o_provedor(setup):
    _, client, llm = setup
    assert started(client, confirm_send=True).status_code == 202
    again = client.post("/api/tips/generate", json={"confirm_send": True})  # nem pede confirmação: nada será enviado
    assert (again.status_code, again.json()["reused"], again.json()["batch"]) == (200, True, 1)
    assert len(llm.calls) == 1
    assert client.post("/api/tips/generate", json={}).json()["reused"] is True  # sem confirm_send também


def test_force_gera_lote_novo_mesmo_com_o_mesmo_resumo(setup):
    _, client, llm = setup
    started(client, confirm_send=True)
    response = started(client, confirm_send=True, force=True)
    assert (response.status_code, response.json()["reused"]) == (202, False)
    assert len(llm.calls) == 2 and [b["id"] for b in client.get("/api/tips/batches").json()["batches"]] == [2, 1]


def test_resumo_novo_modelo_novo_ou_prompt_novo_nao_reaproveitam(tmp_path, monkeypatch):
    llm = FakeLLM(reply(PHASE_TIP))
    app = build_tips_app(tmp_path, llm)
    ids = seed_basic(app)
    client = TestClient(app)
    started(client, confirm_send=True)
    assert client.get("/api/tips").json()["batch"]["outdated"] is False

    # modelo diferente (mesmo banco, mesmo resumo)
    other = FakeLLM(reply(PHASE_TIP), model="outro-modelo")
    app2 = build_tips_app(tmp_path, other, llm_model="outro-modelo")
    client2 = TestClient(app2)
    assert started(client2, confirm_send=True).json()["reused"] is False and len(other.calls) == 1

    # versão do prompt diferente
    with monkeypatch.context() as scoped:
        scoped.setattr(dicas, "PROMPT_VERSION", dicas.PROMPT_VERSION + 1)  # a próxima versão
        assert started(client2, confirm_send=True).json()["reused"] is False and len(other.calls) == 2

    # resumo diferente: as dicas antigas ficam "desatualizadas" e o POST gera de novo
    add_game(app, "1. e4 e5", end_time=datetime(2026, 12, 6, 12))
    assert client.get("/api/tips", params={"batch": 1}).json()["batch"]["outdated"] is True
    assert started(client, confirm_send=True).json()["reused"] is False and len(llm.calls) == 2
    assert ids  # (partidas semeadas)


def test_filtro_de_ritmo_no_corpo_muda_o_resumo_e_o_lote(tmp_path):
    llm = FakeLLM(reply(PHASE_TIP))
    app = build_tips_app(tmp_path, llm)
    add_game(app, "1. e4 e5 2. Nf3 Nc6", time_class="rapid", losses={1: 25.0})
    add_game(app, "1. d4 d5 2. c4 e6", time_class="blitz")
    client = TestClient(app)
    started(client, confirm_send=True, time_class="blitz")
    assert summary_of(llm.calls[0][1])["scope"]["games"] == 1
    assert client.get("/api/tips").json()["batch"]["time_class"] == "blitz"
    assert started(client, confirm_send=True).json()["reused"] is False  # sem filtro: outro resumo


# --- uma geração por vez, sem travar o banco ---


class BlockingLLM(FakeLLM):
    def __init__(self, *responses):
        super().__init__(*responses)
        self.inside, self.release = threading.Event(), threading.Event()

    def complete(self, system, user):
        self.inside.set()
        assert self.release.wait(10)
        return super().complete(system, user)


def test_so_uma_geracao_por_vez_com_estado_de_progresso(tmp_path):
    llm = BlockingLLM(reply(PHASE_TIP))
    app = build_tips_app(tmp_path, llm)
    seed_basic(app)
    client = TestClient(app)
    assert client.post("/api/tips/generate", json={"confirm_send": True}).status_code == 202
    assert llm.inside.wait(10)
    running = generation(client)
    assert (running["state"], running["step"]) == ("running", "waiting_provider") and running["started_at"]
    second = client.post("/api/tips/generate", json={"confirm_send": True, "force": True})
    assert (second.status_code, second.json()["error"]["code"]) == (409, "tips_in_progress")
    assert client.get("/api/tips").json()["generation"]["state"] == "running"
    llm.release.set()
    app.state.tips_manager.wait(10)
    assert generation(client)["state"] == "idle" and len(llm.calls) == 1


def test_o_banco_fica_livre_durante_a_chamada_ao_provedor(tmp_path):
    app_holder = {}

    def write_while_waiting(user):
        # Se a geração segurasse uma transação aberta, esta escrita esbarraria em "database is locked".
        add_game(app_holder["app"], "1. c4 e5", end_time=datetime(2026, 12, 7, 12))
        return reply(PHASE_TIP)

    app = build_tips_app(tmp_path, FakeLLM(write_while_waiting))
    app_holder["app"] = app
    seed_basic(app)
    client = TestClient(app)
    started(client, confirm_send=True)
    assert generation(client)["state"] == "idle", generation(client)
    assert client.get("/api/tips").json()["batch"]["outdated"] is True  # a partida nova entrou no meio


def test_depois_do_desligamento_nao_inicia_mais(setup):
    app, client, llm = setup
    app.state.tips_manager.stop()
    response = client.post("/api/tips/generate", json={"confirm_send": True})
    assert response.status_code == 409 and llm.calls == []


def test_com_lifespan_nada_chama_o_provedor_nem_gera_sozinho(tmp_path):
    app = build_tips_app(tmp_path)  # LLM configurado, mas o cliente é o ForbiddenLLM: qualquer chamada falha
    seed_basic(app)
    with TestClient(app) as client:
        for path in ("/api/tips/status", "/api/tips/summary", "/api/tips", "/api/tips/batches", "/api/puzzles",
                     "/api/training/map", "/api/stats/errors"):
            assert client.get(path).status_code == 200, path
        app.state.puzzle_manager.wait(10)
    assert generation(TestClient(app))["state"] == "idle"
    assert TestClient(app).get("/api/tips").json()["batch"] is None


# --- resposta mal formada, descartes e erros do provedor ---


def test_resposta_mal_formada_tem_uma_nova_tentativa(tmp_path):
    llm = FakeLLM("isto não é JSON", reply(PHASE_TIP))
    app = build_tips_app(tmp_path, llm)
    seed_basic(app)
    client = TestClient(app)
    started(client, confirm_send=True)
    done = generation(client)
    assert done["state"] == "idle" and done["result"]["retried"] is True and len(llm.calls) == 2
    first, second = llm.calls[0][1], llm.calls[1][1]
    assert second == first + "\n\n" + dicas.RETRY_NOTICE and dicas.RETRY_NOTICE not in first
    assert llm.calls[0][0] == llm.calls[1][0]


def test_tudo_descartado_tambem_tenta_de_novo_e_falha_com_no_valid_tips(tmp_path):
    bad = reply(tip(source_keys=["inventada"]), tip(explanation="Jogue Qxf7# já."))
    llm = FakeLLM(bad)
    app = build_tips_app(tmp_path, llm)
    seed_basic(app)
    client = TestClient(app)
    started(client, confirm_send=True)
    done = generation(client)
    assert (done["state"], done["error"], len(llm.calls)) == ("failed", "no_valid_tips", 2)
    assert "validação" in done["message"] and client.get("/api/tips").json()["batch"] is None


def test_lista_vazia_do_modelo_e_sucesso_sem_lote_e_sem_nova_tentativa(tmp_path):
    """O modelo disse que os dados não sustentam dicas: não é falha, não grava lote vazio e não gasta a 2ª chamada."""
    llm = FakeLLM('{"tips": []}')
    app = build_tips_app(tmp_path, llm)
    seed_basic(app)
    client = TestClient(app)
    started(client, confirm_send=True)
    done = generation(client)
    assert (done["state"], done["error"], done["data_may_have_been_sent"]) == ("idle", None, None)
    assert done["result"] == {"outcome": "no_tips", "batch": None, "tips": 0, "retried": False, "discarded": [], "discard_reasons": {}}
    assert done["message"] == "Os dados ainda não sustentam dicas; analise mais partidas."
    assert len(llm.calls) == 1  # sem custo dobrado
    assert client.get("/api/tips").json()["batch"] is None and client.get("/api/tips/batches").json() == {"batches": []}
    # Nada foi gravado, então o próximo clique pergunta de novo (e uma geração com dicas volta ao normal).
    llm.responses = [reply(PHASE_TIP)]
    started(client, confirm_send=True)
    assert generation(client)["result"]["outcome"] == "saved" and generation(client)["message"] is None


def test_lista_vazia_depois_de_resposta_mal_formada_tambem_e_sem_dicas(tmp_path):
    llm = FakeLLM("lixo", '{"tips": []}')
    app = build_tips_app(tmp_path, llm)
    seed_basic(app)
    client = TestClient(app)
    started(client, confirm_send=True)
    done = generation(client)
    assert (done["state"], done["result"]["outcome"], done["result"]["retried"], len(llm.calls)) == ("idle", "no_tips", True, 2)


def test_dicas_todas_descartadas_continuam_sendo_no_valid_tips(tmp_path):
    """Lista vazia é 'nada a dizer'; dicas que o servidor derrubou são resposta ruim (com a nova tentativa)."""
    llm = FakeLLM(reply(tip(source_keys=["inventada"])))
    app = build_tips_app(tmp_path, llm)
    seed_basic(app)
    client = TestClient(app)
    started(client, confirm_send=True)
    assert (generation(client)["error"], len(llm.calls)) == ("no_valid_tips", 2)


def test_json_invalido_duas_vezes_e_invalid_response_e_nao_apaga_o_que_ja_existe(setup):
    app, client, llm = setup
    started(client, confirm_send=True)
    llm.responses = ["lixo", "mais lixo"]
    llm.calls.clear()
    started(client, confirm_send=True, force=True)
    done = generation(client)
    assert (done["state"], done["error"], len(llm.calls)) == ("failed", "invalid_response", 2)
    assert done["result"] is None and done["message"]
    body = client.get("/api/tips").json()  # as dicas do lote 1 continuam lá
    assert body["batch"]["id"] == 1 and len(body["tips"]) == 1 and body["generation"]["state"] == "failed"


def test_dicas_boas_e_descartadas_na_mesma_resposta(tmp_path):
    llm = FakeLLM(reply(
        tip(title="Boa"),
        tip(title="Fonte falsa", source_keys=["phase.inventada"]),
        tip(title="Ação falsa", action={"type": "open_trail", "ref": "trail.opening.fork"}),
        tip(title="Número falso", explanation="Você perde 87% das partidas."),
        tip(title="Lance falso", explanation="Jogue Nxe5!"),
        tip(title="Malformada", priority="altíssima"),
    ))
    app = build_tips_app(tmp_path, llm)
    seed_basic(app)
    client = TestClient(app)
    started(client, confirm_send=True)
    result = generation(client)["result"]
    assert (result["tips"], result["retried"], len(llm.calls)) == (1, False, 1)
    assert [(d["reason"], d["title"]) for d in result["discarded"]] == [
        ("unknown_source", "Fonte falsa"), ("unknown_action", "Ação falsa"), ("number_not_in_summary", "Número falso"),
        ("move_not_in_summary", "Lance falso"), ("malformed", "Malformada"),
    ]
    assert [t["title"] for t in client.get("/api/tips").json()["tips"]] == ["Boa"]


def test_limite_de_dicas_vem_da_configuracao(tmp_path):
    llm = FakeLLM(reply(*[tip(title=f"Dica {name}") for name in "ABCDE"]))
    app = build_tips_app(tmp_path, llm, tips_max=2)
    seed_basic(app)
    client = TestClient(app)
    started(client, confirm_send=True)
    assert "no máximo 2 dicas" in llm.calls[0][0] and "no máximo 2 dicas" in llm.calls[0][1]
    assert [t["title"] for t in client.get("/api/tips").json()["tips"]] == ["Dica A", "Dica B"]
    assert generation(client)["result"]["discarded"][0]["reason"] == "over_limit"


@pytest.mark.parametrize("code", ["provider_unreachable", "provider_timeout", "provider_auth", "provider_error"])
def test_falhas_do_provedor_viram_estado_failed_sem_nova_tentativa(tmp_path, code):
    llm = FakeLLM(LLMError(code, "mensagem clara do provedor"))
    app = build_tips_app(tmp_path, llm)
    seed_basic(app)
    client = TestClient(app)
    response = started(client, confirm_send=True)
    assert response.status_code == 202  # a falha aparece no estado, como a da sync
    done = generation(client)
    assert (done["state"], done["error"], done["message"], done["step"]) == ("failed", code, "mensagem clara do provedor", None)
    assert done["finished_at"] and len(llm.calls) == 1
    llm.responses = [reply(PHASE_TIP)]  # depois de falhar dá para tentar de novo
    assert started(client, confirm_send=True).status_code == 202 and generation(client)["state"] == "idle"


def test_erro_inesperado_e_internal_error_sem_detalhes(tmp_path):
    llm = FakeLLM(RuntimeError("detalhe interno"))
    app = build_tips_app(tmp_path, llm)
    seed_basic(app)
    client = TestClient(app)
    started(client, confirm_send=True)
    done = generation(client)
    assert (done["state"], done["error"]) == ("failed", "internal_error") and "detalhe interno" not in done["message"]


# --- leitura, histórico e voto ---


def test_historico_ordem_e_contagem_de_votos(setup):
    _, client, llm = setup
    llm.responses = [reply(tip(title="A"), tip(title="B"), tip(title="C"))]
    started(client, confirm_send=True)
    started(client, confirm_send=True, force=True)
    ids = [t["id"] for t in client.get("/api/tips", params={"batch": 1}).json()["tips"]]
    client.patch(f"/api/tips/{ids[0]}", json={"feedback": "useful"})
    client.patch(f"/api/tips/{ids[1]}", json={"feedback": "dismissed"})
    batches = client.get("/api/tips/batches").json()["batches"]
    assert [b["id"] for b in batches] == [2, 1]
    assert (batches[1]["tips"], batches[1]["useful"], batches[1]["dismissed"]) == (3, 1, 1)
    assert (batches[0]["tips"], batches[0]["useful"], batches[0]["dismissed"]) == (3, 0, 0)
    assert batches[0]["created_at"].endswith("Z") and batches[0]["provider"] == "anthropic"
    assert len(client.get("/api/tips/batches", params={"limit": 1}).json()["batches"]) == 1
    assert client.get("/api/tips/batches", params={"limit": 0}).status_code == 422


def test_lote_pedido_e_o_mais_recente_por_padrao(setup):
    _, client, _ = setup
    started(client, confirm_send=True)
    started(client, confirm_send=True, force=True)
    assert client.get("/api/tips").json()["batch"]["id"] == 2
    assert client.get("/api/tips", params={"batch": 1}).json()["batch"]["id"] == 1
    missing = client.get("/api/tips", params={"batch": 9})
    assert (missing.status_code, missing.json()["error"]["code"]) == (404, "batch_not_found")
    assert client.get("/api/tips", params={"batch": 0}).status_code == 422


def test_voto_util_dispensada_e_limpar_e_persiste_no_reaproveitamento(setup):
    _, client, _ = setup
    started(client, confirm_send=True)
    tip_id = client.get("/api/tips").json()["tips"][0]["id"]
    for feedback in ("useful", "dismissed", None):
        response = client.patch(f"/api/tips/{tip_id}", json={"feedback": feedback})
        assert response.status_code == 200 and response.json()["feedback"] == feedback
        assert response.json()["id"] == tip_id and response.json()["sources"]
    client.patch(f"/api/tips/{tip_id}", json={"feedback": "useful"})
    assert client.post("/api/tips/generate", json={}).json()["reused"] is True
    assert client.get("/api/tips").json()["tips"][0]["feedback"] == "useful"


@pytest.mark.parametrize("body", [{"feedback": "otima"}, {}, {"feedback": 3}])
def test_voto_invalido_e_422(setup, body):
    _, client, _ = setup
    started(client, confirm_send=True)
    assert client.patch("/api/tips/1", json=body).status_code == 422


def test_voto_em_dica_inexistente_e_404(setup):
    _, client, _ = setup
    response = client.patch("/api/tips/77", json={"feedback": "useful"})
    assert (response.status_code, response.json()["error"]["code"]) == (404, "tip_not_found")


def test_mudar_provider_gera_lote_novo_mesmo_com_o_mesmo_resumo(tmp_path):
    """Reuso é por (hash, prompt_version, provider, model): mudar o provider gera lote novo."""
    llm = FakeLLM(reply(PHASE_TIP))
    app = build_tips_app(tmp_path, llm)  # anthropic
    seed_basic(app)
    client = TestClient(app)
    started(client, confirm_send=True)
    batch_antropico = client.get("/api/tips").json()["batch"]["id"]

    outro = FakeLLM(reply(PHASE_TIP), provider="openai_compat", model="llama3")
    app2 = build_tips_app(tmp_path, outro, llm_provider="openai_compat",
                          llm_base_url="http://localhost:11434/v1", llm_model="llama3")
    client2 = TestClient(app2)
    resp = started(client2, confirm_send=True)
    assert resp.status_code == 202  # mesmo banco/resumo, mas provider diferente: lote novo
    app2.state.tips_manager.wait(10)
    assert client2.get("/api/tips").json()["batch"]["id"] != batch_antropico
    assert client2.get("/api/tips").json()["batch"]["provider"] == "openai_compat"


def _app_com_llm(tmp_path, sub, llm, seed=True):
    app = build_tips_app(tmp_path / sub, llm)
    if seed:
        seed_basic(app)
    return app, TestClient(app)


def test_ordem_dos_erros_no_post_respeita_a_sequencia_documentada(tmp_path):
    """As checagens do POST /generate acontecem na ordem:
    llm_not_configured → tips_in_progress → summary_empty → summary_changed → reuso → send_confirmation_required."""
    llm = FakeLLM(reply(PHASE_TIP))
    app, client = _app_com_llm(tmp_path, "a", llm)
    summary_hash = client.get("/api/tips/summary").json()["hash"]

    # 1) não configurado vence tudo (mesmo com confirmação).
    app_off = build_app(tmp_path / "off")  # llm_provider padrão: none
    client_off = TestClient(app_off)
    assert client_off.post("/api/tips/generate", json={"confirm_send": True}).json()["error"]["code"] == "llm_not_configured"

    # 2) geração em andamento vence summary_empty/changed/confirmação.
    blocking = BlockingLLM(reply(PHASE_TIP))
    app_busy, client_busy = _app_com_llm(tmp_path, "busy", blocking)
    assert client_busy.post("/api/tips/generate", json={"confirm_send": True}).status_code == 202
    assert blocking.inside.wait(10)
    assert client_busy.post("/api/tips/generate", json={"confirm_send": True}).json()["error"]["code"] == "tips_in_progress"
    blocking.release.set()
    app_busy.state.tips_manager.wait(10)

    # 3) summary vazio vence changed e confirmação (não chega a pedir confirm_send).
    app_vazio, client_vazio = _app_com_llm(tmp_path, "vazio", llm, seed=False)
    assert client_vazio.post("/api/tips/generate", json={"confirm_send": True}).json()["error"]["code"] == "summary_empty"

    # 4) summary_changed vence reuso e confirmação.
    add_game(app, "1. e4 e5", end_time=datetime(2026, 12, 6, 12))
    assert client.post("/api/tips/generate", json={"confirm_send": True, "summary_hash": summary_hash}).json()["error"]["code"] == "summary_changed"

    # 5) reuso vence send_confirmation_required: lote reusável não pede confirmação nem envia.
    assert client.post("/api/tips/generate", json={"confirm_send": True}).status_code == 202
    app.state.tips_manager.wait(10)  # a thread grava o lote com o hash atual
    r2 = client.post("/api/tips/generate", json={})
    assert r2.status_code == 200 and r2.json()["reused"] is True  # sem confirm_send: reusou

    # 6) só depois de tudo passa (force para pular o reuso): exige confirm_send para destino externo.
    assert client.post("/api/tips/generate", json={"confirm_send": False, "force": True}).json()["error"]["code"] == "send_confirmation_required"
    assert client.post("/api/tips/generate", json={"force": True}).json()["error"]["code"] == "send_confirmation_required"
    assert client.post("/api/tips/generate", json={"confirm_send": True, "force": True}).status_code == 202


def test_start_e_atomico_mesmo_sem_a_checagem_da_rota(tmp_path):
    """Duas requisições simultâneas passam pela checagem da rota: quem decide é o `start()`."""
    from app.services.dicas_resumo import build_summary
    from app.services.aberturas import get_theory

    llm = BlockingLLM(reply(PHASE_TIP))
    app = build_tips_app(tmp_path, llm)
    seed_basic(app)
    with app.state.session_factory() as session:
        build = build_summary(session, "alice", None, get_theory(), key_positions=8, min_loss=10.0)
    manager = app.state.tips_manager
    results = [manager.start("alice", build, None), manager.start("alice", build, None)]
    assert results == [True, False]
    assert llm.inside.wait(10)
    llm.release.set()
    manager.wait(10)
    assert len(llm.calls) == 1 and manager.status().state == "idle"
