# Roteiro de verificação do Docker (etapa 7)

Os arquivos de Docker foram escritos e conferidos **sem o daemon ligado** (`docker compose config`, testes estáticos em
`backend/tests/test_docker_estatico.py`). Este roteiro é o que falta: construir e rodar de verdade. Cada passo tem o comando
e o **resultado esperado**; um passo que não bate é um defeito a relatar (com o comando e a saída).

Quem executa precisa do Docker ligado (`docker info` responde) e do Compose v2 (`docker compose version`).

## Regras para não atrapalhar o uso real

- **Não rode na pasta do projeto do usuário.** Ela tem o `.env` real (com usuário e talvez a chave). Use uma **cópia limpa**
  (passo 0) e um **projeto Compose com outro nome** (`-p goldfish-verif`): o volume (`goldfish-verif_data`), as redes e os
  containers ficam separados dos de `goldfish`.
- Porta **18080**, para não colidir com a 8080 do uso real, nem com o back (8000) e o Vite (5173) que o usuário
  pode estar rodando. Nada aqui para esses processos.
- O passo de sincronizar usa a **internet de verdade** (API pública do Chess.com) e precisa de um usuário real. Só faça
  com um nome que o usuário autorize; sem ele, pule o passo 9 (o resto não depende dele).
- No fim, limpe (passo 15). Não use `docker system prune`.

Em todos os comandos abaixo, `D` é o atalho:

```bash
alias D='docker compose -p goldfish-verif'
```

## 0. Cópia limpa e .env de teste

```bash
rm -rf /tmp/goldfish-verif && git clone --quiet /caminho/do/GoldFish /tmp/goldfish-verif
cd /tmp/goldfish-verif
cp .env.example .env
sed -i 's/^CHESSCOM_USERNAME=.*/CHESSCOM_USERNAME=seu_usuario/' .env
echo 'GOLDFISH_PORT=18080' >> .env
```

Esperado: a pasta tem `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`, `scripts/db-docker.sh`
e **não** tem `node_modules`, `backend/data` nem `.venv` (vêm do clone limpo). `git clone` só leva o que está commitado:
se a etapa 7 ainda não foi commitada, copie os arquivos novos por cima (`cp -r` dos arquivos listados).

## 1. A configuração do Compose é válida

```bash
D config > /dev/null && echo CONFIG_OK
D config | grep -E 'published|host_ip|DATABASE_URL|STOCKFISH_PATH'
```

Esperado: `CONFIG_OK`; `host_ip: 127.0.0.1`, `published: "18080"`, `DATABASE_URL: sqlite:////data/treinador.db` e
`STOCKFISH_PATH: ""`.

## 2. As imagens constroem

```bash
time D build 2>&1 | tail -25
docker images --format 'table {{.Repository}}\t{{.Tag}}\t{{.Size}}' | grep goldfish
```

Esperado: termina sem erro (primeira vez: alguns minutos). Falhas típicas e o que significam:

- `manifest unknown` / tag não encontrada em `FROM`: a tag base (`python:3.12-slim-trixie`, `node:24-bookworm-slim`,
  `nginxinc/nginx-unprivileged:1.27-alpine`) não existe no registro; relate qual e proponha a vizinha.
- `uv sync --frozen` falha: o `backend/uv.lock` não bate com o `pyproject.toml`.
- `npm ci` falha: `frontend/package-lock.json` fora de sincronia; ou o `tsc`/`vite build` quebrou (a saída mostra o erro).
- `apt-get install stockfish` falha: o pacote não existe no Debian da imagem.

Tamanhos esperados (ordem de grandeza): `goldfish-api:local` entre 300 e 600 MB; `goldfish-web:local` abaixo de 100 MB.

## 3. Conteúdo e usuário das imagens

```bash
docker run --rm --entrypoint id goldfish-api:local
docker run --rm --entrypoint sh goldfish-api:local -c 'ls /app /app/app | head -30; ls -la /data'
docker run --rm --entrypoint sh goldfish-api:local -c 'test ! -e /app/.env && test ! -d /app/tests && test ! -e /.env && echo SEM_ENV_E_SEM_TESTES'
docker run --rm --entrypoint sh goldfish-api:local -c 'echo quit | /usr/games/stockfish | head -1'
docker run --rm --entrypoint sh goldfish-web:local -c 'id; ls /usr/share/nginx/html /usr/share/nginx/html/assets | head -20'
docker history --no-trunc goldfish-api:local goldfish-web:local | grep -i -E 'KEY|TOKEN|SECRET|PASSWORD|CHESSCOM' || echo SEM_SEGREDO_NAS_CAMADAS
```

Esperado: `uid=10001(app) gid=10001(app)`; `/app` com a pasta `app`; `/app/app` com `api`, `services`, `db`, `prompts`,
`aberturas_base`; `/data` pertencente a `app app`; `SEM_ENV_E_SEM_TESTES`; uma linha `Stockfish NN by the Stockfish developers`;
no web `uid=101(nginx)`, `index.html`, `favicon.svg` e `assets/` com `index-*.js`, `index-*.css` e `inter-*.woff2`;
`SEM_SEGREDO_NAS_CAMADAS`. Anote a versão do Stockfish que veio.

## 4. Sobe e fica saudável

```bash
D up -d
for i in $(seq 1 24); do D ps --format '{{.Service}} {{.Health}}'; sleep 5; done | tail -4
D ps
```

Esperado: em até ~1 minuto `api healthy` e `web healthy`. O `web` só inicia depois da `api` saudável
(`D logs web` não mostra `host not found in upstream`). `D logs api` mostra `Application startup complete` e
`Uvicorn running on http://0.0.0.0:8000`, sem `Traceback`.

## 5. A aplicação responde pelo nginx

```bash
B=http://127.0.0.1:18080
curl -s $B/api/health; echo
curl -s -o /dev/null -w '%{http_code} %{content_type}\n' $B/
curl -s -o /dev/null -w '%{http_code} %{content_type}\n' $B/partidas        # rota do React: cai no index.html
curl -s -o /dev/null -w '%{http_code} %{content_type}\n' $B/aberturas?view=repertoire
curl -s $B/api/nao-existe; echo                                              # 404 em JSON, vindo da api (não HTML do nginx)
A=$(curl -s $B/ | grep -o 'assets/index-[^"]*\.js' | head -1)
curl -sI $B/$A | grep -i -E '^HTTP|cache-control|content-type'
curl -sI $B/ | grep -i -E 'cache-control|x-content-type|x-frame'
curl -s $B/ | grep -c -i 'https\?://' || true
```

Esperado: `{"status":"ok","username":"seu_usuario"}`; `200 text/html` nas três rotas de página;
`{"error":{"code":"not_found","message":"Endereço não encontrado."}}`; o `.js` com `200`, `application/javascript` e
`cache-control: max-age=31536000`; o `index.html` com `cache-control: no-cache` e os cabeçalhos `x-content-type-options: nosniff`
e `x-frame-options: DENY`; a contagem final de `http(s)://` no HTML é `0` (nada de CDN). Abra `http://127.0.0.1:18080` num
navegador: a tela do Painel carrega com a fonte Inter, sem erros de rede no console (aba Rede: só `/api/...` e `/assets/...`).

## 6. Só uma porta, só em loopback

```bash
ss -ltn | grep 18080
D port web 8080
D port api 8000 || echo API_SEM_PORTA_PUBLICADA
D exec web wget -q -O - http://api:8000/api/health; echo
IP=$(hostname -I | awk '{print $1}'); curl -s -m 3 -o /dev/null -w '%{http_code}\n' http://$IP:18080/ || echo RECUSADO_NA_REDE
```

Esperado: o `ss` mostra `127.0.0.1:18080` (nunca `0.0.0.0` nem `*`); `D port web 8080` devolve `127.0.0.1:18080`;
`API_SEM_PORTA_PUBLICADA`; o `wget` de dentro do `web` devolve o JSON da saúde (a rede interna funciona);
a chamada pelo IP da rede é recusada (`RECUSADO_NA_REDE` ou `000`).

## 7. Usuários sem privilégios e volume

```bash
D exec api id
D exec web id
D exec api ls -la /data
D exec api python -c "import os; print(os.access('/data', os.W_OK))"
docker volume ls --format '{{.Name}}' | grep goldfish-verif
```

Esperado: `uid=10001(app)` e `uid=101(nginx)`; `/data` com `treinador.db`, `treinador.db-wal` e `treinador.db-shm` de dono `app`; `True`;
o volume `goldfish-verif_data` listado.

## 8. A migração rodou e o Stockfish funciona dentro do container

```bash
curl -s -X POST "$B/api/analysis?limit=1" | python3 -m json.tool | grep -E 'state|available|version'
curl -s $B/api/stats/summary | head -c 120; echo
curl -s $B/api/training/map | head -c 120; echo
D exec api python -c "import sqlite3; print(sqlite3.connect('/data/treinador.db').execute('select version_num from alembic_version').fetchone())"
```

Esperado: a análise responde com `"available": true` e `"version": "Stockfish NN"` (se `available` for `false` ou vier `503
engine_not_found`, o Stockfish não foi achado: **defeito**); `stats/summary` e `training/map` respondem `200` com zeros (banco vazio);
a versão do Alembic é a mais nova (`0005` ou maior, ver `backend/app/db/migrations/versions/`).

## 9. Sincronizar de verdade (opcional; usa a internet)

Só com um usuário autorizado. Troque `CHESSCOM_USERNAME` no `.env` da cópia e aplique:

```bash
sed -i 's/^CHESSCOM_USERNAME=.*/CHESSCOM_USERNAME=USUARIO_AUTORIZADO/' .env
D up -d                       # recria só a api com o valor novo
curl -s -X POST $B/api/sync; echo
sleep 20; curl -s $B/api/sync | head -c 300; echo
```

Esperado: `up -d` imprime `Recreated` só para a `api` (o `web` não muda); a sincronização começa (`running`) e termina (`completed`)
com partidas baixadas; `D logs api` sem `Traceback`. Depois: `curl -s "$B/api/games?limit=2"` lista partidas e
`curl -s -X POST "$B/api/analysis?limit=2"` analisa duas (cada uma ~3 a 5 s). **O usuário nunca deve aparecer em arquivo versionado.**

## 10. Os dados sobrevivem a `down` e a reconstruir

```bash
D exec api python -c "import os; print(os.path.getsize('/data/treinador.db'))"
D down
docker volume ls --format '{{.Name}}' | grep goldfish-verif_data          # o volume continua
D up -d --build
sleep 40
D exec api python -c "import os; print(os.path.getsize('/data/treinador.db'))"
```

Esperado: o volume continua listado depois do `down`; o tamanho do banco é o mesmo (ou maior) depois de subir de novo, e,
se o passo 9 foi feito, `curl -s $B/api/stats/summary` mostra o mesmo `total` de antes.

## 11. Mudar o `.env` recria a api (e `restart` não relê)

```bash
echo 'ANALYSIS_WORKERS=1' >> .env
D up -d 2>&1 | tail -3
D exec api printenv ANALYSIS_WORKERS
```

Esperado: `Recreated`/`Started` para a `api`; `printenv` mostra `1`.

## 12. Backup, restauração e reset (scripts/db-docker.sh)

```bash
export COMPOSE_PROJECT_NAME=goldfish-verif       # o script usa `docker compose`; assim ele mira o projeto de teste
scripts/db-docker.sh backup backups/teste.db
head -c 15 backups/teste.db; echo
scripts/db-docker.sh backup backups/teste.db || echo RECUSA_SOBRESCREVER
scripts/db-docker.sh restore /etc/hostname || echo RECUSA_NAO_SQLITE
scripts/db-docker.sh restore backups/teste.db
D up -d
curl -s $B/api/health; echo
ls backups/
echo nao | scripts/db-docker.sh reset || echo RESET_CANCELADO
echo apagar | scripts/db-docker.sh reset
docker volume ls --format '{{.Name}}' | grep goldfish-verif_data || echo VOLUME_APAGADO
unset COMPOSE_PROJECT_NAME
```

Esperado: `SQLite format 3`; `RECUSA_SOBRESCREVER`; `RECUSA_NAO_SQLITE`; o `restore` imprime `Banco restaurado.` e depois
`D up -d` sobe a api, e a saúde responde; `ls backups/` mostra `teste.db` e um `antes-de-restaurar-*.db`; o reset com `nao`
é cancelado e com `apagar` roda `down -v`; `VOLUME_APAGADO`. (O script usa o nome do projeto do `docker-compose.yml`;
para mirar o projeto de teste, a variável `COMPOSE_PROJECT_NAME` precisa valer. Se o script ainda mirar `goldfish`,
**pare**: não rode `reset` contra o projeto real do usuário. Relate.)

## 13. Destino local do LLM (privacidade)

Se o passo 12 apagou o volume, suba de novo (`D up -d`). Depois:

```bash
curl -s $B/api/tips/status | python3 -m json.tool | grep -E 'configured|problem"|host|local'
cat >> .env <<'ENV'
LLM_PROVIDER=openai_compat
LLM_MODEL=modelo-de-teste
LLM_BASE_URL=http://host.docker.internal:11434/v1
ENV
D up -d
D exec api getent hosts host.docker.internal
curl -s $B/api/tips/status | python3 -m json.tool | grep -E 'configured|host|local|via_proxy'
```

Esperado: antes, `"configured": false` e `problem` = `disabled`. Depois: `host.docker.internal` resolve para um IP (no Linux, o
gateway do host); o status mostra `"configured": true`, `"host": "host.docker.internal"` e **`"local": false`** (o app não trata
o host como loopback; a tela de Dicas pedirá a confirmação do envio). Se `local` vier `true`, é **defeito de privacidade**.
**Não** gere dicas neste passo (não há modelo nessa porta; nada é enviado sem o clique).

## 14. Reinício e erros de configuração

```bash
sed -i 's/^PUZZLE_VERIFY_DEPTH=.*/PUZZLE_VERIFY_DEPTH=5/' .env
D up -d 2>&1 | tail -5
sleep 20; D ps --format '{{.Service}} {{.Status}}'; D logs api 2>&1 | tail -4
```

Esperado: a `api` não sobe (`PUZZLE_VERIFY_DEPTH ... não pode ser menor que PUZZLE_DEPTH` no log; o compose falha em
esperar a saúde e o `web` não inicia). Volte o valor (`PUZZLE_VERIFY_DEPTH=18`) e `D up -d`: tudo volta ao normal.

Opcional: a porta ocupada. `python3 -m http.server 18081 --bind 127.0.0.1 &` e `GOLDFISH_PORT=18081 D up -d` falha com
`address already in use`; mate o servidor de teste (`kill %1`).

## 15. Limpeza

```bash
D down -v --rmi local
cd / && rm -rf /tmp/goldfish-verif
docker ps -a --format '{{.Names}}' | grep goldfish-verif || echo LIMPO
```

Esperado: `LIMPO`; o projeto real (`goldfish`) e o `.env` do usuário não foram tocados.

## Resultado a relatar

Uma tabela com os passos 1 a 15: `ok`, `falhou` (com comando e saída) ou `pulado` (e por quê), mais a versão do Stockfish
(passo 3), os tamanhos das imagens (passo 2) e o tempo da primeira subida (passos 2 e 4).
