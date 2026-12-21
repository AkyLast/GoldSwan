# syntax=docker/dockerfile:1
#
# Imagem da API do GoldFish. O contexto de build é a RAIZ do projeto (veja docker-compose.yml e .dockerignore).
#
# Etapas:
#   builder    instala as dependências Python (só as de execução, pelo uv.lock) num ambiente virtual.
#   stockfish  o Stockfish 19 oficial (x86-64), por URL e SHA256 fixos; em arm64 fica só o pacote do Debian.
#   final      Python limpo + Stockfish + o ambiente virtual copiado + o código. Sem uv, sem compilador, sem testes.
#
# Versões base fixadas até a série (3.12) e a versão do Debian (trixie); o patch acompanha a imagem oficial.
# Para atualizar, veja "Atualizar" no README.md (docker compose build --pull).

FROM python:3.12-slim-trixie AS builder

# O uv vem de uma imagem oficial com versão fixa (a mesma usada no desenvolvimento).
COPY --from=ghcr.io/astral-sh/uv:0.9.7 /uv /usr/local/bin/uv

ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /build
# Só os arquivos de dependência primeiro: enquanto eles não mudam, esta camada vem do cache.
COPY backend/pyproject.toml backend/uv.lock backend/.python-version ./
# --frozen: instala exatamente o uv.lock (não resolve nada de novo). --no-dev: sem pytest.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project


FROM python:3.12-slim-trixie AS stockfish-amd64

ADD --checksum=sha256:9defc0d4e55d49c65a6d042f3e571a39fcea499ade6dbe741b53b8c65e03611f \
    https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish-linux-x86-64-universal.tar.gz \
    /tmp/stockfish.tar.gz
RUN mkdir /tmp/extraido /opt/stockfish \
    && tar -xzf /tmp/stockfish.tar.gz -C /tmp/extraido --no-same-owner \
        stockfish/stockfish-linux-x86-64-universal stockfish/Copying.txt stockfish/AUTHORS \
    && install -m 755 /tmp/extraido/stockfish/stockfish-linux-x86-64-universal /opt/stockfish/stockfish \
    && install -m 644 /tmp/extraido/stockfish/Copying.txt /tmp/extraido/stockfish/AUTHORS /opt/stockfish/ \
    && echo uci | /opt/stockfish/stockfish | grep -qx 'id name Stockfish 19'


FROM python:3.12-slim-trixie AS stockfish-arm64

RUN mkdir /opt/stockfish \
    && echo 'arm64: esta imagem usa o Stockfish do pacote do Debian, e não o 19 oficial.' \
        | tee /opt/stockfish/LEIA-ME.txt


FROM stockfish-${TARGETARCH:-amd64} AS stockfish


FROM python:3.12-slim-trixie

# Stockfish do Debian: a reserva (em arm64, o único). O 19 vem da etapa stockfish e ganha por estar no PATH.
RUN apt-get update \
    && apt-get install -y --no-install-recommends stockfish \
    && rm -rf /var/lib/apt/lists/*

# Usuário sem privilégios. /data é a pasta do banco; ela é criada e entregue a esse usuário AQUI, porque um volume
# nomeado novo herda o dono da pasta que já existe na imagem (por isso não há problema de UID/GID).
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
    && mkdir /data \
    && chown app:app /data

COPY --from=builder /opt/venv /opt/venv
COPY --from=stockfish /opt/stockfish /opt/stockfish

ENV PATH="/opt/venv/bin:/opt/stockfish:$PATH" \
    STOCKFISH_FALLBACK_PATH=/usr/games/stockfish \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DATABASE_URL=sqlite:////data/treinador.db

# /app/app/... : o código (inclui prompts/ e aberturas_base/, lidos do disco em execução).
WORKDIR /app
COPY backend/app ./app

USER app
VOLUME ["/data"]
EXPOSE 8000

# Um único processo: o andamento da sincronização e da análise fica em memória (não use --workers).
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
