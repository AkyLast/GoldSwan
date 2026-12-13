#!/usr/bin/env bash
set -euo pipefail

versao="${1:?uso: imagens.sh VERSAO}"
raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$raiz"

repositorio="${GOLDFISH_REPOSITORIO:-ghcr.io/akylast/goldswan}"
fonte="${GOLDFISH_FONTE:-https://github.com/AkyLast/GoldSwan}"
porta="${GOLDFISH_PORTA_TESTE:-19080}"
projeto="goldswan-teste"
usuario="usuario_ficticio"
revisao="$(git rev-parse HEAD)"
criada="$(git show -s --format=%cI HEAD)"
api="$repositorio-api:$versao"
web="$repositorio-web:$versao"
tempos=()

etapa() {
    local nome="$1"
    shift
    local inicio=$SECONDS
    echo "::group::$nome"
    "$@"
    echo "::endgroup::"
    tempos+=("$nome: $((SECONDS - inicio)) s")
}

falha() {
    echo "::error::$*"
    exit 1
}

construir() {
    local imagem="$1" dockerfile="$2" titulo="$3"
    docker build \
        --file "$dockerfile" \
        --tag "$imagem" \
        --label "org.opencontainers.image.source=$fonte" \
        --label "org.opencontainers.image.revision=$revisao" \
        --label "org.opencontainers.image.version=$versao" \
        --label "org.opencontainers.image.created=$criada" \
        --label "org.opencontainers.image.title=$titulo" \
        .
}

conferir_icones() {
    python3 scripts/ci/icones_neutros.py frontend
}

conferir_rotulos() {
    local imagem
    for imagem in "$api" "$web"; do
        [ "$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.source"}}' "$imagem")" = "$fonte" ] \
            || falha "$imagem sem o rótulo org.opencontainers.image.source"
        [ "$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$imagem")" = "$revisao" ] \
            || falha "$imagem com revisão diferente de $revisao"
        docker image inspect --format "$imagem {{.Size}} bytes" "$imagem"
    done
}

conferir_conteudo() {
    local imagem container lista proibidos
    for imagem in "$api" "$web"; do
        container="$(docker create "$imagem")"
        lista="$(docker export "$container" | tar -tf -)"
        docker rm "$container" > /dev/null
        proibidos="$(grep -E \
            -e '(^|/)(\.git|\.maestri|\.claude|\.trabalho)(/|$)' \
            -e '^((app|data|src|build|tmp|root|home|usr/share/nginx/html)/)?(memoria|backups|docs)(/|$)' \
            -e '(^|/)\.env(\.[^/]*)?$' \
            -e '^(app|data|src|build|tmp|root|home|usr/share/nginx/html)/.*\.(db|db-wal|db-shm|db-journal|sqlite3?|pgn)$' \
            -e '^(app|data)/.*(^|/)tests?/' \
            <<< "$lista" || true)"
        if [ -n "$proibidos" ]; then
            echo "$proibidos" | head -50
            falha "$imagem contém arquivos que não deveriam estar nela"
        fi
        echo "$imagem: $(wc -l <<< "$lista") entradas, nenhuma proibida"
    done
}

pasta=""
compose=()

limpar() {
    local status=$?
    if [ ${#compose[@]} -gt 0 ]; then
        if [ $status -ne 0 ]; then
            "${compose[@]}" ps -a || true
            "${compose[@]}" logs --no-color --tail 200 || true
        fi
        "${compose[@]}" down -v --remove-orphans > /dev/null 2>&1 || true
    fi
    [ -z "$pasta" ] || rm -rf "$pasta"
    exit $status
}

subir() {
    pasta="$(mktemp -d "${RUNNER_TEMP:-$raiz}/imagens.XXXXXX")"
    cp docker-compose.images.yml "$pasta/"
    sed -e "s/^CHESSCOM_USERNAME=.*/CHESSCOM_USERNAME=$usuario/" -e 's/^LLM_PROVIDER=.*/LLM_PROVIDER=none/' \
        .env.example > "$pasta/.env"
    {
        echo "GOLDFISH_PORT=$porta"
        echo "GOLDFISH_API_IMAGE=$repositorio-api"
        echo "GOLDFISH_WEB_IMAGE=$repositorio-web"
        echo "GOLDFISH_VERSION=$versao"
    } >> "$pasta/.env"
    compose=(docker compose --project-directory "$pasta" -p "$projeto" -f "$pasta/docker-compose.images.yml")
    "${compose[@]}" config --quiet
    "${compose[@]}" up -d --pull never --wait --wait-timeout 240
    "${compose[@]}" ps
}

conferir_servicos() {
    local base="http://127.0.0.1:$porta" saude pagina avaliacao portas_web portas_api
    portas_web="$(docker port "$("${compose[@]}" ps -q web)")"
    portas_api="$(docker port "$("${compose[@]}" ps -q api)")"
    echo "portas do web: $portas_web"
    [ "$portas_web" = "8080/tcp -> 127.0.0.1:$porta" ] || falha "a porta do web não está só em 127.0.0.1"
    [ -z "$portas_api" ] || falha "a api publicou porta: $portas_api"
    [ "$("${compose[@]}" exec -T api id -u)" = "10001" ] || falha "a api não roda como o usuário 10001"

    saude="$(curl -fsS --retry 5 --retry-all-errors --retry-delay 2 "$base/api/health")"
    echo "/api/health: $saude"
    python3 -c 'import json, sys; d = json.loads(sys.argv[1]); sys.exit(0 if d == {"status": "ok", "username": sys.argv[2]} else 1)' \
        "$saude" "$usuario" || falha "/api/health respondeu diferente do esperado"

    pagina="$(curl -fsS "$base/")"
    grep -q '<div id="root"' <<< "$pagina" || falha "a página inicial não é o index.html do front"
    curl -fsS -o /dev/null "$base/treino" || falha "rota do front não cai no index.html"

    "${compose[@]}" exec -T api python -c '
import chess
import chess.engine
with chess.engine.SimpleEngine.popen_uci("/usr/games/stockfish") as motor:
    info = motor.analyse(chess.Board(), chess.engine.Limit(depth=10))
    lance = motor.play(chess.Board(), chess.engine.Limit(depth=6)).move
    print(motor.id.get("name"), "profundidade", info.get("depth"), "avaliação", info["score"].white(), "lance", lance)
    assert info.get("depth", 0) >= 10 and lance is not None
'

    avaliacao="$(curl -fsS --get "$base/api/engine/eval" \
        --data-urlencode "fen=rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1" \
        --data-urlencode "depth=8" --data-urlencode "wait_ms=5000")"
    python3 -c 'import json, sys; d = json.loads(sys.argv[1]); print("motor pelo web:", d.get("engine"), "profundidade", d.get("depth")); sys.exit(0 if d.get("lines") else 1)' \
        "$avaliacao" || falha "/api/engine/eval pelo web não trouxe linhas do Stockfish"

    if "${compose[@]}" logs --no-color | grep -q 'fen='; then
        falha "o log da api ou do web registrou a posição"
    fi
    "${compose[@]}" exec -T api sh -c 'test -s /data/treinador.db' || falha "a api não criou o banco no volume"
}

etapa "Ícones neutros" conferir_icones
etapa "Construir $api" construir "$api" backend/Dockerfile goldswan-api
etapa "Construir $web" construir "$web" frontend/Dockerfile goldswan-web
etapa "Rótulos" conferir_rotulos
etapa "Conteúdo das imagens" conferir_conteudo
trap limpar EXIT
etapa "Subir com docker-compose.images.yml" subir
etapa "Saúde, front e Stockfish" conferir_servicos

printf '%s\n' "${tempos[@]}"
if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
    {
        echo "### Imagens $versao"
        printf -- '- %s\n' "${tempos[@]}"
        for imagem in "$api" "$web"; do
            echo "- $imagem: $(docker image inspect --format '{{.Size}}' "$imagem") bytes"
        done
    } >> "$GITHUB_STEP_SUMMARY"
fi
