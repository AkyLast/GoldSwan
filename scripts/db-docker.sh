#!/usr/bin/env bash
# Backup, restauração e reset do banco do GoldFish quando o app roda no Docker.
#
#   scripts/db-docker.sh backup [arquivo.db]    copia o banco para um arquivo (padrão: backups/goldfish-DATA.db)
#   scripts/db-docker.sh restore arquivo.db     troca o banco do Docker por esse arquivo (para a api antes)
#   scripts/db-docker.sh reset                  APAGA o banco e o progresso (pede confirmação)
#
# O banco fica no volume `data` (/data/treinador.db dentro da api). Cada comando abre um container descartável da
# MESMA imagem da api (usuário sem privilégios, então o dono dos arquivos do volume continua certo) e troca os dados
# com o seu computador pela entrada e saída padrão: nada de pasta compartilhada, nada de problema de UID/GID.

set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
DOCKER="${DOCKER:-docker}"
COMPOSE=("$DOCKER" compose)
# `run --rm --no-deps -T`: container descartável, sem subir o web, sem terminal (a saída é binária).
RUN_API=("${COMPOSE[@]}" run --rm --no-deps -T api)

SQLITE_HEADER_CHECK='SQLite format 3'

# Copia o banco com a API de backup do próprio SQLite: o arquivo sai consistente mesmo com a api rodando.
BACKUP_PY='
import os, shutil, sqlite3, sys, tempfile
origem = os.path.join(os.environ.get("GOLDFISH_DATA", "/data"), "treinador.db")
if not os.path.exists(origem):
    sys.exit("Nao ha banco em " + origem + " (a api ainda nao subiu nenhuma vez?)")
with tempfile.TemporaryDirectory() as pasta:
    destino = os.path.join(pasta, "copia.db")
    a, b = sqlite3.connect(origem), sqlite3.connect(destino)
    a.backup(b)
    b.close()
    a.close()
    with open(destino, "rb") as arquivo:
        shutil.copyfileobj(arquivo, sys.stdout.buffer)
'

# Lê o arquivo da entrada padrão, confere que é um SQLite íntegro e só então troca o banco.
RESTORE_PY='
import os, shutil, sqlite3, sys
pasta = os.environ.get("GOLDFISH_DATA", "/data")
temporario = os.path.join(pasta, "restaurando.tmp")
with open(temporario, "wb") as arquivo:
    shutil.copyfileobj(sys.stdin.buffer, arquivo)
try:
    with open(temporario, "rb") as arquivo:
        if arquivo.read(15) != b"SQLite format 3":
            sys.exit("Este arquivo nao e um banco SQLite.")
    conexao = sqlite3.connect(temporario)
    resultado = conexao.execute("PRAGMA integrity_check").fetchone()[0]
    conexao.close()
    if resultado != "ok":
        sys.exit("O arquivo esta corrompido: " + resultado)
except BaseException:
    os.remove(temporario)
    raise
for sufixo in ("-wal", "-shm"):  # restos do banco antigo não valem para o novo
    caminho = os.path.join(pasta, "treinador.db" + sufixo)
    if os.path.exists(caminho):
        os.remove(caminho)
os.replace(temporario, os.path.join(pasta, "treinador.db"))
print("Banco restaurado.", file=sys.stderr)
'

erro() { echo "Erro: $*" >&2; exit 1; }

arquivo_sqlite() {
    [ -s "$1" ] && [ "$(head -c 15 "$1")" = "$SQLITE_HEADER_CHECK" ]
}

fazer_backup() {
    local destino="$1"
    mkdir -p "$(dirname "$destino")"
    if ! "${RUN_API[@]}" python -c "$BACKUP_PY" > "$destino"; then
        rm -f "$destino"
        return 1
    fi
    if ! arquivo_sqlite "$destino"; then
        rm -f "$destino"
        return 1
    fi
    echo "Backup salvo em $destino ($(wc -c < "$destino") bytes)."
}

comando="${1:-}"
case "$comando" in
    backup)
        destino="${2:-backups/goldfish-$(date +%Y%m%d-%H%M%S).db}"
        [ ! -e "$destino" ] || erro "$destino já existe; escolha outro nome."
        fazer_backup "$destino" || erro "não consegui copiar o banco (o Docker está ligado? a pasta do projeto é a certa?)."
        ;;
    restore)
        origem="${2:-}"
        [ -n "$origem" ] || erro "uso: $0 restore arquivo.db"
        arquivo_sqlite "$origem" || erro "$origem não existe ou não é um banco SQLite."
        # Um arquivo -wal não vazio ao lado = há gravações que ainda não estão no arquivo principal (o servidor que usa
        # esse banco está rodando ou caiu sem fechar). Copiar só o principal perderia essas gravações.
        if [ -s "${origem}-wal" ]; then
            erro "há gravações pendentes em ${origem}-wal. Pare o servidor que usa esse banco (Ctrl+C) e tente de novo.
Se o arquivo continuar lá, consolide-o uma vez: python3 -c \"import sqlite3; sqlite3.connect('${origem}').execute('PRAGMA wal_checkpoint(TRUNCATE)')\""
        fi
        echo "Parando a api (o banco não pode ser trocado com ela rodando)..."
        "${COMPOSE[@]}" stop api
        # Rede de segurança: guarda o banco que está lá antes de trocar (se houver um).
        seguranca="backups/antes-de-restaurar-$(date +%Y%m%d-%H%M%S).db"
        if fazer_backup "$seguranca"; then :; else echo "(não havia banco para guardar antes)"; fi
        "${RUN_API[@]}" python -c "$RESTORE_PY" < "$origem" || erro "a restauração falhou; o banco anterior foi mantido."
        echo "Pronto. Suba de novo com: docker compose up -d"
        ;;
    reset)
        echo "Isto APAGA o banco do Docker: partidas, análises, puzzles, progresso, repertório e dicas."
        echo "Faça antes: scripts/db-docker.sh backup"
        read -r -p 'Digite "apagar" para confirmar: ' resposta
        [ "$resposta" = "apagar" ] || erro "cancelado, nada foi apagado."
        "${COMPOSE[@]}" down -v
        echo "Banco apagado. Na próxima subida (docker compose up -d) o app começa vazio."
        ;;
    *)
        sed -n '2,8p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
        [ -z "$comando" ] || exit 2
        ;;
esac
