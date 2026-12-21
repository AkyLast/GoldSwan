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
- No fim, limpe (passo 17). Não use `docker system prune`.

Em todos os comandos abaixo, `D` é o atalho:

```bash
alias D='docker compose -p goldfish-verif'
```

## 0. Cópia limpa e .env de teste

```bash
rm -rf /tmp/goldfish-verif && git clone --quiet "$(git rev-parse --show-toplevel)" /tmp/goldfish-verif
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
- `digest mismatch` ou `checksum` no `ADD` do Stockfish: o arquivo baixado não é o fixado no `backend/Dockerfile`; **não** troque o SHA256 para passar.
- a etapa `stockfish-amd64` falha no `grep`: o motor não respondeu `id name Stockfish 19`.
- `apt-get install stockfish` falha: o pacote (a reserva) não existe no Debian da imagem.

Tamanhos esperados (ordem de grandeza): `goldfish-api:local` entre 400 e 700 MB (cerca de 103 MB são o binário do Stockfish 19); `goldfish-web:local` abaixo de 100 MB.

## 3. Conteúdo e usuário das imagens

```bash
docker run --rm --entrypoint id goldfish-api:local
docker run --rm --entrypoint sh goldfish-api:local -c 'ls /app /app/app | head -30; ls -la /data'
docker run --rm --entrypoint sh goldfish-api:local -c 'test ! -e /app/.env && test ! -d /app/tests && test ! -e /.env && echo SEM_ENV_E_SEM_TESTES'
docker run --rm --entrypoint sh goldfish-api:local -c 'for m in stockfish /usr/games/stockfish; do command -v $m; echo uci | $m | grep "id name"; done'
docker run --rm --entrypoint sh goldfish-web:local -c 'id; ls /usr/share/nginx/html /usr/share/nginx/html/assets | head -20'
docker history --no-trunc goldfish-api:local goldfish-web:local | grep -i -E 'KEY|TOKEN|SECRET|PASSWORD|CHESSCOM' || echo SEM_SEGREDO_NAS_CAMADAS
```

Esperado: `uid=10001(app) gid=10001(app)`; `/app` com a pasta `app`; `/app/app` com `api`, `services`, `db`, `prompts`,
`aberturas_base`; `/data` pertencente a `app app`; `SEM_ENV_E_SEM_TESTES`; em x86-64, `/opt/stockfish/stockfish` com `id name Stockfish 19` e `/usr/games/stockfish` com a versão do Debian (17 no trixie); em arm64, só a do Debian;
no web `uid=101(nginx)`, `index.html`, `favicon.svg` e `assets/` com `index-*.js`, `index-*.css` e `inter-*.woff2`;
`SEM_SEGREDO_NAS_CAMADAS`. Anote as versões do Stockfish que vieram.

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

Esperado: a análise responde com `"available": true` e `"version": "Stockfish 19"` em x86-64 (se `available` for `false` ou vier `503
engine_not_found`, o Stockfish não foi achado: **defeito**); `stats/summary` e `training/map` respondem `200` com zeros (banco vazio);
a versão do Alembic é a mais nova (`0006` ou maior, ver `backend/app/db/migrations/versions/`).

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

## 15. Motor interativo: avaliação em segundos, cache e prioridade (etapa 8)

A parte da prioridade (`nice`) precisa de uma análise rodando: faça depois do passo 9 (que sincroniza partidas de verdade);
sem ele, execute só os dois primeiros blocos.

```bash
FEN='rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR%20b%20KQkq%20-%200%201'
curl -s $B/api/engine/status | python3 -m json.tool | grep -E '"(available|version|state|engines_running|nice|analysis)"'
time curl -s "$B/api/engine/eval?fen=$FEN&depth=14&multipv=3" | python3 -m json.tool | grep -E '"(status|source|depth|engine)"'
time curl -s "$B/api/engine/eval?fen=$FEN&depth=14&multipv=3" | python3 -m json.tool | grep -E '"(status|source)"'
curl -s $B/api/engine/status | python3 -m json.tool | grep -E '"(searches_run|hits|misses|rows)"'

# com a análise rodando (precisa do passo 9):
curl -s -X POST "$B/api/analysis?limit=60" >/dev/null; sleep 5
for f in 'rnbqkbnr/pppppppp/8/8/3P4/8/PPP1PPPP/RNBQKBNR%20b%20KQkq%20-%200%201' 'rnbqkbnr/pppppppp/8/8/2P5/8/PP1PPPPP/RNBQKBNR%20b%20KQkq%20-%200%201'; do
  ( time curl -s "$B/api/engine/eval?fen=$f&depth=14" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d['status'], d['source'])" ) 2>&1 | grep -E 'ready|real'
done
# `nice` de TODAS as threads de cada Stockfish (a prioridade é por thread: olhar só o pid mostra a principal):
D exec api python -c "
import os
for pid in sorted(p for p in os.listdir('/proc') if p.isdigit()):
    if 'stockfish' not in open(f'/proc/{pid}/comm').read():
        continue
    nices = sorted({int(open(f'/proc/{pid}/task/{t}/stat').read().rsplit(')', 1)[1].split()[16]) for t in os.listdir(f'/proc/{pid}/task')})
    print('stockfish pid', pid, 'nice de todas as threads:', nices)"
curl -s -X POST $B/api/analysis/stop >/dev/null
D logs api 2>&1 | grep -ci 'nice'            # avisos de nice que falhou
D logs api 2>&1 | grep -c 'rnbqkbnr'         # a FEN não pode aparecer no log da api
D logs web 2>&1 | grep -c 'rnbqkbnr'         # nem no do nginx (access_log sem query; error_log do /api/engine/ em crit)
D logs api 2>&1 | grep -m2 'api/engine/eval'
D logs web 2>&1 | grep -m2 'api/engine/eval'
```

Esperado: `status` com `available: true`, a versão `Stockfish 19` (x86-64), `engines_running: 0` e `batch.nice: 10`. A 1ª avaliação:
`ready`, `source: engine`, `depth` 14 (ou mais), em **menos de ~3 s**; a 2ª: `ready`, `source: cache`, em **menos de 0,1 s**; o `status`
depois mostra `searches_run: 1`, `hits: 1`, `misses: 1` e `rows: 3`. Com a análise rodando: as duas avaliações voltam `ready` em
**poucos segundos** (menos de ~3 s é o normal; mais de ~5 s é defeito) sem esperar a fila. A lista de processos mostra, para os motores da análise e dos puzzles, **todas as threads com `nice [10]`**, e para o do interativo `[0]`
(**uma lista mista `[0, 10]` é defeito: o `nice` pegou só na thread principal, e a thread que calcula continuou em 0; `[0]` em todos também é defeito: o `nice` não pegou dentro do container com
`cap_drop: ALL`**). `grep -ci nice` imprime `0` (nenhum aviso de falha) e os dois `grep -c rnbqkbnr` imprimem `0`. A linha de acesso da api aparece como
`GET /api/engine/eval?<omitido> HTTP/1.1` e a do nginx como `"GET /api/engine/eval"`, **sem query**.

## 16. Proteção contra outros sites (CSRF e DNS rebinding)

```bash
code() { curl -s -o /dev/null -w '%{http_code}' "$@"; echo; }
code $B/api/health                                              # direto, como um curl
code -H 'Sec-Fetch-Site: same-origin' $B/api/health            # o próprio front
code -H 'Sec-Fetch-Site: cross-site' $B/api/health             # página de outro site
code -H 'Sec-Fetch-Site: same-site' $B/api/health              # outra porta do localhost
curl -s -H 'Sec-Fetch-Site: cross-site' $B/api/stats/summary; echo
code -X POST -H "Origin: $B" $B/api/health                      # POST do próprio front, sem Sec-Fetch-Site: passa (405: a rota só aceita GET)
code -X POST -H 'Origin: http://evil.example' $B/api/health     # POST de outro site, sem Sec-Fetch-Site
code -X POST -H 'Origin: null' $B/api/health                    # página sandbox / arquivo local
code -H 'Host: evil.example' $B/api/health                      # DNS rebinding: o nginx repassa o $host
curl -s -H 'Host: evil.example' $B/api/engine/status; echo
D ps --format '{{.Service}} {{.Health}}'                        # o healthcheck da api (Host 127.0.0.1:8000) segue passando
echo 'API_ALLOWED_HOSTS=meupc.local' >> .env
D up -d 2>&1 | tail -3
for i in $(seq 1 24); do D ps --format '{{.Service}} {{.Health}}' | grep -q 'api healthy' && break; sleep 3; done
code -H 'Host: meupc.local' $B/api/health                      # agora aceito
code -H 'Host: outro.local' $B/api/health                       # ainda recusado
D logs api 2>&1 | grep -c 'Traceback'
```

Esperado, na ordem: `200`; `200`; `403`; `403`; o corpo do 5º é `{"error":{"code":"forbidden_origin",...}}`; `405`; `403`; `403`; `403` (`Host` estranho); o corpo do seguinte é `forbidden_host`; `api healthy`;
depois do `up -d` (a api é recriada): `200`, `403`, e `0` tracebacks. **Se `api` ficar `unhealthy` depois de ligar a proteção, o healthcheck do Compose
foi barrado: defeito.**

## 17. Limpeza

```bash
D down -v --rmi local
cd / && rm -rf /tmp/goldfish-verif
docker ps -a --format '{{.Names}}' | grep goldfish-verif || echo LIMPO
```

Esperado: `LIMPO`; o projeto real (`goldfish`) e o `.env` do usuário não foram tocados.

## Resultado a relatar

Uma tabela com os passos 1 a 17: `ok`, `falhou` (com comando e saída) ou `pulado` (e por quê), mais a versão do Stockfish
(passo 3), os tamanhos das imagens (passo 2) e o tempo da primeira subida (passos 2 e 4).
