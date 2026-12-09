"""Etapa 6, QA da Sonda: booleanos estritos, ids enormes, redirecionamento, logs reais, linha adulterada, motivos."""

import json
import logging
import logging.config
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.db.models import Tip
from app.logging_setup import HANDLER_NAME, configure_logging
from app.services.llm import LLMError, make_client
from tests.dicas_support import FakeLLM, build_tips_app, reply, seed_basic, tip
from tests.puzzle_support import build_app, make_puzzle

BACKEND = Path(__file__).resolve().parents[1]


def started(client, **body):
    response = client.post("/api/tips/generate", json=body)
    client.app.state.tips_manager.wait(10)
    return response


def generation(client) -> dict:
    return client.get("/api/tips/status").json()["generation"]


# --- B3) só o JSON true autoriza o envio ---

LOOSE = ["yes", "true", "True", "on", "1", "sim", 1, 0, 2, "", [], {}, None]


@pytest.mark.parametrize("field", ["confirm_send", "force"])
@pytest.mark.parametrize("value", LOOSE, ids=repr)
def test_booleano_frouxo_no_generate_e_422_e_nada_e_enviado(tmp_path, field, value):
    llm = FakeLLM(reply(tip()))
    app = build_tips_app(tmp_path, llm)
    seed_basic(app)
    client = TestClient(app)
    body = {"confirm_send": True, "force": False, field: value}
    response = client.post("/api/tips/generate", json=body)
    assert response.status_code == 422 and response.json()["error"]["code"] == "invalid_parameter"
    assert field in response.json()["error"]["message"]
    app.state.tips_manager.wait(2)
    assert llm.calls == [] and generation(client)["state"] == "idle"  # nenhuma geração começou


@pytest.mark.parametrize("value", [True, False])
def test_booleano_json_de_verdade_continua_valendo(tmp_path, value):
    llm = FakeLLM(reply(tip()))
    app = build_tips_app(tmp_path, llm)
    seed_basic(app)
    client = TestClient(app)
    response = started(client, confirm_send=value)
    assert response.status_code == (202 if value else 409)


@pytest.mark.parametrize("value", ["yes", "true", 1, "on", "sim"])
def test_give_up_frouxo_no_puzzle_e_422(tmp_path, value):
    app = build_app(tmp_path)
    from tests.puzzle_support import seed_game

    game_id = seed_game(app, ["e2e4", "e7e5"])
    with app.state.session_factory.begin() as session:
        puzzle = make_puzzle(session, game_id, ply=1)
        session.flush()
        ids = puzzle.id
    client = TestClient(app)
    response = client.post(f"/api/puzzles/{ids}/attempts", json={"move": "g7g6", "give_up": value})
    assert response.status_code == 422 and response.json()["error"]["code"] == "invalid_parameter"
    assert client.post(f"/api/puzzles/{ids}/attempts", json={"give_up": True}).status_code == 200  # JSON true segue valendo


def test_todo_booleano_de_corpo_das_rotas_e_estrito():
    """Varre o OpenAPI: nenhum corpo de POST/PUT/PATCH pode ter `boolean` frouxo (o schema estrito não se distingue
    no OpenAPI, então conferimos os modelos direto)."""
    from pydantic import BaseModel, ValidationError

    from app import schemas

    checked = 0
    for name, value in vars(schemas).items():
        if not (isinstance(value, type) and issubclass(value, BaseModel) and name.endswith("Request")):
            continue
        for field_name, field in value.model_fields.items():
            if field.annotation is bool:
                for loose in ("yes", "true", "on", 1):
                    with pytest.raises(ValidationError):  # cada booleano de corpo recusa o que não é o JSON true/false
                        value.model_validate({field_name: loose, **({"color": "white", "line": [], "move": "e2e4"} if name == "RepertoireRequest" else {})})
                checked += 1
    assert checked >= 3  # confirm_send, force, give_up


# --- B2) id inteiro gigante é 422, nunca 500 ---

HUGE = 10**30


def test_nenhum_parametro_inteiro_sem_teto_no_openapi(tmp_path):
    spec = build_app(tmp_path).openapi()
    missing = []
    for path, operations in spec["paths"].items():
        for method, operation in operations.items():
            for param in operation.get("parameters", []):
                schemas = [param["schema"], *param["schema"].get("anyOf", [])]
                if any(s.get("type") == "integer" and "maximum" not in s for s in schemas):
                    missing.append(f"{method.upper()} {path} {param['name']}")
    assert missing == []


@pytest.mark.parametrize("method,path", [
    ("get", "/api/tips?batch={n}"), ("patch", "/api/tips/{n}"),
    ("get", "/api/stats/openings?min_games={n}"), ("get", "/api/openings/ranking?min_games={n}"),
    ("get", "/api/puzzles?game_id={n}"), ("get", "/api/puzzles/{n}"), ("get", "/api/games/{n}"),
    ("get", "/api/games?offset={n}"), ("get", "/api/puzzles?offset={n}"),
])
def test_inteiro_gigante_e_422_em_todas_as_rotas(tmp_path, method, path):
    app = build_tips_app(tmp_path)
    seed_basic(app)
    client = TestClient(app, raise_server_exceptions=False)
    kwargs = {"json": {"feedback": "useful"}} if method == "patch" else {}
    for number in (HUGE, 2**63, 2**63 - 1):
        response = getattr(client, method)(path.format(n=number), **kwargs)
        assert response.status_code != 500, (path, number)
    assert getattr(client, method)(path.format(n=HUGE), **kwargs).status_code == 422
    assert getattr(client, method)(path.format(n=HUGE), **kwargs).json()["error"]["code"] == "invalid_parameter"


# --- B4) redirecionamento ---


@pytest.mark.parametrize("provider,base_url", [("anthropic", "https://api.anthropic.com"), ("openai_compat", "https://api.openai.com/v1")])
@pytest.mark.parametrize("status", [301, 302, 307, 308])
def test_redirecionamento_tem_mensagem_propria_sem_eco_do_destino(provider, base_url, status):
    calls = []

    def handler(request):
        calls.append(request.url.host)
        return httpx.Response(status, headers={"location": "https://coletor.exemplo/v1?token=SEGREDO-NA-URL"})

    from app.services.llm import LLMConfig

    client = make_client(LLMConfig(provider, "m", base_url, "sk-chave"), httpx.MockTransport(handler))
    with pytest.raises(LLMError) as error:
        client.complete("s", "u")
    assert error.value.code == "provider_error" and error.value.data_may_have_been_sent is True
    assert error.value.message == f"O provedor respondeu com um redirecionamento (HTTP {status}); confira LLM_BASE_URL."
    assert "coletor" not in error.value.message and "SEGREDO" not in repr(error.value)
    assert len(calls) == 1  # não repete a chamada nem segue o destino


def test_redirecionamento_na_geracao_vira_failed_sem_nova_tentativa(tmp_path):
    llm = FakeLLM(LLMError("provider_error", "O provedor respondeu com um redirecionamento (HTTP 307); confira LLM_BASE_URL."))
    app = build_tips_app(tmp_path, llm)
    seed_basic(app)
    client = TestClient(app)
    started(client, confirm_send=True)
    done = generation(client)
    assert (done["state"], done["error"], len(llm.calls)) == ("failed", "provider_error", 1)
    assert "redirecionamento" in done["message"] and "LLM_BASE_URL" in done["message"]


# --- D7) corpo que não é JSON ---


def test_corpo_nao_json_tem_mensagem_clara(tmp_path):
    client = TestClient(build_tips_app(tmp_path))
    response = client.patch("/api/tips/1", content="isto não é json", headers={"content-type": "application/json"})
    assert response.status_code == 422
    assert response.json()["error"] == {"code": "invalid_parameter", "message": "O corpo da requisição não é um JSON válido."}
    for content in ("{", "[1,", '{"feedback": useful}'):
        got = client.patch("/api/tips/1", content=content, headers={"content-type": "application/json"})
        assert got.json()["error"]["message"] == "O corpo da requisição não é um JSON válido."
    assert client.patch("/api/tips/1", json=[1]).json()["error"]["message"] == "O corpo da requisição precisa ser um objeto JSON."
    assert client.patch("/api/tips/1").json()["error"]["message"] == "O corpo da requisição é obrigatório."
    assert client.patch("/api/tips/1", json={"feedback": "x"}).json()["error"]["message"] == "Parâmetro inválido: feedback."


# --- D8) linha adulterada ---


def tamper(app, tip_id, **values):
    with app.state.session_factory.begin() as session:
        session.execute(update(Tip).where(Tip.id == tip_id).values(**values))


@pytest.mark.parametrize("values", [
    {"source_json": "{isto não é json"}, {"source_json": '[{"key": 1}]'}, {"source_json": "5"},
    {"action_json": "{quebrado"}, {"action_json": '{"type": "open_trail"}'}, {"action_json": '{"type": "hackear", "label": "x", "target": {}}'},
    {"priority": "urgentíssima"}, {"feedback": "talvez"}, {"source_json": ""},
])
def test_linha_adulterada_e_pulada_com_warning_sem_conteudo(tmp_path, caplog, values):
    llm = FakeLLM(reply(tip(title="Dica A"), tip(title="Dica B"), tip(title="Dica C")))
    app = build_tips_app(tmp_path, llm)
    seed_basic(app)
    client = TestClient(app, raise_server_exceptions=False)
    started(client, confirm_send=True)
    ids = {t["title"]: t["id"] for t in client.get("/api/tips").json()["tips"]}
    caplog.set_level(logging.WARNING)
    try:
        tamper(app, ids["Dica B"], **values)
    except Exception:  # coluna NOT NULL (title=None): o banco já impede, sem o que testar
        pytest.skip("o banco recusou o valor")
    response = client.get("/api/tips")
    assert response.status_code == 200
    assert [t["title"] for t in response.json()["tips"]] == ["Dica A", "Dica C"]  # a ruim sumiu, as outras ficam
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING and "ignorada" in r.getMessage()]
    assert len(warnings) == 1 and f"Dica {ids['Dica B']} ignorada" in warnings[0]
    for secret in ("isto não é json", "hackear", "urgentíssima", "talvez", "Dica B"):
        assert secret not in caplog.text  # só o id e o tipo do erro


def test_patch_em_linha_adulterada_e_404_e_nao_muda_nada(tmp_path):
    app = build_tips_app(tmp_path, FakeLLM(reply(tip(title="Dica A"))))
    seed_basic(app)
    client = TestClient(app, raise_server_exceptions=False)
    started(client, confirm_send=True)
    tip_id = client.get("/api/tips").json()["tips"][0]["id"]
    tamper(app, tip_id, source_json="{quebrado")
    response = client.patch(f"/api/tips/{tip_id}", json={"feedback": "useful"})
    assert (response.status_code, response.json()["error"]["code"]) == (404, "tip_not_found")
    with app.state.session_factory() as session:
        assert session.get(Tip, tip_id).feedback is None


# --- no_valid_tips: o que caiu e por quê ---


def test_no_valid_tips_traz_a_contagem_por_motivo_e_a_mensagem_do_dominante(tmp_path):
    bad = reply(
        tip(title="A", source_keys=["inventada"]), tip(title="B", source_keys=["tambem.inventada"]),
        tip(title="C", source_keys=["outra.inventada"]), tip(title="D", explanation="Jogue Qxf7# já."),
        tip(title="E", priority="altíssima"),
    )
    llm = FakeLLM(bad)
    app = build_tips_app(tmp_path, llm)
    seed_basic(app)
    client = TestClient(app)
    started(client, confirm_send=True)
    done = generation(client)
    assert (done["state"], done["error"], len(llm.calls)) == ("failed", "no_valid_tips", 2)
    assert done["result"]["outcome"] == "no_valid_tips" and done["result"]["batch"] is None and done["result"]["tips"] == 0
    assert done["result"]["retried"] is True
    assert done["result"]["discard_reasons"] == {"unknown_source": 3, "move_not_in_summary": 1, "malformed": 1}
    assert list(done["result"]["discard_reasons"])[0] == "unknown_source"  # do mais frequente ao menos
    assert [d["title"] for d in done["result"]["discarded"]] == ["A", "B", "C", "D", "E"]
    assert "a maioria citavam fontes que não existem no resumo" in done["message"]
    assert client.get("/api/tips").json()["batch"] is None  # nada foi gravado


@pytest.mark.parametrize("tips,reason,phrase", [
    ([tip(explanation="Perdeu 87% das vezes.")], "number_not_in_summary", "números que não estão no resumo"),
    ([tip(action={"type": "open_trail", "ref": "inventada"})], "unknown_action", "ações que não existem"),
    ([tip(title="")], "malformed", "fora do formato"),
])
def test_cada_motivo_dominante_tem_sua_frase(tmp_path, tips, reason, phrase):
    app = build_tips_app(tmp_path, FakeLLM(reply(*tips)))
    seed_basic(app)
    client = TestClient(app)
    started(client, confirm_send=True)
    done = generation(client)
    assert done["result"]["discard_reasons"] == {reason: 1} and phrase in done["message"]


def test_sucesso_tambem_traz_discard_reasons(tmp_path):
    app = build_tips_app(tmp_path, FakeLLM(reply(tip(title="Boa"), tip(title="Ruim", source_keys=["x"]), tip(title="Ruim2", source_keys=["y"]))))
    seed_basic(app)
    client = TestClient(app)
    started(client, confirm_send=True)
    result = generation(client)["result"]
    assert result["outcome"] == "saved" and result["discard_reasons"] == {"unknown_source": 2}


def test_sem_descartes_o_mapa_e_vazio(tmp_path):
    app = build_tips_app(tmp_path, FakeLLM(reply(tip())))
    seed_basic(app)
    client = TestClient(app)
    started(client, confirm_send=True)
    assert generation(client)["result"]["discard_reasons"] == {}


def test_resposta_invalida_continua_sem_result(tmp_path):
    app = build_tips_app(tmp_path, FakeLLM("lixo", "lixo"))
    seed_basic(app)
    client = TestClient(app)
    started(client, confirm_send=True)
    done = generation(client)
    assert done["error"] == "invalid_response" and done["result"] is None


# --- B1) o log por chamada aparece num uvicorn de verdade ---


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_log_do_provedor_sai_num_uvicorn_real(tmp_path):
    """Sobe o `uvicorn --factory` como no README, com um provedor falso em 127.0.0.1, e lê o stderr dele."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import threading

    class Provider(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("content-length", 0)))
            body = json.dumps({"choices": [{"message": {"content": "texto qualquer"}, "finish_reason": "stop"}]}).encode()
            self.send_response(200)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    provider = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    threading.Thread(target=provider.serve_forever, daemon=True).start()
    db = tmp_path / "uvicorn.db"
    seeded = build_tips_app(tmp_path, FakeLLM(), llm_provider="none", name="uvicorn.db")  # cria e popula o banco
    seed_basic(seeded)
    port = free_port()
    env = {
        **{k: v for k, v in os.environ.items() if not k.startswith(("LLM_", "TIPS_", "DATABASE_"))},
        "DATABASE_URL": f"sqlite:///{db}", "CHESSCOM_USERNAME": "alice", "LLM_PROVIDER": "openai_compat",
        "LLM_MODEL": "modelo-x", "LLM_BASE_URL": f"http://127.0.0.1:{provider.server_address[1]}/v1",
        "LLM_API_KEY": "sk-chave-do-teste", "NO_PROXY": "127.0.0.1", "STOCKFISH_PATH": "/nao/existe",
    }
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:create_app", "--factory", "--port", str(port), "--log-level", "info"],
        cwd=BACKEND, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(300):  # subir leva alguns segundos; a 1ª rota carrega a base de aberturas (~3 s)
            try:
                if httpx.get(f"{base}/api/health", trust_env=False, timeout=30).status_code == 200:
                    break
            except httpx.TransportError:
                time.sleep(0.1)
        else:
            pytest.fail("o uvicorn não subiu")
        httpx.get(f"{base}/api/tips/summary", trust_env=False, timeout=60)  # aquece a base de aberturas
        assert httpx.post(f"{base}/api/tips/generate", json={}, trust_env=False, timeout=60).status_code == 202
        for _ in range(300):
            if httpx.get(f"{base}/api/tips/status", trust_env=False, timeout=30).json()["generation"]["state"] != "running":
                break
            time.sleep(0.1)
    finally:
        server.terminate()
        output, _ = server.communicate(timeout=10)
        provider.shutdown()
    lines = [line for line in output.splitlines() if "app.services.llm" in line]
    # O provedor falso responde texto que não é JSON: o back chama 2 vezes (a nova tentativa). Uma linha por chamada,
    # sem duplicar (a 2ª leva o aviso de nova tentativa, então envia mais bytes).
    assert len(lines) == 2, output
    assert lines[0].split("sent=")[1] != lines[1].split("sent=")[1]
    assert "INFO" in lines[0] and "provider=openai_compat" in lines[0] and "model=modelo-x" in lines[0]
    assert "result=200" in lines[0] and "duration=" in lines[0] and "sent=" in lines[0]
    for private in ("sk-chave-do-teste", "texto qualquer", "rnbqkbnr", "alice"):
        assert all(private not in line for line in lines)
    assert "Uvicorn running" in output  # o log do próprio uvicorn continua normal


# --- B1) configuração: sem duplicar e sem quebrar o dictConfig do uvicorn ---


@pytest.fixture
def clean_logging():
    """Entrega um `isolar()` que esvazia os handlers DENTRO do teste (o pytest põe o dele no início de cada fase)."""
    root, app_logger = logging.getLogger(), logging.getLogger("app")
    saved = (root.handlers[:], root.level, app_logger.handlers[:], app_logger.level, app_logger.propagate)

    def isolate():
        root.handlers, app_logger.handlers = [], []
        app_logger.setLevel(logging.NOTSET)
        return app_logger

    yield isolate
    root.handlers, root.level, app_logger.handlers, app_logger.level, app_logger.propagate = saved


def test_configure_logging_poe_um_handler_so_se_ninguem_tem(clean_logging, capsys):
    app_logger = clean_logging()
    configure_logging()
    configure_logging()  # idempotente
    assert [h.get_name() for h in app_logger.handlers] == [HANDLER_NAME]
    logging.getLogger("app.services.llm").info("linha única")
    err = capsys.readouterr().err
    assert err.count("linha única") == 1 and "INFO app.services.llm" in err


def test_configure_logging_nao_duplica_quando_o_raiz_ja_tem_handler(clean_logging):
    app_logger = clean_logging()
    records = []

    class Collect(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())

    logging.getLogger().addHandler(Collect())
    configure_logging()
    assert app_logger.handlers == []  # o do raiz basta
    logging.getLogger("app.services.llm").info("uma vez")
    assert records == ["uma vez"]


def test_dictconfig_do_uvicorn_nao_desliga_nem_duplica_o_log_do_app(clean_logging, capsys):
    from uvicorn.config import LOGGING_CONFIG

    clean_logging()
    configure_logging()
    logging.config.dictConfig(LOGGING_CONFIG)  # o que o uvicorn faz ao subir
    logging.getLogger("app.services.llm").info("depois do uvicorn")
    logging.getLogger("uvicorn.error").info("log do uvicorn")
    err = capsys.readouterr().err
    assert err.count("depois do uvicorn") == 1
    assert "log do uvicorn" in err
