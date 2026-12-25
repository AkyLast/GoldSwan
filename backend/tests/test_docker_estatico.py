"""Etapa 7: confere os arquivos de Docker SEM o daemon ligado.

O que dá para provar aqui: o compose é válido e tem a forma combinada (uma porta, só em loopback, volume, healthchecks,
`.env` fora da imagem), os Dockerfiles copiam só o que existe e não vazam segredo, o nginx tem o proxy e o fallback da SPA,
o script de backup funciona (com um `docker` de mentira que roda o Python local) e o README não aponta para o nada.
O que NÃO dá: construir a imagem e subir os containers. Isso é o roteiro `docs/docker-verificacao.md`.

Nenhum teste lê o `.env` do usuário: o que precisa de um `.env` usa uma cópia do `.env.example`.
"""

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "docker-compose.yml"
BACKEND_DOCKERFILE = ROOT / "backend" / "Dockerfile"
FRONTEND_DOCKERFILE = ROOT / "frontend" / "Dockerfile"
NGINX = ROOT / "frontend" / "nginx.conf"
DOCKERIGNORE = ROOT / ".dockerignore"
ENV_EXAMPLE = ROOT / ".env.example"
README = ROOT / "README.md"
VERIFICACAO = ROOT / "docs" / "docker-verificacao.md"
SCRIPT = ROOT / "scripts" / "db-docker.sh"


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# --- .dockerignore: o que entra no contexto de build ---


def ignore_rules() -> list[tuple[bool, re.Pattern]]:
    """(negada?, regex) de cada linha do .dockerignore, na ordem. Os padrões valem a partir da raiz do contexto."""
    rules = []
    for line in text(DOCKERIGNORE).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        negated = line.startswith("!")
        pattern = line.lstrip("!").lstrip("/")
        regex, index = "", 0
        while index < len(pattern):
            if pattern.startswith("**/", index):
                regex, index = regex + "(?:.*/)?", index + 3
            elif pattern.startswith("**", index):
                regex, index = regex + ".*", index + 2
            elif pattern[index] == "*":
                regex, index = regex + "[^/]*", index + 1
            elif pattern[index] == "?":
                regex, index = regex + "[^/]", index + 1
            else:
                regex, index = regex + re.escape(pattern[index]), index + 1
        rules.append((negated, re.compile(regex + r"\Z")))
    return rules


def is_ignored(path: str) -> bool:
    """O caminho (ou uma pasta acima dele) casa com um padrão; a última regra que casa decide."""
    parts = path.strip("/").split("/")
    candidates = ["/".join(parts[: size + 1]) for size in range(len(parts))]
    ignored = False
    for negated, regex in ignore_rules():
        if any(regex.match(candidate) for candidate in candidates):
            ignored = not negated
    return ignored


@pytest.mark.parametrize("path", [
    ".env", "backend/.env", ".env.local", "backend/.env.production", ".git/config", "backend/data/treinador.db", "backend/data", "backend/.venv/bin/python",
    "backend/tests/test_x.py", "frontend/node_modules/react/index.js", "frontend/dist/index.html", "memoria/00-INDEX.md",
    "docs/API.md", "README.md", "backups/x.db", "partidas.pgn", "backend/app/__pycache__/x.pyc", "scripts/db-docker.sh",
    "Treinador de Xadrez, 3 temas - Tema claro.html", ".maestri/roles/x/CLAUDE.md",
])
def test_dockerignore_deixa_de_fora_segredo_dado_e_peso(path):
    assert is_ignored(path), path


@pytest.mark.parametrize("path", [
    "backend/app/main.py", "backend/app/prompts/dicas_v2.md", "backend/app/aberturas_base/a.tsv",
    "backend/app/aberturas_base/ORIGEM.md", "backend/pyproject.toml", "backend/uv.lock", "backend/.python-version",
    "frontend/package.json", "frontend/package-lock.json", "frontend/index.html", "frontend/src/main.tsx",
    "frontend/public/favicon.svg", "frontend/nginx.conf", "frontend/tsconfig.json", "frontend/vite.config.ts",
])
def test_dockerignore_deixa_entrar_o_que_o_build_usa(path):
    assert not is_ignored(path), path


# --- Dockerfiles ---


def instructions(dockerfile: Path) -> list[tuple[str, str]]:
    """(instrução, argumentos) de cada linha lógica (junta as continuações com barra)."""
    joined = re.sub(r"\\\n", " ", text(dockerfile))
    found = []
    for line in joined.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            keyword, _, rest = line.partition(" ")
            found.append((keyword.upper(), rest.strip()))
    return found


def final_stage(dockerfile: Path) -> list[tuple[str, str]]:
    items = instructions(dockerfile)
    last_from = max(index for index, (keyword, _) in enumerate(items) if keyword == "FROM")
    return items[last_from:]


@pytest.mark.parametrize("dockerfile", [BACKEND_DOCKERFILE, FRONTEND_DOCKERFILE], ids=["backend", "frontend"])
def test_dockerfile_fixa_versao_base_e_nao_vaza_segredo(dockerfile):
    items = instructions(dockerfile)
    for keyword, args in items:
        if keyword == "FROM":
            image = args.split()[0]
            assert ":" in image and not image.endswith(":latest"), f"imagem sem versão fixada: {image}"
        if keyword in ("ENV", "ARG"):
            assert not re.search(r"KEY|TOKEN|SECRET|PASSWORD|CHESSCOM|LLM_", args, re.IGNORECASE), args
        if keyword == "ADD":
            assert not args.startswith("http"), "ADD de URL: baixa código sem conferência"
        if keyword == "COPY" and "--from" not in args:
            sources = [part for part in args.split() if not part.startswith("--")][:-1]
            assert not any(src in (".", "./", ".env") or src.endswith("/.env") for src in sources), args
    assert text(dockerfile).startswith("# syntax=docker/dockerfile:1")


@pytest.mark.parametrize("dockerfile", [BACKEND_DOCKERFILE, FRONTEND_DOCKERFILE], ids=["backend", "frontend"])
def test_todo_copy_aponta_para_arquivo_que_existe_e_que_o_dockerignore_nao_corta(dockerfile):
    copied = 0
    for keyword, args in instructions(dockerfile):
        if keyword != "COPY" or "--from" in args:
            continue
        sources = [part for part in args.split() if not part.startswith("--")][:-1]
        for source in sources:
            assert (ROOT / source).exists(), f"COPY de {source}, que não existe"
            assert not is_ignored(source), f"COPY de {source}, mas o .dockerignore o tira do contexto"
            copied += 1
    assert copied >= 3


def test_imagem_da_api_roda_sem_root_com_stockfish_e_uvicorn_de_processo_unico():
    items = instructions(BACKEND_DOCKERFILE)
    final = final_stage(BACKEND_DOCKERFILE)
    keywords = [keyword for keyword, _ in final]
    user = [args for keyword, args in final if keyword == "USER"]
    assert user and user[-1] not in ("root", "0") and keywords.index("USER") < keywords.index("CMD")
    commands = " ".join(args for keyword, args in final if keyword == "RUN")
    assert "apt-get install" in commands and "--no-install-recommends" in commands and "stockfish" in commands
    assert "rm -rf /var/lib/apt/lists" in commands
    assert "uv" not in commands.split() and not any("pytest" in args for _, args in items)  # sem uv nem testes na final
    builder = " ".join(args for keyword, args in items if keyword == "RUN")
    assert "uv sync --frozen --no-dev" in builder  # só o que está no uv.lock, sem pytest
    cmd = json.loads(next(args for keyword, args in final if keyword == "CMD"))
    assert cmd[:2] == ["uvicorn", "app.main:create_app"] and "--factory" in cmd
    assert "--workers" not in cmd and "--reload" not in cmd  # o andamento fica em memória: um processo só
    assert cmd[cmd.index("--port") + 1] == "8000"
    # /data é criada e entregue ao usuário na imagem (é o que dá o dono certo ao volume nomeado novo)
    assert re.search(r"mkdir /data.*chown app:app /data", " ".join(args for keyword, args in final if keyword == "RUN"))
    env = " ".join(args for keyword, args in final if keyword == "ENV")
    assert "DATABASE_URL=sqlite:////data/treinador.db" in env and "PYTHONDONTWRITEBYTECODE=1" in env


def test_imagem_do_front_compila_com_lockfile_e_serve_com_nginx_sem_root():
    items = instructions(FRONTEND_DOCKERFILE)
    runs = [args for keyword, args in items if keyword == "RUN"]
    assert any("npm ci" in run for run in runs) and any("npm run build" in run for run in runs)
    final = final_stage(FRONTEND_DOCKERFILE)
    assert final[0][1].startswith("nginxinc/nginx-unprivileged:")
    copies = [args for keyword, args in final if keyword == "COPY"]
    assert any("frontend/nginx.conf /etc/nginx/conf.d/default.conf" in copy for copy in copies)
    assert any("--from=build /src/dist /usr/share/nginx/html" in copy for copy in copies)
    assert ("EXPOSE", "8080") in final


# --- nginx ---


def test_healthcheck_da_api_usa_um_host_que_a_protecao_aceita():
    """app/security.py recusa Host desconhecido: o healthcheck do compose (direto na api) tem de usar um local."""
    from urllib.parse import urlparse

    from app.security import LOCAL_HOSTS, host_without_port

    compose = text(COMPOSE)
    url = re.search(r"urlopen\('(http://[^']+)'", compose).group(1)
    assert urlparse(url).path == "/api/health" and host_without_port(urlparse(url).netloc) in LOCAL_HOSTS


def nginx_block(code: str, header: str) -> str:
    return re.search(re.escape(header) + r" \{(.*?)\n    \}", code, re.S).group(1)


def test_nginx_nao_loga_a_query_nem_a_fen_de_nenhum_log():
    """Privacidade (etapa 8): `request: "GET /api/engine/eval?fen=..."` iria ao access_log e ao error_log."""
    code = re.sub(r"#.*", "", text(NGINX))
    format_line = re.search(r"log_format goldfish ('[^']*');", code).group(1)
    assert "$uri" in format_line and "$request_method" in format_line
    for forbidden in ("$request ", "$request\"", "$request'", "$args", "$query_string", "$request_uri"):
        assert forbidden not in format_line + " "
    assert "access_log /var/log/nginx/access.log goldfish;" in code  # e nenhum access_log com o formato padrão
    assert len(re.findall(r"access_log ", code)) == 1
    engine = nginx_block(code, "location /api/engine/")
    assert "error_log /var/log/nginx/error.log crit;" in engine  # o error_log traz a linha da requisição com a query
    assert "error_log" not in nginx_block(code, "location /api/")  # os outros /api seguem diagnosticáveis


def test_nginx_blocos_api_e_api_engine_sao_iguais_fora_o_error_log():
    code = re.sub(r"#.*", "", text(NGINX))
    engine = [line.strip() for line in nginx_block(code, "location /api/engine/").splitlines() if line.strip()]
    api = [line.strip() for line in nginx_block(code, "location /api/").splitlines() if line.strip()]
    assert [line for line in engine if not line.startswith("error_log")] == api


def test_nginx_repassa_o_host_e_os_cabecalhos_do_navegador_que_o_back_confere():
    """app/security.py valida `Host` e `Sec-Fetch-Site`: o nginx repassa o Host (sem porta) e não apaga o resto."""
    code = re.sub(r"#.*", "", text(NGINX))
    for block in ("location /api/", "location /api/engine/"):
        body = nginx_block(code, block)
        assert "proxy_set_header Host $host;" in body
        assert "Sec-Fetch" not in body and "proxy_pass_request_headers off" not in body  # os cabeçalhos do navegador seguem


def test_nginx_serve_a_spa_e_repassa_a_api():
    conf = text(NGINX)
    code = re.sub(r"#.*", "", conf)
    assert code.count("{") == code.count("}")
    for line in code.splitlines():
        line = line.strip()
        assert not line or line.endswith((";", "{", "}")), f"diretiva sem ponto e vírgula: {line}"
    assert "listen 8080;" in code
    assert re.search(r"location /api/ \{[^}]*set \$api_upstream http://api:8000;[^}]*proxy_pass \$api_upstream;", code, re.S)
    assert "resolver 127.0.0.11" in code  # o nome `api` é resolvido a cada uso, não só ao subir
    assert re.search(r"proxy_pass \$api_upstream;", code) and not re.search(r"proxy_pass [^$]*api_upstream/", code)
    assert re.search(r"location / \{[^}]*try_files \$uri \$uri/ /index\.html;", code, re.S)  # fallback da SPA
    assert re.search(r"location /assets/ \{[^}]*expires 1y;", code, re.S)
    assert "nosniff" in code and "X-Frame-Options" in code
    assert "http://" not in code.replace("http://api:8000", "")  # nenhum destino externo


# --- docker-compose.yml: texto (vale sem o Docker instalado) ---


def test_compose_texto_tem_a_forma_combinada():
    compose = text(COMPOSE)
    code = re.sub(r"(?m)^\s*#.*$", "", compose)
    assert re.search(r"(?m)^name: goldfish$", code)
    assert set(re.findall(r"(?m)^  ([a-z]+):$", code.split("services:")[1].split("\nvolumes:")[0])) == {"api", "web"}
    web = code.split("\n  web:")[1].split("\nvolumes:")[0]
    api = code.split("\n  api:")[1].split("\n  web:")[0]
    assert '"${GOLDFISH_BIND:-127.0.0.1}:${GOLDFISH_PORT:-8080}:8080"' in web  # loopback por padrão, uma só porta
    assert "ports:" not in api and 'expose:\n      - "8000"' in api  # a api não publica porta
    assert "env_file: .env" in api
    assert "DATABASE_URL: sqlite:////data/treinador.db" in api and 'STOCKFISH_PATH: ""' in api
    assert "- data:/data" in api and re.search(r"(?m)^volumes:\s*\n  data:\s*$", code)
    assert "/api/health" in api and "healthcheck:" in web
    assert "condition: service_healthy" in web
    assert api.count("restart: unless-stopped") == 1 and web.count("restart: unless-stopped") == 1
    assert "host.docker.internal:host-gateway" in api
    assert "init: true" in api and "no-new-privileges:true" in api and "cap_drop:\n      - ALL" in api
    for danger in ("privileged", "network_mode", "docker.sock", "pid: host", "cap_add"):
        assert danger not in code, danger
    # nenhuma chave nem usuário real no compose: tudo vem do .env em execução
    assert not re.search(r"sk-|ANTHROPIC|LLM_API_KEY|CHESSCOM_USERNAME", code)


def test_compose_nao_usa_bind_mount_do_projeto_nem_monta_o_env():
    code = re.sub(r"(?m)^\s*#.*$", "", text(COMPOSE))
    assert not re.search(r"(?m)^\s+- \.{0,2}/", code)  # nenhum volume do tipo "- ./pasta:/destino"
    assert "- .env:" not in code


# --- docker-compose.yml: resolvido pelo próprio Compose (precisa só do CLI, não do daemon) ---


def compose_available() -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "compose", "version"], capture_output=True).returncode == 0


needs_compose = pytest.mark.skipif(not compose_available(), reason="docker compose não instalado")


def resolved_config(tmp_path: Path, extra_env: dict[str, str] | None = None, project_files: bool = True) -> dict:
    """`docker compose config --format json` numa cópia mínima do projeto com um .env de EXEMPLO (nunca o do usuário)."""
    project = tmp_path / "projeto"
    (project / "backend").mkdir(parents=True)
    (project / "frontend").mkdir()
    shutil.copy(COMPOSE, project / "docker-compose.yml")
    shutil.copy(BACKEND_DOCKERFILE, project / "backend" / "Dockerfile")
    shutil.copy(FRONTEND_DOCKERFILE, project / "frontend" / "Dockerfile")
    if project_files:
        example = text(ENV_EXAMPLE).replace("CHESSCOM_USERNAME=\n", "CHESSCOM_USERNAME=seu_usuario\n")
        (project / ".env").write_text(example, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GOLDFISH_", "COMPOSE_", "DOCKER_CONFIG"))}
    env.update(extra_env or {})
    done = subprocess.run(
        ["docker", "compose", "config", "--format", "json"], cwd=project, env=env, capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@needs_compose
def test_compose_resolvido_uma_porta_so_em_loopback_e_api_sem_porta(tmp_path):
    config = resolved_config(tmp_path)
    assert config["name"] == "goldfish" and set(config["services"]) == {"api", "web"}
    ports = config["services"]["web"]["ports"]
    assert [(p["host_ip"], p["published"], p["target"]) for p in ports] == [("127.0.0.1", "8080", 8080)]
    assert "ports" not in config["services"]["api"] and config["services"]["api"]["expose"] == ["8000"]


@needs_compose
def test_compose_resolvido_porta_e_endereco_vem_do_env(tmp_path):
    config = resolved_config(tmp_path, {"GOLDFISH_PORT": "18081", "GOLDFISH_BIND": "0.0.0.0"})
    port = config["services"]["web"]["ports"][0]
    assert (port["host_ip"], port["published"]) == ("0.0.0.0", "18081")


@needs_compose
def test_compose_resolvido_env_do_app_banco_no_volume_e_stockfish_da_imagem(tmp_path):
    api = resolved_config(tmp_path)["services"]["api"]
    env = api["environment"]
    assert env["DATABASE_URL"] == "sqlite:////data/treinador.db" and env["STOCKFISH_PATH"] == ""  # vencem o que vier do .env
    assert env["CHESSCOM_USERNAME"] == "seu_usuario" and env["LLM_PROVIDER"] == "none"  # o resto do .env chega igual
    assert {"ANALYSIS_DEPTH", "ANALYSIS_WORKERS", "PUZZLE_MIN_CLASS", "TIPS_MAX"} <= set(env)
    assert api["volumes"] == [{"type": "volume", "source": "data", "target": "/data", "volume": {}}]
    assert api["restart"] == "unless-stopped" and api["init"] is True


@needs_compose
def test_compose_resolvido_healthchecks_e_ordem_de_subida(tmp_path):
    services = resolved_config(tmp_path)["services"]
    api_check = services["api"]["healthcheck"]
    assert api_check["test"][:3] == ["CMD", "python", "-c"] and "/api/health" in api_check["test"][3]
    assert services["web"]["depends_on"]["api"]["condition"] == "service_healthy"
    assert "healthcheck" in services["web"] and services["web"]["restart"] == "unless-stopped"


@needs_compose
def test_compose_sem_env_falha_em_vez_de_subir_sem_configuracao(tmp_path):
    project = tmp_path / "sem-env"
    (project / "backend").mkdir(parents=True)
    (project / "frontend").mkdir()
    shutil.copy(COMPOSE, project / "docker-compose.yml")
    done = subprocess.run(["docker", "compose", "config"], cwd=project, capture_output=True, text=True, timeout=60)
    assert done.returncode != 0 and ".env" in done.stderr


# --- .env.example, README e roteiro ---


def env_example_names() -> set[str]:
    return set(re.findall(r"(?m)^#?\s*([A-Z][A-Z0-9_]{2,})=", text(ENV_EXAMPLE)))


def test_env_example_tem_toda_variavel_que_o_app_le_e_as_do_docker():
    config = text(ROOT / "backend" / "app" / "config.py")
    read = set(re.findall(r'"([A-Z][A-Z0-9_]{2,})"', config.split("def _load_settings")[1].split("def read_int")[0]))
    assert {"CHESSCOM_USERNAME", "DATABASE_URL", "LLM_PROVIDER", "TIPS_KEY_POSITIONS"} <= read
    assert read <= env_example_names(), read - env_example_names()
    assert {"GOLDFISH_PORT", "GOLDFISH_BIND"} <= env_example_names()


def test_env_example_nao_traz_usuario_nem_chave():
    for line in text(ENV_EXAMPLE).splitlines():
        if line.startswith(("CHESSCOM_USERNAME=", "LLM_API_KEY=")):
            assert line.endswith("="), line  # em branco
    assert not re.search(r"sk-[A-Za-z0-9]|AKIA", text(ENV_EXAMPLE))


def test_readme_documenta_toda_variavel_do_env_example():
    readme = text(README)
    missing = [name for name in sorted(env_example_names()) if f"| `{name}` |" not in readme]  # uma linha da tabela de configuração
    assert missing == []


def slug(heading: str) -> str:
    """O âncora que o GitHub gera: minúsculas, sem pontuação, espaços viram hífen."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


@pytest.mark.parametrize("document", [README, VERIFICACAO], ids=["README", "docker-verificacao"])
def test_links_relativos_e_ancoras_apontam_para_algo_que_existe(document):
    content = text(document)
    content_no_code = re.sub(r"```.*?```", "", content, flags=re.S)
    anchors = {slug(m.group(1)) for m in re.finditer(r"(?m)^#{1,6} (.+)$", content_no_code)}
    checked = 0
    for target in re.findall(r"\]\(([^)\s]+)\)", content_no_code):
        if target.startswith(("http://", "https://", "mailto:")):
            continue
        path, _, anchor = target.partition("#")
        if path:
            assert (document.parent / path).exists(), f"{document.name}: link para {path}, que não existe"
        else:
            assert anchor in anchors, f"{document.name}: âncora #{anchor} sem título correspondente"
        checked += 1
    assert checked >= 3 or document is VERIFICACAO


def test_readme_cobre_o_que_o_brief_pede():
    readme = text(README)
    for heading in (
        "Início rápido com Docker", "Rodar sem Docker, para desenvolver", "Configuração (`.env`)", "Fluxo de uso real",
        "Privacidade", "Dados e backup", "Testes", "Estrutura de pastas", "Solução de problemas",
        "Créditos e licenças de dados", "Licença do projeto", "Abrir para a rede local",
    ):
        assert f"## {heading}" in readme or f"### {heading}" in readme, heading
    assert "docker compose up -d --build" in readme and "cp .env.example .env" in readme
    assert "127.0.0.1:8080" in readme and "host.docker.internal" in readme
    assert "AGPL-3.0-or-later" in readme and "GNU AFFERO GENERAL PUBLIC LICENSE" in text(ROOT / "LICENSE")  # a licença é decisão do dono
    for credit in ("lichess-org/chess-openings", "CC0", "GPL", "Chess.com"):
        assert credit in readme, credit


def test_readme_e_roteiro_sem_dado_pessoal_nem_chave():
    for document in (README, VERIFICACAO, ENV_EXAMPLE, COMPOSE, SCRIPT):
        content = text(document)
        assert not re.search(r"sk-[A-Za-z0-9]{8}|[\w.+-]+@[\w-]+\.[\w.]+|AKIA[0-9A-Z]{8}", content), document.name
    assert "seu_usuario" in text(README)


def test_roteiro_de_verificacao_tem_todos_os_passos_e_resultado_esperado():
    roteiro = text(VERIFICACAO)
    steps = re.findall(r"(?m)^## (\d+)\. ", roteiro)
    assert steps == [str(n) for n in range(0, 18)]
    assert roteiro.count("Esperado") >= 14 and "goldfish-verif" in roteiro and "18080" in roteiro
    assert "Não rode na pasta do projeto do usuário" in roteiro


# --- scripts/db-docker.sh, com um `docker` de mentira ---

FAKE_DOCKER = """#!/usr/bin/env bash
# Finge `docker compose ...`: registra a chamada e, no `run`, executa o Python local sobre uma pasta de teste.
echo "$*" >> "$STUB_LOG"
[ "$1" = compose ] && shift
sub="$1"; shift
case "$sub" in
    run)
        while [ "$1" != api ]; do shift; done; shift
        [ "$1" = python ] && shift
        [ -n "${STUB_FAIL:-}" ] && exit 1
        GOLDFISH_DATA="$STUB_DATA" exec "$STUB_PYTHON" "$@"
        ;;
    stop|down) exit 0 ;;
    *) echo "subcomando inesperado: $sub" >&2; exit 9 ;;
esac
"""


@pytest.fixture
def sandbox(tmp_path):
    """Uma "raiz de projeto" temporária com o script, o `docker` falso e a pasta que faz de volume /data."""
    project = tmp_path / "projeto"
    (project / "scripts").mkdir(parents=True)
    shutil.copy(SCRIPT, project / "scripts" / "db-docker.sh")
    data = tmp_path / "volume"
    data.mkdir()
    fake = tmp_path / "docker"
    fake.write_text(FAKE_DOCKER, encoding="utf-8")
    fake.chmod(0o755)
    log = tmp_path / "calls.log"
    log.write_text("")

    def run(*args: str, stdin: str = "", fail: bool = False) -> subprocess.CompletedProcess:
        env = {
            **os.environ, "DOCKER": str(fake), "STUB_LOG": str(log), "STUB_DATA": str(data), "STUB_PYTHON": sys.executable,
            **({"STUB_FAIL": "1"} if fail else {}),
        }
        return subprocess.run(
            ["bash", str(project / "scripts" / "db-docker.sh"), *args], cwd=project, env=env, input=stdin,
            capture_output=True, text=True, timeout=60,
        )

    def calls() -> list[str]:
        return [line for line in log.read_text().splitlines() if line]

    return type("Sandbox", (), {"project": project, "data": data, "run": staticmethod(run), "calls": staticmethod(calls)})


def make_db(path: Path, rows: list[str], keep_open: bool = False):
    """Banco em modo WAL com as linhas dadas. `keep_open`: deixa a conexão aberta (parte dos dados fica só no -wal)."""
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("create table if not exists t (v text)")
    connection.executemany("insert into t values (?)", [(row,) for row in rows])
    connection.commit()
    if keep_open:
        return connection
    connection.close()
    return None


def read_rows(path: Path) -> list[str]:
    connection = sqlite3.connect(path)
    try:
        return [row[0] for row in connection.execute("select v from t order by rowid")]
    finally:
        connection.close()


def test_script_tem_sintaxe_valida_e_e_executavel():
    assert os.access(SCRIPT, os.X_OK)
    assert subprocess.run(["bash", "-n", str(SCRIPT)], capture_output=True).returncode == 0
    assert text(SCRIPT).startswith("#!/usr/bin/env bash") and "set -euo pipefail" in text(SCRIPT)


def test_backup_copia_o_banco_inclusive_o_que_ainda_esta_so_no_wal(sandbox):
    connection = make_db(sandbox.data / "treinador.db", ["a", "b", "c"], keep_open=True)  # como uma api ligada
    try:
        assert (sandbox.data / "treinador.db-wal").stat().st_size > 0  # os dados estão no -wal, não no arquivo principal
        done = sandbox.run("backup", "meu.db")
        assert done.returncode == 0, done.stderr
        saved = sandbox.project / "meu.db"
        assert saved.read_bytes()[:15] == b"SQLite format 3"
        assert read_rows(saved) == ["a", "b", "c"]
        assert not (sandbox.project / "meu.db-wal").exists() or (sandbox.project / "meu.db-wal").stat().st_size == 0
    finally:
        connection.close()
    assert any("run --rm --no-deps -T api python -c" in call for call in sandbox.calls())


def test_backup_sem_nome_vai_para_backups_com_data_e_nao_sobrescreve(sandbox):
    make_db(sandbox.data / "treinador.db", ["x"])
    done = sandbox.run("backup")
    assert done.returncode == 0 and "backups/goldfish-" in done.stdout
    [saved] = list((sandbox.project / "backups").glob("goldfish-*.db"))
    assert re.fullmatch(r"goldfish-\d{8}-\d{6}\.db", saved.name) and read_rows(saved) == ["x"]
    again = sandbox.run("backup", str(saved.relative_to(sandbox.project)))
    assert again.returncode != 0 and "já existe" in again.stderr and read_rows(saved) == ["x"]


def test_backup_que_falha_nao_deixa_arquivo_pela_metade(sandbox):
    done = sandbox.run("backup", "falho.db", fail=True)
    assert done.returncode != 0 and "não consegui copiar o banco" in done.stderr
    assert not (sandbox.project / "falho.db").exists()
    empty = sandbox.run("backup", "vazio.db")  # sem banco nenhum no volume
    assert empty.returncode != 0 and not (sandbox.project / "vazio.db").exists()


def test_restore_troca_o_banco_guarda_o_anterior_e_limpa_wal_e_shm(sandbox):
    old = make_db(sandbox.data / "treinador.db", ["velho"], keep_open=True)
    new_file = sandbox.project / "novo.db"
    make_db(new_file, ["n1", "n2"])
    old.close()
    (sandbox.data / "treinador.db-wal").write_bytes(b"resto")
    (sandbox.data / "treinador.db-shm").write_bytes(b"resto")
    done = sandbox.run("restore", "novo.db")
    assert done.returncode == 0, done.stderr
    assert read_rows(sandbox.data / "treinador.db") == ["n1", "n2"]
    assert not (sandbox.data / "treinador.db-wal").exists() and not (sandbox.data / "restaurando.tmp").exists()
    [safety] = list((sandbox.project / "backups").glob("antes-de-restaurar-*.db"))
    assert read_rows(safety) == ["velho"]  # o banco anterior ficou guardado
    calls = sandbox.calls()
    assert calls.index("compose stop api") < min(i for i, c in enumerate(calls) if "python -c" in c)  # para a api antes de mexer


def test_restore_em_volume_vazio_funciona_sem_backup_de_seguranca(sandbox):
    make_db(sandbox.project / "novo.db", ["so"])
    done = sandbox.run("restore", "novo.db")
    assert done.returncode == 0 and "não havia banco para guardar antes" in done.stdout
    assert read_rows(sandbox.data / "treinador.db") == ["so"]
    assert not list((sandbox.project / "backups").glob("antes-*")) if (sandbox.project / "backups").exists() else True


def test_restore_recusa_arquivo_que_nao_e_sqlite_sem_parar_a_api(sandbox):
    (sandbox.project / "lixo.db").write_text("isto não é um banco")
    done = sandbox.run("restore", "lixo.db")
    assert done.returncode != 0 and "não é um banco SQLite" in done.stderr
    assert sandbox.calls() == []  # nem chegou a chamar o Docker
    assert sandbox.run("restore", "naoexiste.db").returncode != 0
    assert sandbox.run("restore").returncode != 0


def test_restore_recusa_banco_com_gravacoes_pendentes_no_wal(sandbox):
    connection = make_db(sandbox.project / "vivo.db", ["a"], keep_open=True)  # um servidor ainda usando o arquivo
    try:
        done = sandbox.run("restore", "vivo.db")
        assert done.returncode != 0 and "gravações pendentes" in done.stderr and "Pare o servidor" in done.stderr
        assert sandbox.calls() == []
    finally:
        connection.close()


def test_restore_de_arquivo_corrompido_mantem_o_banco_atual(sandbox):
    make_db(sandbox.data / "treinador.db", ["intacto"])
    (sandbox.project / "quebrado.db").write_bytes(b"SQLite format 3\x00" + os.urandom(4096))
    done = sandbox.run("restore", "quebrado.db")
    assert done.returncode != 0 and "o banco anterior foi mantido" in done.stderr
    assert read_rows(sandbox.data / "treinador.db") == ["intacto"]
    assert not (sandbox.data / "restaurando.tmp").exists()


def test_reset_so_apaga_se_digitar_apagar(sandbox):
    cancelled = sandbox.run("reset", stdin="nao\n")
    assert cancelled.returncode != 0 and "cancelado" in cancelled.stderr
    assert not any("down" in call for call in sandbox.calls())
    erased = sandbox.run("reset", stdin="apagar\n")
    assert erased.returncode == 0 and "compose down -v" in sandbox.calls()
    assert sandbox.run("reset", stdin="").returncode != 0  # fim da entrada sem resposta também cancela


def test_script_sem_comando_mostra_ajuda_e_comando_desconhecido_falha(sandbox):
    helped = sandbox.run()
    assert helped.returncode == 0 and "backup" in helped.stdout and "restore" in helped.stdout and "reset" in helped.stdout
    assert sandbox.run("explodir").returncode == 2
    assert sandbox.calls() == []
