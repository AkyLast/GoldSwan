"""app/security.py: requisição de outro site (Sec-Fetch-Site) e Host estranho (DNS rebinding) levam 403 em TODO o /api."""

import pytest
from fastapi.testclient import TestClient

from app import security
from app.config import Settings, load_settings
from app.main import create_app
from app.security import host_without_port, parse_allowed_hosts

LOCAL = {"Host": "127.0.0.1:8000"}


@pytest.fixture
def client(tmp_path):
    app = create_app(Settings(username="alice", database_url=f"sqlite:///{tmp_path / 's.db'}"))
    with TestClient(app) as test_client:
        yield test_client


def get(client, path="/api/health", **headers):
    return client.get(path, headers=headers)


# ---- Sec-Fetch-Site (CSRF / navegação entre sites)

@pytest.mark.parametrize("site", ["cross-site", "same-site", "CROSS-SITE", "qualquer-coisa", ""])
def test_chamada_de_outro_site_leva_403(client, site):
    response = get(client, "/api/stats/summary", **{"Sec-Fetch-Site": site}, **LOCAL)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden_origin"


@pytest.mark.parametrize("site", ["same-origin", "none", "Same-Origin"])
def test_mesma_origem_e_digitar_o_endereco_passam(client, site):
    assert get(client, "/api/health", **{"Sec-Fetch-Site": site}, **LOCAL).status_code == 200


def test_sem_sec_fetch_site_passa_curl_healthcheck_e_testes(client):
    assert get(client, "/api/health", **LOCAL).status_code == 200  # healthcheck do compose: Host 127.0.0.1:8000
    assert client.get("/api/health").status_code == 200  # TestClient puro (Host testserver, só nos testes)


@pytest.mark.parametrize("method", ["get", "post", "put", "delete"])
def test_todos_os_metodos_e_rotas_sao_cobertos(client, method):
    for path in ("/api/sync", "/api/engine/eval?fen=x", "/api/games", "/rota-que-nao-existe"):
        response = getattr(client, method)(path, headers={"Sec-Fetch-Site": "cross-site", **LOCAL})
        assert response.status_code == 403, (method, path)


def test_recusa_acontece_antes_da_rota_nada_e_executado(client):
    response = client.post("/api/sync", headers={"Sec-Fetch-Site": "cross-site", **LOCAL})
    assert response.status_code == 403
    assert client.get("/api/sync").json()["state"] == "idle"  # a sincronização não chegou a começar


# ---- Host (DNS rebinding)

@pytest.mark.parametrize("host", ["evil.com", "evil.com:8000", "127.0.0.1.evil.com", "localhost.evil.com:80",
                                  "192.168.0.10:8000", "", "local host", "localhost@evil.com", "localhost/", "[::2]",
                                  "notlocalhost", "evil.localhost", "x127.0.0.1", "evil-localhost:8000"])
def test_host_estranho_leva_403(client, host):
    response = get(client, "/api/health", Host=host)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden_host"


@pytest.mark.parametrize("host", ["localhost", "localhost:8000", "LOCALHOST:5173", "127.0.0.1", "127.0.0.1:8080",
                                  "[::1]", "[::1]:8000", "localhost."])
def test_hosts_locais_passam_com_qualquer_porta(client, host):
    assert get(client, "/api/health", Host=host).status_code == 200


def test_o_nginx_do_docker_repassa_o_host_sem_porta_e_funciona(client):
    assert get(client, "/api/health", Host="127.0.0.1", **{"Sec-Fetch-Site": "same-origin"}).status_code == 200


def test_rebinding_pagina_do_atacante_apontando_para_127_0_0_1(client):
    """Para o navegador é 'a mesma origem' (Sec-Fetch-Site: same-origin), mas o Host continua sendo o do atacante."""
    response = get(client, "/api/engine/status", Host="evil.example:8000", **{"Sec-Fetch-Site": "same-origin"})
    assert response.status_code == 403 and response.json()["error"]["code"] == "forbidden_host"


def test_dois_cabecalhos_host_sao_recusados(client):
    import httpx

    request = httpx.Request("GET", "http://testserver/api/health", headers=[("Host", "localhost"), ("Host", "evil.com")])
    assert client.send(request).status_code == 403


def test_resposta_de_recusa_nao_ecoa_o_que_veio_na_requisicao(client):
    body = get(client, "/api/health", Host="evil.com").text
    assert "evil" not in body


# ---- Origin (POST de navegador sem Sec-Fetch-Site)

@pytest.mark.parametrize("origin", ["http://evil.com", "https://evil.com:8443", "null", "http://localhost.evil.com",
                                    "http://127.0.0.1.evil.com", "http://192.168.0.10:8000", "file://", "ftp://localhost",
                                    "localhost", "", "http://localhost:5173/caminho", "http://localhost@evil.com",
                                    "http://evil.localhost", "http://notlocalhost:5173", "http://x127.0.0.1"])
def test_origin_de_outro_site_leva_403_mesmo_sem_sec_fetch_site(client, origin):
    response = client.post("/api/sync", headers={"Origin": origin, **LOCAL})
    assert response.status_code == 403, origin
    assert response.json()["error"]["code"] == "forbidden_origin"
    assert client.get("/api/sync").json()["state"] == "idle"


@pytest.mark.parametrize("origin", ["http://localhost:5173", "http://127.0.0.1:5173", "http://[::1]:5173",
                                    "http://localhost", "https://localhost:8443", "http://LOCALHOST:5173"])
def test_origin_local_passa_vite_em_dev_e_nginx_local(client, origin):
    assert client.post("/api/sync", headers={"Origin": origin, **LOCAL}).status_code in (200, 202)


def test_sem_origin_passa_curl_e_testes(client):
    assert client.post("/api/sync", headers=LOCAL).status_code in (200, 202)


def test_dois_cabecalhos_origin_sao_recusados(client):
    import httpx

    request = httpx.Request("POST", "http://testserver/api/sync", headers=[("Host", "localhost"), ("Origin", "http://localhost:5173"), ("Origin", "http://localhost:5173")])
    assert client.send(request).status_code == 403


def test_origin_do_nome_da_rede_local_so_vale_em_api_allowed_hosts(tmp_path):
    local = {"Host": "meupc.local", "Origin": "http://meupc.local:8080"}
    default = TestClient(create_app(Settings(username="alice", database_url=f"sqlite:///{tmp_path / 'o1.db'}")))
    with default as client:
        assert client.post("/api/sync", headers=local).status_code == 403
        assert client.post("/api/sync", headers={**LOCAL, "Origin": local["Origin"]}).status_code == 403
    extended = TestClient(create_app(Settings(username="alice", database_url=f"sqlite:///{tmp_path / 'o2.db'}",
                                              api_allowed_hosts=("meupc.local",))))
    with extended as client:
        assert client.post("/api/sync", headers=local).status_code in (200, 202)
        assert client.post("/api/sync", headers={**local, "Origin": "http://evil.com"}).status_code == 403


def test_origin_valido_nao_dispensa_um_sec_fetch_site_de_outro_site(client):
    headers = {"Origin": "http://localhost:5173", "Sec-Fetch-Site": "cross-site", **LOCAL}
    assert client.post("/api/sync", headers=headers).status_code == 403


def test_o_proxy_do_vite_mantem_o_host_do_navegador():
    from pathlib import Path

    config = (Path(__file__).resolve().parents[2] / "frontend" / "vite.config.ts").read_text()
    assert "changeOrigin: false" in config and "changeOrigin: true" not in config
    assert "'/api': 'http" not in config and '"/api": "http' not in config


# ---- API_ALLOWED_HOSTS

def test_hosts_extras_do_env_valem(tmp_path):
    app = create_app(Settings(username="alice", database_url=f"sqlite:///{tmp_path / 'h.db'}",
                              api_allowed_hosts=("meupc.local", "192.168.0.10")))
    with TestClient(app) as client:
        for host in ("meupc.local", "MEUPC.local:8080", "192.168.0.10:8080", "localhost"):
            assert get(client, "/api/health", Host=host).status_code == 200, host
        assert get(client, "/api/health", Host="outro.local").status_code == 403


def test_a_lista_padrao_nao_inclui_o_testserver():
    """O 'testserver' só é aceito porque tests/conftest.py o acrescenta durante os testes."""
    import importlib

    fresh = importlib.reload(security)
    try:
        assert fresh.LOCAL_HOSTS == ("localhost", "127.0.0.1", "[::1]")
    finally:
        security.LOCAL_HOSTS = (*security.LOCAL_HOSTS, "testserver")  # o fixture autouse desfaz ao terminar


def test_env_le_e_valida_api_allowed_hosts(tmp_path):
    env = tmp_path / ".env"
    env.write_text("API_ALLOWED_HOSTS= MeuPC.local , 192.168.0.10,,::1\n")
    assert load_settings(env).api_allowed_hosts == ("meupc.local", "192.168.0.10", "[::1]")
    env.write_text("")
    assert load_settings(env).api_allowed_hosts == ()
    for bad in ("http://meupc.local", "meupc.local:8000", "*.local", "a b", "meupc.local/"):
        env.write_text(f"API_ALLOWED_HOSTS={bad}\n")
        with pytest.raises(ValueError, match="API_ALLOWED_HOSTS"):
            load_settings(env)


def test_funcoes_de_apoio():
    assert host_without_port("Localhost:8000") == "localhost"
    assert host_without_port("[::1]:80") == "[::1]"
    assert host_without_port("a.b-c.d.") == "a.b-c.d"
    assert host_without_port("evil.com/x") is None and host_without_port(" ") is None
    assert parse_allowed_hosts("") == () and parse_allowed_hosts("a.com,a.com") == ("a.com",)
