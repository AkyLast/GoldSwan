#!/usr/bin/env bash
set -euo pipefail

uso="uso: stockfish.sh sha256 | versao | instalar PASTA_DO_CACHE PASTA_DO_BINARIO"
raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
dockerfile="$raiz/backend/Dockerfile"

falha() {
    echo "::error::$*" >&2
    exit 1
}

sha256="$(sed -nE 's/^ADD --checksum=sha256:([0-9a-f]{64}) .*/\1/p' "$dockerfile")"
url="$(grep -oE 'https://github\.com/official-stockfish/Stockfish/releases/download/sf_[0-9.]+/[A-Za-z0-9._-]+\.tar\.gz' "$dockerfile" || true)"
[[ "$sha256" =~ ^[0-9a-f]{64}$ ]] || falha "backend/Dockerfile sem um único SHA256 do Stockfish"
[ "$(grep -c . <<< "$url")" = 1 ] || falha "backend/Dockerfile sem uma única URL do Stockfish"
tag="${url%/*}"
versao="Stockfish ${tag##*/sf_}"
arquivo="${url##*/}"
executavel="${arquivo%.tar.gz}"

instalar() {
    local cache="$1" destino="$2" pacote="$1/$arquivo" extraido
    mkdir -p "$cache" "$destino"
    if [ -s "$pacote" ]; then
        echo "Pacote no cache: $arquivo"
    else
        curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
            --retry 4 --retry-all-errors --output "$pacote" "$url"
    fi
    if ! echo "$sha256  $pacote" | sha256sum --check --status; then
        rm -f "$pacote"
        falha "SHA256 de $arquivo diferente do fixado em backend/Dockerfile"
    fi
    extraido="$(mktemp -d)"
    tar -xzf "$pacote" -C "$extraido" "stockfish/$executavel"
    install -m 755 "$extraido/stockfish/$executavel" "$destino/stockfish"
    rm -rf "$extraido"
    echo uci | "$destino/stockfish" | grep -x "id name $versao" || falha "o motor não respondeu $versao"
}

case "${1:-}" in
    sha256) echo "$sha256" ;;
    versao) echo "$versao" ;;
    instalar)
        [ $# = 3 ] || falha "$uso"
        instalar "$2" "$3"
        ;;
    *) falha "$uso" ;;
esac
