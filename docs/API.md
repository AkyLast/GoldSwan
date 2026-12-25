# API — Etapas 1 a 10

Contrato entre front e back.

- **Etapa 1** (baixar partidas, SQLite, estatísticas de abertura): aprovada e implementada em `backend/`.
- **Etapa 2** (análise com Stockfish e classificação de erros): aprovada e implementada em `backend/`.
  Não altera nada da etapa 1.
- **Etapa 3** (lista de partidas, tabuleiro e erros): aprovada e implementada em `backend/`.
  Só acrescenta, sem mudar as rotas anteriores.
- **Etapa 4** (árvore de aberturas): aprovada e implementada em `backend/`. Está no fim do documento.
  Rotas novas; nas antigas o formato não muda, mas os nomes de abertura mudam.
- **Etapa 5** (puzzles dos próprios erros e treino): aprovada e implementada em `backend/`. Está no fim do
  documento. Só acrescenta rotas e tabelas.
- **Etapa 6** (dicas com LLM): aprovada e implementada em `backend/`. Está no fim do documento. Só acrescenta rotas, a
  tabela `tips` e variáveis do `.env`.
- **Etapa 8** (motor interativo separado da fila e cache de avaliações): aprovada e implementada em `backend/` (com a revisão de segurança e privacidade descrita em "Segurança da API"). Está no fim do
  documento. Só acrescenta duas rotas (`/api/engine/status` e `/api/engine/eval`), a tabela `position_evals` (migração `0006`) e variáveis do `.env`.
- **Etapa 9** (classificação completa e revisão da partida): **implementado**. Está no fim do documento. Só acrescenta campos (`move_class`, `review`,
  `class_rules`, `accuracy`, `analysis_version`, `reanalysis`), a rota `POST /api/analysis/complete`, o parâmetro `mode` e a migração `0007`; nada existente muda.
- **Etapa 10** (avaliação do motor na árvore de aberturas, contagem por classe na lista de partidas, progresso do repertório no ranking): **implementado e na `main`** (a recontagem de classes é a thread que a 10.1 reaproveita). Está no fim do documento.
  Só acrescenta campos (`eval`, `classes`, `classes_index`, `fen`, `repertoire`), a rota `GET /api/openings/position/evals`, a migração `0008` e cinco variáveis do `.env`; nada existente muda.
- **Etapa 10.1** (precisão da partida na lista de partidas): **contrato revisado pelo Crivo; código na branch `feat/etapa-10-1`**. Está no fim do documento. Acrescenta o campo `accuracy` a cada item de `GET /api/games` e a migração `0009`; **muda o significado** de `classes_index.state`/`pending_games` (passam a contar também a precisão) e de `python -m app.reclassificar` (zera também `accuracy_key`). Nenhum campo, tipo ou rota existente muda de nome.

## Como o front chega no back (desenvolvimento)

| Serviço | Endereço |
|---|---|
| Back (FastAPI) | `http://127.0.0.1:8000` |
| Front (Vite) | `http://localhost:5173` |

O front chama sempre caminhos relativos (`/api/...`) e o Vite repassa ao back. Assim não é preciso CORS.

**No Docker (etapa 7)** o papel do proxy do Vite é do nginx do serviço `web` (`frontend/nginx.conf`): ele serve o front compilado e repassa
`/api/...` para a `api` (`http://api:8000`, rede interna do Compose). O navegador fala só com `http://127.0.0.1:8080`; a `api` não
publica porta. **O contrato não muda**: continua tudo em `/api/...`, sem CORS, e as rotas do React (`/partidas`, `/treino`...) caem no
`index.html`. No Docker o banco fica no volume `data` (`/data/treinador.db`), e `DATABASE_URL`/`STOCKFISH_PATH` do `.env` são ignorados.

```ts
// frontend/vite.config.ts
server: {
  port: 5173,
  proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: false } },
}
```

## Convenções

- JSON em UTF-8. Datas e horas em UTC (`2026-12-08T14:30:00Z`); filtros de data em `AAAA-MM-DD`.
- `score` é o aproveitamento, `(V + 0,5·E) / total`, de `0` a `1`. É `null` quando `total` é `0`.
- O usuário vem de `CHESSCOM_USERNAME` no `.env` da raiz (ver `.env.example`). Mudou o `.env`, reinicie o back.
- Resumo e aberturas consideram só as partidas do usuário configurado.

### Formato de erro

Todo erro HTTP tem este corpo. O front decide pelo `code`; `message` é um texto em português que pode ser exibido.

```json
{ "error": { "code": "user_not_configured", "message": "Defina CHESSCOM_USERNAME no arquivo .env e reinicie o servidor." } }
```

| HTTP | `code` | Quando |
|---|---|---|
| 404 | `not_found` | caminho inexistente |
| 404 | `game_not_found` | partida inexistente ou de outro usuário (etapa 3) |
| 405 | `method_not_allowed` | método não aceito no caminho |
| 413 | `payload_too_large` | corpo da requisição acima de 1 MB (etapa 11; o mesmo teto do nginx no Docker) |
| 409 | `user_not_configured` | `CHESSCOM_USERNAME` vazio |
| 409 | `sync_in_progress` | pediram sincronização com outra rodando |
| 403 | `forbidden_origin` | requisição que o navegador marca como de **outro site** (`Sec-Fetch-Site` diferente de `same-origin`/`none`) ou com `Origin` de outro host (inclui `null`); ver "Segurança da API" |
| 403 | `forbidden_host` | cabeçalho `Host` que não é `localhost`, `127.0.0.1`, `[::1]` nem um nome de `API_ALLOWED_HOSTS` (DNS rebinding) |
| 409 | `analysis_in_progress` | pediram análise com outra rodando (etapa 2) |
| 422 | `invalid_parameter` | filtro inválido (inclui `from` depois de `to`) |
| 500 | `internal_error` | falha inesperada |
| 503 | `engine_not_found` | Stockfish não encontrado ou não responde (etapa 2) |

Falhas do Chess.com (usuário inexistente, rate limit) acontecem dentro da sincronização em background,
então **não** viram erro HTTP: aparecem em `GET /api/sync`, no campo `error`.

**Banco vazio não é erro:** os endpoints de consulta respondem `200` com zeros, `null` e listas vazias.

### Segurança da API (CSRF e DNS rebinding)

O app não tem login e escuta em `127.0.0.1`. Sem proteção, **qualquer página aberta no seu navegador** pode mandá-lo chamar a API local
(`<img src="http://127.0.0.1:8000/api/engine/eval?...">` gasta CPU; um `fetch` sem ler a resposta dispara `POST /api/sync`), e um site que aponte o
próprio nome para `127.0.0.1` (**DNS rebinding**) passa a ser "da mesma origem" para o navegador e pode até **ler** as respostas. Um middleware
(`app/security.py`) recusa com `403`, **em toda requisição**, antes de chegar à rota:

| Verificação | Regra | Erro |
|---|---|---|
| Origem (`Sec-Fetch-Site`) | Se o cabeçalho existe, só passam `same-origin` (o nosso front) e `none` (digitar o endereço, favorito). `cross-site`, `same-site` (inclui outra porta do `localhost`) e qualquer outro valor são recusados. **Sem o cabeçalho passa** (curl, scripts, testes, navegador muito antigo). | `403 forbidden_origin` |
| `Origin` | Se o cabeçalho existe (todo `POST`/`PUT`/`DELETE` de navegador, mesmo quando falta `Sec-Fetch-Site`), o host dele (sem esquema e sem porta) precisa estar entre os aceitos em `Host`. `Origin: null`, esquema que não é `http`/`https`, caminho no valor ou dois cabeçalhos são recusados. **Sem o cabeçalho passa** (curl, scripts, testes). | `403 forbidden_origin` |
| `Host` | Só `localhost`, `127.0.0.1`, `[::1]` (**qualquer porta**) e os nomes de `API_ALLOWED_HOSTS` (só o nome, sem porta, separados por vírgula). Comparação sem diferenciar maiúsculas, sem a porta e sem o ponto final. `Host` ausente, repetido ou mal formado também é recusado. | `403 forbidden_host` |

- **`API_ALLOWED_HOSTS`** (`.env`): para quem abre o app na rede local (`GOLDFISH_BIND=0.0.0.0`) e digita `192.168.0.10` ou `meupc.local` no navegador. Valor inválido
  (porta, `http://`, curinga, espaço) faz o app recusar subir, com a variável no erro.
- O corpo da recusa é o formato de erro padrão e **não ecoa** nada da requisição.
- **Vite (desenvolvimento):** `frontend/vite.config.ts` usa o proxy na forma longa, com `changeOrigin: false`, que **mantém** o `Host` do navegador (`localhost:5173`, `127.0.0.1:5173`) e repassa `Sec-Fetch-Site` e `Origin` (`http://localhost:5173`); todos passam. A forma curta (`proxy: { "/api": "http://..." }`) liga `changeOrigin` e reescreve o `Host` para `127.0.0.1:8000`, o que faria o back aceitar qualquer `Host` que o Vite deixasse passar. Conferido com Vite e uvicorn reais: `Host: 127.0.0.2:PORTA` leva `403 forbidden_host` (com a forma curta levava `200`), e `Origin: http://evil.com` ou `Origin: null` levam `403 forbidden_origin`.
- **Docker:** o nginx repassa o `Host` **sem a porta** (`$host`) e os cabeçalhos `Sec-Fetch-*` do navegador (conferido por teste estático do `nginx.conf`). O **healthcheck** do
  Compose chama `http://127.0.0.1:8000/api/health` direto na `api`: `Host` local e sem `Sec-Fetch-Site`, continua passando. Em rede local o nome digitado entra em `API_ALLOWED_HOSTS`.
- Nos testes, `tests/conftest.py` acrescenta `testserver` (o `Host` do `TestClient`) à lista; a lista de produção não o inclui.
- Navegador sem `Sec-Fetch-Site` mas com `Origin` (qualquer `POST` de navegador) é coberto pela checagem de `Origin`. Em rede local, quem digita `meupc.local` precisa ter `meupc.local` em `API_ALLOWED_HOSTS` também para o `Origin` passar (é a mesma lista do `Host`).
- Limite: `GET` de navegador muito antigo, sem `Sec-Fetch-Site` e sem `Origin`, só tem a proteção do `Host`. O front não precisa mudar nada (chama sempre caminhos relativos).

---

## GET /api/health

Diz se o back está de pé e qual usuário está configurado. Sem parâmetros. Nunca falha por falta de configuração.

```json
{ "status": "ok", "username": "seu_usuario" }
```

Sem usuário configurado: `{ "status": "ok", "username": null }`.

---

## POST /api/sync

Inicia a sincronização em background e responde na hora. Sem parâmetros nem corpo.

- Primeira vez: baixa todos os arquivos mensais.
- Depois: baixa só o que falta (o mês atual e meses ainda não baixados por completo). Meses fechados não são baixados de novo.
  Um mês só é considerado fechado um dia depois de terminar.
- Partidas já salvas não são duplicadas.

**202 Accepted:** mesmo formato de `GET /api/sync`, com `state: "running"`.

**Erros:** `409 user_not_configured`, `409 sync_in_progress`.

---

## GET /api/sync

Estado da sincronização atual ou da última. Sem parâmetros. Enquanto `state` for `running`, consultar a cada 1 ou 2 segundos.

```json
{
  "state": "running",
  "started_at": "2026-12-08T14:30:00Z",
  "finished_at": null,
  "progress": {
    "months_total": 24,
    "months_done": 7,
    "current_month": "2025-07",
    "games_added": 512,
    "games_ignored": 9
  },
  "error": null,
  "last_success_at": "2026-12-01T09:12:44Z"
}
```

| Campo | Significado |
|---|---|
| `state` | `idle` (nada rodou desde que o back subiu), `running`, `completed` ou `failed` |
| `progress` | `null` quando `idle` |
| `months_done` | meses baixados e salvos; um mês que falhou não conta |
| `months_total` | meses a baixar **nesta** execução; `null` enquanto a lista de meses não chegou |
| `current_month` | `AAAA-MM`, ou `null` fora do download de um mês |
| `games_added` | partidas novas salvas nesta execução |
| `games_ignored` | partidas puladas nesta execução (ver "Partidas ignoradas"). Como não são salvas, as de meses ainda abertos são contadas de novo a cada sincronização: não some entre execuções |
| `error` | preenchido só quando `failed` |
| `last_success_at` | última sincronização concluída; fica salvo no banco; `null` se nunca houve |

Exemplo de falha:

```json
{
  "state": "failed",
  "started_at": "2026-12-08T14:30:00Z",
  "finished_at": "2026-12-08T14:31:10Z",
  "progress": { "months_total": 24, "months_done": 7, "current_month": null, "games_added": 512, "games_ignored": 9 },
  "error": { "code": "rate_limited", "message": "O Chess.com limitou as requisições. Tente de novo em alguns minutos." },
  "last_success_at": null
}
```

| `error.code` | Quando |
|---|---|
| `user_not_found` | o usuário de `CHESSCOM_USERNAME` não existe no Chess.com |
| `rate_limited` | o Chess.com continuou respondendo 429 mesmo após esperar e tentar de novo |
| `chesscom_unavailable` | sem internet, timeout, erro do servidor deles ou falha em um ou mais meses |
| `internal_error` | falha inesperada no back |

Meses já salvos continuam no banco depois de uma falha; um novo `POST /api/sync` continua de onde parou.

Como cada falha é tratada:

- **Falha de rede ou rate limit:** a sincronização para ali.
- **Erro só de um mês** (resposta HTTP diferente de 200 e de 429, ou JSON inválido): o mês é pulado e os
  outros são baixados. No fim, `state` é `failed` com `chesscom_unavailable`, `message` cita os meses que
  falharam, `months_done` fica menor que `months_total` e `last_success_at` não muda. Os meses pulados
  continuam abertos e são tentados na próxima sincronização.

**Erros HTTP:** apenas `500`.

---

## GET /api/stats/summary

Resumo geral e por cor.

| Query (opcional) | Valores | Padrão |
|---|---|---|
| `from`, `to` | `AAAA-MM-DD`, inclusivos, pela data de término da partida (UTC) | todo o histórico |
| `time_class` | `bullet`, `blitz`, `rapid`, `daily` | todos |

Exemplo: `GET /api/stats/summary?from=2026-11-08&time_class=rapid`

```json
{
  "total": 200,
  "wins": 96,
  "draws": 14,
  "losses": 90,
  "score": 0.515,
  "most_played_opening": { "name": "Sicilian Defense", "games": 41 },
  "by_color": {
    "white": {
      "total": 101, "wins": 53, "draws": 6, "losses": 42, "score": 0.5545,
      "most_played_opening": { "name": "Italian Game", "games": 33 }
    },
    "black": {
      "total": 99, "wins": 43, "draws": 8, "losses": 48, "score": 0.4747,
      "most_played_opening": { "name": "Sicilian Defense", "games": 38 }
    }
  },
  "first_game_at": "2025-09-03T18:20:00Z",
  "last_game_at": "2026-12-08T21:05:00Z",
  "by_time_class": [
    { "time_class": "rapid", "total": 150, "wins": 74, "draws": 12, "losses": 64, "score": 0.5333 },
    { "time_class": "blitz", "total": 50, "wins": 22, "draws": 2, "losses": 26, "score": 0.46 }
  ],
  "accuracy": {
    "average": 76.4, "games": 180,
    "recent": 78.1, "recent_games": 22,
    "previous": 76.0, "previous_games": 19,
    "delta": 2.1, "delta_state": "ok"
  }
}
```

Campos acrescentados (só no nível de cima, não dentro de `by_color`):

| Campo | Significado |
|---|---|
| `first_game_at`, `last_game_at` | término da primeira e da última partida **dentro dos filtros**; `null` sem partidas |
| `by_time_class` | V/E/D por ritmo, **só os ritmos com partidas**, do que tem mais partidas para o que tem menos (empate: ordem alfabética) |
| `accuracy.average`, `games` | média de `accuracy.user` das partidas com precisão dentro dos filtros, com 1 casa, e quantas entraram |
| `accuracy.recent`, `recent_games` | o mesmo nos 30 dias que terminam na data da última partida |
| `accuracy.previous`, `previous_games` | os 30 dias anteriores a esses |
| `accuracy.delta` | `recent` menos `previous`, calculado antes de arredondar, com 1 casa; número só quando `delta_state` é `ok` |
| `accuracy.delta_state` | `no_recent` (nada nos 30 dias recentes), `short_history` (nada nos 30 anteriores), `few_games` (menos de 5 partidas em alguma das janelas) ou `ok`, testados nessa ordem |

`recent`, `previous` e `delta` **ignoram `from` e `to`** (seguem só `time_class`): a âncora é a última partida, não o relógio.
Entra na média a partida com análise `done` cuja precisão foi calculada com a fórmula atual; partida esperando
recontagem ou sem lance do usuário fica de fora. Sem nenhuma, a média é `null` e a contagem é `0`.

"Abertura mais jogada" conta por família; empate é decidido por ordem alfabética.
"Desconhecida" não concorre (mas aparece em `/api/stats/openings`); se só houver partidas assim,
`most_played_opening` é `null` mesmo com `total` maior que zero.

Banco vazio (ou filtro sem partidas):

```json
{
  "total": 0, "wins": 0, "draws": 0, "losses": 0, "score": null,
  "most_played_opening": null,
  "by_color": {
    "white": { "total": 0, "wins": 0, "draws": 0, "losses": 0, "score": null, "most_played_opening": null },
    "black": { "total": 0, "wins": 0, "draws": 0, "losses": 0, "score": null, "most_played_opening": null }
  },
  "first_game_at": null,
  "last_game_at": null,
  "by_time_class": [],
  "accuracy": {
    "average": null, "games": 0,
    "recent": null, "recent_games": 0,
    "previous": null, "previous_games": 0,
    "delta": null, "delta_state": "no_recent"
  }
}
```

**Erros:** `409 user_not_configured`, `422 invalid_parameter`.

---

## GET /api/stats/timeline

Série de evolução para o gráfico. A janela e o passo (dia, semana ou mês) acompanham o histórico que existe e o período
pedido.

| Query (opcional) | Valores | Padrão |
|---|---|---|
| `from`, `to` | `AAAA-MM-DD`, inclusivos, pela data de término da partida (UTC) | todo o histórico |
| `time_class` | `bullet`, `blitz`, `rapid`, `daily` | todos |
| `granularity` | `auto`, `day`, `week`, `month` | `auto` |
| `weeks` | inteiro de 1 a 52: fica só com os N pontos mais recentes | sem corte |

Exemplo: `GET /api/stats/timeline?from=2026-11-01&time_class=rapid`

```json
{
  "granularity": "week",
  "from": "2026-11-18",
  "to": "2026-12-08",
  "games": 31,
  "points": [
    { "start": "2026-11-16", "end": "2026-11-22", "games": 9, "score": 0.5, "analyzed_games": 9, "accuracy": 74.1, "partial": true },
    { "start": "2026-11-23", "end": "2026-11-29", "games": 0, "score": null, "analyzed_games": 0, "accuracy": null, "partial": false },
    { "start": "2026-11-30", "end": "2026-12-06", "games": 14, "score": 0.5714, "analyzed_games": 12, "accuracy": 77.3, "partial": false },
    { "start": "2026-12-07", "end": "2026-12-13", "games": 8, "score": 0.625, "analyzed_games": 6, "accuracy": 79.0, "partial": true }
  ],
  "weeks": [
    { "start": "2026-11-16", "end": "2026-11-22", "games": 9, "score": 0.5, "analyzed_games": 9, "accuracy": 74.1, "partial": true },
    { "start": "2026-11-23", "end": "2026-11-29", "games": 0, "score": null, "analyzed_games": 0, "accuracy": null, "partial": false },
    { "start": "2026-11-30", "end": "2026-12-06", "games": 14, "score": 0.5714, "analyzed_games": 12, "accuracy": 77.3, "partial": false },
    { "start": "2026-12-07", "end": "2026-12-13", "games": 8, "score": 0.625, "analyzed_games": 6, "accuracy": 79.0, "partial": true }
  ]
}
```

| Campo | Significado |
|---|---|
| `granularity` | passo dos pontos: `day`, `week` ou `month` |
| `from`, `to` | janela efetiva, inclusive (veja abaixo) |
| `games` | partidas na janela; sempre igual à soma de `points[].games` |
| `points[]` | do mais antigo ao mais novo |
| `points[].start`, `end` | limites reais do dia, da semana (segunda a domingo) ou do mês civil |
| `points[].games`, `score` | partidas do ponto **que estão dentro da janela** e o aproveitamento (V + 0,5 E) / total |
| `points[].analyzed_games` | dessas, as com análise `done` |
| `points[].accuracy` | média da precisão do usuário nas que têm a precisão calculada; `null` sem nenhuma |
| `points[].partial` | `true` quando a janela corta o ponto (só o primeiro ou o último; nunca em `day`) |
| `weeks` | **obsoleto**: a mesma lista de `points`, mantida para quem ainda lê este campo |

**Janela.** Começa na data mais recente entre `from` e a primeira partida; termina na data mais antiga entre `to` e a
última partida (as duas partidas no `time_class` pedido). Assim o gráfico não ganha dias vazios até hoje.

**Passo automático.** Pela quantidade de dias da janela, contando as duas pontas: até 16, `day`; de 17 a 112, `week`;
acima de 112, `month`.

**Cortes.** Cada passo tem um teto de pontos: 120 dias, 104 semanas ou 24 meses; `weeks=N` pode baixá-lo. Sobram os
pontos mais recentes, e `from` e `games` passam a descrever só esses. Nunca é erro.

**Buracos.** Um dia, semana ou mês sem partida dentro da janela aparece com `games` 0, `score` e `accuracy` `null`.

**Fuso.** Dia, semana e mês são **UTC**, como em todas as rotas de período. Uma partida terminada à 01:30 UTC e outra às
23:59 UTC do mesmo dia caem no mesmo ponto, mesmo que no fuso de quem jogou (por exemplo, UTC−3) a primeira tenha sido na
véspera.

Sem partidas no ritmo ou no período pedido:

```json
{ "granularity": null, "from": null, "to": null, "games": 0, "points": [], "weeks": [] }
```

**Erros:** `409 user_not_configured`, `422 invalid_parameter` (inclui `from` depois de `to`).

---

## GET /api/stats/diagnosis

O que está ruim nas últimas partidas analisadas. Sem LLM. Query: `games` (5 a 100, padrão 20), `from`, `to`,
`time_class` e `today` (só para `practice.done`).

```json
{
  "based_on": { "games": 22, "analyzed": 20, "from": "2026-11-20", "to": "2026-12-12" },
  "items": [
    {
      "id": "hanging", "category": "middlegame", "priority": "medium", "severity": 0.35,
      "occurrences": 7, "out_of": 20, "value": 7, "previous": 4, "move_from": 15, "move_to": 30,
      "opening_family": null, "color": null,
      "title": "Peças penduradas", "summary": "…", "what": "…", "why": "…", "do": "…",
      "action": { "type": "puzzles", "target": { "theme": "hanging", "phase": null, "family": null, "color": null, "game_id": null, "ply": null } },
      "practice": { "label": "Resolver puzzles de peça pendurada", "done": 3, "goal": 10 }
    }
  ],
  "missed_themes": [ { "theme": "fork", "missed": 6, "allowed": 2 } ]
}
```

**Janela:** as últimas `games` partidas analisadas; com `from` ou `to`, as analisadas do período (`games` é
ignorado). `previous` é o `value` da janela anterior, com o mesmo número de partidas analisadas (`null` se não dá
para calcular; em `hanging`, também quando a anterior é menor). `based_on.games` conta todas as partidas do
período, `analyzed` as usadas. Sem partida analisada: `analyzed: 0`, listas vazias.

Um item só aparece quando a condição vale. `items` vem por `severity` (maior primeiro); `priority` é `high` a
partir de 0,66 e `medium` a partir de 0,33.

| `id` | Condição | `severity` | `value` | `occurrences` / `out_of` |
|---|---|---|---|---|
| `hanging` | erro (perda ≥ 10) cuja melhor resposta captura peça de valor ≥ 3 | partidas afetadas / analisadas | partidas afetadas | afetadas / analisadas |
| `missed_fork` | ≥ 3 garfos perdidos | perdidos / (achados + perdidos) | fração achada | perdidos / (achados + perdidos) |
| `endgame` | ≥ 5 partidas com final e aproveitamento 5 pontos abaixo do geral | 1 − aproveitamento | aproveitamento nos finais | não vencidas / com final |
| `low_time` | ≥ 20 lances com menos de 30 s e taxa de erro ≥ 1,5 vez a geral (sem `daily`) | (razão − 1) / 2, teto 1 | taxa de erro com pouco tempo | erros / lances |
| `left_theory` | família com ≥ 3 partidas e saída própria mediana ≤ 8 (uma, a pior) | (10 − lance) / 10 | lance mediano de saída | saídas próprias / partidas da família |
| `conversion` | ≥ 5 partidas com chance ≥ 80% e vitória em menos de 75% | 1 − taxa | taxa de vitória | não vencidas / com vantagem |

Frações vão de 0 a 1. O tempo restante de um lance é o `%clk` do lance anterior do próprio usuário (partida sem
relógio fica fora). `move_from`/`move_to`: faixa central dos lances em que aconteceu (`hanging`, `missed_fork`,
`left_theory`); nos outros, `null`.

`action.target` traz sempre as seis chaves; só as do tipo vêm preenchidas: `theme` ou `phase` (puzzles),
`family` e `color` (abertura), `game_id` e `ply` (partida). `practice.done`: puzzles do tema resolvidos em tentativa contada (acerto ou erro) nos últimos 7 dias
(meta 10); em `low_time`, partidas jogadas nos últimos 7 dias (meta 3); em `left_theory` e `conversion`,
`done` e `goal` são `null`.

`missed_themes`: por tema, `missed` = erros em que o melhor lance tinha o tema; `allowed` = erros cuja melhor
resposta do adversário tinha o tema. `other` vem por último.

**Erros:** `409 user_not_configured`, `422 invalid_parameter`.

## GET /api/stats/openings

Uma linha por **abertura e cor**, da mais jogada para a menos jogada.

| Query (opcional) | Valores | Padrão |
|---|---|---|
| `color` | `white`, `black` (cor do usuário) | as duas |
| `from`, `to` | como no resumo | todo o histórico |
| `time_class` | `bullet`, `blitz`, `rapid`, `daily` | todos |
| `group_by` | `family` (ex.: "Sicilian Defense") ou `variation` (ex.: "Sicilian Defense Dragon Variation") | `family` |
| `min_games` | inteiro ≥ 1 | `1` |
| `limit` | inteiro de 1 a 500 | `50` |

Exemplo: `GET /api/stats/openings?color=black&min_games=5&limit=10`

```json
{
  "openings": [
    { "name": "Sicilian Defense", "eco": "B70", "color": "black", "games": 38, "wins": 17, "draws": 3, "losses": 18, "score": 0.4868, "accuracy": 75.2, "theory_until_move": 5 },
    { "name": "Caro Kann Defense", "eco": "B12", "color": "black", "games": 21, "wins": 11, "draws": 1, "losses": 9, "score": 0.5476, "accuracy": null, "theory_until_move": 4 }
  ]
}
```

`eco` é o código **mais frequente** do grupo (um grupo pode reunir vários).
`accuracy` é a média da precisão do usuário nas partidas do grupo que têm a precisão calculada (1 casa; `null` sem
nenhuma). `theory_until_move` é o lance até onde as partidas do grupo costumam seguir a base de teoria:
`(round(média de meios-lances na teoria) + 1) // 2`, só com as partidas já indexadas (`null` sem nenhuma; `0` quando
nem o primeiro lance é seguido).

Banco vazio (ou filtro sem partidas): `{ "openings": [] }`.

**Erros:** `409 user_not_configured`, `422 invalid_parameter`.

---

## Regras de dados

### Nome da abertura

Desde a etapa 4, nome, família e ECO saem dos **lances**, pela base de teoria: ver "Nome e família" na
seção da etapa 4. Os cabeçalhos `ECO` e `ECOUrl` do PGN não são mais usados para isso.

### Resultado

- Vitória: `result` do usuário é `win`.
- Empate: `agreed`, `repetition`, `stalemate`, `insufficient`, `50move`, `timevsinsufficient`.
- Derrota: os demais (`checkmated`, `resigned`, `timeout`, `abandoned`...).

### Partidas ignoradas

Não são salvas nem entram nas estatísticas:

- variantes (`rules` diferente de `chess`: `chess960`, `bughouse`, `threecheck` etc.);
- partidas com `rules: "chess"` mas posição inicial diferente da padrão (ex.: com vantagem de material);
- partidas sem PGN ou com dados incompletos.

Variantes e posições não padrão ficam de fora porque a teoria de aberturas não se aplica a elas,
mesmo que o PGN traga um `ECO`.
Partidas amistosas (não ranqueadas) entram normalmente.

---

# Etapa 2 — Análise e erros

## Regras

### Chance de vitória e classificação

A chance de quem jogou, de 0 a 100: `100 / (1 + exp(-0,00368208 · cp))`, com `cp` do ponto de vista dele.
Com mate a favor vale 100; com mate contra, 0.

A **perda** de um lance é `chance antes − chance depois`, nunca negativa, em pontos percentuais.
Se o lance jogado é o melhor lance do motor, a perda é 0 (evita erro falso por oscilação entre buscas).

| Valor na API | Nome na tela | Perda |
|---|---|---|
| `inaccuracy` | imprecisão | de 5 até menos de 10 |
| `mistake` | erro | de 10 até menos de 20 |
| `blunder` | capivarada | 20 ou mais |

Cada lance tem no máximo uma classificação. Os limites vêm no campo `thresholds` das respostas:
o front não deve fixá-los no código.

### Fase

Decidida pela posição **antes** do lance, contando damas, torres, bispos e cavalos dos dois lados
(a partida começa com 14):

| Valor | Quando (na ordem) |
|---|---|
| `endgame` | 6 peças ou menos, em qualquer lance |
| `opening` | até o lance 12 e com 11 peças ou mais |
| `middlegame` | todo o resto |

---

## POST /api/analysis

Inicia a análise em background das partidas do usuário **ainda não analisadas**, das mais recentes para
as mais antigas. Responde na hora.

| Query (opcional) | Valores | Padrão |
|---|---|---|
| `limit` | máximo de partidas nesta execução, de 1 a 10000 | `100` |
| `time_class` | `bullet`, `blitz`, `rapid`, `daily` | todos |
| `retry_failed` | `true` inclui de novo as que falharam antes | `false` |

Exemplo: `POST /api/analysis?limit=200&time_class=rapid`

- Cada partida é salva por inteiro ao terminar. Parar, fechar o app ou ter uma falha perde no máximo as
  partidas em andamento; um novo `POST` continua das que faltam.
- Uma partida analisada não é analisada de novo.
- Referência: cerca de 3 a 5 segundos por partida na profundidade 12 (100 partidas: 5 a 8 minutos).
- Pode rodar ao mesmo tempo que a sincronização.

**202 Accepted:** mesmo formato de `GET /api/analysis`, com `state: "running"`.
Sem partidas pendentes, termina em seguida com `games_total: 0`.

**Erros:** `409 user_not_configured`, `409 analysis_in_progress` (inclui `stopping`), `422 invalid_parameter`,
`503 engine_not_found`.

## POST /api/analysis/stop

Pede para parar. Sem parâmetros. As partidas em andamento são descartadas; as concluídas ficam.

**200:** formato de `GET /api/analysis`, com `state: "stopping"` (vira `stopped` em instantes).
Sem nada rodando, também responde `200` com o estado atual: chamar duas vezes não é erro.

## GET /api/analysis

Estado da análise. Sem parâmetros. Enquanto for `running` ou `stopping`, consultar a cada 1 ou 2 segundos.

```json
{
  "state": "running",
  "started_at": "2026-12-08T14:30:00Z",
  "finished_at": null,
  "params": { "limit": 100, "time_class": "rapid", "retry_failed": false, "mode": "full", "kind": "new" },
  "progress": { "games_total": 100, "games_done": 12, "games_failed": 0 },
  "error": null,
  "engine": { "available": true, "version": "Stockfish 16", "depth": 12 },
  "pending_games": 3088,
  "pending_review": 0,
  "pending_sacrifice": 947
}
```

| Campo | Significado |
|---|---|
| `state` | `idle` (nada rodou desde que o back subiu), `running`, `stopping`, `stopped`, `completed` ou `failed` |
| `params`, `progress` | `null` quando `idle` |
| `games_total` | partidas desta execução (no máximo `limit`) |
| `games_done`, `games_failed` | analisadas e que falharam; a soma é o andamento |
| `error` | `{ "code", "message" }`, preenchido só quando `failed` |
| `engine.available` | se o Stockfish foi encontrado; permite avisar **antes** de clicar em analisar |
| `engine.version` | `null` quando não disponível |
| `pending_games` | partidas do usuário (de qualquer controle de tempo) sem análise e sem falha registrada |
| `pending_review`, `pending_sacrifice`, `params.mode`, `params.kind` | acréscimos descritos em "`GET /api/analysis` (acréscimo)" |

| `error.code` | Quando |
|---|---|
| `engine_not_found` | o Stockfish deixou de ser encontrado durante a execução |
| `engine_failed` | o motor caiu várias vezes seguidas |
| `internal_error` | falha inesperada no back |

Uma partida isolada que não pode ser analisada conta em `games_failed` e não interrompe as outras.

**Erros HTTP:** apenas `500`.

---

## GET /api/stats/errors

Resumo dos erros **do usuário** para o Painel.

| Query (opcional) | Valores | Padrão |
|---|---|---|
| `from`, `to`, `time_class` | como em `/api/stats/summary` | tudo |

```json
{
  "total_games": 3200,
  "analyzed_games": 100,
  "failed_games": 0,
  "thresholds": { "inaccuracy": 5, "mistake": 10, "blunder": 20 },
  "overall": {
    "user_moves": 3400,
    "inaccuracies": { "count": 310, "per_game": 3.1 },
    "mistakes": { "count": 180, "per_game": 1.8 },
    "blunders": { "count": 150, "per_game": 1.5 }
  },
  "by_phase": {
    "opening": {
      "user_moves": 1150,
      "inaccuracies": { "count": 80, "per_game": 0.8 },
      "mistakes": { "count": 35, "per_game": 0.35 },
      "blunders": { "count": 20, "per_game": 0.2 }
    },
    "middlegame": {
      "user_moves": 1600,
      "inaccuracies": { "count": 170, "per_game": 1.7 },
      "mistakes": { "count": 100, "per_game": 1.0 },
      "blunders": { "count": 85, "per_game": 0.85 }
    },
    "endgame": {
      "user_moves": 650,
      "inaccuracies": { "count": 60, "per_game": 0.6 },
      "mistakes": { "count": 45, "per_game": 0.45 },
      "blunders": { "count": 45, "per_game": 0.45 }
    }
  },
  "by_color": {
    "white": {
      "analyzed_games": 52,
      "user_moves": 1790,
      "inaccuracies": { "count": 160, "per_game": 3.08 },
      "mistakes": { "count": 90, "per_game": 1.73 },
      "blunders": { "count": 72, "per_game": 1.38 }
    },
    "black": {
      "analyzed_games": 48,
      "user_moves": 1610,
      "inaccuracies": { "count": 150, "per_game": 3.12 },
      "mistakes": { "count": 90, "per_game": 1.88 },
      "blunders": { "count": 78, "per_game": 1.62 }
    }
  }
}
```

- `total_games`, `analyzed_games` e `failed_games` respeitam os filtros ("analisadas 100 de 3200").
- `per_game` é `count / analyzed_games` (em `by_color`, as partidas daquela cor). Nas fases o divisor também
  é o total de analisadas, mesmo que nem toda partida chegue ao final; `user_moves` permite calcular taxa por lance.
- Sem partidas analisadas: contagens `0` e `per_game: null`.

**Erros:** `409 user_not_configured`, `422 invalid_parameter`.

---

## GET /api/stats/worst-moves

Os piores lances do usuário, da maior perda para a menor (empate: partida mais recente primeiro).
Só entram lances classificados (perda de 5 ou mais).

| Query (opcional) | Valores | Padrão |
|---|---|---|
| `from`, `to`, `time_class` | como acima | tudo |
| `color` | `white`, `black` | as duas |
| `phase` | `opening`, `middlegame`, `endgame` | todas |
| `classification` | `inaccuracy`, `mistake`, `blunder` | todas |
| `limit` | de 1 a 200 | `20` |

Exemplo: `GET /api/stats/worst-moves?phase=opening&classification=blunder&limit=10`

```json
{
  "thresholds": { "inaccuracy": 5, "mistake": 10, "blunder": 20 },
  "moves": [
    {
      "game": {
        "id": 481,
        "url": "https://www.chess.com/game/live/123456789",
        "end_time": "2026-12-02T20:15:00Z",
        "color": "black",
        "opponent": "adversario",
        "result": "loss",
        "time_class": "rapid",
        "opening_name": "Kings Pawn Opening Wayward Queen Attack"
      },
      "ply": 6,
      "move_number": 3,
      "phase": "opening",
      "classification": "blunder",
      "fen_before": "r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3",
      "played": { "san": "Nf6", "uci": "g8f6" },
      "best": { "san": "g6", "uci": "g7g6" },
      "win_chance_before": 51.8,
      "win_chance_after": 0.0,
      "win_chance_loss": 51.8
    }
  ]
}
```

- `fen_before` é a posição em que o usuário errou (é a vez dele).
- `ply` conta meios-lances a partir de 1; `move_number` é o número do lance na notação.
- As chances são do ponto de vista do usuário, com uma casa decimal.
- `best` pode ser `null` em casos raros, em que o motor não indica lance para a posição.

Sem análise (ou filtro sem resultado): `"moves": []`.

**Erros:** `409 user_not_configured`, `422 invalid_parameter`.

---

# Etapa 3 — Partidas, tabuleiro e erros

Sem tabela nova: os lances e as FENs saem do PGN já salvo, e as avaliações, da análise da etapa 2.

## Situação da análise de uma partida

O campo `analysis_status`, na lista e no detalhe:

| Valor | Significado |
|---|---|
| `pending` | ainda não analisada nem na fila |
| `queued` | na fila da execução atual |
| `analyzing` | um motor está nela agora |
| `done` | analisada |
| `failed` | a análise falhou (dá para pedir de novo) |

---

## GET /api/games

Lista paginada das partidas do usuário, da mais recente para a mais antiga.

| Query (opcional) | Valores | Padrão |
|---|---|---|
| `color` | `white`, `black` (cor do usuário) | as duas |
| `result` | `win`, `draw`, `loss` (do ponto de vista do usuário) | todos |
| `time_class` | `bullet`, `blitz`, `rapid`, `daily` | todos |
| `from`, `to` | como em `/api/stats/summary` | todo o histórico |
| `opening` | nome **exato**, como vem em `/api/stats/openings` | todas |
| `opening_group` | `family` ou `variation`: com qual nome `opening` é comparado (use o mesmo `group_by` da tabela de origem) | `family` |
| `analyzed` | `true`: só `done`; `false`: todas as outras | todas |
| `opponent` | parte do nome do adversário, sem diferenciar maiúsculas (até 50 caracteres) | todos |
| `q` | busca (1 a 50 caracteres): contém, sem diferenciar maiúsculas, no adversário, no nome da abertura **ou** na família; soma-se aos outros filtros; `%` e `_` são texto | todas |
| `limit` | partidas por página, de 1 a 100 | `20` |
| `offset` | quantas pular, a partir de 0 | `0` |

Exemplo: `GET /api/games?opening=Sicilian%20Defense&color=black&analyzed=true&limit=20&offset=0`

```json
{
  "total": 38,
  "limit": 20,
  "offset": 0,
  "games": [
    {
      "id": 481,
      "url": "https://www.chess.com/game/live/123456789",
      "end_time": "2026-12-02T20:15:00Z",
      "color": "black",
      "opponent": "adversario",
      "user_rating": 1240,
      "opponent_rating": 1265,
      "result": "loss",
      "time_class": "rapid",
      "time_control": "600",
      "rated": true,
      "eco": "B20",
      "opening_name": "Sicilian Defense Bowdler Attack",
      "opening_family": "Sicilian Defense",
      "move_count": 41,
      "analysis_status": "done",
      "errors": { "inaccuracies": 3, "mistakes": 1, "blunders": 2 }
    }
  ]
}
```

- `total` é o número de partidas que passam nos filtros (para a paginação).
- `errors` conta só os lances do usuário; é `null` quando `analysis_status` não é `done`.
- `user_rating`, `opponent_rating` e `eco` podem ser `null`.
- `move_count` é o número do último lance jogado, na numeração do PGN (`41` tanto para `41. Qh5` quanto para
  `41... Kf8`); `0` em partida sem lances.
- Sem partidas (banco vazio, filtro sem resultado ou `offset` além do fim): `"games": []`.

**Erros:** `409 user_not_configured`, `422 invalid_parameter`.

---

## GET /api/games/{id}

Uma partida com todos os lances (dos dois jogadores), para o tabuleiro e o gráfico.

```json
{
  "game": {
    "id": 481,
    "url": "https://www.chess.com/game/live/123456789",
    "end_time": "2026-12-02T20:15:00Z",
    "color": "black",
    "opponent": "adversario",
    "user_rating": 1240,
    "opponent_rating": 1265,
    "result": "loss",
    "time_class": "rapid",
    "time_control": "600",
    "rated": true,
    "eco": "C20",
    "opening_name": "Kings Pawn Opening Wayward Queen Attack",
    "opening_family": "Kings Pawn Opening",
    "move_count": 4,
    "analysis_status": "done",
    "errors": { "inaccuracies": 0, "mistakes": 0, "blunders": 1 }
  },
  "engine": { "version": "Stockfish 16", "depth": 12 },
  "thresholds": { "inaccuracy": 5, "mistake": 10, "blunder": 20 },
  "moves": [
    {
      "ply": 6,
      "move_number": 3,
      "color": "black",
      "by_user": true,
      "san": "Nf6",
      "uci": "g8f6",
      "fen_before": "r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3",
      "fen_after": "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4",
      "phase": "opening",
      "eval_before": { "cp": -29, "mate": null },
      "eval_after": { "cp": null, "mate": 1 },
      "best": { "san": "g6", "uci": "g7g6" },
      "win_chance_before": 52.7,
      "win_chance_after": 0.0,
      "win_chance_loss": 52.7,
      "classification": "blunder",
      "user_win_chance_after": 0.0
    },
    {
      "ply": 7,
      "move_number": 4,
      "color": "white",
      "by_user": false,
      "san": "Qxf7#",
      "uci": "h5f7",
      "fen_before": "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4",
      "fen_after": "r1bqkb1r/pppp1Qpp/2n2n2/4p3/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 0 4",
      "phase": "opening",
      "eval_before": { "cp": null, "mate": 1 },
      "eval_after": { "cp": null, "mate": 0 },
      "best": { "san": "Qxf7#", "uci": "h5f7" },
      "win_chance_before": 100.0,
      "win_chance_after": 100.0,
      "win_chance_loss": 0.0,
      "classification": null,
      "user_win_chance_after": 0.0
    }
  ]
}
```

(O exemplo mostra só os dois últimos lances; a resposta traz todos, em ordem.)

| Campo | Significado |
|---|---|
| `game` | os mesmos campos de um item de `GET /api/games` |
| `engine` | motor e profundidade da análise; `null` se não for `done` |
| `color`, `by_user` | quem fez o lance, e se foi o usuário |
| `eval_before`, `eval_after` | sempre do ponto de vista das **brancas**; `cp` **ou** `mate` preenchido. `mate: 0` = mate no tabuleiro, dado por quem fez o lance |
| `win_chance_before`, `win_chance_after`, `win_chance_loss` | do ponto de vista de **quem fez o lance**, de 0 a 100, uma casa |
| `user_win_chance_after` | a mesma chance depois do lance, sempre do ponto de vista do **usuário**: é a série do gráfico |
| `classification` | `inaccuracy`, `mistake`, `blunder` ou `null`; vale para os dois jogadores |
| `best` | melhor lance na posição antes; pode ser `null` |
| `phase` | como na etapa 2; vem preenchida mesmo sem análise |

- Quando o lance é o melhor do motor, `win_chance_loss` é 0 mesmo que antes e depois difiram um pouco.
- Prefira as chances a interpretar `cp`/`mate` no front (o servidor já resolve o ponto de vista e o `mate: 0`).
- O primeiro ponto do gráfico (posição inicial) pode ser desenhado em 50.

**Partida não analisada** (`pending`, `queued`, `analyzing` ou `failed`): `engine` e `game.errors` são `null`;
cada lance vem com `ply`, `move_number`, `color`, `by_user`, `san`, `uci`, `fen_before`, `fen_after` e `phase`,
e com `null` em `eval_before`, `eval_after`, `best`, `win_chance_before`, `win_chance_after`,
`win_chance_loss`, `classification` e `user_win_chance_after`. Os campos existem, só vêm nulos.

Partida sem lances: `"moves": []`. PGN com trecho ilegível: vêm os lances até onde foi possível ler.

**Erros:** `404 game_not_found`, `409 user_not_configured`, `422 invalid_parameter` (`id` que não é número).

---

## POST /api/games/{id}/analysis

Analisa essa partida já, usando a mesma fila e os mesmos motores da etapa 2. Sem parâmetros nem corpo.

| Situação | O que acontece | HTTP |
|---|---|---|
| já `done` | nada (não há reanálise) | 200 |
| fila parada | começa uma execução só com ela | 202 |
| fila rodando, partida fora da fila | entra na **frente**; `games_total` aumenta em 1 | 202 |
| fila rodando, partida já na fila | passa para a frente; `games_total` não muda | 202 |
| partida sendo analisada | nada a fazer | 202 |
| `failed` | é tentada de novo (conforme as linhas acima) | 202 |
| fila parando (`stopping`) | recusado; tente de novo em instantes | 409 |

"Na frente" significa ser a próxima: nenhuma análise em andamento é interrompida (a espera costuma ser de
poucos segundos). `POST /api/analysis/stop` também cancela esse pedido.

```json
{
  "game_id": 481,
  "analysis_status": "queued",
  "analysis": {
    "state": "running",
    "started_at": "2026-12-08T14:30:00Z",
    "finished_at": null,
    "params": { "limit": 100, "time_class": "rapid", "retry_failed": false },
    "progress": { "games_total": 101, "games_done": 12, "games_failed": 0 },
    "error": null,
    "engine": { "available": true, "version": "Stockfish 16", "depth": 12 },
    "pending_games": 3088
  }
}
```

- `analysis_status` é `queued`, `analyzing` ou `done`; `analysis` tem o formato de `GET /api/analysis`.
- Numa execução iniciada por este endpoint, `params` é `{ "limit": 1, "time_class": null, "retry_failed": true }`.
- Para acompanhar, consulte `GET /api/games/{id}` a cada 1 ou 2 segundos enquanto for `queued` ou `analyzing`.
  Se voltar a `pending` ou virar `failed`, veja o motivo em `GET /api/analysis`.

**Erros:** `404 game_not_found`, `409 user_not_configured`, `409 analysis_in_progress` (só com a fila parando,
a pedido ou após falha fatal; `message`: "A análise está parando; tente de novo em instantes."),
`422 invalid_parameter`, `503 engine_not_found`.

---

## GET /api/games/{id}/analysis

O andamento da análise de **uma** partida, para a caixa de carregamento da Revisão. É leve: não monta a revisão
inteira e não abre motor. Vem com `Cache-Control: no-store`. Sem parâmetros.

```json
{
  "game_id": 7,
  "analysis_status": "done",
  "reanalysis": "analyzing",
  "review_available": false,
  "queue_position": null,
  "progress": { "plies_done": 31, "plies_total": 70 },
  "eta_ms": 2400,
  "error": null
}
```

| Campo | Significado |
|---|---|
| `analysis_status` | o mesmo de `GET /api/games/{id}` (`game.analysis_status`): `pending`, `queued`, `analyzing`, `done` ou `failed`. A fila em memória vale mais que o banco |
| `reanalysis` | `null`, `queued` ou `analyzing`: o **complemento** de uma partida já analisada na versão 1 (pedida com `mode=full`). Nesse caso `analysis_status` **continua `done`** e quem informa o andamento é este campo |
| `review_available` | `analysis_status = done` **e** análise na versão 2 (a revisão completa existe) |
| `queue_position` | inteiro a partir de 1 quando a partida espera na fila (análise nova **ou** complemento); `null` fora da fila e quando já está em um motor |
| `progress` | `{ plies_done, plies_total }` enquanto a partida está em um motor (análise nova **ou** complemento); `null` nos demais casos. `plies_total` é o número de lances do PGN; `plies_done` só cresce |
| `eta_ms` | tempo estimado que falta, em milissegundos: tempo decorrido ÷ lances feitos × lances restantes; `null` com menos de 3 lances feitos ou sem `progress` |
| `error` | `{ code, message }` só quando `analysis_status = failed`, senão `null` |

`error.code` é `invalid_game` ("A partida não pôde ser lida para análise."), `engine_failed` ("O motor falhou durante
a análise.") ou `analysis_failed` ("A análise não terminou."). A `message` vem sempre de uma tabela fixa do servidor:
o texto guardado da falha (que pode trazer a posição) nunca sai.

**Em andamento**, para o front, é `analysis_status` em `queued` ou `analyzing` **ou** `reanalysis` diferente de `null`.

**Fluxo sugerido:** abra a partida com `GET /api/games/{id}`; faça no máximo **um** `POST /api/games/{id}/analysis?mode=full`
por abertura da página, quando `analysis_status = pending`, ou `done` com `review.available = false` **e** `reanalysis = null`;
em andamento, só mostre a caixa e consulte este endpoint a cada 500 a 1000 ms; quando `review_available` for verdadeiro,
leia `GET /api/games/{id}` de novo. Se o andamento acabar (`done` sem `reanalysis`) e `review_available` seguir falso, ou se vier
`failed`, mostre "Tentar de novo" e **não** repita o POST sozinho (o back reenfileira uma partida `failed` a cada POST).

Sair da página não cancela a análise: ela termina e fica guardada. Não há rota de cancelamento por partida
(`POST /api/analysis/stop` continua global). Enquanto uma partida avulsa roda, o `POST /api/analysis` do lote
responde `409 analysis_in_progress` por alguns segundos.

**Erros:** `404 game_not_found` (inexistente ou de outro usuário, igual), `409 user_not_configured`, `422 invalid_parameter`.

---

## Card "Posição crítica" do Painel

**Não precisa de endpoint novo:**

1. `GET /api/stats/worst-moves?from=<30 dias atrás>&limit=1`. Se vier vazio, repetir sem `from`.
2. `GET /api/games/{game.id}` para o gráfico (`user_win_chance_after`), marcando o `ply` devolvido no passo 1.

| No card | De onde vem |
|---|---|
| "Siciliana, você de pretas" | `game.opening_family` ou `opening_name`, `game.color` |
| tabuleiro | `fen_before`, virado para a cor do usuário |
| casa destacada | origem e destino de `played.uci` (e `best.uci`, se quiser mostrar a seta) |
| gráfico | `moves[].user_win_chance_after` |
| frase | "Lance {move_number}: sua chance caiu de {win_chance_before}% para {win_chance_after}%. O melhor era {best.san}." |

O protótipo diz também *por que* o lance foi ruim ("o cavalo ficou sem defesa"): isso depende do tema
tático e fica fora, assim como o botão "Treinar posições parecidas".
`worst-moves` traz `game.opening_name`; a família vem no passo 2.

---

# Etapa 4 — Árvore de aberturas

Tudo funciona offline: nenhuma chamada externa em execução e sem o Explorador do Lichess.

## Regras da etapa 4

### Base de teoria

[`lichess-org/chess-openings`](https://github.com/lichess-org/chess-openings), commit `48a8c0e` (20/11/2026),
arquivos `a.tsv` a `e.tsv`, domínio público (CC0, declarado no README de lá). Vai versionada em
`backend/app/aberturas_base/`, com a origem anotada. São 3865 linhas nomeadas, 7983 posições no total,
com até 36 meios-lances.

- **Posição** = os 4 primeiros campos da FEN (EPD: peças, vez, roque e en passant só quando a captura é
  legal). Duas ordens de lances que chegam à mesma EPD são a mesma posição (transposições contam).
- **Na teoria** (`in_theory`): a posição está em **alguma** linha da base, nomeada ou intermediária.
  Um lance está na teoria quando a posição **resultante** está, mesmo que a base não liste aquela ordem.
- "Na teoria" quer dizer "consta na base de nomes", **não** "é um bom lance": há gambitos duvidosos nela, e
  posições comuns podem faltar (ex.: depois de `1.d4 d5 2.Bf4 Nf6` a posição não consta, e com `3.Nf3`
  volta a constar). Sugestão de texto na tela: "na base" / "fora da base".

### Nome e família

O nome de uma partida (e o de uma linha) é o da **posição nomeada mais profunda** por onde ela passou,
nos primeiros 40 meios-lances. `eco` vem da mesma entrada. Substitui o nome tirado do `ECOUrl`.

A família é o nome antes de `": "`, sem o sufixo `", with ..."`. Uma única exceção: quando esse começo é
genérico (`Queen's Pawn Game` ou `Indian Defense`) e a primeira variação é um destes sistemas, a família é
o sistema:

| Primeira variação | Família |
|---|---|
| `London System`, `Accelerated London System` | `London System` |
| `Colle System` | `Colle System` |
| `Torre Attack` | `Torre Attack` |

Conferido na base:

| Lances | `opening_name` | `opening_family` |
|---|---|---|
| `1.d4 d5 2.Bf4` | Queen's Pawn Game: Accelerated London System | London System |
| `1.d4 d5 2.Nf3 Nf6 3.Bf4` | Queen's Pawn Game: London System | London System |
| `1.d4 Nf6 2.Bf4` | Indian Defense: Accelerated London System | London System |
| `1.d4 Nf6 2.Nf3 g6 3.Bf4` | London System | London System |
| `1.d4 d5 2.c4` | Queen's Gambit | Queen's Gambit |
| `1.d4 d5 2.c4 dxc4` | Queen's Gambit Accepted | Queen's Gambit Accepted |
| `1.d4 d5 2.c4 e6` | Queen's Gambit Declined | Queen's Gambit Declined |
| `1.Nf3 Nf6 2.c4 e6 3.Nc3 d5 4.d4` (transposição) | Queen's Gambit Declined: Three Knights Variation | Queen's Gambit Declined |
| `1.d4 d5 2.c4 c6` | Slav Defense | Slav Defense |
| `1.e4 c5 2.c3` | Sicilian Defense: Alapin Variation | Sicilian Defense |
| `1.e4 c5 2.Nf3 d6 3.d4 cxd4 4.Nxd4 Nf6 5.Nc3 a6` | Sicilian Defense: Najdorf Variation | Sicilian Defense |

- Aceito, recusado e Eslava ficam separados (a base já os separa).
- Todo primeiro lance tem nome: `Desconhecida` (`eco: null`) fica só para partida sem lances.
- Os nomes passam a ter apóstrofos, hífens, acentos e `:` (`Caro-Kann Defense`, `Réti Opening`).

**Efeito nas rotas das etapas 1 a 3:** o formato não muda, mas os **valores** de `opening_name`,
`opening_family`, `eco` e `most_played_opening` mudam. Um link salvo com `?opening=<nome antigo>` deixa de
achar partidas. Partidas já salvas são recalculadas do PGN, sem baixar de novo (ver "Preenchimento").

### O que entra na árvore

- Todas as partidas do usuário, analisadas ou não, lidas do PGN.
- Só as posições antes dos primeiros **40 meios-lances** (20 de cada lado).
- Se uma partida repete uma posição, vale só a **primeira** passagem.
- Partida que terminou numa posição (antes do limite) conta nela, sem lance seguinte.
- PGN com trecho ilegível: entram os lances até onde foi possível ler.

### Linha (`line`)

As rotas identificam a posição pelo caminho até ela: lances em UCI separados por vírgula, a partir da
posição inicial (`line=d2d4,d7d5`). Vazio = posição inicial. Máximo de 40 lances. Promoção: `e7e8q`.

- Os **números** (partidas, lances, repertório) são da **posição**: somam todas as ordens de lances.
- A `line` serve para o caminho mostrado na tela, o nome herdado e o link.

### Estatísticas de um lance

- `games`, `wins`, `draws`, `losses`, `score`: do ponto de vista do usuário, como nas outras rotas.
  Em lance do adversário, é o resultado **do usuário** contra aquele lance.
- `avg_win_chance`: média da chance de vitória **do usuário** (0 a 100, uma casa) logo **depois** do lance,
  só nas partidas analisadas (`done`). Mesma fórmula da etapa 2, então mate vale 100 ou 0 sem distorcer.
  Não se faz média de centipeões. `null` se nenhuma foi analisada.
- `analyzed_games`: quantas partidas entraram nessa média.

### Saída da teoria

De cada partida, a saída é o lance jogado a partir da **última** posição dela que consta na base (se saiu e
voltou por transposição, vale a última). Partida que terminou ainda na base não tem saída (`null`).

**Saída desconhecida:** se a leitura parou ainda na base sem a partida ter terminado ali (lance ilegal no
PGN, ou limite de 40 meios-lances), `theory_exit` é `null` e a partida não entra em `by_user`,
`by_opponent` nem `none`. Por isso a soma dos três pode ser **menor** que `stats.games`.

### Repertório e desvio

- O usuário marca, por cor, **um** lance dele por posição (qualquer lance legal). Nada é inferido.
- **Desvio:** partida daquela cor que passou por uma posição marcada, com o usuário na vez, e seguiu com
  outro lance. Conta uma vez por partida: o **primeiro** desvio.
- Vale para todo o histórico, inclusive partidas anteriores à marcação. É calculado na consulta: trocar ou
  remover uma marca atualiza tudo na hora.
- Partida que terminou na posição marcada, sem o usuário jogar, não segue nem desvia.

## Preenchimento (índice de posições)

- Partida nova é indexada (nome, família e posições) na própria sincronização.
- Partidas já salvas são indexadas numa thread em segundo plano quando o app sobe, em lotes, sem atrasar a
  subida. Se interrompida, continua de onde parou. Mudou a base ou a regra de família, tudo é refeito.
- Estimativa para 10 mil partidas: de 2 a 6 minutos (medido nesta máquina, com HD).
- Enquanto isso, as rotas desta etapa respondem `200` com **números parciais** (só as indexadas); as rotas
  antigas mostram o nome antigo nas pendentes.

Todas as respostas `GET` desta etapa trazem `index`:

```json
{ "state": "running", "total_games": 3200, "pending_games": 1400 }
```

| `state` | Significado |
|---|---|
| `running` | preenchendo; mostrar aviso e consultar de novo em alguns segundos |
| `idle` | nada rodando (com `pending_games: 0`, está completo) |
| `failed` | parou por erro (ver o log); é retomado quando o app reiniciar |

Contagens só do usuário configurado. Uma partida que não puder ser lida é marcada como processada (com o
que foi possível), para não travar o preenchimento.

## Filtros e erros comuns

`color` (`white` ou `black`, a cor do usuário) é **obrigatório** em todas as rotas desta etapa. Onde a
tabela da rota disser "filtros", valem `time_class`, `from` e `to`, como em `/api/stats/summary`.

**Erros de todas:** `409 user_not_configured`; `422 invalid_parameter` (falta `color`, filtro inválido,
`line` com lance ilegal ou longa demais). Não há código de erro novo. Banco vazio não é erro.

---

## GET /api/openings/index

Só o estado do preenchimento (sem parâmetros; não exige `color`).

```json
{ "index": { "state": "idle", "total_games": 3200, "pending_games": 0 } }
```

---

## GET /api/openings/ranking

Porta de entrada da árvore: uma linha por família, da mais jogada para a menos jogada (empate: nome).

| Query | Valores | Padrão |
|---|---|---|
| `color` (obrigatório) | `white`, `black` | — |
| filtros | `time_class`, `from`, `to` | todos |
| `min_games` | inteiro ≥ 1 | `1` |
| `limit` | 1 a 500 | `50` |

`GET /api/openings/ranking?color=white&time_class=rapid`

```json
{
  "color": "white",
  "openings": [
    {
      "family": "London System",
      "eco": "D00",
      "games": 84,
      "wins": 45,
      "draws": 6,
      "losses": 33,
      "score": 0.5714,
      "line": [
        { "uci": "d2d4", "san": "d4" },
        { "uci": "d7d5", "san": "d5" },
        { "uci": "c1f4", "san": "Bf4" }
      ],
      "accuracy": 76.8,
      "theory_until_move": 4
    }
  ],
  "index": { "state": "idle", "total_games": 3200, "pending_games": 0 },
  "theory": { "games": 3150, "avg_moves": 4.2, "left_before_move_6": 1980 }
}
```

- `accuracy` e `theory_until_move` de cada família: como em `GET /api/stats/openings`, só com as partidas indexadas.
- `theory` resume **todas** as partidas indexadas dos filtros (`limit` e `min_games` não mudam esse bloco):
  `games` são as partidas consideradas; `avg_moves`, a média de meios-lances na teoria dividida por 2, com 1 casa
  (`null` sem partidas); `left_before_move_6`, quantas têm saída registrada antes do lance 6 (menos de 10
  meios-lances na teoria). São contagens para o front somar as duas cores.
- `line` é o caminho **mais frequente nas suas partidas** até entrar na família: abra a árvore nele.
- `eco` é o código mais frequente do grupo. `Desconhecida` não entra.
- Sem partidas: `"openings": []`.

---

## GET /api/openings/position

A rota da árvore e da tela de estudo: uma posição e os lances a partir dela.

| Query | Valores | Padrão |
|---|---|---|
| `color` (obrigatório) | `white`, `black` | — |
| `line` | lances UCI separados por vírgula | posição inicial |
| filtros | `time_class`, `from`, `to` | todos |

`GET /api/openings/position?color=white&line=d2d4,d7d5`

```json
{
  "color": "white",
  "line": [ { "uci": "d2d4", "san": "d4" }, { "uci": "d7d5", "san": "d5" } ],
  "fen": "rnbqkbnr/ppp1pppp/8/3p4/3P4/8/PPP1PPPP/RNBQKBNR w KQkq - 0 2",
  "user_to_move": true,
  "in_theory": true,
  "opening": { "eco": "D00", "name": "Queen's Pawn Game", "family": "Queen's Pawn Game" },
  "stats": { "games": 120, "wins": 62, "draws": 9, "losses": 49, "score": 0.5542, "ended_here": 1 },
  "repertoire_move": { "uci": "c1f4", "san": "Bf4" },
  "moves": [
    {
      "uci": "c1f4", "san": "Bf4",
      "games": 84, "wins": 45, "draws": 6, "losses": 33, "score": 0.5714,
      "avg_win_chance": 51.8, "analyzed_games": 30,
      "in_theory": true,
      "in_repertoire": true,
      "opening": { "eco": "D00", "name": "Queen's Pawn Game: Accelerated London System", "family": "London System" }
    },
    {
      "uci": "a2a3", "san": "a3",
      "games": 35, "wins": 17, "draws": 3, "losses": 15, "score": 0.5286,
      "avg_win_chance": null, "analyzed_games": 0,
      "in_theory": false,
      "in_repertoire": false,
      "opening": { "eco": "D00", "name": "Queen's Pawn Game", "family": "Queen's Pawn Game" }
    },
    {
      "uci": "c2c4", "san": "c4",
      "games": 0, "wins": 0, "draws": 0, "losses": 0, "score": null,
      "avg_win_chance": null, "analyzed_games": 0,
      "in_theory": true,
      "in_repertoire": false,
      "opening": { "eco": "D06", "name": "Queen's Gambit", "family": "Queen's Gambit" }
    }
  ],
  "theory_exits": {
    "by_user": 41,
    "by_opponent": 70,
    "none": 9,
    "top": [
      {
        "ply": 3, "move_number": 2, "by_user": true, "uci": "a2a3", "san": "a3",
        "games": 35, "score": 0.5286,
        "example": { "game_id": 481, "ply": 3 },
        "line": [ { "uci": "d2d4", "san": "d4" }, { "uci": "d7d5", "san": "d5" } ]
      }
    ]
  },
  "index": { "state": "idle", "total_games": 3200, "pending_games": 0 }
}
```

(O exemplo mostra só parte dos lances.)

- `moves` junta o que foi **jogado** com as continuações da **teoria nunca jogadas** (`games: 0`).
  Ordem: `games` decrescente, depois `san`.
- `user_to_move` diz de quem são os lances da lista: seus (`true`) ou dos adversários (`false`).
- A linha do filho é `line` + `uci` do lance.
- `opening` de um lance é o nome da posição resultante; se ela não tem nome, herda o da linha.
  Na posição inicial, o `opening` da posição é `null`.
- `stats.games` = soma dos `games` dos lances + `ended_here`.
- `repertoire_move` não depende dos filtros; `null` sem marca ou quando é a vez do adversário.
- `theory_exits` considera as partidas que passaram por esta posição: quem saiu da teoria primeiro
  (`none`: terminaram ainda na base) e os até 10 lances de saída mais comuns. `ply` e `move_number` do
  lance de saída são os da partida de `example` (a mais recente).
- Cada item de `top` é uma saída **de uma posição**: o mesmo lance jogado de posições diferentes gera itens
  diferentes. `line` é o caminho, na partida de `example`, até a posição de onde saiu (sem o lance de saída).
- Posição nunca jogada (ou banco vazio): `stats` zerado com `score: null`, `moves` só com a teoria,
  `theory_exits` zerado com `"top": []`. Fora da base e nunca jogada: `"moves": []`.

---

## GET /api/openings/position/games

Partidas reais que passaram pela posição, da mais recente para a mais antiga.

| Query | Valores | Padrão |
|---|---|---|
| `color` (obrigatório) | `white`, `black` | — |
| `line` | como em `/position` | posição inicial |
| filtros | `time_class`, `from`, `to` | todos |
| `move` | UCI: só as que seguiram com este lance | todas |
| `limit`, `offset` | 1 a 100; ≥ 0 | `20`, `0` |

`GET /api/openings/position/games?color=white&line=d2d4,d7d5&move=a2a3&limit=20`

```json
{
  "total": 35,
  "limit": 20,
  "offset": 0,
  "games": [
    {
      "id": 481,
      "end_time": "2026-12-02T20:15:00Z",
      "opponent": "adversario",
      "opponent_rating": 1265,
      "result": "loss",
      "time_class": "rapid",
      "opening_name": "Queen's Pawn Game",
      "ply": 3,
      "move": { "uci": "a2a3", "san": "a3" },
      "theory_exit": { "ply": 3, "move_number": 2, "by_user": true, "uci": "a2a3", "san": "a3" }
    }
  ],
  "index": { "state": "idle", "total_games": 3200, "pending_games": 0 }
}
```

- `ply` é o do lance jogado **a partir** desta posição (igual a `moves[].ply` de `/api/games/{id}`).
  Link: `/partidas/{id}?ply={ply}`; para mostrar a própria posição, `ply - 1`.
- Se a partida terminou ali: `move: null` e `ply` aponta para um lance depois do último
  (o link deve usar `ply - 1`).

---

## Repertório

### GET /api/repertoire

Todas as marcas de uma cor (`?color=white`), ordenadas pela linha. Sem filtros.

```json
{
  "color": "white",
  "entries": [
    {
      "line": [ { "uci": "d2d4", "san": "d4" }, { "uci": "d7d5", "san": "d5" } ],
      "fen": "rnbqkbnr/ppp1pppp/8/3p4/3P4/8/PPP1PPPP/RNBQKBNR w KQkq - 0 2",
      "move": { "uci": "c1f4", "san": "Bf4" },
      "opening": { "eco": "D00", "name": "Queen's Pawn Game", "family": "Queen's Pawn Game" },
      "followed": 84,
      "deviated": 35,
      "updated_at": "2026-12-08T14:30:00Z"
    }
  ],
  "index": { "state": "idle", "total_games": 3200, "pending_games": 0 }
}
```

`followed` e `deviated` contam, nesta posição, as partidas em que o lance foi ou não o marcado.
Sem marcas: `"entries": []`.

### PUT /api/repertoire

Salva ou troca o lance de uma posição. Corpo:

```json
{ "color": "white", "line": ["d2d4", "d7d5"], "move": "c1f4" }
```

Resposta `200` (nova ou trocada):

```json
{
  "color": "white",
  "line": [ { "uci": "d2d4", "san": "d4" }, { "uci": "d7d5", "san": "d5" } ],
  "fen": "rnbqkbnr/ppp1pppp/8/3p4/3P4/8/PPP1PPPP/RNBQKBNR w KQkq - 0 2",
  "move": { "uci": "c1f4", "san": "Bf4" },
  "updated_at": "2026-12-08T14:30:00Z"
}
```

- Uma marca por posição e cor: chegar por outra ordem de lances e salvar **troca** a mesma marca
  (e passa a guardar a nova `line`).
- `line` aqui é uma lista, com até 39 lances.
- `422 invalid_parameter`: não é a sua vez na posição (`white`: quantidade par de lances na linha; `black`:
  ímpar), lance ilegal ou corpo incompleto.

### DELETE /api/repertoire

`DELETE /api/repertoire?color=white&line=d2d4,d7d5` remove a marca da posição.

```json
{ "removed": true }
```

Sem marca ali: `200` com `"removed": false`.

### GET /api/repertoire/deviations

Partidas que saíram do repertório, da mais recente para a mais antiga.

| Query | Valores | Padrão |
|---|---|---|
| `color` (obrigatório) | `white`, `black` | — |
| filtros | `time_class`, `from`, `to` | todos |
| `limit`, `offset` | 1 a 100; ≥ 0 | `20`, `0` |

```json
{
  "color": "white",
  "marked_positions": 4,
  "games_reached": 119,
  "total": 35,
  "limit": 20,
  "offset": 0,
  "deviations": [
    {
      "game": {
        "id": 481,
        "end_time": "2026-12-02T20:15:00Z",
        "opponent": "adversario",
        "result": "loss",
        "time_class": "rapid"
      },
      "ply": 3,
      "move_number": 2,
      "line": [ { "uci": "d2d4", "san": "d4" }, { "uci": "d7d5", "san": "d5" } ],
      "played": { "uci": "a2a3", "san": "a3" },
      "expected": { "uci": "c1f4", "san": "Bf4" }
    }
  ],
  "index": { "state": "idle", "total_games": 3200, "pending_games": 0 }
}
```

- `games_reached`: partidas (nos filtros) em que o usuário jogou um lance em alguma posição marcada.
  `total`: quantas delas desviaram.
- `line` é o caminho **daquela partida** até a posição (para abrir o estudo); `ply` é o do lance desviado
  (link `/partidas/{id}?ply={ply}`).
- Sem marcas ou sem desvios: `"deviations": []` e `total: 0`.

---

## Banco (migração `0003`)

Informação para quem implementa; o front não depende disto.

| Mudança | Conteúdo |
|---|---|
| tabela `game_positions` | `game_id`, `ply`, `epd`, `uci` (nulo na posição final), `san`; chave `(game_id, ply)`; índice `(epd, game_id, uci)` |
| índice em `games` | `(username, index_version)`, para contar as pendentes |
| `games.index_version` | versão do índice aplicada à partida (`0` = pendente) |
| `games.theory_plies` | meios-lances até a última posição na base |
| `games.theory_exit_epd`, `theory_exit_uci`, `theory_exit_san` | posição e lance da saída da teoria (nulos se não saiu; posição sem lance = desconhecida) |
| `games.family_line` | caminho até entrar na família (para o ranking) |
| tabela `repertoire_moves` | `username`, `color`, `epd`, `uci`, `line`, `updated_at`; chave `(username, color, epd)` |

- A teoria fica em memória (carregada dos TSV em segundo plano); não vira tabela.
- Agregação na consulta (sem tabela de totais), para os filtros funcionarem. Com 10 mil partidas sintéticas
  todas analisadas, `/position` na posição inicial (com média de avaliação e saídas da teoria) levou cerca
  de 0,2 s com 5 mil partidas da cor e 0,35 s com as 10 mil na mesma cor.

---

# Etapa 5 — Puzzles dos próprios erros e treino

**Situação: aprovada e implementada.** Só acrescenta rotas e tabelas; nada da etapa 1 a 4 muda
(o único ajuste interno é descrito em "Geração em segundo plano").
Fora do escopo: puzzles do Lichess (base externa) e dicas por LLM (etapa 6). Nenhum dos dois inviabiliza este
desenho: puzzle externo pede `game_id` nulo e uma coluna `source` (migração simples), e as dicas só leem
`theme`, `phase` e `loss` desta tabela.

## Tipos de puzzle (`kind`)

Todo puzzle tem `kind`. Hoje só existe **`own_mistake`** (erro do próprio usuário, o que esta etapa
descreve). Outros tipos (ex.: base do Lichess) entram depois **sem migração destrutiva**: a tabela já aceita
puzzle sem partida (`game_id`, `ply`, `loss` e os campos do erro original são opcionais) e o campo `kind`
aparece na listagem e no detalhe. Em puzzle sem partida, `game` e `opening` vêm `null` e `loss`,
`classification` e `last_move` podem vir `null`. Mapa, fila e estatísticas hoje agregam todos os tipos
(só há um); quando entrar o segundo, decide-se se ganham `?kind=`.

## Ideia em uma frase

Cada erro grave do usuário vira, **se houver um único lance melhor**, um puzzle: a posição antes do erro, o
lance certo e a linha que o motor previu. O usuário treina esses puzzles com repetição espaçada (caixas de
Leitner) e uma trilha por fase e tema libera puzzles aos poucos.

## Regras da etapa 5

### Quais erros viram puzzle

**Os critérios não são fixos no código: vêm do `.env`** (ver "Parâmetros configuráveis" abaixo). Os padrões:

Candidato = lance **do usuário**, em partida com análise `done`, cuja classe (calculada pela perda de chance
de vitória, como na etapa 2) seja **`PUZZLE_MIN_CLASS` ou pior** (padrão `mistake`: perda ≥ 10 pontos, ou
seja, `mistake` e `blunder`; o limite vem de `THRESHOLDS`, não é número novo) e com `best_uci` diferente do
lance jogado.

- **`inaccuracy` fica de fora por padrão.** Com perda de 5 a 10 pontos costuma haver vários lances
  parecidos, o "único lance" quase nunca se sustenta, e o volume cresceria muito sem ensinar mais.
  `PUZZLE_MIN_CLASS=inaccuracy` inclui (e `blunder` deixa só as capivaradas).
- **No máximo `PUZZLE_MAX_PER_GAME` candidatos por partida (padrão 3)**, os de maior perda. Depois de uma
  capivarada a partida costuma desabar e os "erros" seguintes são ruído; o teto também limita o custo do motor.

### Reanálise e lance único

Cada candidato é reanalisado **só nessa posição** (`fen_before`) em **dois passos**.

**Passo 1, filtro rápido:** **MultiPV 2**, profundidade `PUZZLE_DEPTH` (padrão **14**; a análise normal usa
12). Seja `melhor` e `segundo` as duas primeiras linhas, e `chance(x)` a chance de vitória de quem joga
(a mesma fórmula da etapa 2, com o tratamento de mate: a favor 100, contra 0):

| Ordem | Condição | Resultado |
|---|---|---|
| 1 | só existe uma linha (um único lance legal) | descartado: `single_legal_move` |
| 2 | o melhor da reanálise é o lance que o usuário jogou | descartado: `played_is_best` (a reanálise não confirma o erro) |
| 3 | `chance(melhor) − chance(segundo) < PUZZLE_MARGIN` pontos (padrão 10) | descartado: `not_unique` |
| 4 | nenhuma acima | vai para o passo 2 |

**Passo 2, confirmação:** com MultiPV 2 a segunda linha sai **subavaliada** (medido: um lance que vale ~83% em
profundidade 18 aparecia com 68% em MultiPV 2 na 14), e isso inflava a margem. Quem passou no passo 1 é
reavaliado na profundidade `PUZZLE_VERIFY_DEPTH` (padrão **18**) com duas buscas de uma linha só: o
`melhor` sozinho e **todos os outros lances juntos** (a melhor alternativa de verdade, mesmo que não fosse
a 2ª do passo 1). Vale a mesma regra de margem, agora entre essas duas:

| Ordem | Condição | Resultado |
|---|---|---|
| 5 | `chance(melhor) − chance(melhor alternativa) < PUZZLE_MARGIN` na profundidade de confirmação | descartado: `not_unique_deep` |
| 6 | nenhuma acima | **puzzle `ready`** |

Num puzzle `ready` ficam gravados as avaliações, a linha de solução e a profundidade **da confirmação**
(`depth` = `PUZZLE_VERIFY_DEPTH`); num descartado, os do passo em que caiu. Se o motor não devolver linha
nenhuma para o candidato, ele não é julgado: nada é gravado para ele e um puzzle antigo da mesma posição continua
como está. Só um lance legal na posição é `single_legal_move`; uma resposta incompleta do motor **não** conta
como isso.

**Regra do lance único:** o segundo melhor lance precisa ser pior que o melhor por pelo menos `PUZZLE_MARGIN`
pontos de chance de vitória (padrão 10 = o limite de `mistake`: jogá-lo já seria um erro). O lance mais lento num mate (mate em 3 contra mate em 5: os dois valem 100) tem margem 0 e o
puzzle é descartado, o que é certo: quem joga o mate mais lento não errou. Os dois valores de avaliação
(`cp` ou `mate`, **sempre do ponto de vista das brancas**, como em `moves`) ficam gravados para auditar a margem.
**`PUZZLE_VERIFY_DEPTH` precisa ser igual ou maior que `PUZZLE_DEPTH`.**

A resposta aceita é **só o melhor lance** (`solution`). Como só há um lance que passa na regra, não existe
"outro lance equivalente" a aceitar. Uma partida **sem análise `done` não gera puzzle**.

A **linha de solução** é a variação principal do motor a partir do lance certo (até 12 meios-lances; em mate
vai até o mate). Serve de explicação depois da tentativa; o usuário responde **um lance só**.

### Fase, abertura e tema

- `phase`: a do lance (`moves.phase`, regra da etapa 2, posição antes do lance).
- `opening`: abertura da partida (`eco`, `name`, `family`, como em `GET /api/games`), mais
  `in_theory` (a posição está na base de teoria, por EPD) e `line` (os lances UCI até a posição, para abrir
  `GET /api/openings/position`). `opening` é `null` quando o lance passa do meio-lance 40 (fora do índice).
  `epd` = os quatro primeiros campos do FEN; o front pode filtrar por ele.
- `theme`: um só, o primeiro que casar nesta ordem. Todas as regras olham o **primeiro lance da solução**
  (`move`), a posição antes (`before`) e depois (`after`), com `me` = quem joga e `opp` = o adversário.
  Valores: P=1, C=3, B=3, T=5, D=9; o rei só entra onde dito.

| Ordem | `theme` | Regra verificável (python-chess) |
|---|---|---|
| 1 | `mate` | (a) a melhor linha é mate forçado a favor de `me`; **ou** (b) há **ameaça de mate**: `before` sem xeque, depois de um lance nulo `opp` tem um lance legal que dá mate, e depois de `move` ele não tem mais nenhum |
| 2 | `fork` (garfo) | a peça que moveu (não é o rei) ataca (`after.attacks(to)`) **2 ou mais alvos**; alvo = o rei (em xeque pela peça movida), ou peça de `opp` mais valiosa que a movida, ou peça de valor ≥ 3 sem defesa (`not after.is_attacked_by(opp, casa)`) |
| 3 | `skewer` (raio-x) | peça deslizante movida (B, T ou D) ataca uma peça `A` de `opp` e, na mesma linha logo atrás de `A`, há outra peça `B` de `opp` (não o rei), com `A` sendo o rei **ou** mais valiosa que `B`, e capturar `B` não perde material (`B` sem defesa **ou** valor de `B` ≥ valor da peça movida) |
| 4 | `pin` (cravada) | `move` cria uma cravada absoluta nova: existe peça de `opp` (valor ≥ 3) com `after.is_pinned(opp, casa)` que não estava cravada em `before`, e a casa da peça movida está na linha da cravada (`to in after.pin(opp, casa)`) |
| 5 | `hanging` (peça pendurada) | **(a)** `move` captura peça de `opp` de valor ≥ 3 e, depois da captura, `opp` não ataca a casa de destino (`not after.is_attacked_by(opp, to)`: ninguém recaptura, e isso vê também a linha que a própria captura abre); **ou (b)** uma peça de `me` de valor ≥ 3 está atacada e sem defesa (ou atacada por peça de menos valor) em `before`, e `move` a tira dali ou captura um dos atacantes |
| 6 | `other` (outro) | nada acima casou |

`other` é um tema normal: o puzzle vale e entra na trilha "outro". É esperado que seja uma fatia grande,
porque as regras são conservadoras. Quando uma regra for ampliada, aumente `PUZZLE_GEN_VERSION` e os temas
são refeitos. **É heurística**: rotula o tipo de tática, não a prova; o motor é quem garante o lance.

### Geração em segundo plano

Mesmo padrão do preenchimento do índice (etapa 4, ADR-013):

- `PuzzleManager`, uma thread (um Stockfish, `Threads 1`), iniciada no `lifespan` **sem atrasar a subida**, e
  de novo (idempotente, volta na hora se já roda) **cada vez que a fila de análise termina uma partida**.
  A sincronização sozinha não gera puzzle: partida nova ainda não tem análise, e hoje a análise
  só começa quando o usuário pede (`POST /api/analysis`). O puzzle sai quando a análise da partida termina.
- A fila é `game_analyses` com `status = 'done'` e `puzzle_version` diferente da versão atual, **da partida
  mais recente para a mais antiga**, uma partida por transação: puzzles dela (`INSERT ... ON CONFLICT DO
  UPDATE` por `(kind, game_id, ply)`) e `puzzle_version` na **mesma** transação. Interrompeu, recomeça do que
  falta. Partida sem candidato também é marcada como processada.
- **Versão de geração** (`game_analyses.puzzle_version`, texto) = `PUZZLE_GEN_VERSION` do código (muda quando
  a regra de tema ou de descarte muda) + os cinco parâmetros, no formato
  `código:classe=perda mínima:teto:margem:profundidade:confirmação`, ex.: `1:mistake=10:3:10:14:18`. **Mudar qualquer
  parâmetro do `.env` (e reiniciar) ou a versão do código faz toda partida voltar a ser pendente** e os
  puzzles são refeitos, sem baixar nada do Chess.com (custo de CPU como na estimativa abaixo).
  Partida nunca processada tem `puzzle_version` vazio.
- **Regerar:** o `id` do puzzle é estável (chave `(kind, game_id, ply)`). Um puzzle que deixa de valer vira
  `discarded` (`no_longer_candidate` ou o motivo novo), sem apagar nada. **O progresso é mantido, exceto se
  `solution_uci` mudou**: aí a linha de `training_progress` daquele puzzle é apagada (começa de novo).
- **Partida cuja análise deixou de ser `done`** (reanálise que falhou): seus puzzles somem das rotas de puzzle
  e do treino (`404 puzzle_not_found`, fora de lista, fila e mapa) e **voltam sozinhos** quando a análise voltar
  a `done`; o histórico de tentativas continua nas estatísticas.
- **Reanálise de partida** (`POST /api/games/{id}/analysis`) passa a zerar `game_analyses.puzzle_version`
  (vazio); os puzzles da partida são refeitos.
- **Corrida com a reanálise:** a partida é lida com o instante da análise (`analyzed_at`); ao gravar, só vale se
  esse instante ainda é o da análise atual. Se a partida foi reanalisada enquanto o motor trabalhava, nada é
  gravado e ela volta a pendente.
- Motor que cai: tenta de novo uma vez; cai outra vez, a partida é **pulada** (ver `games_skipped`); 3 partidas
  seguidas assim encerram a execução (`failed`, `engine_crashed`). Stockfish ausente: `failed` com `error: "engine_not_found"`. `failed` é retomado
  no próximo início do app ou da próxima partida analisada.
- Depois de `stop()` (desligamento) a geração não liga mais. Só abre o motor se houver pendência e o fecha ao terminar. Quem decide "acabou" faz isso sob o mesmo `_lock`
  que o `start()` usa (regra anticorrida da fila de análise), senão uma partida analisada no instante errado
  ficaria esquecida.
- **Custo (medido aqui: Stockfish 16, 1 thread, 8 posições variadas; ainda sem banco real):**
  MultiPV 2 leva ≈ 0,17 s por posição na profundidade 12, ≈ **0,47 s na 14** e ≈ 1,2 s na 16.
  Com o teto de 3 por partida, são até ≈ 1,5 s por partida: **1.000 partidas ≈ 25 min e 10.000 ≈ 4 h** no pior
  caso (a conta real fica abaixo, nem toda partida tem 3 candidatos). Como vai das mais novas para as mais
  antigas, o treino fica utilizável nos primeiros minutos. Na profundidade 12 o custo cai para ≈ 1/3.

### Resposta durante a geração: `generation`

Todas as respostas `GET` desta etapa trazem:

```json
{ "state": "running", "total": 420, "pending": 310, "error": null, "skipped": 0 }
```

| Campo | Significado |
|---|---|
| `total` | partidas do usuário com análise `done` |
| `pending` | dessas, as ainda sem puzzles na versão atual |
| `state` | `running` (gerando; avisar e consultar de novo em alguns segundos), `idle` (nada rodando; com `pending: 0` está completo), `failed` (parou; ver `error`) |
| `error` | `null`, `engine_not_found`, `engine_crashed` (3 partidas seguidas derrubaram o motor), `games_skipped` (ver abaixo) ou `internal_error` (falha inesperada; ver o log) |
| `skipped` | partidas que falharam nesta execução e foram **puladas**; `0` quando nenhuma. Só é maior que 0 com `error: "games_skipped"` |

**Partidas puladas:** se uma partida falha de um jeito que não derruba o motor três vezes seguidas (o motor
cai duas vezes nela, ou um erro inesperado só nela), ela é **pulada** para não travar as outras. Quando
não resta mais nada além das puladas, a geração termina com `state: "failed"`, `error: "games_skipped"` e
`skipped: N`; essas N continuam contadas em `pending`. **Então `idle` com `pending > 0` nunca é permanente**:
é só o instante entre uma partida ser analisada e a thread ligar. As puladas são tentadas de novo no próximo
início do app ou na próxima partida analisada. O front pode mostrar "N partidas não puderam virar puzzle
(veja o log do servidor)" e continuar usando o que já existe.

As rotas respondem `200` com o que já existe (**números parciais**). `total: 0` quer dizer que o usuário não
tem partida analisada: o front deve mandar para a análise (`POST /api/analysis`). `idle` com `pending > 0`
também é possível (acabou de analisar e a thread ainda vai ligar); consulte de novo.

### Repetição espaçada (caixas de Leitner)

Cinco caixas. Puzzle sem linha em `training_progress` é **novo**.

| Caixa | Estado na API | Próxima revisão |
|---|---|---|
| 1 | `learning` | 1 dia |
| 2 | `reviewing` | 3 dias |
| 3 | `reviewing` | 7 dias |
| 4 | `reviewing` | 14 dias |
| 5 | `mastered` | 30 dias |

- **Acerto** = o lance certo na primeira tentativa. Caixa nova = `min(caixa + 1, 5)`; um puzzle novo conta
  como caixa 1 (acertar de primeira leva à 2).
- **Erro** = lance errado na primeira tentativa **ou** "ver solução" (`give_up`). Caixa nova = 1.
- `due_on` = dia da tentativa + intervalo da **nova** caixa.
- **Só a primeira tentativa do dia de cada puzzle conta** (`counted: true`); as demais ficam gravadas, sem
  mexer em caixa nem em contadores. Assim, recarregar a página, voltar ou tentar de novo depois de errar não
  vira "acerto de primeira". O servidor decide sozinho: conta se o puzzle é novo ou se `today` é **depois** do último dia contado
  (`today > last_counted_on`; um `today` que volta no tempo nunca conta), e a gravação é atômica, então duas abas
  mandando a primeira tentativa ao mesmo tempo contam **uma só vez**. O front não precisa saber qual é a "primeira".
- **Fila "devidos hoje"**: puzzles `ready` com `due_on <= hoje`, mais **novos** (sem progresso) até a cota
  de **5 novos por dia** (conta os que tiveram a primeira tentativa hoje) e só entre os **desbloqueados**.
- **Ordem da fila:** primeiro os vencidos, depois os novos. Dentro de cada grupo, por **tema em que o usuário
  mais erra** (mais puzzles no tema = mais erros reais; `other` sempre por último). Desempate dos **vencidos**:
  o mais atrasado (`due_on` menor), caixa menor e `id`. Dos **novos**: maior perda primeiro (a ordem da trilha) e `id`.

### Data: como o front manda "hoje"

Datas de agendamento (`due_on`, "hoje") são **datas** `AAAA-MM-DD`; instantes (`attempted_at`) são UTC.
O servidor calcula o dia em **UTC**, mas o usuário (ex.: UTC−3) não quer que o dia vire às 21h. Por isso toda
rota que agenda ou lê "hoje" aceita **`today`** opcional (query nos `GET`, campo no corpo do `POST`):
a data do calendário **local** do usuário. Sem `today`, vale a data UTC do servidor. O formato é **exatamente** `AAAA-MM-DD` (datas com hora, como `2026-12-09T00:00`, são recusadas). Aceita-se no máximo
**1 dia de diferença** da data UTC; fora disso, `422 invalid_parameter` (impede datas absurdas que
quebrariam o agendamento). As respostas devolvem o `today` usado.

### Trilhas e desbloqueio

Uma **trilha** é um par `(phase, theme)`: só existem as que têm puzzle. Todas estão sempre abertas;
o que se desbloqueia são os **puzzles dentro** da trilha, que vão numa ordem fixa (maior perda primeiro,
depois `id`):

```
desbloqueados = min(total, 5 + 5 × (resolvidos ÷ 3, arredondado para baixo))
```

`resolvidos` = puzzles da trilha com pelo menos um acerto contado (`hits > 0`); só cresce, então nada
volta a ser trancado. Começa com 5; a cada 3 resolvidos libera mais 5. Isso só afeta a **fila** (puzzle novo
só entra desbloqueado) e a marca `locked`; **qualquer puzzle pode ser aberto e tentado a qualquer hora**
(ex.: pela lista da trilha) e a tentativa conta normalmente.

**"Onde você mais erra"** é a própria lista de trilhas, ordenada por `errors` (quantos erros viraram puzzle
na célula tema × fase) e `avg_loss` (perda média de chance de vitória, em pontos). Só entra quem virou
puzzle; `coverage` diz quantos erros graves existem no total.

### Parâmetros configuráveis

Os cinco primeiros são do `.env` da raiz (valor inválido impede o app de subir, como `ANALYSIS_DEPTH`) e
entram na versão de geração (ver "Geração em segundo plano"). Os demais estão no código.

| Constante | Valor | Onde |
|---|---|---|
| classe mínima | `mistake` | `.env` `PUZZLE_MIN_CLASS` (`inaccuracy`, `mistake` ou `blunder`) |
| teto por partida | 3 | `.env` `PUZZLE_MAX_PER_GAME` (1 a 50) |
| margem do lance único | 10 pontos de chance de vitória | `.env` `PUZZLE_MARGIN` (0,1 a 100; aceita vírgula decimal) |
| profundidade | 14 | `.env` `PUZZLE_DEPTH` (1 a 24) |
| profundidade da confirmação | 18 | `.env` `PUZZLE_VERIFY_DEPTH` (`PUZZLE_DEPTH` a 26) |
| intervalos (caixas 1 a 5) | 1, 3, 7, 14, 30 dias | `treino.py` |
| novos por dia | 5 | `treino.py` |
| desbloqueio | 5 iniciais, +5 a cada 3 resolvidos | `treino.py` |
| linha de solução | até 12 meios-lances | `puzzles.py` |
| `PUZZLE_GEN_VERSION` | 1 | `puzzles.py` (sobe quando a regra de tema ou de descarte muda) |

## Formato comum

### Item de puzzle (lista e fila)

**Nunca traz a solução.** Decisão: a solução só sai na resposta de uma tentativa (certa ou `give_up`); o
servidor valida o lance, o que mantém o "primeira tentativa" confiável e a regra em um lugar só.

```json
{
  "id": 17,
  "kind": "own_mistake",
  "game_id": 481,
  "ply": 6,
  "move_number": 3,
  "fen": "r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3",
  "epd": "r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq -",
  "color": "black",
  "last_move": { "uci": "d1h5", "san": "Qh5" },
  "phase": "opening",
  "theme": "mate",
  "loss": 52.7,
  "classification": "blunder",
  "opening": {
    "eco": "C20", "name": "Kings Pawn Opening Wayward Queen Attack", "family": "Kings Pawn Opening",
    "in_theory": true, "line": "e2e4,e7e5,f1c4,b8c6,d1h5"
  },
  "locked": false,
  "progress": null,
  "difficulty": "easy",
  "rating": 1062,
  "tags": null
}
```

| Campo | Significado |
|---|---|
| `kind` | `own_mistake` (seu erro) ou `lichess` (catálogo, ver "Catálogo do Lichess") |
| `tags` | só no `lichess`: tags do arquivo do Lichess; `null` nos seus puzzles |
| `game_id`, `ply` | partida e meio-lance de origem; `null` quando o puzzle não nasce de uma partida (`lichess`) |
| `fen`, `color` | posição antes do erro; `color` é quem joga (o usuário): orienta o tabuleiro |
| `last_move` | lance do adversário que levou à posição, para destacar; `null` quando o puzzle não guarda o lance anterior (usuário de brancas no lance 1) |
| `phase` | `opening`, `middlegame` ou `endgame` |
| `theme` | `mate`, `fork`, `skewer`, `pin`, `hanging` ou `other` |
| `loss`, `classification` | perda do erro original, em pontos, e a classe **calculada na consulta**; os dois são `null` quando o puzzle não tem perda (`lichess`), e `classification` também pode ser `null` se os limites mudaram depois |
| `opening` | ver "Fase, abertura e tema"; `null` sem partida de origem ou sem linha de abertura (fora dos 40 primeiros meios-lances) |
| `locked` | `true` se ainda não está desbloqueado na trilha (não impede tentar) |
| `progress` | `null` = novo; senão o objeto abaixo |
| `difficulty` | `easy` (peça pendurada ou mate em 1), `hard` (tema `other` ou mate forçado em 3 ou mais), `medium` (o resto) |
| `rating` | pontos do puzzle: `user_rating` da partida de origem (1200 se faltar) −150 (`easy`), +0 ou +150 (`hard`) |

`progress`:

```json
{ "state": "reviewing", "box": 3, "due_on": "2026-12-16", "attempts": 4, "hits": 3, "last_on": "2026-12-09" }
```

`state`: `learning`, `reviewing` ou `mastered` (tabela das caixas). `attempts`/`hits`: só tentativas
**contadas** e acertos entre elas. Puzzle novo aparece com `progress: null` e, nos filtros, `state=new`.

## GET /api/puzzles

Lista e filtra puzzles `ready` do usuário (estado `generation` incluso).

| Query | Valores | Padrão |
|---|---|---|
| `phase` | `opening`, `middlegame`, `endgame` | todas |
| `theme` | `mate`, `fork`, `skewer`, `pin`, `hanging`, `other` | todos |
| `state` | `new`, `learning`, `reviewing`, `mastered` | todos |
| `due` | `true`: só os vencidos (`due_on <= today`) | — |
| `locked` | `true` ou `false` | todos |
| `game_id` | número | todas |
| `kind` | `own_mistake` (único por enquanto) | todos |
| `family` | família da abertura (texto exato) | todas |
| `difficulty` | `easy`, `medium`, `hard` | todas |
| `epd` | EPD (4 campos do FEN) da posição | todas |
| `sort` | `loss` (maior primeiro), `recent` (partida mais nova), `due` (vencimento mais antigo; novos no fim) | `loss` |
| `limit`, `offset` | 1 a 100; 0 ou mais | 20, 0 |
| `today` | `AAAA-MM-DD` | data UTC do servidor |

```json
{
  "generation": { "state": "running", "total": 420, "pending": 310, "error": null, "skipped": 0 },
  "today": "2026-12-09",
  "thresholds": { "inaccuracy": 5, "mistake": 10, "blunder": 20 },
  "total": 57,
  "items": [ { "id": 17, "...": "item de puzzle, como acima" } ]
}
```

`total` é o número de puzzles que passam nos filtros (para paginar). Desempate estável por `id`.
**Erros:** `409 user_not_configured`; `422 invalid_parameter` (valor fora da lista, `limit` fora de 1–100,
`today` inválido ou a mais de 1 dia do UTC).
**Vazio:** `200`, `total: 0`, `items: []` (com `generation.total: 0` = sem partida analisada).

## GET /api/puzzles/{id}

Um puzzle para resolver. **Sem solução.** Aceita `today`.

```json
{
  "generation": { "state": "idle", "total": 420, "pending": 0, "error": null, "skipped": 0 },
  "today": "2026-12-09",
  "thresholds": { "inaccuracy": 5, "mistake": 10, "blunder": 20 },
  "puzzle": { "id": 17, "...": "item de puzzle" },
  "game": {
    "id": 481, "url": "https://www.chess.com/game/live/123456789",
    "end_time": "2026-12-02T20:15:00Z", "opponent": "adversario", "result": "loss", "time_class": "rapid",
    "user_rating": 1212, "opponent_rating": 1230, "time_control": "600"
  },
  "engine": { "version": "Stockfish 16", "depth": 14 },
  "rating": { "current": 1240, "gain": 8, "loss": -8 }
}
```

`rating.current`: o rating de puzzles (`null` sem tentativa contada). `gain`/`loss`: quanto ele muda se este
puzzle for acertado ou errado agora (`loss` negativo); os dois são `null` se o puzzle já teve tentativa contada hoje.

**Rating de puzzles:** Elo (K = 16) recalculado das tentativas contadas, em ordem, contra o `rating` de cada
puzzle; começa no `user_rating` da partida do primeiro puzzle tentado (1200 se faltar). Só `correct` vale acerto.
É um índice interno do app: não é comparável com o rating do Chess.com.

`game` e o `ply` do puzzle permitem abrir a partida no lance do erro (`GET /api/games/{id}`). Puzzle `discarded` **não existe**
para a API (`404`).
**Erros:** `404 puzzle_not_found` (inexistente, descartado ou de partida de outro usuário), `409 user_not_configured`,
`422 invalid_parameter` (`id` que não é número, `today` inválido).

## GET /api/puzzles/{id}/hint

A casa de origem do lance da solução, sem o destino. No puzzle do catálogo, `done` (0 a 20, padrão 0) é quantos
lances seus já foram acertados, para a dica ser do passo atual; nos seus puzzles só vale `done=0`.
`done` além dos lances da solução: `422 invalid_parameter`.

```json
{ "puzzle_id": 17, "square": "g7" }
```

**Erros:** `404 puzzle_not_found`, `409 user_not_configured`.

## POST /api/puzzles/{id}/attempts

Registra uma tentativa. Corpo: **ou** `move` **ou** `moves` **ou** `give_up`; `today`, `hinted` e `duration_ms` são
opcionais. `moves` só vale para puzzle do catálogo (ver "Catálogo do Lichess"); nos seus, `422 invalid_parameter`.

```json
{ "move": "g7g6", "today": "2026-12-09" }
```

```json
{ "give_up": true }
```

- `move`: lance em UCI (`e2e4`; promoção com a letra, `e7e8q`; roque como `e1g1`; maiúsculas são aceitas). Validado no servidor contra
  o FEN do puzzle. Lance ilegal **não é tentativa**: `422 illegal_move`, nada é gravado.
- `hinted: true` (opcional, padrão `false`): o lance saiu com dica. Acerto com dica grava o resultado `hinted`:
  `correct: true` na resposta, mas não conta como acerto, não sobe a caixa (nem a rebaixa) e vale erro no rating.
  O servidor não sabe da dica: `hinted` é o que o cliente declara, e um lance errado depois de pedir a dica grava `wrong`, como qualquer erro.
- `duration_ms` (opcional, inteiro de 0 a 3600000, ou `null`): milissegundos entre o tabuleiro do puzzle ficar pronto
  e o lance ser enviado (ou a solução ser pedida), medidos pelo front. Vale também com `give_up`. Fora da faixa, decimal,
  texto ou `true`/`false`: `422 invalid_parameter` e nada é gravado. É gravado na tentativa e não volta na resposta.
- `give_up: true` ("ver solução"): conta como erro (se for a primeira do dia) e devolve a solução.
- Mandar os dois, nenhum, ou `give_up: false` sem `move`: `422 invalid_parameter`.

Resposta, **acerto** (`correct: true`):

```json
{
  "puzzle_id": 17,
  "correct": true,
  "gave_up": false,
  "counted": true,
  "move": { "uci": "g7g6", "san": "g6" },
  "solution": { "uci": "g7g6", "san": "g6" },
  "line": [ { "uci": "g7g6", "san": "g6" }, { "uci": "h5f3", "san": "Qf3" }, { "uci": "g8f6", "san": "Nf6" } ],
  "mistake": { "uci": "g8f6", "san": "Nf6" },
  "progress": { "state": "reviewing", "box": 2, "due_on": "2026-12-12", "attempts": 1, "hits": 1, "last_on": "2026-12-09" },
  "today": "2026-12-09",
  "finished": true,
  "reply": null
}
```

Resposta, **erro** (`correct: false`, lance legal mas não é a solução): `solution`, `line` e `mistake` vêm
`null`, para o usuário **poder tentar de novo**; `counted` diz se este erro foi o que valeu no dia.
Quem desiste (`give_up`) recebe a solução, `correct: false`, `gave_up: true`, `move: null`.

| Campo | Significado |
|---|---|
| `correct` | `move` é igual a `solution`; no `lichess`, outro lance que também dá mate vale quando a solução dá mate |
| `counted` | `true` se esta foi a primeira tentativa do dia do puzzle e mexeu na caixa |
| `solution`, `line` | só em acerto ou `give_up`; `line` começa pela solução (variação principal do motor) |
| `mistake` | o lance que o usuário jogou na partida (só junto da solução) |
| `progress` | estado **depois** desta tentativa (o novo, se contou) |
| `finished` | `false` só no acerto parcial de um puzzle do catálogo; nos seus puzzles, sempre `true` |
| `reply` | lance do adversário (`{uci, san}`) depois de um acerto parcial; senão `null` |

**Erros:** `404 puzzle_not_found`, `409 user_not_configured`, `422 illegal_move` (lance ilegal na posição),
`422 invalid_parameter` (UCI malformado, corpo errado, `today` inválido).

## Catálogo do Lichess

Puzzles de terceiros (arquivo CC0 de `database.lichess.org`), importados à mão com
`python -m app.importar_lichess` (ver `backend/README.md`). Sem importação, o resto do app funciona igual.

Um puzzle do catálogo só vira puzzle do app quando é servido: ele é copiado para os puzzles do usuário com
`kind: "lichess"`, e daí em diante `GET /api/puzzles/{id}`, `/hint` e `/attempts` valem para ele. No item:
`game_id`, `ply`, `loss`, `classification` e `opening` são `null`; `fen` é a posição **depois** do lance do
adversário e `last_move` é esse lance; `rating` é o rating do puzzle no Lichess; `theme` é um dos 6 temas do app
(mate, garfo, espeto, cravada, peça pendurada, outro) derivado das tags; `difficulty` sai do rating (`easy` abaixo
de 1200, `hard` de 1800 para cima, `medium` no meio); `locked` é sempre `false`. No detalhe, `game` e `engine`
são `null`. Lista (`GET /api/puzzles`), mapa e trilhas continuam só com os seus erros.

### Resolver um puzzle do catálogo (vários lances)

A solução pode ter vários lances seus, alternados com os do adversário. A cada lance, o front chama
`POST /api/puzzles/{id}/attempts` com `moves`: **os seus lances desde o começo do puzzle**, em UCI (até 20).

| Situação | Resposta | Grava tentativa? |
|---|---|---|
| lance certo e ainda há lances | `correct: true`, `finished: false`, `reply` = lance do adversário a tocar, `counted: false` | não |
| lance certo e era o último | `correct: true`, `finished: true`, `reply: null`, `solution` e `line` | sim |
| lance errado (em qualquer passo) | `correct: false`, `finished: true`, `solution` e `line` `null` | sim |
| `give_up: true` | a solução, `gave_up: true`, `finished: true` | sim |

Depois de um erro, para tentar de novo, mande os lances certos que já tinha e o novo lance. `hinted` e
`duration_ms` vão na chamada que encerra (`hinted: true` se usou dica em qualquer passo; duração do puzzle
inteiro). Mandar `move` num puzzle do catálogo é o mesmo que `moves` com um lance só.

## GET /api/training/catalog

Os 42 temas com a contagem do catálogo e o seu desempenho nele.

```json
{
  "available": true,
  "imported_at": "2026-12-09T12:00:00",
  "stats": { "rating": 1216, "attempts": 3, "solved": 2, "accuracy": 0.6667 },
  "themes": [ { "theme": "fork", "group": "tactics", "total": 500, "solved": 2, "missed_recent": 4 } ]
}
```

| Campo | Significado |
|---|---|
| `available` | `false` sem catálogo importado; aí `themes` é `[]` |
| `stats.rating` | rating de táticas do catálogo: mesma fórmula dos seus puzzles, começando em 1200, contra o rating de cada puzzle; número **separado** do rating dos seus erros; `null` sem tentativa contada |
| `stats.attempts`, `accuracy` | tentativas contadas no catálogo e fração de acertos (`null` sem tentativa) |
| `stats.solved` | puzzles distintos do catálogo que você já acertou |
| `themes[].theme` | tag do Lichess (os 42 temas, na ordem fixa dos grupos); nome, descrição e diagrama são do front |
| `themes[].group` | `tactics`, `mates`, `middlegame` ou `endgames` |
| `themes[].total`, `solved` | puzzles importados no tema e quantos deles você acertou (`solved` ≤ `total`) |
| `themes[].missed_recent` | quantas vezes você deixou passar o tema nas últimas 20 partidas, pelo mapa dos 6 temas do app (todos os temas de mate mostram o número de `mate`; `fork`, `pin`, `skewer` e `hangingPiece` o seu; os demais, 0) |

**Erros:** `409 user_not_configured`.

O treino do catálogo conta na meta diária, na sequência de dias e no desafio da semana; um puzzle que você errou
volta pela fila de revisão (`GET /api/training/queue`), com as mesmas caixas dos seus puzzles. Rating por tema,
trilhas, mapa e radar continuam só com os seus erros.

## POST /api/training/catalog/{theme}/puzzle

Escolhe o próximo puzzle do tema e devolve o detalhe dele (mesma resposta de `GET /api/puzzles/{id}`, sem a
solução). Corpo opcional: `{ "today": "AAAA-MM-DD" }`.

Escolha: entre os puzzles do tema que você ainda não tentou, sorteia um com rating a até 100 pontos do seu rating
de táticas, depois 200, depois 400, depois qualquer um. Acabados os não tentados, repete o critério entre os
que você ainda não acertou.

**Erros:** `404 catalog_empty` (tema sem puzzle não resolvido), `409 catalog_not_imported`,
`409 user_not_configured`, `422 invalid_parameter` (tema fora dos 42, `today` inválido).

## GET /api/training/openings

As aberturas que têm puzzle no catálogo, com o seu desempenho e quantas partidas suas são de cada uma.

```json
{
  "available": true,
  "imported_at": "2026-12-09T12:00:00",
  "openings": [ { "family": "Sicilian Defense", "total": 700, "solved": 2, "games": 31 } ]
}
```

| Campo | Significado |
|---|---|
| `available` | `false` sem puzzle com abertura no catálogo; aí `openings` é `[]` |
| `openings[].family` | família da abertura, com o mesmo nome das outras rotas (`opening_family`); é o valor a mandar no próximo puzzle |
| `openings[].total`, `solved` | puzzles do catálogo nessa abertura e quantos deles você acertou |
| `openings[].games` | suas partidas dessa família, das duas cores e de qualquer ritmo |

Ordem: mais partidas suas primeiro, depois mais puzzles, depois o nome. Só aparece abertura com `total` > 0.

A família do puzzle sai da primeira tag de abertura do Lichess, casada com o nome do app ignorando maiúsculas,
acentos, apóstrofos, hífens e sublinhados (`Queens_Pawn_Game` = `Queen's Pawn Game`). Como no resto do app,
London System, Colle System e Torre Attack são famílias próprias mesmo quando o Lichess as registra dentro de
Queen's Pawn Game ou Indian Defense. `Russian_Game` vira `Petrov's Defense`, `Englund_Gambit_Complex` vira
`Englund Gambit`, `Giuoco_Piano` vira `Italian Game`, `Kings_Pawn` vira `King's Pawn Game` (1.e4 e 1.e4 e5 são dessa
família na teoria do app), `System System_Double_Duck_Formation` vira `Bird Opening` (onde o app guarda a Double Duck
Formation) e o sufixo `_with_...` é ignorado.

Não casam: famílias do app sem puzzle no arquivo (Amsterdam Attack, Basque Opening, Dresden Opening, Formation,
Queen's Pawn Mengarini Attack, Zaire Defense) e tags raras do Lichess sem família no app (Gedults Opening,
Guatemala Defense, Crab Opening, Bronstein Gambit), que aparecem com o nome do Lichess e `games` 0.

**Erros:** `409 user_not_configured`.

## POST /api/training/openings/puzzle

Próximo puzzle de uma abertura. Corpo: `{ "family": "Sicilian Defense", "today": "AAAA-MM-DD" }` (`today`
opcional). Mesma resposta e mesmo critério de escolha de `POST /api/training/catalog/{theme}/puzzle`; o puzzle é
do catálogo (`kind: "lichess"`), com as mesmas rotas de dica e tentativa, a mesma revisão e o mesmo rating.

**Erros:** `404 catalog_empty` (abertura desconhecida ou sem puzzle não resolvido), `409 catalog_not_imported`,
`409 user_not_configured`, `422 invalid_parameter` (`family` ausente, vazia ou com mais de 100 caracteres, `today` inválido).

## GET /api/training/queue

A fila "devidos hoje". Query: `limit` (1 a 100, padrão 20) e `today`.

```json
{
  "generation": { "state": "idle", "total": 420, "pending": 0, "error": null, "skipped": 0 },
  "today": "2026-12-09",
  "counts": { "due": 12, "new_available": 5, "new_today": 0, "new_per_day": 5 },
  "items": [ { "id": 17, "...": "item de puzzle, sem solução" } ]
}
```

`counts.due`: vencidos no total (não só os da página). `new_available`: novos que ainda cabem hoje
(`min(cota restante, desbloqueados sem progresso)`). `new_today`: novos já iniciados hoje.
`items`: vencidos primeiro, depois novos, na ordem das regras; no máximo `limit`.
Entre os vencidos entram os puzzles do catálogo do Lichess (`kind: "lichess"`) que você já errou, pediu a solução
ou acertou com dica, e eles contam em `due`; os **novos** são só os dos seus erros.
**Fila vazia** (`items: []`, tudo zero) com `generation.total: 0` = sem partida analisada; com
`total > 0` e `pending: 0` = nada para hoje (volte amanhã ou abra as trilhas). **Erros:** `409 user_not_configured`,
`422 invalid_parameter`.

## GET /api/training/map

Mapa de treino: as trilhas e "onde você mais erra". Query: `today`.

```json
{
  "generation": { "state": "running", "total": 420, "pending": 310, "error": null, "skipped": 0 },
  "today": "2026-12-09",
  "totals": { "puzzles": 57, "new": 40, "learning": 6, "reviewing": 9, "mastered": 2, "due": 12 },
  "coverage": { "errors": 190, "puzzles": 57, "discarded": 61 },
  "unlock": { "initial": 5, "step": 5, "per_solved": 3, "new_per_day": 5 },
  "trails": [
    {
      "phase": "middlegame", "theme": "hanging",
      "errors": 18, "avg_loss": 27.4,
      "total": 18, "unlocked": 10, "solved": 4,
      "states": { "new": 13, "learning": 2, "reviewing": 2, "mastered": 1 },
      "due": 3,
      "status": "open", "order": 1
    }
  ]
}
```

- `trails`: uma por `(phase, theme)` com puzzle, ordenadas por `errors` (maior primeiro), depois `avg_loss`.
  `errors` = `total` = puzzles `ready` da célula; `avg_loss` com uma casa.
- `solved`: puzzles da trilha com acerto contado; `unlocked` pela fórmula acima (ex.: 4 resolvidos →
  `5 + 5·⌊4/3⌋ = 10`).
- `coverage.errors`: erros do usuário nas partidas analisadas que atendem à classe mínima configurada
  (`PUZZLE_MIN_CLASS`; por padrão `mistake` + `blunder`); `puzzles` os que viraram
  puzzle; `discarded` os candidatos descartados (sem lance único etc.). O resto é o que passou do teto por
  partida ou ainda está pendente.
- `status`: `done` quando todos os puzzles da trilha foram resolvidos, senão `open`. `order`: posição da trilha
  dentro da fase (mais puzzles primeiro, `other` no fim).
- Mapa vazio: `trails: []` e zeros. **Erros:** `409 user_not_configured`, `422 invalid_parameter`.

## GET /api/training/stats

Estatísticas simples de treino. Query: `days` (1 a 365, padrão 30) e `today`. Só tentativas **contadas**, de **todos** os puzzles, inclusive os que depois foram descartados numa regeração (o histórico de treino não some); o tema é o gravado no puzzle.

```json
{
  "generation": { "state": "idle", "total": 420, "pending": 0, "error": null, "skipped": 0 },
  "today": "2026-12-09",
  "reviewed": 48,
  "correct": 33,
  "accuracy": 0.6875,
  "streak_days": 4,
  "best_streak_days": 9,
  "by_day": [ { "date": "2026-12-08", "reviewed": 10, "correct": 7 }, { "date": "2026-12-09", "reviewed": 6, "correct": 5 } ],
  "by_theme": [ { "theme": "hanging", "reviewed": 20, "correct": 11, "accuracy": 0.55 } ],
  "solved_total": 31,
  "previous_accuracy": 0.6,
  "rating": { "current": 1240, "delta": 46, "weekly": [ { "date": "2026-12-09", "rating": 1240 } ] },
  "by_theme_phase": [ { "theme": "hanging", "phase": "middlegame", "reviewed": 12, "correct": 7, "accuracy": 0.5833, "rating": 1210 } ],
  "by_phase": [ { "phase": "middlegame", "reviewed": 30, "correct": 20, "accuracy": 0.6667, "rating": 1235 } ],
  "by_box": [ { "box": 1, "reviewed": 20, "correct": 12, "accuracy": 0.6 } ],
  "avg_duration_ms": 11800,
  "avg_correct_ms": 14100,
  "avg_wrong_ms": 9200,
  "error_reasons": [
    { "reason": "short_calc", "count": 8, "share": 0.5333 },
    { "reason": "ignored_threat", "count": 5, "share": 0.3333 },
    { "reason": "too_fast", "count": 2, "share": 0.1333 }
  ]
}
```

`solved_total`: puzzles com ao menos um acerto contado, em todo o histórico. `previous_accuracy`: `accuracy` dos
`days` dias anteriores à janela. `rating.current` é `null` sem tentativa; `delta` é a diferença para o rating no
começo da janela; `weekly` tem 12 semanas móveis terminando em `today` (`date` é o último dia de cada uma).
`by_theme_phase`, `by_phase` e `by_box` usam a janela `days`; o `rating` de cada célula ou fase usa todo o
histórico dela e é `null` com menos de 5 tentativas. `by_box`: sempre as 5 caixas; a caixa é a do puzzle no momento
da tentativa, refeita pela sequência de tentativas.

`avg_duration_ms`, `avg_correct_ms`, `avg_wrong_ms`: tempo médio, em milissegundos, das tentativas contadas da janela
`days` que têm `duration_ms`. `avg_correct_ms` só `correct`, `avg_wrong_ms` só `wrong` (inclui o erro depois de pedir
dica), `avg_duration_ms` junta os dois; `gave_up` e `hinted` ficam de fora. Arredondado ao inteiro mais próximo, metade
para cima. `null` sem dado (tentativas antigas não têm duração).

`error_reasons`: por que os erros aconteceram. Entram só as tentativas `wrong` contadas da janela que têm
`duration_ms`; cada uma recebe **um** motivo, nesta precedência:

- `too_fast`: `duration_ms` menor que a metade da mediana das durações dos acertos (`correct`) contados da janela. Só
  vale com 5 acertos com duração ou mais. A mediana não é arredondada (com quantidade par, é a média dos dois do meio)
  e duração igual à metade **não** é rápida.
- `ignored_threat`: a ameaça existia **antes** do lance e **continuou depois**. Ameaça é uma peça sua (menos o rei) que
  o adversário captura ganhando material, ou um mate em 1 dele se você passasse a vez (sem estar em xeque). Peça
  ameaçada é comparada pela casa: se ela saiu dali, a ameaça foi tratada. É calculada quando a tentativa é gravada.
- `short_calc`: os demais erros, inclusive os gravados antes desta regra existir.

Cada item traz `reason`, `count` e `share` (`count` / total com motivo, 4 casas, metade para cima; a soma dos `share`
pode diferir de 1 por até 0,00015). Ordem: `count` decrescente; empate na ordem acima. Motivo sem erro não aparece;
`[]` sem dado.

`user_rating` igual a 0 na partida de origem vale como ausente: os pontos do puzzle e o rating inicial usam 1200
(o Chess.com não devolve 0).

`reviewed`/`correct`: tentativas contadas na janela; `accuracy` = `correct / reviewed` (`null` sem
tentativas). `streak_days`: dias seguidos com ao menos uma tentativa contada, terminando em `today`
(ou em ontem, se hoje ainda não treinou). `best_streak_days`: a maior sequência de dias seguidos de todo o
histórico (não depende de `days`). `by_day`: todos os dias da janela, com zeros, do mais antigo ao mais novo.
`by_theme`: só temas com tentativa (puzzle descartado mantém o tema que tinha). Sem treino ainda: zeros, `accuracy: null`, listas com os dias zerados
(`by_theme: []`).
`streak_days` e `best_streak_days` contam também os dias em que você só treinou puzzles do catálogo do Lichess.
Os demais números (`reviewed`, `accuracy`, `by_day`, temas, fases, caixas e `rating`) são só dos seus erros; o
desempenho no catálogo está em `GET /api/training/catalog`.

## DELETE /api/engine/cache

Limpa o cache de avaliações do motor. Apaga **só** as avaliações guardadas (`position_evals`): partidas, análises,
puzzles, tentativas, repertório e dicas ficam. Elas voltam a ser calculadas quando forem pedidas.

```json
{ "removed": 1240 }
```

Também zera os contadores `hits` e `misses` de `GET /engine/status`.

Como as outras rotas que alteram dados, recusa origem ou `Host` de fora (`403`).

## POST /api/bot/move

Um lance do robô. O servidor não guarda a partida: o front manda tudo a cada pedido. Nada é gravado no banco.

```json
{ "start_fen": null, "moves": ["e2e4", "e7e5"], "level": 800, "color": "white", "seed": null }
```

`start_fen`: posição inicial (padrão a de sempre); `moves`: os lances em UCI desde ela; `level`: inteiro de 400 a
3190 (rótulo aproximado) ou `"max"`; `color`: a cor que o robô joga. Campos a mais (como `clock`) são ignorados.
Em `moves`, o roque vale como `e1g1` e também como "rei sobre a própria torre" (`e1h1`).
Na `start_fen` os contadores têm limite, porque o Stockfish 19 encerra o processo com valores absurdos (o 16 aceitava):
meio-lance sem captura ou peão (`halfmove`) de 0 a 99 e número do lance (`fullmove`) de 1 a 9999; fora disso,
`422 invalid_position` sem abrir o motor. FEN de 5 campos (só `halfmove`) também tem o `halfmove` conferido e vale `fullmove` 1; sem contadores (4 campos) continua valendo.

```json
{ "uci": "g1f3", "thinking_ms": 140 }
```

**Força:** de 1320 para cima, o limite de força do próprio Stockfish; abaixo, sorteio entre os melhores lances, com
chance de ignorar capturas e peças atacadas (quanto menor o nível, mais); `max`, força total.

**`seed` só reproduz o lance abaixo de 1320.** De 1320 a 3190 o limite de força do Stockfish (`UCI_LimitStrength`)
não é determinístico: o motor sorteia por conta própria e o `seed` não vale. Em `max` não há sorteio e o `seed` é
ignorado; o lance costuma se repetir, mas pode mudar quando a busca é cortada pelo limite de tempo.

O robô usa um processo de motor separado, fechado após 5 minutos parado.

Motor vivo que não responde (mudo) é morto pela vigia do próprio robô depois do limite da busca (1,5 s nos níveis abaixo de 1320 e em `max`, 0,5 s nos demais) mais 5 s de tolerância; o processo é refeito e a busca repetida uma vez. Se o motor novo também ficar mudo, a rota responde `503 engine_failed`, e a chamada seguinte não espera a anterior: abre outro motor.

**Erros:** `422 invalid_position` (FEN ou lance ilegal), `422 bot_level_invalid`, `409 not_bot_turn`, `409 game_over`
(mate, empate, três repetições ou 50 lances), `503 engine_not_found`, `503 engine_failed`, `422 invalid_parameter`.

## GET /api/training/journey

A trilha numerada, o puzzle do dia e as metas. Query: `today`.

```json
{
  "level": 8, "total": 57,
  "nodes": [ { "position": 7, "puzzle_id": 31, "state": "done", "theme": "fork" }, { "position": 8, "puzzle_id": 17, "state": "current", "theme": null } ],
  "daily": { "puzzle_id": 12, "theme": "hanging", "phase": "middlegame", "difficulty": "easy", "done": false },
  "goal": { "done": 5, "target": 8 },
  "week_challenge": { "done": 12, "target": 20 },
  "records": { "storm": 23, "streak": null }
}
```

`level` = resolvidos (com acerto contado) + 1; `total`: puzzles prontos. `nodes`: até 5 feitos, o atual e os 10
seguintes. Ordem: resolvidos pela data do primeiro treino; depois os vencidos, os novos liberados e os demais, por
tema; por último os trancados. `state` `locked` é só de exibição: não impede tentar. `nodes[].theme` é o tema do puzzle
(`mate`, `fork`, `skewer`, `pin`, `hanging` ou `other`, o mesmo de `GET /api/puzzles/{id}`); é `null` no nó
`current` (o tema fica escondido) e quando `puzzle_id` é `null`.

`daily`: entre os puzzles gerados antes de `today`, um do tema mais frequente, o mesmo o dia todo; `done` é `true`
depois de acertá-lo hoje sem dica (acerto `hinted` não conta). Refazer os puzzles de uma partida (reanálise ou outra
versão de geração) não muda a data em que cada puzzle foi gerado: o puzzle do dia continua o mesmo, com o "feito",
mesmo se a solução mudar (o progresso do puzzle recomeça, mas o acerto de hoje continua valendo); se o puzzle for
descartado, sai do grupo e outro vira o do dia. Sem puzzle seu gerado antes de `today`, o puzzle do dia
vem do catálogo do Lichess (`GET /api/puzzles/{id}` devolve `kind: "lichess"`): um de rating 1200 a 1799 (sem nenhum
nessa faixa, qualquer um), escolhido pela data e o mesmo o dia todo, mesmo depois de resolvido e mesmo se o catálogo for
reimportado no mesmo dia (a cópia servida hoje é reaproveitada, com o "feito" dela; só sem cópia de hoje vale a escolha
pela data). Nesse caso este `GET` grava a cópia do puzzle no banco na primeira chamada e a marca como a do dia
(`generation` `daily:AAAA-MM-DD`, que não aparece na API). Sem puzzle seu anterior a hoje e sem catálogo importado,
`puzzle_id` e os rótulos são `null`. `goal.done`: tentativas
contadas hoje (a meta, 8, é fixa por enquanto); `week_challenge.done`: tentativas contadas desde segunda-feira.
Os dois contam também as tentativas do catálogo do Lichess; nós e nível são só dos seus erros.

`records`: melhor placar de cada modo nas corridas registradas (`POST /api/training/runs`); `null` sem corrida no
modo. A tabela `training_runs` (migração `0013`) guarda só usuário, modo, placar e data; desfazer a migração apaga
os placares. O `DELETE /api/engine/cache` não mexe neles.

**Erros:** `409 user_not_configured`, `422 invalid_parameter`.

## GET /api/training/run-puzzles

Os puzzles de uma corrida de Storm (Relâmpago) ou Streak (Corrida), tirados da base do Lichess importada.

Query: `mode` (`storm` ou `streak`, obrigatório), `count` (1 a 100, padrão 30), `seed` (inteiro de 0 a
2147483647, opcional: a mesma semente sobre a mesma base devolve a mesma lista; sem ela, sorteia).

```json
{
  "mode": "storm",
  "puzzles": [
    { "lichess_id": "abc12", "fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
      "moves": ["e2e4", "e7e5"], "rating": 612 }
  ]
}
```

`puzzles` vem em rating crescente, espalhado de 600 a 2400. Menos itens que `count` só quando a base não tem o
bastante nessa faixa. Os dois modos sorteiam do mesmo jeito.

O formato é o do Lichess, diferente de `GET /puzzles/{id}`: `fen` é a posição **antes** do lance do adversário,
`moves[0]` é esse lance (a jogar sozinho na tela) e, a partir de `moves[1]`, alternam-se o lance do usuário e a
resposta. A solução vai junto (é dado público) e o **navegador julga**: vale o lance igual ao gravado; quando o
gravado dá mate, qualquer outro lance que dê mate também vale.

A rota só lê: não grava tentativa, não entra na revisão nem no rating. No fim da corrida o front envia o placar
para `POST /api/training/runs`.

**Erros:** `409 user_not_configured`, `409 catalog_not_imported`, `422 invalid_parameter`.

## POST /api/training/runs

Registra uma corrida terminada de Storm ou Streak e diz se o placar é recorde.

```json
{ "mode": "storm", "score": 23, "today": "2026-12-18" }
```

`mode`: `storm` ou `streak`. `score`: inteiro de 0 a 10000 (`true`, decimal e texto são recusados). `today`
(opcional): data local, a no máximo 1 dia da data do servidor.

```json
{ "mode": "storm", "score": 23, "best": 23, "is_record": true }
```

`best`: maior placar do usuário nesse modo, já contando esta corrida. `is_record`: `true` só quando o placar passa
o melhor anterior; igualar não é recorde e a primeira corrida de placar 0 também não. O placar é declarado pelo
cliente (app local) e cada chamada grava uma corrida: o front envia uma vez por corrida terminada.

**Erros:** `409 user_not_configured`, `422 invalid_parameter` (nada é gravado).

## GET /api/training/themes

Um resumo por tema, sempre os seis.

```json
{
  "recent_games": 20,
  "themes": [
    { "theme": "hanging", "total": 18, "solved": 4, "accuracy": 0.55, "rating": 1210, "missed_recent": 6, "allowed_recent": 2 }
  ]
}
```

`total`: puzzles prontos do tema; `solved`: com acerto contado. `accuracy`: de todas as tentativas contadas
(`null` sem tentativa). `rating`: `null` com menos de 5 tentativas no tema. `missed_recent`/`allowed_recent`: de
`missed_themes` em `GET /stats/diagnosis` nas últimas `recent_games` partidas analisadas.

**Erros:** `409 user_not_configured`.

## Erros novos desta etapa

| HTTP | `code` | Quando |
|---|---|---|
| 404 | `puzzle_not_found` | `id` inexistente, descartado ou de outro usuário |
| 422 | `illegal_move` | `move` válido em UCI mas ilegal na posição do puzzle (nada é gravado) |

Os demais (`user_not_configured`, `invalid_parameter`) são os de sempre. Banco vazio, geração em andamento
e usuário sem partida analisada **não são erro**: `200` com zeros e `generation` explicando.

## Banco (migração `0004`)

Informação para quem implementa; o front não depende disto. Segue as convenções de nomes do `models.py`.

| Mudança | Conteúdo |
|---|---|
| `game_analyses.puzzle_version` | texto, `server_default ''`: versão de geração aplicada à partida (vazio = pendente; ver "Geração em segundo plano") |
| tabela `puzzles` | `id`; `kind` (texto, padrão `own_mistake`); `game_id` (FK, `ON DELETE CASCADE`, **nulo** para tipos sem partida); `ply` (nulo idem); único `(kind, game_id, ply)`; `status` (`ready`\|`discarded`); `discard_reason` (nulo se `ready`); `fen`, `epd`, `color`, `phase`, `theme`; `loss` (cópia de `moves.win_chance_loss`, nulo se não houver); `mistake_uci`, `mistake_san`; `last_move_uci`, `last_move_san` (nulos se não há); `solution_uci`; `line_uci` (UCI separados por espaço); `eval_best_cp`/`eval_best_mate`, `eval_second_cp`/`eval_second_mate` (**brancas**, um dos dois, como em `moves`); `opening_line` (UCI com vírgulas, nulo se `ply` > 40); `engine_version`, `depth` (nulos se não houve motor), `generation` (versão de geração do puzzle), `generated_at` (quando o puzzle apareceu pela primeira vez; refazer não muda) |
| índices de `puzzles` | `(status, phase, theme)`; `(epd)`; `(game_id)` |
| tabela `training_progress` | `puzzle_id` (PK e FK, `CASCADE`); `box` (1 a 5); `due_on` (data); `attempts`, `hits` (só contadas); `first_seen_on`, `last_counted_on` (datas); `updated_at` |
| índice de `training_progress` | `(due_on)` |
| tabela `puzzle_attempts` | `id`; `puzzle_id` (FK, `CASCADE`); `attempted_at` (UTC); `attempted_on` (data usada); `move_uci` (nulo em `give_up`); `result` (`correct`\|`wrong`\|`gave_up`\|`hinted`); `counted` (bool); `duration_ms` e `threat_ignored` (nulos; migração `0011`) |
| índices de `puzzle_attempts` | `(puzzle_id)`; `(attempted_on)` |

- **Colunas de `phase`/`theme`/`status` como texto**, sem enum no banco (mesmo padrão de `moves.phase`);
  a validação fica no código.
- Descartados ficam gravados (`status = 'discarded'`) para a contagem em `coverage` e para o app não refazer
  o trabalho; `GET` nunca os devolve.
- `puzzles.solution_uci` mudou ao regerar: apagar a linha de `training_progress` desse puzzle. Tentativas
  antigas ficam (histórico).
- Posição "desbloqueada": função de janela (`row_number() over (partition by phase, theme order by loss desc, id)`)
  comparada com `desbloqueados` da trilha; o SQLite do projeto já a suporta.
- A migração só acrescenta; a coluna nova entra com `ADD COLUMN` (rápida). **Downgrade da `0004` apaga o
  progresso e o histórico de treino do usuário** (como a `0003` com o repertório).
- Código novo previsto (não escrito nesta rodada): `services/puzzles.py` (candidatos, regras de lance único),
  `services/temas.py` (funções puras do tema, testáveis com FENs), `services/treino.py` (caixas, fila, trilhas),
  `services/geracao_puzzles.py` (`PuzzleManager`), `api/puzzles.py`, `api/training.py`; método
  `evaluate_lines(board, count)` no motor (os fakes dos testes também implementam); `PUZZLE_DEPTH` em
  `config.py` (mais `PUZZLE_MIN_CLASS`, `PUZZLE_MAX_PER_GAME`, `PUZZLE_MARGIN`); `puzzle_engine_factory` opcional em `create_app`.

---

## GET /api/settings

Só leitura, para a tela de Configurações. Responde `200` sempre, também sem usuário configurado (a tela precisa
abrir para explicar o `.env`). Não há `PUT`: tudo aqui vem do `.env` e vale depois de reiniciar o back.

```json
{
  "account": { "configured": true, "source": "env" },
  "engine": {
    "version": "Stockfish 16", "analysis_depth": 12, "analysis_workers": 2, "analysis_mode": "full",
    "deep_depth": 20, "interactive_threads": 1, "interactive_hash_mb": 128
  },
  "data": { "db_size_bytes": 52428800 }
}
```

- `engine.version`: a linha `id name` do motor, a mesma de `GET /api/engine/status`; `null` se o motor não está
  disponível. Se o binário principal não abriu e a reserva (`STOCKFISH_FALLBACK_PATH`) entrou, é a versão da reserva. O
  caminho do binário não é enviado. O front compara com `engine.version` da análise de cada partida
  (`GET /api/games/{id}`) para saber se ela foi feita por outro motor.
- `data.db_size_bytes`: arquivo do banco mais o `-wal`, se existir; `null` se o banco não é um arquivo.
- Sem dados da conta (o nome está em `GET /api/health`) e sem provedor, modelo ou chave do LLM (estão em
  `GET /api/tips/status`: a tela faz as duas chamadas).

## GET /api/export/games.pgn

Baixa o PGN **como está guardado** (com os cabeçalhos originais do Chess.com) de cada partida do usuário, da mais
antiga para a mais nova (`end_time`), separadas por linha em branco. Sem partidas: `200` com corpo vazio.

Query (todos opcionais): `from`, `to` (`AAAA-MM-DD`, dias UTC, inclusivos), `time_class` e `color` (a sua cor).

Resposta: `Content-Type: application/x-chess-pgn`, `Content-Disposition: attachment; filename="goldfish-partidas.pgn"`,
`Cache-Control: no-store`, em fluxo (sem `Content-Length`).

Erros, todos antes do primeiro byte: `409 user_not_configured`, `422 invalid_parameter`. Falha depois do primeiro
byte **interrompe a conexão** (não há como mandar o envelope de erro): o download fica incompleto e o log leva só o
tipo do erro.

## GET /api/export/analyses.csv

Uma linha por lance das partidas com análise `done`, na ordem das partidas e dos lances. Mesma query, cabeçalhos,
erros e comportamento em fluxo de `games.pgn`, com `Content-Type: text/csv; charset=utf-8` e
`filename="goldfish-analises.csv"`. Sem partidas: só o cabeçalho.

Colunas: `game_id,end_time,ply,move_number,color,san,best_san,eval_before_cp,eval_before_mate,eval_after_cp,eval_after_mate,win_chance_loss,phase`.

- Sem FEN, sem nome de adversário e sem o nome do usuário. `color` é a cor de quem fez o lance.
- `end_time` em UTC (`2026-12-08T14:30:00Z`); avaliações do ponto de vista das brancas; vazio = não há valor.
- Números saem como números (`-35` continua `-35`). Só em `san` e `best_san`, um valor que começa com `=`, `+`,
  `-`, `@`, tabulação ou retorno de carro ganha um apóstrofo na frente, para a planilha não o ler como fórmula.

# Etapa 6 — Dicas com LLM

**Status: aprovada e implementada em `backend/`** (ajustes feitos na implementação estão nas seções "Verificado na documentação dos provedores" e "Cache de leitura"). Só acrescenta rotas, uma tabela
(`tips`, migração `0005`) e variáveis do `.env`; nada das etapas 1 a 5 muda.

## Ideia em uma frase

O usuário clica em "Gerar dicas"; o back monta um **resumo JSON determinístico** com números que ele já calculou,
manda ao modelo configurado (local ou com chave própria) e **valida** o que volta: só ficam dicas que citam
estatísticas que existem no resumo, e os links para o app são montados pelo servidor, nunca pelo modelo.

Princípios (do usuário) e como o desenho os cumpre:

| Princípio | Como |
|---|---|
| O LLM só interpreta, nunca calcula | Todo número, ranking, diferença e proporção que uma dica possa precisar **já está no resumo** (ex.: `delta` entre períodos). O servidor descarta dica com número que não vem do resumo. |
| Configurável | `.env`: `none`, qualquer API compatível com a da OpenAI (Ollama, LM Studio, vLLM, OpenAI) ou Anthropic. |
| Útil e offline sem LLM | Padrão `LLM_PROVIDER=none`. Nada nas telas antigas depende disto; `/dicas` mostra o resumo mesmo sem LLM (é uma leitura dos seus números). |
| Privacidade | Nada é enviado sem clique. Provedor fora desta máquina exige confirmação explícita (`confirm_send`). O resumo é auditável antes (`GET /api/tips/summary`) e a lista do que **nunca** sai está abaixo. |
| Código aberto | Prompt em arquivo do repositório; cliente HTTP de ~100 linhas, sem SDK. |

**Fora do escopo:** chat livre com o modelo; análise de posição pelo modelo (quem avalia é o Stockfish); qualquer envio
a serviço "nosso"; geração automática (após sync, análise ou ao abrir a tela).

## Rotas (visão geral)

| Rota | Para que serve |
|---|---|
| `GET /api/tips/status` | LLM configurado? provedor, modelo, destino, estado da geração. Nunca devolve a chave. |
| `GET /api/tips/summary` | **Exatamente** o que seria enviado (resumo + prompt), com hash e tamanho estimado. Não chama o LLM. |
| `POST /api/tips/generate` | Pede a geração (manual). Segundo plano; reaproveita se o resumo não mudou. |
| `GET /api/tips` | Dicas de um lote (padrão: o mais recente) e o estado da geração. |
| `GET /api/tips/batches` | Histórico: um item por geração. |
| `PATCH /api/tips/{id}` | Marcar `useful`, `dismissed` ou limpar. |

Todas exigem `CHESSCOM_USERNAME` (`409 user_not_configured`). **Só `POST /api/tips/generate` pode falar com o provedor**;
as outras rotas e a subida do app nunca abrem conexão externa (continua valendo a [ADR-008]: o front só chama `/api`,
não há CORS, e o back só sai da máquina por ordem de um clique).

## Configuração (`.env`)

| Variável | Padrão | Significado |
|---|---|---|
| `LLM_PROVIDER` | `none` | `none`, `openai_compat` ou `anthropic`. Outro valor: o back não sobe, com mensagem clara (como `PUZZLE_MIN_CLASS`). |
| `LLM_MODEL` | vazio | Nome do modelo. Anthropic: vazio = `claude-sonnet-5-5`. `openai_compat`: obrigatório. |
| `LLM_BASE_URL` | vazio | `openai_compat`: obrigatório, **com o `/v1`** (ex.: `http://localhost:11434/v1` no Ollama, `http://localhost:1234/v1` no LM Studio, `https://api.openai.com/v1`). Anthropic: vazio = `https://api.anthropic.com`. Sem `/` no fim. |
| `LLM_API_KEY` | vazio | Opcional em modelo local; obrigatória na Anthropic. |
| `LLM_TIMEOUT_SECONDS` | `120` | Espera pela resposta (1 a 600). A conexão tem limite fixo de 10 s. Modelo local lento pode precisar de mais. |
| `LLM_MAX_OUTPUT_TOKENS` | `16000` | Limite de resposta (200 a 21000). **Modelos que pensam (Claude 5, o-series) gastam este mesmo limite pensando antes de responder**: com valor baixo a resposta vem cortada (`provider_truncated`). Acima de ~21000 a Anthropic passa a exigir streaming. |
| `TIPS_MAX` | `5` | Máximo de dicas por geração (1 a 10). |
| `TIPS_KEY_POSITIONS` | `8` | Posições-chave no resumo (0 a 20). `0` = nenhuma FEN sai da máquina. |

`LLM_PROVIDER=none` (ou vazio) **não é erro**: o recurso fica desligado. Configuração incompleta também não derruba o app:
`GET /api/tips/status` devolve `configured: false` e `problem` (tabela adiante), e `POST /generate` responde `409 llm_not_configured`.

- A chave só existe em memória do back. Nunca aparece em log, resposta, mensagem de erro, resumo ou banco (`status` só diz `api_key_set`).
  Mensagens vindas do provedor são cortadas em 200 caracteres e, se a chave aparecer nelas, trocadas por `***`.
- **Proxy (revisão de privacidade).** Destino **local** (`localhost`, `127.0.0.0/8`, `::1`): o cliente HTTP **ignora** o ambiente
  (`trust_env=False`): `HTTP_PROXY`/`ALL_PROXY` nunca carregam o resumo de `http://localhost` para fora da máquina. Destino
  **externo**: o proxy do ambiente (`HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY`/`NO_PROXY`) continua valendo ([ADR-008]) e
  `destination.via_proxy` (em `status` e `summary`) diz `true` quando ele carregaria a chamada; a tela de confirmação deve
  mostrar isso. A URL do proxy nunca sai do back. Efeito colateral: destino local também ignora `SSL_CERT_FILE`/`SSL_CERT_DIR`.
- **`http://` sem TLS com chave, para fora da máquina, é recusado:** `problem: "insecure_base_url"` (a chave e o resumo
  viajariam em texto aberto). Vale para `http://` com `LLM_API_KEY` e host que não seja loopback (inclui 192.168.x.x).
  `http://` sem chave para a rede interna é aceito (o `confirm_send` continua exigido); `https://` e `localhost` são livres.
- O back loga (nível INFO, uma linha por chamada ao provedor, `app.services.llm`): provedor, modelo, resultado (código HTTP ou código do erro), duração e tamanhos em bytes enviados e recebidos. Nunca o prompt, o resumo, a FEN, a resposta ou a chave.

## Provedores: interface mínima

```python
class LLMClient(Protocol):
    provider: str   # "openai_compat" | "anthropic"
    model: str
    def complete(self, system: str, user: str) -> str:   # texto -> texto; levanta LLMError(code, message)
        ...
```

Texto para texto, **sem** `response_format`, `tools` nem esquema do provedor: o formato JSON é pedido no prompt e conferido
pelo servidor. É o que funciona em qualquer servidor compatível (nem todo Ollama/LM Studio aceita `json_object`).

| Provedor | Chamada |
|---|---|
| `openai_compat` | `POST {LLM_BASE_URL}/chat/completions`, `{"model", "messages": [{"role":"system"},{"role":"user"}], "max_tokens"}` (em `api.openai.com` o campo é `max_completion_tokens`); cabeçalho `Authorization: Bearer` **só se** houver chave; texto em `choices[0].message.content`. Sem `temperature`. |
| `anthropic` | `POST {LLM_BASE_URL}/v1/messages`, cabeçalhos `x-api-key`, `anthropic-version: 2026-10-21` e `content-type: application/json`, `{"model", "max_tokens", "system", "messages": [{"role":"user"}], "output_config": {"effort": "low"}}` (o `output_config` só vai para modelos que o aceitam, abaixo); texto: os blocos `type: "text"` de `content`, juntados. Sem `temperature`. |

**Verificado na documentação dos provedores (mudou em relação à proposta):** (1) a Anthropic aceita `anthropic-version: 2026-10-21`
(a que a documentação atual da Anthropic lista; a proposta citava `2023-06-01`, de memória); (2) alguns modelos novos **rejeitam `temperature`**
(e os locais variam), então ela não é enviada: a estabilidade vem do prompt e da validação, não da temperatura; (3) a OpenAI pede
`max_completion_tokens` (o `max_tokens` é legado e os modelos de raciocínio o recusam), mas Ollama, LM Studio e vLLM só conhecem
`max_tokens`: o campo é escolhido pelo host (`api.openai.com` ou outro). Nada disso muda rotas, formatos de resposta ou `.env`.

**Pensamento e `max_tokens` (revisão).** Nos modelos Claude novos (Sonnet 5.5 e família) o pensamento adaptativo conta no **mesmo**
`max_tokens` da resposta, e o padrão de esforço é `high`/`medium`. Por isso: (1) o padrão de `LLM_MAX_OUTPUT_TOKENS` subiu para
16000; (2) o back envia `output_config: {"effort": "low"}` (resumir estatísticas não pede raciocínio longo) **somente** a modelos
que a documentação lista com `effort`: `claude-{fable,mythos,opus,sonnet,haiku}-5*`, `claude-opus-4-6/4-7/4-8` e `claude-sonnet-4-6`.
Haiku 4.5, Sonnet 4.5, modelos anteriores e qualquer nome desconhecido **não** recebem o campo (eles o recusam com 400, e
sem ele só se gasta mais). Na OpenAI/compatíveis nada de effort (`reasoning_effort` não é enviado: servidores locais o rejeitam).

Cliente: `httpx` (já é dependência, usado no Chess.com). Dois endpoints não justificam SDKs: menos dependências, timeouts
e redação da chave sob nosso controle e o código inteiro cabe numa leitura (o usuário quer aprender com ele).

Erros do cliente (`LLMError.code`), todos viram o `error` da geração em segundo plano:

| `code` | Quando |
|---|---|
| `provider_unreachable` | recusou a conexão, DNS, TLS, proxy (**nada saiu**), ou a conexão caiu depois de aberta (`ReadError`, `WriteError`, `RemoteProtocolError`: **pode ter saído**) |
| `provider_timeout` | passou de `LLM_TIMEOUT_SECONDS` na leitura/escrita (**pode ter saído**) ou a conexão nem abriu em 10 s (**nada saiu**) |
| `provider_auth` | `401` ou `403` (chave errada ou ausente) |
| `provider_error` | outro status `>= 400` (inclui `429`, modelo inexistente) ou corpo sem o texto esperado; a mensagem traz o status. **Redirecionamento `3xx`:** não é seguido (levaria a chave e o resumo a outro endereço) nem repetido; a mensagem é "O provedor respondeu com um redirecionamento (HTTP 307); confira LLM_BASE_URL." e **nunca** repete o destino do `Location` |
| `provider_truncated` | a resposta bateu no limite de tokens (Anthropic `stop_reason: "max_tokens"`; OpenAI `finish_reason: "length"`). Sem nova tentativa; a mensagem manda aumentar `LLM_MAX_OUTPUT_TOKENS`. O texto cortado é descartado |
| `provider_refused` | o provedor recusou responder (Anthropic `stop_reason: "refusal"`; OpenAI `refusal` ou `finish_reason: "content_filter"`). Sem nova tentativa; sem a explicação do provedor na mensagem |

**`data_may_have_been_sent`** (em `generation`, quando `state: "failed"`): `false` só quando a conexão **nem abriu** (`ConnectError`,
`ConnectTimeout`, fila de conexões, proxy recusando, protocolo inválido): nada do resumo saiu. `true` em todo o resto: depois de
aberta a conexão o corpo pode ter chegado ao provedor, mesmo que a resposta tenha falhado (inclui erro HTTP, resposta cortada,
recusa, resposta inválida e erro interno, em que se supõe o pior). `null` quando não há erro. As mensagens dizem "Nada foi
enviado." ou "O resumo pode ter chegado ao provedor."

## O resumo determinístico

`GET /api/tips/summary` (query opcional: `time_class` = `bullet|blitz|rapid|daily`, igual às outras rotas).

> **Como o `time_class` vale:** filtra `scope`, `overall`, `colors`, `phases`, `openings`, `repertoire`, `periods` e `key_positions`.
> **Não** filtra `themes`, `trails` nem `puzzles`: os puzzles e o treino não guardam o ritmo da partida de origem no
> contrato da etapa 5, então esses três blocos sempre cobrem tudo. O resumo mostra isso por inteiro (é auditável).

**Regras:**

1. É função **só do banco e dos parâmetros**: o relógio não entra (nada de "hoje", "últimos N dias contados de hoje", sequências ou "vencem hoje").
   Mesmo banco, mesmo resumo, mesmo `hash`. Os períodos usam como âncora a data da última partida do escopo.
2. JSON canônico para o hash: chaves em ordem alfabética, sem espaços, UTF-8, `separators=(",", ":")`; arredondamento fixo
   (perdas e chances com 1 casa, `score` e proporções com 4). `hash` = SHA-256 em hexadecimal desse texto.
3. Todo item citável tem um `id` (`^[a-z0-9_.-]+$`). **Só ids do resumo podem ser citados por uma dica.** O LLM nunca vê nem devolve
   id de banco, FEN, UCI ou número de partida como referência: o servidor resolve o link a partir do `id`.
4. Todo valor derivado que uma dica pode querer (diferença entre períodos, participação de cada fase nos erros, taxas por partida)
   vem pronto. Se falta um número, falta uma chave no resumo, nunca é o modelo que calcula.
5. Listas têm teto fixo (abaixo) e ordem definida; empate decide por `id`.
6. Termos: **erro** = lance `mistake` ou `blunder` pelos limites atuais; `inaccuracies` é contado à parte. `avg_loss_per_move`
   = média da perda (pontos de chance de vitória, 0 nos lances sem perda) sobre **todos** os lances do usuário analisados;
   `avg_loss_per_error` = média só entre os erros. `errors_per_game` = erros ÷ partidas analisadas do grupo.
7. Só partidas com análise `done` entram em tudo que depende de análise. Partidas sem análise entram apenas nas contagens e
   aproveitamento (`games`, `score`) e aparecem em `scope.games_without_analysis`.

**Exemplo** (valores ilustrativos; um item por lista):

```json
{
  "schema_version": 1,
  "scope": {
    "time_class": null, "games": 3200, "analyzed_games": 100, "games_without_analysis": 3100,
    "small_sample": false, "first_game": "2025-01-03", "last_game": "2026-12-02"
  },
  "thresholds": { "inaccuracy": 5, "mistake": 10, "blunder": 20 },
  "overall": {
    "id": "overall", "games": 3200, "score": 0.515, "analyzed_games": 100, "user_moves": 3400,
    "inaccuracies": 310, "mistakes": 180, "blunders": 150, "errors": 330,
    "errors_per_game": 3.3, "avg_loss_per_move": 4.2
  },
  "phases": [
    { "id": "phase.middlegame", "phase": "middlegame", "user_moves": 1600, "errors": 185, "errors_per_game": 1.85,
      "share_of_errors": 0.5606, "avg_loss_per_move": 5.4 }
  ],
  "colors": [
    { "id": "color.black", "color": "black", "games": 1590, "score": 0.4747, "analyzed_games": 48,
      "errors": 168, "errors_per_game": 3.5, "avg_loss_per_move": 4.5 }
  ],
  "themes": [
    { "id": "theme.hanging", "theme": "hanging", "puzzles": 22, "share_of_puzzles": 0.3860,
      "avg_loss_per_error": 27.4, "attempts": 20, "correct": 11, "accuracy": 0.55 }
  ],
  "trails": [
    { "id": "trail.middlegame.hanging", "phase": "middlegame", "theme": "hanging",
      "puzzles": 18, "avg_loss_per_error": 27.4, "unlocked": 10, "solved": 4 }
  ],
  "openings": [
    { "id": "opening.black.sicilian-defense", "color": "black", "family": "Sicilian Defense", "eco": "B70",
      "reasons": ["most_played", "weakest"], "games": 38, "score": 0.4868, "analyzed_games": 12,
      "errors_per_game": 4.1, "avg_loss_per_move": 5.0,
      "theory": { "left_by_user": 21, "left_by_opponent": 11, "unknown": 6, "avg_theory_plies": 9.4 } }
  ],
  "repertoire": [
    { "id": "repertoire.white", "color": "white", "marked_positions": 4, "games_reached": 119, "deviations": 35,
      "deviation_rate": 0.2941,
      "top_deviations": [
        { "id": "deviation.white.1", "games": 9, "expected": "Bf4", "played": "a3", "move_number": 2 }
      ] }
  ],
  "periods": [
    { "id": "period.recent", "from": "2026-11-03", "to": "2026-12-02", "games": 41, "score": 0.5122,
      "analyzed_games": 20, "errors_per_game": 2.9, "avg_loss_per_move": 3.8,
      "delta": { "score": 0.0344, "errors_per_game": -0.6, "avg_loss_per_move": -0.5 } },
    { "id": "period.previous", "from": "2026-10-04", "to": "2026-11-02", "games": 38, "score": 0.4778,
      "analyzed_games": 18, "errors_per_game": 3.5, "avg_loss_per_move": 4.3, "delta": null }
  ],
  "puzzles": {
    "id": "puzzles", "errors_in_scope": 190, "became_puzzles": 57, "discarded": 61,
    "attempts": 48, "correct": 33, "accuracy": 0.6875
  },
  "key_positions": [
    { "id": "kp.1", "color": "black", "phase": "opening", "move_number": 3, "classification": "blunder",
      "fen": "r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3",
      "played": { "san": "Nf6", "uci": "g8f6" }, "best": { "san": "g6", "uci": "g7g6" },
      "win_chance_before": 51.8, "win_chance_after": 0.0, "loss": 51.8,
      "theme": "mate", "opening_family": "Kings Pawn Opening" }
  ]
}
```

**Origem de cada bloco e limites** (tudo vem de consultas que o back já tem; só `top_deviations`, `theory` por família e o
`period.*` são agregações novas):

| Bloco | Como sai | Teto |
|---|---|---|
| `scope` | contagens de `games` e `game_analyses`; `small_sample` = `analyzed_games < 20` | — |
| `overall`, `phases`, `colors` | como `/api/stats/summary` e `/api/stats/errors`, mais `share_of_errors` e `avg_loss_per_move` | 1 + 3 + 2 |
| `themes` | `puzzles` `ready` por `theme` + tentativas **contadas** (histórico inteiro). **Só erros que viraram puzzle têm tema**: os demais não aparecem aqui | até 6 (maior `puzzles` primeiro; `other` por último) |
| `trails` | como `/api/training/map`, sem `due` (depende de "hoje") | até 8 (maior `puzzles`, depois `avg_loss_per_error`) |
| `openings` | por cor: as 3 **mais jogadas** e as 5 de **pior aproveitamento** com `games >= 5` (a união, sem repetir; `reasons` diz por quê). `theory` vem de `games.theory_plies` e de quem fez o lance de saída (cor e paridade) | até 8 por cor |
| `repertoire` | como `/api/repertoire/deviations`; `top_deviations` agrupa por (posição, lance jogado) e conta partidas. Cor sem marcas: `marked_positions: 0`, `top_deviations: []` | até 3 desvios por cor |
| `periods` | os 30 dias que terminam em `scope.last_game` e os 30 anteriores; `delta` = recente − anterior (`null` se um dos dois não tem partida analisada) | 2 |
| `puzzles` | como `coverage` do mapa + `attempts`/`correct`/`accuracy` do histórico | 1 |
| `key_positions` | os lances de maior perda (`mistake` ou pior) de partidas analisadas, no máximo 2 por partida, até `TIPS_KEY_POSITIONS`; `theme` só se o erro virou puzzle | `TIPS_KEY_POSITIONS` |

**Tamanho.** `estimated_tokens = ceil(caracteres do JSON canônico ÷ 3)` (estimativa conservadora, não é contagem do modelo).
Orçamento fixo: **6000** tokens estimados para o resumo. Se passar, o servidor corta, nesta ordem, até caber: posições-chave
(de trás para frente), `openings` (as de menos partidas), `trails`, `themes`; e marca `scope.trimmed: true`. Um resumo típico
fica em 2 mil a 4 mil. Os cortes entram no hash (o hash é do que é enviado).

**Datas: a lista exata do que sai.** Só **dia** (`AAAA-MM-DD`, sem hora) e só em quatro lugares: `scope.first_game` e `scope.last_game`
(a partida mais antiga e a mais nova do escopo) e `from`/`to` de `period.recent` e `period.previous` (as fronteiras das duas
janelas de 30 dias, calculadas a partir de `last_game`). Nenhuma partida individual tem data no resumo. Um teste varre o JSON atrás de
qualquer data e falha se ela aparecer fora desses quatro campos.

**O que NUNCA vai no resumo:** PGN (inteiro ou parcial), `raw_json`, URLs e `uuid` do Chess.com, o nome de usuário do
Chess.com (nem como "você"/"eu"), nomes ou ratings de adversários, ratings do usuário, data e hora de cada partida (só as datas acima),
ids do banco, o caminho do banco, a chave e qualquer texto livre de terceiros (os nomes de abertura vêm só da base de teoria
empacotada, [ADR-011]; isso também reduz o risco de injeção de instruções no prompt). Sai por posição-chave: FEN, lances,
perdas e a fase. É o item de maior sensibilidade: `TIPS_KEY_POSITIONS=0` as elimina.
Um teste de contrato percorre o JSON inteiro procurando o usuário, o adversário, `[Event`, `http` e `uuid` (ver "Testes").

### GET /api/tips/summary

```json
{
  "hash": "9f2c...e41a",
  "estimated_tokens": 3120,
  "empty": false,
  "reason": null,
  "summary": { "...": "como acima" },
  "prompt": {
    "version": 2,
    "system": "Você é um treinador de xadrez...",
    "user_prefix": "Resumo das estatísticas do jogador (JSON). Gere no máximo 5 dicas.",
    "max_tips": 5
  },
  "destination": { "provider": "anthropic", "model": "claude-sonnet-5-5", "host": "api.anthropic.com", "local": false, "via_proxy": false }
}
```

- O que o provedor recebe é `system` = `prompt.system` e `user` = `prompt.user_prefix` + `"\n"` + JSON canônico do `summary`.
  Nada mais é enviado (nem os ids de partida usados para montar os links).
- `destination` é `null` se o LLM não estiver configurado; o resumo continua disponível (serve de auditoria e de relatório).
- `empty: true` quando não há **nenhuma partida analisada** no escopo: `reason: "no_analyzed_games"`, `summary` traz só `scope`
  e `thresholds` (e `hash` calculado do mesmo jeito). Banco vazio é o mesmo caso. Nunca é erro.
- `422 invalid_parameter` para `time_class` inválido.

## Estado do LLM

### GET /api/tips/status

```json
{
  "configured": true,
  "problem": null,
  "provider": "anthropic",
  "model": "claude-sonnet-5-5",
  "api_key_set": true,
  "problem_message": null,
  "destination": { "host": "api.anthropic.com", "local": false, "via_proxy": false },
  "limits": { "max_tips": 5, "key_positions": 8, "timeout_seconds": 120 },
  "prompt_version": 2,
  "generation": {
    "state": "idle", "step": null, "started_at": null, "finished_at": null,
    "error": null, "message": null, "data_may_have_been_sent": null, "result": null
  }
}
```

- `configured: false` com `provider: "none"` e `problem: "disabled"` é o estado normal sem LLM.
- `local` é `true` só para `localhost`, `127.0.0.0/8` e `::1`. Endereço de rede interna (192.168.x.x etc.) conta como **fora desta máquina**.
- `problem` (quando `configured` é `false`) e `problem_message` (texto em português para exibir):

| `problem` | Mensagem (campo `problem_message`) |
|---|---|
| `disabled` | "O recurso de dicas está desligado. Defina LLM_PROVIDER no .env para ligá-lo." |
| `missing_model` | "Defina LLM_MODEL no .env." |
| `missing_base_url` | "Defina LLM_BASE_URL no .env (ex.: http://localhost:11434/v1)." |
| `invalid_base_url` | "LLM_BASE_URL precisa começar com http:// ou https://." |
| `missing_api_key` | "Defina LLM_API_KEY no .env." |
| `insecure_base_url` | "LLM_BASE_URL usa http:// (sem criptografia) com uma chave e um servidor fora desta máquina: a chave e o resumo viajariam em texto aberto. Use https:// (ou um servidor em localhost)." |

`problem` e `problem_message` são `null` quando `configured` é `true`.

`generation` (também devolvido por `GET /api/tips`; fica só em memória, some ao reiniciar o back):

| Campo | Valores |
|---|---|
| `state` | `idle` (nunca rodou ou terminou bem), `running`, `failed` (a última tentativa falhou; **não** apaga as dicas já salvas) |
| `step` | `null` fora do `running`; senão `waiting_provider`, `retrying` (resposta mal formada, segunda tentativa) ou `saving` |
| `started_at`, `finished_at` | UTC, ou `null` |
| `error`, `message` | em `failed`: código da tabela de erros e texto em português. Em sucesso sem dicas (`outcome: "no_tips"`), `message` traz o aviso "Os dados ainda não sustentam dicas; analise mais partidas." |
| `data_may_have_been_sent` | em `failed`: `false` = nada saiu da máquina; `true` = o resumo pode ter chegado ao provedor; `null` sem erro |
| `result` | após uma geração que terminou: `{ "outcome": "saved", "batch": 3, "tips": 4, "discarded": [ { "reason": "unknown_source", "title": "..." } ], "discard_reasons": { "unknown_source": 1 }, "retried": false }` (`discard_reasons` = contagem de descartes por motivo, do mais frequente ao menos; `{}` sem descartes). **Sucesso sem dicas:** `{ "outcome": "no_tips", "batch": null, "tips": 0, "discarded": [], "discard_reasons": {}, "retried": false }` (o modelo respondeu `{"tips": []}`: não é falha, **não** repete a chamada e **não** grava lote vazio; a tela mostra o aviso de `message`) |

**`no_valid_tips` também traz `result`** (única falha que traz): `{ "outcome": "no_valid_tips", "batch": null, "tips": 0, "retried": true, "discarded": [ { "reason", "title" } ], "discard_reasons": { "unknown_source": 3, "malformed": 1 } }`, com o que o modelo mandou na **última** tentativa e foi derrubado. O front usa `discard_reasons` para explicar (o primeiro motivo é o dominante); a `message` do back já cita o dominante ("a maioria citavam fontes que não existem no resumo", "...usavam números que não estão no resumo", etc.). Nas outras falhas (`invalid_response`, erros do provedor) `result` continua `null`.

**O `generation` descreve só a última geração que rodou neste processo.** Quem recarrega a tela vê o `result` dela de novo: o front
deve anunciar "dicas geradas" apenas para a execução que ele mesmo iniciou (compare `started_at`) e, no resto, só usar o estado.
**Reaproveitar não é gerar:** o `POST` que reaproveita um lote (`reused: true`) devolve `generation` **neutro** (`idle`, tudo
`null`) e esquece o `result` da execução anterior em `GET /status`; o `batch` reaproveitado vai só na resposta do `POST`.

Quem acompanha faz polling de `GET /api/tips/status` (ou de `GET /api/tips`) como já faz com sync e análise.

## Geração

### POST /api/tips/generate

**Decisão: em segundo plano** (thread, uma por vez, como sync/análise/puzzles), não síncrona. Modelo local leva dezenas de
segundos a minutos, com tentativa extra pode dobrar; uma requisição presa por esse tempo estoura timeouts de proxy/navegador
e não dá como mostrar progresso. O custo é o polling, que o front já sabe fazer.

Corpo (todos opcionais):

```json
{ "confirm_send": true, "summary_hash": "9f2c...e41a", "time_class": "rapid", "force": false }
```

| Campo | Significado |
|---|---|
| `confirm_send` | **só o JSON `true`/`false`** (booleano estrito: `"yes"`, `"true"` entre aspas, `1`, `"on"`, `null` etc. dão `422 invalid_parameter` e nada é enviado). Obrigatório (`true`) se `destination.local` for `false`: o front mostra "isto enviará o resumo X para `api.anthropic.com`" com o link para a auditoria. Sem ele: `409 send_confirmation_required` (nada é enviado) |
| `summary_hash` | o `hash` que o usuário auditou. Se o resumo atual for outro: `409 summary_changed` (o front mostra o novo e pede de novo). Omitido: sem checagem |
| `time_class` | mesmo filtro do resumo |
| `force` | booleano estrito como `confirm_send`. `true` ignora o reaproveitamento e gera um lote novo mesmo com o mesmo resumo |

O que o servidor faz, na ordem (os três primeiros no próprio pedido, o resto na thread):

1. Não configurado: `409 llm_not_configured` (a mensagem diz o `problem`). Geração rodando: `409 tips_in_progress`.
2. Monta o resumo e calcula o `hash`. Resumo vazio: `409 summary_empty`. `summary_hash` diferente: `409 summary_changed`, com o hash de agora em
   `error.summary_hash` (o front reconfere o resumo e envia de novo com ele; o POST já deixou esse resumo no cache de leitura).
3. **Reaproveitamento:** existe lote com o mesmo `summary_hash`, `prompt_version`, provedor e modelo e `force` não é `true`
   → `200` com `reused: true` e o `batch`, **sem chamar o provedor**. Trocar de modelo ou de versão do prompt gera lote novo.
4. Destino fora da máquina sem `confirm_send`: `409 send_confirmation_required`.
5. Dispara a thread: `202`. Ela envia, valida (próxima seção), grava o lote numa transação curta (sem transação aberta
   durante a chamada ao provedor, para não travar o SQLite) e volta a `idle`.

`202` (começou):

```json
{ "reused": false, "batch": null, "generation": { "state": "running", "step": "waiting_provider", "started_at": "2026-12-09T14:30:00Z", "finished_at": null, "error": null, "message": null, "data_may_have_been_sent": null, "result": null } }
```

`200` (reaproveitado):

```json
{ "reused": true, "batch": 3, "generation": { "state": "idle", "step": null, "started_at": null, "finished_at": null, "error": null, "message": null, "data_may_have_been_sent": null, "result": null } }
```

### Validação da resposta (anti-alucinação)

O modelo deve devolver **somente** este JSON (o prompt pede; cercas ```` ```json ```` são toleradas e removidas):

```json
{
  "tips": [
    {
      "title": "Cuidado com peças soltas no meio-jogo",
      "explanation": "Em 56% dos seus erros o lance foi no meio-jogo, e a trilha de peças penduradas é onde você mais perde chance de vitória (27,4 pontos por erro). ...",
      "priority": "high",
      "source_keys": ["phase.middlegame", "trail.middlegame.hanging"],
      "action": { "type": "open_trail", "ref": "trail.middlegame.hanging" }
    }
  ]
}
```

| Campo | Regra |
|---|---|
| `title` | texto, 1 a 80 caracteres |
| `explanation` | texto em português, 1 a 600 caracteres |
| `priority` | `high`, `medium` ou `low` |
| `source_keys` | de 1 a 3 `id`s **do resumo enviado** |
| `action` | `null` ou `{ "type", "ref" }`; qualquer outro campo é ignorado (nunca usado) |

O modelo **não escreve** FEN, UCI, número de partida, URL nem id de puzzle: só `ref` (um `id` do resumo). O servidor transforma o
`ref` no destino. Isso elimina por construção o link inventado; o que sobra é checado abaixo.

**Checagens por dica** (a que falhar é descartada com o motivo em `generation.result.discarded`; as outras continuam):

| `reason` | Descarta quando |
|---|---|
| `malformed` | campo faltando, tipo errado, `priority` desconhecida, `title`/`explanation` vazios ou acima do limite, `source_keys` vazio ou com mais de 3 |
| `unknown_source` | algum `source_keys` não é `id` do resumo enviado |
| `unknown_action` | `type` fora de `open_trail`/`open_opening`/`open_position`, ou `ref` que não é `id` do tipo certo (tabela abaixo) |
| `number_not_in_summary` | número no `title`/`explanation` que o resumo não contém (regra abaixo) |
| `move_not_in_summary` | lance em notação algébrica, **inglesa ou portuguesa** (`Nf3`/`Cf3`, `Qh5#`/`Dh5#`, `Rd1`/`Td1`, `Bxf7+`, `O-O`/`0-0`; C = cavalo, D = dama, T = torre, R = rei, B = bispo; o `R` vale como torre e como rei), no texto que não esteja nos `played`/`best` das posições-chave nem no `top_deviations` do resumo; ou uma FEN no texto |
| `over_limit` | passou de `TIPS_MAX` (ficam as primeiras depois de ordenar por prioridade `high` > `medium` > `low`, mantida a ordem do modelo) |

Ação → `id` aceito → destino montado pelo servidor (guardado na dica, em `action.target`):

| `type` | `ref` aceito | `action.target` | Tela |
|---|---|---|---|
| `open_trail` | `trail.*`, `phase.*` ou `theme.*` | `{ "phase": "middlegame"\|null, "theme": "hanging"\|null }` | `/treino` com os filtros |
| `open_opening` | `opening.*` ou `deviation.*` | `{ "color": "white", "line": [ { "uci": "d2d4", "san": "d4" } ] }` (a linha mais frequente da família, ou o caminho do desvio) | `/aberturas` na árvore |
| `open_position` | `kp.*` | `{ "game_id": 481, "ply": 6 }` | `/partidas/481?ply=6` |

`action.label` é um texto fixo em português montado pelo servidor ("Treinar: meio-jogo · peça pendurada", "Ver na árvore: Sicilian
Defense", "Ver o lance 3 da partida"), nunca texto do modelo.

**Regra dos números.** Um número no texto passa se for igual (com tolerância de `0,05`) a algum valor numérico **do resumo
inteiro**, nas formas: o valor; arredondado a 0, 1 ou 2 casas; `valor × 100` (proporções como porcentagem); e o **módulo** de cada uma
("a perda caiu 0,6" cita o delta `-0.6`; o sinal é lido do contexto, não do número). Aceita-se
`27,4`, `27.4`, `1.200`, `56%`. Inteiros de 0 a 3 sempre passam ("3 erros", "primeiro"). É deliberadamente conservadora:
prefere descartar a deixar passar um número inventado (o prompt pede para usar só números do resumo).

**Extração do JSON:** o primeiro `{` do texto que abre um objeto JSON com a lista `tips` (tenta até 50 chaves; uma chave solta antes do JSON, como
"use {chaves} assim: {...}", não derruba a resposta).

**Lista vazia:** `{"tips": []}` (e nenhuma dica descartada) é **sucesso sem dicas**, sem nova tentativa (ver `generation.result.outcome`).

**Resposta mal formada:** não é JSON, não tem `tips`, ou dicas existiram mas **nenhuma** sobrou depois das checagens → uma segunda tentativa
(`step: "retrying"`), a mesma chamada com este aviso no fim da mensagem do usuário: "Sua resposta anterior não seguiu o
formato. Responda apenas com o JSON pedido, usando somente ids do resumo." Continuando inválida: `failed` com
`invalid_response` (resposta sem JSON utilizável) ou `no_valid_tips` (JSON bom, mas tudo descartado). Falhas de rede, tempo ou
autenticação **não** são repetidas sozinhas (o usuário clica de novo; evita dobrar a espera).

Um lote com algumas dicas boas e outras descartadas é gravado e conta como sucesso; os descartes ficam em `result.discarded`.

## Dicas salvas

### GET /api/tips

Query: `batch` (inteiro, padrão: o mais recente).

```json
{
  "batch": {
    "id": 3, "created_at": "2026-12-09T14:31:12Z", "provider": "anthropic", "model": "claude-sonnet-5-5",
    "prompt_version": 2, "summary_hash": "9f2c...e41a", "time_class": null, "outdated": false
  },
  "tips": [
    {
      "id": 21, "position": 1,
      "title": "Cuidado com peças soltas no meio-jogo",
      "explanation": "Em 56% dos seus erros...",
      "priority": "high",
      "feedback": null,
      "sources": [
        { "key": "phase.middlegame", "stat": { "id": "phase.middlegame", "phase": "middlegame", "errors": 185, "share_of_errors": 0.5606 } },
        { "key": "trail.middlegame.hanging", "stat": { "id": "trail.middlegame.hanging", "puzzles": 18, "avg_loss_per_error": 27.4 } }
      ],
      "action": { "type": "open_trail", "label": "Treinar: meio-jogo · peça pendurada", "target": { "phase": "middlegame", "theme": "hanging" } }
    }
  ],
  "generation": { "state": "idle", "step": null, "started_at": null, "finished_at": null, "error": null, "message": null, "result": null }
}
```

- `sources[].stat` é o **retrato do item do resumo na hora da geração**: o texto e os números que o sustentam ficam
  juntos, mesmo que as partidas mudem depois.
- `outdated: true` quando o resumo de hoje (mesmo `time_class`) tem `hash` diferente do lote: "há partidas ou análises novas desde estas dicas".
  O front só avisa; gerar de novo é sempre decisão do usuário. (O cálculo do resumo roda a cada `GET`: medir na implementação;
  se passar de ~300 ms com milhares de partidas, `outdated` passa a ser calculado só em `/status`.)
- Sem nenhuma geração ainda: `"batch": null, "tips": []`. `404 batch_not_found` se `batch` não existir.
- Ordem das dicas: `position` (prioridade, depois a ordem do modelo). Dica `dismissed` continua na lista com `feedback: "dismissed"`;
  esconder é com o front.

### GET /api/tips/batches

Histórico, do mais novo ao mais antigo. Query: `limit` (1 a 100, padrão `20`).

```json
{
  "batches": [
    { "id": 3, "created_at": "2026-12-09T14:31:12Z", "provider": "anthropic", "model": "claude-sonnet-5-5",
      "prompt_version": 2, "summary_hash": "9f2c...e41a", "time_class": null, "tips": 4, "useful": 1, "dismissed": 0 }
  ]
}
```

Sem histórico: `{ "batches": [] }`.

### PATCH /api/tips/{id}

Corpo: `{ "feedback": "useful" }`, `"dismissed"` ou `null` (limpa). Devolve a dica no formato de `GET /api/tips`. O voto é por dica e
**permanece** quando um lote é reaproveitado. `404 tip_not_found` (inclui uma dica cuja linha no banco foi adulterada: ela é tratada como inexistente e nada é alterado); `422 invalid_parameter` para outro valor ou para corpo que não é JSON ("O corpo da requisição não é um JSON válido."), que não é um objeto ("...precisa ser um objeto JSON.") ou que falta ("...é obrigatório.").

## Erros novos desta etapa

Em HTTP (formato de sempre):

| HTTP | `code` | Quando |
|---|---|---|
| 404 | `tip_not_found` | `id` de dica inexistente |
| 404 | `batch_not_found` | `batch` inexistente |
| 409 | `llm_not_configured` | `POST /generate` sem LLM utilizável (a mensagem cita o `problem`) |
| 409 | `tips_in_progress` | já existe uma geração rodando |
| 409 | `summary_empty` | nenhuma partida analisada no escopo (analise partidas antes) |
| 409 | `summary_changed` | `summary_hash` enviado não é mais o do resumo atual (o corpo do erro traz `summary_hash` com o atual) |
| 409 | `send_confirmation_required` | destino fora da máquina sem `confirm_send: true` |
| 422 | `invalid_parameter` | `time_class` ou `feedback` inválido, booleano que não é `true`/`false` de verdade, `batch`/`id` fora de `1..2^63-1`, corpo inválido (a mensagem diz qual caso) |

Falhas do provedor acontecem na thread e aparecem em `generation.error` (como as do Chess.com em `GET /api/sync`):
`provider_unreachable`, `provider_timeout`, `provider_auth`, `provider_error`, `provider_truncated`, `provider_refused`, `invalid_response`, `no_valid_tips`, `internal_error`.
Mensagens em português, sem a chave e sem trechos do prompt.

**Não são erro (`200`):** banco vazio; usuário sem partida analisada em `GET /summary` (`empty: true`) e `GET /tips`
(`batch: null`); LLM desligado em `GET /status`, `/summary`, `/tips` e `/batches`.

## Banco (migração `0005`)

| Mudança | Conteúdo |
|---|---|
| tabela `tips` | `id`; `username` (de quem são; CHESSCOM_USERNAME na geração); `batch` (inteiro, lote da geração: `máx + 1` **global**, uma geração por vez, então os números de um usuário podem pular); `position` (ordem no lote); único `(batch, position)`; `created_at` (UTC); `provider`, `model`; `prompt_version` (inteiro); `summary_hash` (64 caracteres); `time_class` (nulo = todos); `title`, `explanation`, `priority` (`high`\|`medium`\|`low`); `source_keys` (JSON, lista de ids); `source_json` (JSON, retrato dos itens citados); `action_json` (JSON ou nulo, com `type`, `label` e `target`); `feedback` (`useful`\|`dismissed`\|nulo); `feedback_at` |
| índices | `(username, batch)`, `(created_at)`, `(username, summary_hash, prompt_version, provider, model)` |

- Colunas de texto sem enum no banco; a validação é do código (padrão do projeto).
- **O resumo inteiro não é gravado** (duplicaria dezenas de KB por lote); ficam o `hash` e o retrato dos itens citados.
- Nada se apaga sozinho. O downgrade da `0005` **apaga o histórico de dicas** (e os votos).
- `down_revision = "0004"`; teste de migração sobre banco da `0004` com dados, como nas anteriores.

## Prompt (versionado no repositório)

Arquivo: `backend/app/prompts/dicas_v2.md`; a constante `PROMPT_VERSION = 2` aponta para ele e vai na tabela (`prompt_version` em cada
dica, em `GET /api/tips`, em `/batches`, em `/status` e em `prompt.version` de `/summary`). **Mudou o texto = novo arquivo `dicas_v3.md`
e nova versão** (o histórico guarda com qual versão cada dica nasceu; as versões antigas continuam no repositório: `dicas_v1.md`
segue lá). O `system` é o arquivo com `{max_tips}` substituído; `user_prefix` é a linha fixa mostrada no `/summary`.

**Troca da v1 para a v2 (sem migração):** lotes gravados com a v1 ficam como estão (`prompt_version: 1`, aparecem em `/batches` e em
`GET /api/tips?batch=N`). Como o reaproveitamento exige a mesma versão, o primeiro `POST /generate` depois da troca gera um lote **novo**
(com a v2) mesmo com o resumo igual; o lote antigo não é apagado nem alterado. O front não precisa mudar: só mostrar `prompt_version`
se quiser distinguir os lotes.

**O que a v2 muda (só texto; o formato de saída e o validador são os mesmos):** (1) glossário em português do app: puzzles, trilha, peça
pendurada, garfo, raio-x, cravada, mate, outros, fases, imprecisão/erro/erro grave, chance de vitória; o tema `mate` significa que o
MELHOR lance era um mate forçado a favor do jogador ou o que impedia uma ameaça de mate (**não** que ele levou mate); nomes de abertura
copiados do campo `family` do resumo, sem traduzir (hoje em inglês: "Queen's Gambit Accepted"); (2) diversidade: no máximo uma dica de "treine
puzzles" em geral, pelo menos 3 áreas diferentes entre as que têm dado (aberturas, fases, temas, repertório/desvios, evolução, cores;
repertório só com `marked_positions > 0` e evolução só com `delta` não nulo), nenhuma fonte principal repetida; (3) a ação é da
mesma fase/tema/abertura/posição da **primeira** fonte (`source_keys[0]`): `kp.N` leva a `open_position` com o mesmo `kp.N`, ou a uma trilha
só se ela for da mesma fase **e** do mesmo tema; (4) sempre uma ação quando houver alvo válido; (5) números só os do resumo (fração pode virar
porcentagem arredondada ao inteiro ou a uma casa) e sem datas nem janelas de tempo; (6) `{"tips": []}` só se os dados não sustentam.
**A coerência ação/fonte é pedida no prompt, não imposta pelo servidor** (o validador continua conferindo só que o `ref` existe e tem o prefixo certo).

Texto-base (v2):

```text
Você é um treinador de xadrez que conversa em português do Brasil com um jogador amador.
Vou lhe entregar um resumo em JSON com estatísticas das partidas dele, já calculadas por um programa. Sua tarefa é
interpretar esses números e transformá-los em, no máximo {max_tips} dicas de estudo, da mais importante para a menos importante.
Você não calcula nada: só escolhe o que mais vale a pena e explica com as palavras de um treinador.

## O que cada parte do resumo quer dizer

- erro: lance que reduz bem a chance de vitória (imprecisão, erro e erro grave, do menor ao maior; os limites estão em "thresholds").
  "chance de vitória": de 0 a 100, a chance que o jogador tem de ganhar naquela posição segundo o motor. "loss"/"avg_loss_per_move":
  quanto cada lance (ou o lance) derrubou essa chance, em pontos. "errors_per_game": erros por partida. "score": aproveitamento (1 = só vitórias).
- "phases" (fases): abertura, meio-jogo e final. "share_of_errors" é a fatia dos erros do jogador que caiu naquela fase.
- "colors": brancas e pretas, cada uma com seus números.
- "openings": aberturas em que ele joga ou vai pior. "reasons" diz por que ela está na lista: "most_played" (mais jogada) e/ou
  "weakest" (pior resultado). "theory.left_by_user" é quantas vezes o jogador saiu da teoria primeiro.
- "repertoire" (repertório): posições que o jogador marcou como seu repertório. "marked_positions" = 0 quer dizer que ele ainda
  não montou repertório. "deviations" são as vezes em que saiu do que marcou; "top_deviations" traz o lance esperado e o jogado.
- "periods": "period.recent" (últimos 30 dias de jogo) contra "period.previous" (os 30 dias antes). "delta" é recente MENOS anterior:
  em "errors_per_game" e "avg_loss_per_move", delta negativo é melhora; em "score", delta positivo é melhora. Se "delta" for null,
  não há comparação (falta partida em um dos períodos): não fale de evolução.
- "puzzles": os erros que viram exercícios no app. "themes" e "trails" só existem para esses erros. "attempts"/"accuracy": quantas vezes
  ele tentou resolver e quanto acertou; "unlocked"/"solved": quantos puzzles da trilha já foram liberados e resolvidos.
- "key_positions" (posições-chave): os piores lances dele, com a fase, o número do lance, a abertura ("opening_family") e o tema.

## Vocabulário do aplicativo (use exatamente estas palavras)

- Chame os exercícios de **puzzles** (nunca "quebra-cabeças", "problemas" nem "exercícios táticos"). Um conjunto de puzzles de uma fase e
  de um tema é uma **trilha**.
- Temas dos puzzles, com estes nomes: **mate**, **garfo**, **raio-x**, **cravada**, **peça pendurada** (nunca "peça pendente"
  nem "peça em prise") e **outros** (o tema "other": nenhuma das categorias anteriores).
  - **peça pendurada**: peça sem defesa que podia ser capturada ou que ele deixou ser capturada.
  - **garfo**: uma peça ataca duas ou mais peças do adversário ao mesmo tempo.
  - **raio-x**: ataque a uma peça valiosa que, ao sair, deixa outra peça atrás dela sem proteção.
  - **cravada**: uma peça não pode se mover porque deixaria uma peça mais valiosa (ou o rei) atacada.
  - **mate**: ATENÇÃO. Num puzzle de mate, o MELHOR lance era dar um mate forçado a favor do jogador, ou o lance que impedia uma ameaça de
    mate do adversário. NÃO quer dizer que o jogador levou mate nem que perdeu a partida por mate. Diga "deixou passar um mate" ou
    "não viu uma ameaça de mate", nunca "perde partidas por mate".
- Fases: **abertura**, **meio-jogo**, **final**.
- Níveis de erro: **imprecisão** (pequeno), **erro** (médio), **erro grave** (grande).
- Nomes de abertura: copie o campo "family" do resumo EXATAMENTE como está (por exemplo, "Queen's Gambit Accepted"). Não traduza,
  não abrevie, não descreva com outras palavras e não troque por outro nome (nada de "peão da dama aceito"). Se o campo está em
  inglês, o nome fica em inglês no texto.
- Escreva "chance de vitória", não "winrate" nem "expectativa".

## Como escolher as dicas

1. Escolha o que dá mais retorno ao jogador: maior "share_of_errors", maior perda ("avg_loss_per_move", "avg_loss_per_error", "loss"),
   mais partidas ("games"). Ordene da mais importante para a menos.
2. Variedade. As áreas possíveis são: aberturas, fases, temas/trilhas de puzzles, repertório e desvios, evolução (período recente contra
   anterior) e cores (brancas contra pretas). Cubra pelo menos 3 áreas diferentes, sempre entre as que TÊM dado no resumo:
   - repertório: só se "marked_positions" for maior que 0 (e desvios só se "deviations" for maior que 0);
   - evolução: só se "delta" do período recente não for null;
   - aberturas: só as que estão em "openings"; cores: só se a diferença entre brancas e pretas for relevante nos números.
   Área sem dado simplesmente não entra: não invente nem diga "não há dados".
3. No máximo UMA dica pode ter como ideia central "treine puzzles" ou "resolva mais táticas" em geral. As outras precisam apontar algo
   concreto: uma abertura, uma fase, uma posição-chave, uma cor, um desvio ou o progresso recente.
4. Não repita a fonte principal: duas dicas não podem ter a mesma primeira fonte em "source_keys".
5. Se "scope.small_sample" for verdadeiro ou houver poucas partidas analisadas, diga que a amostra é pequena e dê menos dicas.
6. Se os dados não sustentarem nenhuma dica útil, devolva {"tips": []}. Não encha linguiça.

## Fontes e ação (a ação tem de combinar com a fonte)

- Cada dica se apoia em 1 a 3 itens do resumo e os cita em "source_keys" pelo "id" exato. A PRIMEIRA fonte é a principal.
- "action" aponta para onde o jogador vai estudar o que a dica disse. Dê uma ação sempre que existir um alvo que combine; use null só
  quando nenhum "id" servir. O "ref" tem de ser um "id" do resumo, e o alvo tem de ser da MESMA fase, tema, abertura, cor ou
  posição da fonte principal. Nunca leve o jogador a uma trilha de outra fase ou de outro tema do que a dica explicou.
  - fonte principal "phase.X": ação open_trail com o "ref" "phase.X" (ou com uma "trail.X.*" da mesma fase).
  - fonte principal "theme.T": ação open_trail com "theme.T" (ou uma "trail.*.T" do mesmo tema).
  - fonte principal "trail.X.T": ação open_trail com essa mesma trilha.
  - fonte principal "opening.C.nome": ação open_opening com esse mesmo "opening.C.nome".
  - fonte principal "deviation.C.n": ação open_opening com esse mesmo "deviation.C.n".
  - fonte principal "kp.N": ação open_position com esse mesmo "kp.N". Só use open_trail se existir uma trilha da MESMA fase E do
    MESMO tema da posição (por exemplo, a posição é de final com tema mate: não use a trilha de meio-jogo); senão, use o "kp.N".
  - fonte principal "color.C": use open_opening com a abertura "opening.C.*" mais fraca (a de "weakest") da MESMA cor, se houver; senão null.
  - fonte principal "period.*" ou "overall": use null, a menos que a dica também fale de uma fase ou abertura citada nas fontes (então
    a ação é desta fonte).
- Tipos de ação: open_trail (ids que começam com trail., phase. ou theme.), open_opening (opening. ou deviation.), open_position (kp.).

## Números e lances

- Use SOMENTE números que estão no resumo. Não calcule, não some, não estime, não compare por conta própria: se precisar de uma
  diferença ou proporção, use o campo pronto ("delta", "share_of_errors", "deviation_rate"...). Se não houver, não cite.
- Você pode escrever uma fração como porcentagem (0,4469 pode virar 45% ou 44,7%), mas sem mudar o valor: arredonde só para o inteiro
  mais próximo ou para uma casa decimal. Não troque o número por uma palavra vaga ("quase metade") quando o número ajuda.
- Não escreva datas, "últimos 30 dias" nem outras janelas de tempo com número: diga "no período recente" e "no período anterior".
  Não escreva o número de uma partida, de um lance ou de uma posição se ele não estiver no resumo.
- Não invente lances, linhas, posições, nomes de abertura nem partidas. Só mencione lances que aparecem no resumo (campos "played",
  "best" e "expected"). Nunca escreva FEN nem os ids do resumo (kp.1, trail.opening.fork...) no texto da dica.

## Tom

Treinador direto e encorajador, sem julgar, em português do Brasil. Frases curtas. De 2 a 4 frases, com no máximo 600 caracteres.
Diga o que acontece, por que importa para o jogador e o que fazer. Evite jargão; quando usar "chance de vitória" ou "perda", explique
de forma simples. O título tem no máximo 80 caracteres e diz o assunto, não o conselho genérico ("Treine mais" não é título).

Responda APENAS com um objeto JSON, sem texto antes ou depois, neste formato:
{"tips":[{"title":"até 80 caracteres","explanation":"até 600 caracteres","priority":"high|medium|low","source_keys":["id","id"],"action":{"type":"open_trail|open_opening|open_position","ref":"id"}}]}
"action" pode ser null.
```

## Cache de leitura

Montar o resumo agrupa os lances do banco: **com 10 mil partidas analisadas (600 mil lances) leva cerca de 2,3 s**. Por isso
`GET /api/tips/summary` e `GET /api/tips` (que o refaz para calcular `outdated`) reaproveitam o resumo enquanto uma impressão
digital do banco não muda. A impressão digital é: contagens e máximos de partidas, lances (com a **soma de `win_chance_loss`**,
que pega reclassificação e reanálise sem mudar contagem), análises e puzzles **por status** (pega puzzle descartado depois),
progresso, tentativas e repertório. Medido: **~230 ms** por leitura com o cache quente (a impressão digital sozinha custa
~215 ms, quase tudo na soma sobre 600 mil lances) e **~2,3 s** na primeira leitura depois de qualquer mudança nos dados.
`outdated` **continua em `GET /api/tips`** (não foi para `/status`, que o front consulta em laço).

`POST /api/tips/generate` **nunca lê o cache**: reconstrói o resumo na hora (`~2,3 s` com 10 mil partidas), então o que vai ao
provedor e o `summary_hash` conferido são sempre do dado atual. E **grava** no cache o resumo que acabou de montar. Por isso o
pior caso de uma mudança que a impressão digital não enxerga é **um** `409 summary_changed` (que já devolve o hash novo em
`error.summary_hash`, e `GET /summary` passa a mostrar o mesmo resumo): o POST seguinte, com o hash novo, passa. Um cache velho
nunca causa um envio errado. Sem mudança de rota ou de formato.

**Tempo do `POST /api/tips/generate`:** a resposta `202` (ou `200` do reaproveitamento) só sai depois de montar o resumo, então com
10 mil partidas ela leva **~2,1 a 2,3 s** (medido). O front deve manter o botão em "Preparando..." até a resposta e não tratar
isso como travamento. A chamada ao provedor depois disso é na thread, acompanhada por `GET /status`.

**Dados adulterados:** uma dica cuja linha no banco esteja corrompida (JSON quebrado, valor fora do contrato) é **pulada** em
`GET /api/tips` (200 com as demais, nunca 500) e registrada num log WARNING com o id e o tipo do erro,
sem o conteúdo. `GET /api/tips/batches` só conta linhas (não lê o JSON), então o `tips` de um lote pode ser maior que as dicas listadas.

**Ids e números inteiros:** todo parâmetro inteiro de rota ou de consulta tem teto `2^63-1` (o maior inteiro do SQLite); acima
disso a resposta é `422 invalid_parameter` (antes `GET /api/tips?batch=<20 dígitos>` dava 500). Vale para `batch`, `{tip_id}`,
`min_games` (em `/stats/openings` e `/openings/ranking`) e os que já tinham.

**Booleanos de corpo** (`confirm_send`, `force`, `give_up`): só o JSON `true`/`false`. `"yes"`, `"on"`, `"true"` (texto), `1`, `0`,
`null` ou `""` dão `422 invalid_parameter` e **nada é enviado** (a decisão de privacidade nunca é inferida).

**Logs:** cada chamada ao provedor gera uma linha INFO (`app.services.llm`) com provedor, modelo, status, duração e bytes
enviados/recebidos; nunca a chave, o prompt, o resumo nem a resposta. Sai no stderr do uvicorn.

## Testes (sem rede)

- `create_app(..., llm_client_factory=...)`: cliente falso injetável (`FakeLLM` devolve textos programados, guarda as chamadas
  e pode levantar `LLMError`). **Nenhum teste chama provedor real**; o cliente de verdade é testado com `httpx.MockTransport`
  (URL, cabeçalhos, corpo e leitura da resposta de cada provedor; `Authorization` ausente sem chave).
- **Teste de contrato do formato:** `tests/fixtures/dicas_resposta_v2.json` (resposta válida da v2; a `_v1.json` fica para o histórico) passa no validador e usa só ids
  de um resumo-fixture, cumpre diversidade e coerência ação/fonte, e cada campo citado no glossário do prompt existe no resumo (`tests/test_dicas_prompt_v2.py`); o arquivo do prompt contém o mesmo esquema e as mesmas chaves que o validador exige (se um mudar sem o outro, falha).
- Resumo: forma e tipos de todos os blocos (golden); teto de cada lista; mesmo banco = mesmo hash; **hash não muda com o relógio**;
  corte por orçamento de tokens; banco vazio e partidas sem análise; nada proibido no JSON (usuário, adversário, `[Event`, `http`, `uuid`).
- Validação: um teste por `reason`; ação com campos extras (`fen`, `uci`) ignorados; número com vírgula, ponto e porcentagem; ordenação por prioridade.
- Geração: reaproveitamento sem chamar o cliente; `force`; modelo ou versão diferentes geram lote novo; tentativa extra
  uma única vez; `invalid_response`/`no_valid_tips`; `confirm_send` e `summary_hash`; só uma geração por vez; falha não apaga
  dicas antigas; nenhuma chamada ao cliente fora do `POST /generate`.
- **Chave:** com `LLM_API_KEY=sk-teste-SEGREDO`, forçar cada erro e conferir que o texto não aparece em respostas, em `caplog` e no banco.
- Config: `none`, incompleta (cada `problem`), `LLM_PROVIDER` inválido, limites. Migração `0005` sobre banco da `0004` com dados, e downgrade.


---

# Etapa 8 — Motor interativo e cache de avaliações

**Status: contrato proposto, aguardando aprovação. Nada foi implementado.** É a base das etapas 9 a 14: só acrescenta duas
rotas, uma tabela (`position_evals`, migração `0006`) e variáveis do `.env`. Nenhuma rota, campo ou tabela das etapas 1 a 7 muda.
Não há tela nova: o front só ganha rotas para as etapas 10 e 11 usarem (a barra de avaliação e a análise profunda **não** fazem
parte desta etapa).

## Ideia em uma frase

Um (ou mais) processo Stockfish **só para quem está esperando na tela**, fora da fila de partidas, mais uma tabela que guarda
cada avaliação já calculada: a mesma posição pedida duas vezes não roda o motor de novo.

## Decisões e por quê

| Decisão | Por quê |
|---|---|
| Processo Stockfish **próprio** do interativo, em threads do mesmo servidor, sem fila compartilhada com a análise | A fila de análise segura os motores por ~1 h; dividir a fila obrigaria preempção. Processo separado tem prioridade de graça. Mesmo desenho da ADR-007 (threads, um motor por thread). |
| Os motores da fila e da geração de puzzles passam a rodar com `nice 10` (`ENGINE_BATCH_NICE`) | É a "prioridade real" de CPU: o kernel dá a vez ao interativo quando as CPUs estão disputadas, sem pausar ninguém. Medido abaixo: com 4 ou mais motores de fundo a latência do interativo fica em ~0,36 s com `nice 10` (contra 0,55 a 0,93 s com `nice 0`). |
| Motor aberto **sob demanda** e fechado após 5 min parados | Subir o app não custa nada; sem uso, sem processo e sem memória de hash. Custo do primeiro pedido depois de parado: ~0,3 s (medido: abrir + configurar = 0,26 s). |
| Rotas **sem espera obrigatória**: respondem `ready` ou `pending` e o front repete a mesma chamada | Sem id de tarefa, sem estado no cliente: o servidor reconhece a busca pela posição, profundidade e MultiPV. Espera de até 1,5 s dentro da chamada (`wait_ms`) evita a maioria das repetições. |
| Cache em **tabela**, chave `(epd, depth, rank, engine_version)`, pontos de vista das **brancas** | Pedido do spec; mesma convenção de `moves` (ver "Chance de vitória e classificação", etapa 2). O EPD é o mesmo formato de `game_positions`. |
| Posição **sem histórico**: só o EPD vale (sem relógio de 50 lances nem repetição) | Sem isso a chave não identificaria a avaliação. Para barra e análise isso é o esperado; o bot (etapa 12) joga com histórico e **não usa este cache**. |
| Teto simples do cache: `ENGINE_CACHE_MAX_ROWS`, apaga as linhas mais antigas, **aos poucos** | Medido: apagar 30 mil linhas de uma vez travou o banco por ~16 s; apagar 3 a cada escrita custa ~25 ms. |
| Os pedidos do motor interativo **não** reaproveitam nem alimentam `moves` nem a geração de puzzles | Ver "Relação com `moves` e com os puzzles". |

## Motor interativo (pool)

Serviço `EngineService` (`services/motor_interativo.py`), um por processo do servidor (continua valendo "um único processo uvicorn").
Ele é dono de `ENGINE_INTERACTIVE_WORKERS` threads; cada thread é dona de **um** processo Stockfish (`Threads = ENGINE_INTERACTIVE_THREADS`,
`Hash = ENGINE_INTERACTIVE_HASH_MB`, `nice 0`).

### Ciclo de vida

| Momento | O que acontece |
|---|---|
| Subida do app | Nada. Não abre Stockfish nem lê o banco. (`GET /api/health` e o resto não dependem dele.) |
| Primeiro trabalho | A thread abre o processo. Se o Stockfish não existe: o trabalho falha com `engine_not_found`; **o app segue funcionando**; o erro fica 10 s na memória (um pedido por 10 s tenta abrir de novo, então instalar o Stockfish "pega" sem reiniciar). |
| Cada busca | `ucinewgame` antes (hash limpo: mesma posição e mesma profundidade dão o mesmo resultado), `Limit(depth, time=ENGINE_INTERACTIVE_TIME_LIMIT)`. |
| Tempo estourado | A busca recebe `stop`; o resultado vale na profundidade que **chegou** e vem com `truncated: true` (ver Regras do cache). Motor que não responde até 5 s além do limite é morto e conta como queda. |
| Motor cai (processo morreu, erro UCI) | A thread fecha o processo, abre outro e **repete a busca uma vez** (como a geração de puzzles). Cair de novo: o trabalho falha com `engine_failed`, a falha fica 10 s na memória e a thread continua viva para o próximo trabalho. Contador `restarts` no status. |
| 5 min sem trabalho | A thread fecha o **processo** (a thread continua). O próximo pedido reabre. |
| Desligamento do app | No `lifespan`, antes de tudo: trabalhos em fila são cancelados, a busca em andamento recebe `stop` e o resultado é descartado, os processos recebem `quit` (e `kill` após 5 s). Nenhum Stockfish fica rodando. |

### Fila curta, prioridade e limite de espera

- Trabalho = uma busca com **chave** `(epd, depth, multipv)` (ou, para `evaluate_moves`, `(epd, lances, depth)`).
  **Chaves iguais viram um só trabalho**: 10 pedidos simultâneos da mesma posição fazem uma busca.
- Prioridade: `HIGH` (0), `NORMAL` (1), `LOW` (2). A próxima busca é a de **menor número** e, entre iguais, a pedida **mais recentemente**
  (quem acabou de mexer no tabuleiro vem antes das posições que o usuário já deixou para trás). Sem preempção: busca em andamento não é interrompida por outra.
- Cada pedido repetido (o polling) renova o "último pedido" do trabalho. Trabalho de rota que **ninguém pede há 10 s** é descartado antes de rodar
  (o usuário foi embora). Trabalhos internos sem polling (bot) podem pedir `ttl=None` e só saem por `cancel()`. A análise profunda (etapa 11) não usa esta fila: tem serviço próprio.
- Fila cheia (`ENGINE_INTERACTIVE_QUEUE`, padrão 32): o **pedido novo também concorre**. Sai o de pior prioridade e, entre iguais, o mais antigo, entre os que podem expirar **mais o próprio pedido novo**.
  Se o pior é o novo (por exemplo, um `priority=low` com a fila cheia de `normal`), **ele não entra**: a resposta é `pending` (`queued`, `queue_position` = fim da fila + 1) e o front repete depois; nenhum trabalho que já esperava é expulso por um pedido menos importante.
  Um pedido expulso, se repetido, volta ao fim. Fila cheia só de trabalhos sem `ttl`: `QueueFull` (nenhuma rota atual produz isso).
- **Resultado guardado para o polling:** o resultado de um trabalho de rota (com `ttl`) fica na memória por `ttl` (10 s) depois de pronto e é entregue a quem repetir o pedido (mesma chave) antes de criar uma busca nova.
  Importa para resultado `truncated` (profundidade alcançada menor que a pedida: não vale como acerto de cache, e sem isto o polling recomeçaria uma busca de até 30 s) e para `evaluate_moves` (que não usa cache). `cancel()` o esquece.
- **Erro do banco não derruba a avaliação:** se ler ou gravar `position_evals` falhar (banco ocupado, disco cheio, somente leitura), a leitura vale como "não achei", a gravação é pulada, o **resultado calculado é devolvido mesmo assim**, o motor continua aberto e a falha **não** é lembrada como erro do motor. Só o tipo do erro vai ao log (sem FEN nem SQL).
  A trava de tempo (vigia) cobre **só a busca**, nunca o banco: uma gravação lenta não mata um motor saudável.
- Quem espera: a rota (uma thread do servidor) bloqueia no máximo `wait_ms` (padrão 1500, máx 5000) e responde `pending` se a busca não terminou. **`pending` nunca dura para sempre:** ou a busca termina
  (no máximo `time_limit` + espera na fila), ou expira por falta de pedido, ou falha (`engine_failed`). Sugestão ao front: repetir a cada `retry_after_ms` e desistir
  após 60 s.

## Os três consumidores do Stockfish

Hoje: fila de análise (`ANALYSIS_WORKERS`, 2), geração de puzzles (1) e, agora, o interativo (`ENGINE_INTERACTIVE_WORKERS`, 1).
Cada um tem seus processos, e **nada é compartilhado entre eles além do banco e da CPU**.

| Consumidor | Processos | `Threads` | `Hash` | `nice` | Quando roda |
|---|---|---|---|---|---|
| Fila de análise | `ANALYSIS_WORKERS` (2) | 1 | 64 MB | `ENGINE_BATCH_NICE` (10) | enquanto há partidas na fila |
| Geração de puzzles | 1 | 1 | 64 MB | `ENGINE_BATCH_NICE` (10) | logo após cada partida analisada |
| Interativo | `ENGINE_INTERACTIVE_WORKERS` (1) | `ENGINE_INTERACTIVE_THREADS` (1) | `ENGINE_INTERACTIVE_HASH_MB` (128) | 0 | só enquanto alguém espera |

- **Máximo de processos ocupados** (padrão): 2 + 1 + 1 = 4, igual aos 4 núcleos da máquina de referência (`nproc` = 4). Memória de hash: 2×64 + 64 + 128 = **320 MB** no pior caso
  (mais ~140 MB por processo além do hash, medidos na etapa 11); o do interativo só existe enquanto é usado. A etapa 11 acrescenta um quinto processo.
- **Quem cede a quem:** o interativo nunca espera pelos outros dois (processo dedicado). Os outros dois cedem CPU pelo escalonador (`nice`), não por pausa:
  pausar um Stockfish (`SIGSTOP`) estouraria a trava de 30 s por posição da fila e ia ser contado como queda.
- `nice` vale desde o **nascimento** do processo: o Stockfish é iniciado como `nice -n N stockfish ...` (o `exec` mantém o PID, então `kill` e `get_pid()` continuam certos), e todas as threads dele herdam. **Não** use `setpriority` no PID depois de aberto: no Linux a prioridade é por thread e só a principal mudaria. O `nice -n N` é **relativo** ao `nice` do processo pai: se o uvicorn já roda com `nice 5`, os motores de fundo ficam em `5 + 10 = 15` e o interativo em `5` (o escalonador só olha a diferença entre eles, então a prioridade relativa se mantém). Sem o programa `nice` (raro), o plano B baixa cada thread de `/proc/PID/task`; onde nada existir (Windows), segue sem `nice`. Subir o número de `nice` (baixar a
  prioridade) **não exige permissão**, então funciona no contêiner com `cap_drop: ALL` e `no-new-privileges` (a confirmar no roteiro de verificação do Docker, que precisa de um passo novo).
- **Docker:** nenhuma mudança em `docker-compose.yml`: as variáveis novas entram pelo `.env` (`env_file`) e o contêiner não limita CPU. Quem limitar `cpus:` continua com o `nice` valendo
  dentro do limite.
- Mudar `ANALYSIS_WORKERS` para mais que os núcleos livres só fatia a CPU em pedaços menores; com `nice` o interativo continua na frente.

### Medido (Stockfish 16, esta máquina: 4 núcleos, Hash 128, `Threads` 1)

Tempo de uma busca (segundos, mediana de 3, posições: inicial, meio-jogo, tática, final de peões):

| Profundidade | MultiPV 1 | MultiPV 3 |
|---|---|---|
| 10 | 0,03 a 0,05 | 0,05 a 0,16 |
| 12 | 0,04 a 0,16 | 0,07 a 0,75 |
| **14** | **0,05 a 0,37** | 0,09 a 1,91 |
| 16 | 0,05 a 1,27 | 0,10 a 3,61 |
| 18 | 0,09 a 2,56 | 0,12 a 5,91 |
| 20 | 0,12 a 3,57 | 0,15 a 10,6 |
| 22 | 0,15 a 6,08 | 0,19 a 19,4 |

**Latência com os motores de fundo ocupados** (`scripts/medir_nice.py`: N motores de fundo buscando sem parar, como a fila de análise, e um interativo avaliando 12 posições
diferentes em profundidade 14, uma de cada vez; 2 rodadas por linha, alternando a ordem; **24 buscas por célula**; Stockfish 16, 4 núcleos; carga do computador de 2 a 4 por causa do navegador e de outros programas, **então os números têm ruído**).
Os motores de fundo **nascem** com o `nice` (`nice -n 10 stockfish`) e o script confere `nice 10` em **todas** as threads de cada um:

| Motores de fundo | `nice 0` (mediana / p95 / máx) | `nice 10` (mediana / p95 / máx) |
|---|---|---|
| 0 (máquina parada) | 0,18 / 0,30 / — | — |
| 3 | 0,35 / 0,56 / 0,56 | 0,34 / 0,55 / 0,60 |
| 4 | 0,55 / 1,08 / 1,10 | **0,37 / 0,57 / 0,58** |
| 6 | 0,76 / 1,45 / 1,51 | **0,36 / 0,60 / 0,65** |
| 8 | 0,93 / 1,67 / 1,94 | **0,36 / 0,61 / 0,63** |

Leitura, só do que foi medido: com **3** motores de fundo (menos que os 4 núcleos) o `nice` não muda nada, porque sobra núcleo para o interativo. Com **4 ou mais**, `nice 0` piora
com o número de motores (0,55 s a 0,93 s de mediana) e `nice 10` fica em **0,36 a 0,37 s, independente de quantos**. A sobra de 0,18 s (parado) para 0,36 s (com 4 a 8 de fundo, `nice 10`) **eu não
investiguei**: pode ser divisão de cache, frequência ou hyperthreads dos núcleos, mas isso é hipótese, não medida.

**Correção (revisão da Lupa):** a primeira versão da implementação aplicava o `nice` com `os.setpriority(PRIO_PROCESS, pid)` depois de o processo abrir. No Linux a prioridade é **por thread** e
isso só atingia a thread principal: a thread que calcula continuava em `nice 0` (visto em `/proc/PID/task/*/stat`: `[0, 10]`). Medido com o script acima no método antigo (4 de fundo, 2 rodadas): mediana 0,40 e 0,43 s, p95
0,98 e 1,15 s (contra p95 0,57 s com o `nice` certo). A tabela do contrato da etapa 8 e a primeira medição de aceite
foram feitas por métodos diferentes (a primeira com o processo nascendo com `nice`, via `preexec_fn`; a de aceite com a versão com `setpriority` no pid, por isso não mostrou ganho). Agora o motor **nasce** com o `nice`
(`nice -n N` na linha de comando; o `exec` mantém o PID) e, sem o programa `nice`, o plano B percorre `/proc/PID/task`. Os testes conferem **todas** as threads.

**Aceite com a fila de análise de verdade** (`scripts/medir_motor_interativo.py`; banco sintético de 100 partidas em `/tmp`, `ANALYSIS_WORKERS=2` + geração de puzzles = 3 motores de fundo; 20 posições de abertura em profundidade 14, uma de cada vez;
3 rodadas por configuração, alternando; carga do computador de 3,5 a 4,9): `nice 0`: mediana 0,78 a 0,93 s, p95 1,80 a 2,13 s; `nice 10`: mediana 0,77 a 0,82 s, p95 1,73 a 1,86 s (os motores de fundo com `nice (10,)` em todas as threads). **Meta p95 < 3 s: cumprida
nas 6 rodadas.** Com só 3 motores de fundo o `nice` quase não faz diferença (de acordo com a tabela). A segunda chamada igual vem do cache: `source: cache`, mediana 0,02 s, p95 <= 0,05 s, sem nova busca.
Uma **rajada** de 20 posições distintas pedidas ao mesmo tempo, com 1 worker interativo, leva de 11 a 13 s no total (as buscas se enfileiram): pedir só o que está visível.

Profundidade padrão das rotas: **14**.

## Interface interna (para as etapas 9 a 14)

O que as próximas etapas **usam** (nenhuma delas reabre processo Stockfish por conta própria nem lê `position_evals` direto):

```python
class Priority(IntEnum): HIGH = 0; NORMAL = 1; LOW = 2

class EngineService:
    def evaluate(self, position: chess.Board | str, depth: int, multipv: int = 1, *,
                 wait: float = 0.0, priority: Priority = Priority.NORMAL,
                 time_limit: float | None = None, ttl: float | None = 10.0) -> EvalResult | Pending: ...
    def peek(self, position: chess.Board | str, depth: int, multipv: int = 1) -> EvalResult | None: ...
    def evaluate_moves(self, position: chess.Board | str, moves: list[chess.Move], depth: int, *,
                       wait: float = 0.0, priority: Priority = Priority.HIGH,
                       time_limit: float | None = None) -> MovesResult | Pending: ...
    def submit(self, key: Hashable, task: Callable[[SearchEngine, StopFlag], T], *,
               priority: Priority, wait: float = 0.0, ttl: float | None = None) -> T | Pending: ...
    def cancel(self, key: Hashable) -> bool: ...
    def status(self) -> EngineStatus: ...
    def shutdown(self) -> None: ...
```

| Função | Para quê | Etapa que usa |
|---|---|---|
| `evaluate(position, depth, multipv)` | Cache primeiro; se faltar, enfileira a busca. `ready` traz `EvalResult(epd, depth, lines[rank, evaluation, pv], source, truncated, engine_version)`. A barra e os lances filhos da árvore avaliam **a posição depois do lance** com ela (mesma posição por transposição = mesmo cache). | 10, 11, 14 |
| `peek(...)` | Só lê o cache; nunca liga o motor (e devolve `None` também enquanto a versão do motor ainda é desconhecida, o que só acontece até a primeira busca ou consulta de `status`). Para montar uma lista com o que já se sabe, sem custo. | 9, 10, 14 |
| `evaluate_moves(position, moves, depth)` | A melhor linha **só entre os lances dados** (`searchmoves`, a mesma função que a geração de puzzles usa). **Não usa o cache** (o resultado depende do conjunto de lances). | 12, 14 |
| `submit(key, task, ...)` | Gancho genérico: roda `task(engine, stop)` no motor dedicado, com a mesma fila, prioridade, trava de tempo e queda. A humanização do bot (etapa 12) liga `UCI_LimitStrength`/`UCI_Elo`, busca e **restaura** as opções num `finally`. | 12 |
| `cancel(key)` | Tira da fila ou manda `stop` na busca em andamento (resultado descartado, nada vai ao cache). Quem repete o pedido depois recria a busca. | 11 |
| `status()` | O mesmo que `GET /api/engine/status`. | 10 (aviso de motor indisponível) |

Erros levantados (as rotas os convertem): `InvalidPosition` (FEN que não lê ou posição ilegal), `EngineNotFound`, `EngineFailed`, `QueueFull`.

**Como o resultado vem (como foi implementado):** `evaluate`, `evaluate_moves` e `submit` devolvem **o próprio resultado** (`EvalResult`, `MovesResult` ou o que a tarefa devolveu)
ou um `Pending`; não existe wrapper `Ready`. `Pending` leva `key`, `state` (`queued`/`running`), `queue_position` e `job`, um handle com `done`, `state`, `result` e `error`
para quem quer esperar sem repetir a chamada. Na rota, `QueueFull` vira `503 engine_failed` ("O motor está ocupado, tente de novo em instantes").

- **`EvalResult.lines`:** de 1 a `multipv` linhas (menos se a posição tem poucos lances legais). Avaliação sempre das **brancas**; quem precisa do ponto de vista de quem joga usa
  `classificador.win_chance(evaluation, mover)` como hoje.
- **Posição terminal** (xeque-mate ou afogamento): `Ready` com `lines = []` e `terminal` preenchido; **não chama o motor e não grava no cache**.
- O motor ganha um método `search(board, depth, multipv, time_limit, stop)` (com `analysis()` do python-chess, pois só ele aceita `stop` no meio da busca). **Os métodos atuais
  (`evaluate`, `evaluate_lines`, `evaluate_moves`) e os fakes de teste não mudam**; o construtor só ganha `threads`, `hash_mb` e `nice` com os valores de hoje como padrão.
- Teste sem rede: `create_app(..., interactive_engine_factory=...)` (fake com `name`, `search(board, depth, multipv, time_limit, stop, root_moves=None)` e `close`; `evaluate_moves` é um caso de `search` com `root_moves`).

## O cache `position_evals`

### Chave e conteúdo

Uma linha por `(epd, depth, rank, engine_version)`.

| Coluna | Conteúdo |
|---|---|
| `epd` | `board.epd()` da posição (peças, vez, roques, en passant **só se a captura for legal**); sem relógios. Mesmo formato de `game_positions.epd`. |
| `depth` | profundidade que a busca **realmente alcançou** (o menor `depth` entre as linhas, se a busca foi parada) |
| `rank` | 1 a N, a posição da linha no MultiPV |
| `cp` / `mate` | avaliação das **brancas**: exatamente um dos dois é nulo. `mate` com sinal (positivo: brancas dão mate em N lances). Mate em 0 não é guardado (posição terminal) |
| `pv_uci` | variante principal, lances UCI separados por espaço, **até 16 meios-lances** (cobre os 8 a 12 da etapa 11) |
| `engine_version` | `engine.name`, ex. `Stockfish 16` (outra versão do motor = outras avaliações) |
| `created_at` | UTC |

### Regras

- **Acerto (hit):** pedido `(epd, depth D, multipv N)` acerta quando, para a versão do motor atual, existe um `depth` ≥ D com **todas** as `rank` de 1 até `min(N, lances legais)`.
  Entre os `depth` que servem vale o **maior**. Pedir N menor que o guardado acerta (usa só as primeiras linhas); pedir N maior que o guardado **erra** e roda a busca.
- **Um conjunto por `(epd, depth)` vem sempre de uma única busca.** Ao gravar, a transação apaga as linhas de `(epd, depth, engine_version)` e insere as novas. Uma busca com menos linhas
  que o conjunto já guardado **não substitui** (nunca encolhe). Isso impede misturar o `rank 1` de uma busca com o `rank 2` de outra (poderiam repetir o mesmo lance).
- **Busca parada pelo tempo** (`truncated: true`): grava no `depth` alcançado. Como esse `depth` fica abaixo do pedido, **o mesmo pedido roda de novo** da próxima vez. É
  aceitável: o limite padrão (30 s) cobre as profundidades normais da rota (medido: profundidade 22 com MultiPV 3 levou até 19 s); combinações pesadas (22 com MultiPV 5) podem vir `truncated`. Busca cancelada ou descartada **não grava**.
  **Exceção (etapa 11):** busca parada pelo tempo que alcançou **20 ou mais** não grava (é entregue a quem pediu e só fica na memória por `ttl`): as linhas podem ter profundidades diferentes, e a análise profunda, que aceita do cache qualquer conjunto de 20 para cima, misturaria profundidades na perda.
- **Antes de buscar, o trabalho consulta o cache outra vez:** fecha a corrida em que a busca de outro pedido terminou entre a consulta da rota e a entrada na fila.
  A ordem na thread é "grava e **depois** tira o trabalho do registro", sob o mesmo cadeado dos demais estados (regra anticorrida: não quebrar).
- **Posição canônica:** o motor recebe sempre `epd + " 0 1"`. A FEN do pedido é só lida (relógios e en passant ilegal são ignorados). Por isso a resposta traz `fen` e `epd` canônicos.
- **Ponto de vista:** sempre das brancas (como `moves`). Quem mostra do ponto de vista do usuário converte na hora.
- **Linha adulterada ou corrompida** (`pv_uci` vazio, com lance ilegal para a posição ou ilegível): é **ignorada** com um `WARNING` sem FEN (`Cache de avaliações: linha de PV inválida ignorada`), e o conjunto daquela profundidade conta como não encontrado (outra profundidade válida ainda serve; senão é miss e a busca nova regrava o conjunto). Nunca vira 500 nem lance impossível na tela.
- **Limite do cache:** `ENGINE_CACHE_MAX_ROWS` (padrão 200000; medido ~330 bytes por linha, **~66 MB**, ou ~66 mil posições com MultiPV 3). Depois de gravar, se o total passar do teto, apaga as
  linhas **mais antigas** (menor `id`), no máximo 500 por escrita, dentro da mesma transação; o total é contado uma vez e mantido em memória. Linhas de outra `engine_version` são as primeiras a envelhecer.
  Medido em 300 mil linhas: `count(*)` 20 a 30 ms; escrever 3 linhas e podar 3: mediana 25 ms, p95 47 ms; leitura por `epd`: 0,015 ms; podar 30 mil de uma vez: **16 s** (por isso é aos poucos). Medido em `/tmp`; no HD do projeto tende a ser pior.
  Ponto fraco: a poda por idade pode apagar posição muito usada (a inicial); ela volta na próxima consulta, uma busca.
- **Apagar o cache é seguro** (`DELETE FROM position_evals`): só se perde tempo de cálculo.

### Relação com `moves`, `game_positions` e os puzzles

| Quem | Reaproveita o cache? | Por quê |
|---|---|---|
| `moves` (análise da partida) | **Não** nesta etapa. A análise não grava em `position_evals` e a barra não lê `moves` | `moves` guarda `fen_before` com relógios e MultiPV 1 sem variante (só `best_uci`). Misturar daria avaliações de origens diferentes sob a mesma chave. A etapa 9 usa MultiPV 2 na análise e **pode** gravar aí o `rank 1` e `2`; a decisão e o contrato são dela. |
| Geração de puzzles | **Não** | Ela busca com o **histórico** da partida (repetições), com `searchmoves` e em profundidades próprias (14 e 18) para confirmar lance único. Se lesse o cache, o puzzle passaria a depender do que o usuário olhou na árvore e a `puzzle_version` não bastaria para reproduzir o resultado. O ganho é pequeno (~2,3 s por partida, em segundo plano). |
| `game_positions` | Só a **chave**: mesmo EPD, então a etapa 10 junta posições da árvore com avaliações por `epd` | — |
| Resumo das dicas (etapa 6) | **Nunca** | O resumo não lê `position_evals`; um teste garante que o hash do resumo não muda com o cache cheio. |

## Rotas

Nenhuma exige `CHESSCOM_USERNAME`: funcionam sem usuário configurado, sem partidas e com o banco vazio. Ambas respondem com `Cache-Control: no-store`.
Com o Stockfish ausente **só estas rotas** falham (`503 engine_not_found`); o resto do app não muda.

### Qual Stockfish é aberto

As cinco frentes que usam o motor (análise das partidas, geração de puzzles, motor interativo, análise profunda e robô)
abrem **o mesmo binário**: o de `STOCKFISH_PATH` (vazio: `stockfish` no `PATH` e depois `/usr/games/stockfish`). Com
`STOCKFISH_FALLBACK_PATH` definido, a reserva só é usada **na abertura** do processo e só quando o principal não abre
(arquivo ausente ou sem permissão, CPU sem as instruções do binário, resposta `uci` que falha). Uma busca em andamento
nunca troca de motor, e um motor que morre numa entrada é tratado como antes (`engine_failed`). O log avisa quando a reserva entra, e nenhuma
linha de log do motor traz posição. O caminho do binário também não vai ao log (só o tipo da falha), **exceto** quando o arquivo é
executável mas não roda (outra arquitetura, biblioteca ausente, ELF inválido, quase sempre com `nice`): aí a mensagem do próprio
sistema entra no log, com o caminho, para o dono ter o diagnóstico. Voltar ao Stockfish anterior é só apontar `STOCKFISH_PATH` para ele.

Nenhum código ou campo novo: `503 engine_not_found` continua cobrindo "não abre". Quando o motivo é o processador, a
mensagem do **log** é "O Stockfish não roda nesta CPU: use o binário universal." (o `message` das respostas continua
fixo por `code`).

### GET /api/engine/status

Sem parâmetros. **Nunca** abre um motor de busca: a primeira chamada abre e fecha **um** Stockfish só para ler a versão (como `GET /api/analysis`, ~0,3 s) e guarda o nome em memória se
deu certo.

```json
{
  "interactive": {
    "available": true,
    "version": "Stockfish 16",
    "state": "idle",
    "workers": 1, "engines_running": 0, "busy": 0,
    "queued": 0, "queue_limit": 32,
    "threads": 1, "hash_mb": 128, "time_limit": 30,
    "searches_run": 0, "restarts": 0,
    "last_error": null
  },
  "cache": { "rows": 0, "max_rows": 200000, "hits": 0, "misses": 0 },
  "batch": { "analysis": "running", "analysis_workers": 2, "puzzle_generation": "idle", "nice": 10 },
  "cpu_count": 4
}
```

| Campo | Significado |
|---|---|
| `available`, `version` | o Stockfish abre (`version` é `null` quando não) |
| `state` | `idle` (ninguém usando), `busy` (há busca em andamento ou na fila) ou `unavailable` (não abre) |
| `engines_running` | processos abertos agora (0 depois de 5 min parado) |
| `busy`, `queued` | threads com busca em andamento; trabalhos esperando |
| `searches_run` | buscas **concluídas no motor** desde que o servidor subiu (não conta acertos do cache nem trabalhos descartados) |
| `restarts` | processos **reabertos depois de uma queda** (contado ao abrir o novo: uma queda dupla na mesma busca soma 1 na hora e 1 quando o próximo trabalho reabrir) |
| `last_error` | `{ "code": "engine_failed", "message": "O motor caiu durante uma busca.", "at": "2026-12-10T14:30:00Z" }` ou `null`. O `message` é **fixo por `code`** (`engine_not_found`: "O Stockfish não foi encontrado ou não iniciou."; `engine_failed`; `internal_error`: nome da classe do erro), nunca caminho do Stockfish nem texto de biblioteca |
| `cache.rows` | linhas em `position_evals` agora |
| `cache.hits` | pedidos respondidos pelo cache sem buscar (inclui o acerto que uma busca na fila encontra ao chegar a sua vez, porque outra acabou de gravar a posição) |
| `cache.misses` | buscas que **de fato rodaram** no motor por falta de cache (contada quando a busca começa: repetir um `pending`, ou vários pedidos iguais, conta **uma** vez; busca expulsa ou cancelada antes de rodar não conta) |
| `batch.*` | só leitura, para diagnosticar disputa de CPU: estado da fila de análise (`idle`, `running`, ...), seus motores, o estado da geração de puzzles e o `nice` aplicado a eles |
| `cpu_count` | núcleos vistos pelo Python (`os.cpu_count()`) |

Contadores `searches_run`, `hits`, `misses`, `restarts` zeram quando o servidor reinicia. `cache.rows` vem de um contador mantido a cada escrita: o `status` **não espera** uma gravação ou poda lenta. **Erros HTTP:** só `500`.

### GET /api/engine/eval

| Query | Valores | Padrão |
|---|---|---|
| `fen` (obrigatório) | FEN completa ou só as 4 primeiras partes; até 100 caracteres | — |
| `depth` | inteiro de 1 a 22 | 14 |
| `multipv` | inteiro de 1 a 5 | 1 |
| `wait_ms` | inteiro de 0 a 5000: quanto a chamada pode esperar pela busca | 1500 |
| `priority` | `normal` ou `low` (a barra usa `normal`; avaliar muitos lances filhos de uma vez usa `low`) | `normal` |
| `prefetch` | booleano; marca o pedido como **pré-cálculo descartável** (a posição que o usuário provavelmente verá a seguir). **Só vale com `priority=low`**: com `normal`, `422 invalid_parameter` | `false` |
| `panel` | texto de 1 a 32 caracteres (`A-Z`, `a-z`, `0-9`, `_`, `-`): **quem está olhando** (um por tabuleiro e por aba). Cada painel quer **uma posição por vez**; veja "Busca abandonada". Não vale com `prefetch=true` (`422 invalid_parameter`) | — |

`GET /api/engine/eval?fen=rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR%20b%20KQkq%20e3%200%201&depth=14&multipv=3`

**`ready`** (do cache ou da busca que terminou dentro de `wait_ms`):

```json
{
  "status": "ready",
  "fen": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
  "epd": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq -",
  "turn": "black",
  "requested_depth": 14,
  "requested_multipv": 3,
  "depth": 14,
  "truncated": false,
  "source": "engine",
  "engine": "Stockfish 16",
  "terminal": null,
  "complete": true,
  "lines": [
    {
      "rank": 1,
      "depth": 14,
      "eval": { "cp": 36, "mate": null },
      "white_win_chance": 53.3,
      "move": { "uci": "e7e5", "san": "e5" },
      "pv": [
        { "uci": "e7e5", "san": "e5" }, { "uci": "g1f3", "san": "Nf3" }, { "uci": "b8c6", "san": "Nc6" },
        { "uci": "b1c3", "san": "Nc3" }, { "uci": "g8f6", "san": "Nf6" }, { "uci": "f1b5", "san": "Bb5" }
      ]
    },
    {
      "rank": 2,
      "depth": 14,
      "eval": { "cp": 36, "mate": null },
      "white_win_chance": 53.3,
      "move": { "uci": "c7c5", "san": "c5" },
      "pv": [ { "uci": "c7c5", "san": "c5" }, { "uci": "g1f3", "san": "Nf3" }, { "uci": "d7d6", "san": "d6" } ]
    },
    {
      "rank": 3,
      "depth": 14,
      "eval": { "cp": 52, "mate": null },
      "white_win_chance": 54.8,
      "move": { "uci": "d7d6", "san": "d6" },
      "pv": [ { "uci": "d7d6", "san": "d6" }, { "uci": "d2d4", "san": "d4" }, { "uci": "e7e5", "san": "e5" } ]
    }
  ]
}
```

| Campo | Significado |
|---|---|
| `fen`, `epd` | a posição **canônica** (relógios zerados; en passant só se legal). O cache é por `epd` |
| `turn` | `white` ou `black`: quem joga na posição |
| `requested_depth`, `requested_multipv` | o que foi pedido |
| `depth` | profundidade das linhas devolvidas: **maior ou igual** ao pedido (o cache aceita profundidade maior), menor só se `truncated` |
| `truncated` | `true` quando a trava de tempo parou a busca antes da profundidade pedida |
| `source` | `cache` (nada rodou), `engine` (a busca rodou para este pedido) ou `rules` (posição terminal) |
| `engine` | versão do motor que calculou |
| `terminal` | `null`, `checkmate` ou `stalemate`; com valor, `lines` é `[]` e `depth` é `0` |
| `lines` | de 1 a `multipv` linhas, da melhor para a pior (menos se houver poucos lances legais). Lista de variantes distintas: o primeiro lance de cada uma é diferente |
| `complete` | `true` no `ready`: a busca acabou. **Não quer dizer que chegou à profundidade pedida** (`truncated` diz isso) |
| `lines[].depth` | profundidade da linha. No `ready` é igual a `depth` (o **mínimo** das linhas quando o limite de tempo truncou a busca); no `pending`, a da lista parcial |
| `lines[].eval` | `{ cp, mate }` do ponto de vista das **brancas** (mesma regra de `moves`); `mate` positivo: as brancas dão mate em N lances; exatamente um dos dois é nulo |
| `lines[].white_win_chance` | chance de vitória das **brancas**, de 0 a 100, com 1 casa (mesma fórmula da etapa 2). Em mate: 100 ou 0. Para a cor do usuário: `100 - valor` se ele joga de pretas |
| `lines[].move` | o primeiro lance da linha (igual a `pv[0]`) |
| `lines[].pv` | variante principal, até 16 meios-lances em UCI e SAN |

**`pending`** (a busca existe mas não terminou em `wait_ms`):

```json
{
  "status": "pending",
  "fen": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
  "epd": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq -",
  "turn": "black",
  "requested_depth": 14,
  "requested_multipv": 3,
  "job": { "state": "running", "queue_position": null, "waited_ms": 212 },
  "retry_after_ms": 250,
  "depth": 12,
  "complete": false,
  "lines": [
    {
      "rank": 1,
      "depth": 12,
      "eval": { "cp": 36, "mate": null },
      "white_win_chance": 53.3,
      "move": { "uci": "e7e5", "san": "e5" },
      "pv": [ { "uci": "e7e5", "san": "e5" }, { "uci": "g1f3", "san": "Nf3" } ]
    },
    {
      "rank": 2,
      "depth": 12,
      "eval": { "cp": 36, "mate": null },
      "white_win_chance": 53.3,
      "move": { "uci": "c7c5", "san": "c5" },
      "pv": [ { "uci": "c7c5", "san": "c5" }, { "uci": "g1f3", "san": "Nf3" } ]
    },
    {
      "rank": 3,
      "depth": 12,
      "eval": { "cp": 52, "mate": null },
      "white_win_chance": 54.8,
      "move": { "uci": "d7d6", "san": "d6" },
      "pv": [ { "uci": "d7d6", "san": "d6" }, { "uci": "d2d4", "san": "d4" } ]
    }
  ]
}
```

| Campo | Significado |
|---|---|
| `job.state` | `queued` (esperando um motor) ou `running` |
| `job.queue_position` | 1 = a próxima a rodar; **`null` só quando `running`** (um pedido que não coube na fila cheia vem `queued` com a posição depois do fim) |
| `job.waited_ms` | quanto esta chamada **realmente** esperou (milissegundos medidos no servidor; com `wait_ms=0` é perto de 0, não o valor pedido) |
| `retry_after_ms` | quando repetir **a mesma chamada**: 250 quando há `lines` ou a chamada traz `panel`, senão 500; o servidor reconhece a busca pelo `epd`, `depth` e `multipv`, sem id |
| `lines` | o **resultado parcial**: as linhas da última iteração **completa** da busca, todas da mesma profundidade (`min(multipv, lances legais)` linhas, nunca uma lista incompleta). `[]` antes da primeira iteração com profundidade 10 ou mais, e enquanto a busca está na fila |
| `depth` | a profundidade dessa lista; `null` quando `lines` é `[]`. No mesmo trabalho só sobe, e duas respostas seguidas com o mesmo `depth` trazem as mesmas linhas |
| `complete` | sempre `false` no `pending` |

Só se publica profundidade de 10 até a anterior à pedida: a iteração final sai como `ready`, nunca como `pending`. Se o motor cair e a busca recomeçar, `lines` volta a `[]` e a profundidade recomeça (guarde o que já mostrou até a nova profundidade passar dela). Uma lista rasa pode trocar a ordem das linhas a cada profundidade e **não é a final**: mostre-a como provisória até o `ready`. Acerto no cache vem direto como `ready`, sem `pending`.

**Busca abandonada.** Uma busca `normal` ou `high` que ninguém consulta há mais de 1,5 s (a chamada que ainda está dentro de `wait_ms` conta como consulta) para quando **outra** busca `normal` ou `high` é criada; juntar-se a uma busca que já existe nunca para ninguém. Repita a chamada no ritmo de `retry_after_ms` enquanto a posição estiver na tela. Um pedido com `prefetch=true` é parado **na hora** por qualquer busca `normal` ou `high` nova, e perde a marca se alguém pedir a mesma posição sem `prefetch`. A árvore de aberturas e qualquer pedido `low` sem `prefetch` nunca são parados por isso.

**Painel (`panel`).** Sem ele, a regra de 1,5 s acima só é testada no instante em que a busca nova nasce, e a posição que o próprio tabuleiro acabou de consultar continua rodando. Com `panel`, quando o mesmo painel pede **outra** busca (posição, `depth` ou `multipv`), a anterior é solta **na hora**, mesmo que a nova venha do cache ou seja mate ou afogamento: se estiver rodando é interrompida, se estiver na fila sai dela. Ela **continua** se outro painel a consultou nos últimos 1,5 s ou se alguém a pediu sem `panel` e sem `prefetch` (a árvore de aberturas, por exemplo). Voltar a uma posição interrompida recomeça a busca. Gere o identificador uma vez por aba e mande-o em toda consulta do tabuleiro; o pré-cálculo não manda. Na resposta só muda o `retry_after_ms` do `pending`: 250 com `panel` ou quando já há `lines`, e 500 sem painel e sem linhas. O servidor lembra de até 64 painéis; ao passar disso esquece o que está sem pedir há mais tempo, e a busca desse painel deixa de ser solta quando ele pedir outra.

Posição terminal (sem motor, `source: "rules"`):

```json
{
  "status": "ready", "fen": "7k/5Q2/6K1/8/8/8/8/8 b - - 0 1", "epd": "7k/5Q2/6K1/8/8/8/8/8 b - -", "turn": "black",
  "requested_depth": 14, "requested_multipv": 1, "depth": 0, "truncated": false,
  "source": "rules", "engine": null, "terminal": "stalemate", "complete": true, "lines": []
}
```

**Como o front deve usar** (etapa 10): chamar; se `pending`, esperar `retry_after_ms` e **repetir a mesma URL**; desistir ao mudar de posição (parar de repetir, o que faz o
servidor descartar a busca se ainda estiver na fila) ou após cerca de 60 s. Não é preciso cancelar. A mesma chamada com `depth` maior ou `multipv` maior é **outra busca**.

### Erros desta etapa

| HTTP | `code` | Quando |
|---|---|---|
| 422 | `invalid_parameter` | `fen` ausente, `depth`/`multipv`/`wait_ms` fora da faixa ou não inteiro, `priority` desconhecido, `prefetch` com `priority=normal`, `panel` fora do formato ou junto de `prefetch=true`, FEN com mais de 100 caracteres |
| 422 | `invalid_fen` | a FEN não se lê, ou a posição é ilegal (falta rei, rei demais, peão na primeira ou última fileira, lado que não joga em xeque, ...). A `message` diz o motivo, em português |
| 503 | `engine_not_found` | o Stockfish não abre (mesma mensagem da etapa 2). O app segue funcionando |
| 503 | `engine_failed` | o motor caiu duas vezes seguidas **nesta** busca (já houve um reinício). Tentar de novo depois de ~10 s; a falha é lembrada por 10 s para o polling não martelar o motor |

Exemplos:

```json
{ "error": { "code": "invalid_fen", "message": "FEN inválida: não foi possível ler a posição." } }
{ "error": { "code": "invalid_fen", "message": "Posição ilegal: falta um rei." } }
{ "error": { "code": "invalid_parameter", "message": "Parâmetro inválido: depth." } }
{ "error": { "code": "engine_not_found", "message": "Stockfish não encontrado. Instale-o ou defina STOCKFISH_PATH no .env." } }
{ "error": { "code": "engine_failed", "message": "O Stockfish caiu durante esta avaliação. Tente de novo em alguns segundos." } }
```

Valores do serviço interno (a rota é mais estreita): `depth` de 1 a 30, `multipv` de 1 a 8 (o bot da etapa 12 usa de 4 a 8), `time_limit` próprio por chamada. A análise profunda (etapa 11) não passa por este serviço.

## Configuração (`.env`)

Todas opcionais; valor inválido derruba a subida com mensagem clara, como as demais (`read_int`). Entram em `.env.example` (comentadas), na tabela do `README.md` da raiz e em `config.py`.

| Variável | Padrão | Faixa | Para quê |
|---|---|---|---|
| `ENGINE_INTERACTIVE_WORKERS` | 1 | 1 a 4 | processos Stockfish do interativo (cada um = 1 busca por vez) |
| `ENGINE_INTERACTIVE_THREADS` | 1 | 1 a 4 | `Threads` de cada um. Mais de 1 encurta buscas profundas, mas disputa núcleos com a fila |
| `ENGINE_INTERACTIVE_HASH_MB` | 128 | 16 a 1024 | `Hash` de cada um |
| `ENGINE_INTERACTIVE_QUEUE` | 32 | 1 a 256 | trabalhos esperando (um conjunto de lances filhos da árvore cabe) |
| `ENGINE_INTERACTIVE_TIME_LIMIT` | 30 | 1 a 300 | segundos por busca; depois o resultado vale na profundidade alcançada |
| `ENGINE_BATCH_NICE` | 10 | 0 a 19 | `nice` dos motores da fila de análise e da geração de puzzles; 0 desliga |
| `ENGINE_CACHE_MAX_ROWS` | 200000 | 1000 a 5000000 | teto de `position_evals` |

A memória de hash total é `(ANALYSIS_WORKERS + 1) × 64 + ENGINE_INTERACTIVE_WORKERS × ENGINE_INTERACTIVE_HASH_MB` MB (padrão 320).

## Banco (migração `0006`)

| Mudança | Conteúdo |
|---|---|
| tabela `position_evals` | `id`; `epd` (100); `depth`; `rank`; `cp` e `mate` (inteiros, nulos; `CHECK` exige exatamente um preenchido); `pv_uci` (200); `engine_version` (60); `created_at`; **único** `(epd, depth, rank, engine_version)` (esse índice serve a consulta por `epd`; não há outro índice) |

- Só cria a tabela e nada mais: não escreve linhas nem mexe em `games`, `moves` ou outras. A etapa 9 usa a **`0007`**.
- `down_revision = "0005"`. O downgrade da `0006` remove só `position_evals` (apaga o cache; nada que não se recalcule).
- Teste de migração sobre banco da `0005` com dados (as linhas antigas ficam intactas) e downgrade, como nas anteriores.
- Linhas novas só nascem de uma consulta a `GET /api/engine/eval` (ou do serviço, pelas etapas seguintes); nada é gerado ao subir o app.

## Privacidade

- **Nada daqui abre conexão de rede.** O Stockfish conversa por pipe (UCI) com o processo filho; as rotas e o serviço não usam `httpx`, `socket` nem o cliente do LLM.
  A posição pedida vive só na memória do servidor, na URL da chamada local e em `position_evals` (no seu banco local).
- A FEN **não** é registrada em log (nem em nível INFO ou acima); o log de uma consulta traz só profundidade, MultiPV, origem (`cache`/`engine`) e duração (`avaliação: depth= multipv= resultado= duração=`). Quatro caminhos por onde ela poderia vazar, e como cada um é fechado:
  1. **Log de acesso do uvicorn** (`GET /api/engine/eval?fen=... HTTP/1.1`): o filtro `logging_setup.MaskAccessQuery` tira a query de **toda** linha de acesso (vira `?<omitido>`), não só da rota do motor. Decisão: comparar o caminho com a rota exata falharia com `%65`, barra final, maiúsculas ou `//`, e nenhuma query desta API é necessária para diagnosticar; tirar de todas é mais simples e não tem como ser contornado. Testado com um uvicorn de verdade e com essas variações.
  2. **Log do python-chess** (`Exception parsing pv from info ..., position at root: <FEN>`, nível ERROR quando o motor manda uma linha ilegível): o filtro `HideFen` no logger `chess.engine` troca qualquer FEN por `<posição omitida>` (o erro continua registrado).
  3. **Log do python-chess ao ler um PGN corrompido** (etapa 10; `illegal san ... in <FEN> while parsing <Game at 0x... ('Branco' vs. 'Preto', ...)>`, nível ERROR; a recontagem das classes lê todos os PGNs na subida): o mesmo `HideFen` está também no logger `chess.pgn` e troca a FEN por `<posição omitida>` e os cabeçalhos do `<Game ...>` (nomes dos jogadores) por `(cabeçalhos omitidos)`. O lance ilegal continua no log.
  4. **Erros do SQLAlchemy** (`[parameters: ...]` com o EPD): `create_engine(..., hide_parameters=True)`; o serviço também só registra o **tipo** do erro de banco.
  5. **nginx (Docker):** o `access_log` usa o formato `goldfish` (`$request_method $uri`, sem query) e o `location /api/engine/` tem `error_log ... crit` (os erros de upstream do nginx trazem `request: "GET /api/engine/eval?fen=..."`; os outros `/api/` seguem com log de erro normal). Roteiro do Docker, passo 15: `D logs web | grep -c rnbqkbnr` deve dar `0`. **Não consegui rodar o nginx** nesta máquina (sem imagem local, sem rede): a sintaxe só foi conferida por teste estático; o passo do roteiro é a prova.
- `last_error.message` do `status` é um **texto fixo** por código (`engine_not_found`: "O Stockfish não foi encontrado ou não iniciou."; `engine_failed`: "O motor caiu durante uma busca."); nunca o caminho do Stockfish nem o texto de uma biblioteca.
- `position_evals` **nunca** entra no resumo das dicas nem no que vai ao LLM (etapa 6, `ADR-015`). O chat (etapa 14) só o fará pelo mesmo caminho de "O que será enviado".
- No Docker a `api` continua sem porta publicada; o nginx só repassa `/api/`. A espera máxima de uma chamada (5 s) cabe no tempo do proxy.

## Como medir e testar o aceite

| Critério (spec) | Como |
|---|---|
| Avaliar em segundos com a fila de análise rodando | **Automático:** motor falso da fila trancado num `Event`; a rota devolve `ready` na hora com o interativo (prova que são motores e filas separados). **Medido (Sonda, Stockfish real):** `POST /api/analysis` com 100 partidas, `ANALYSIS_WORKERS=2` e depois 4; 20 posições diferentes na profundidade 14 de uma vez; mediana e p95 do tempo até `ready`, com `ENGINE_BATCH_NICE=10` e com `0` (controle). Meta: p95 < 3 s, sem esperar a fila. Conferir `ps -o pid,ni,args` (os motores de fundo com `NI` 10). |
| A mesma posição duas vezes não roda de novo | Motor falso conta as chamadas a `search`: 1 só para 2 pedidos e para 10 pedidos simultâneos. No real: a 2ª resposta tem `source: "cache"`, leva < 50 ms e `searches_run` e `cache.misses` do `status` não sobem, `cache.hits` sobe. |
| Cache: hit e miss | Tabela de casos: `depth` maior serve o menor; menor não serve; `multipv` menor serve, maior não; conjunto sempre de uma busca; busca menor não encolhe o conjunto; outra `engine_version` ignorada; posição terminal não grava; busca cancelada/parada não grava; poda por teto aos poucos; `pv_uci` até 16. |
| Concorrência | Várias threads pedindo a mesma chave (1 busca) e chaves distintas (ordem por prioridade e depois por pedido mais recente); expulsão com a fila cheia; expiração por falta de repetição (relógio falso); `wait_ms=0` volta `pending` na hora; fila de análise e interativo ao mesmo tempo, com motores falsos, sem travar nem perder resultado; teste de estresse repetido para a corrida "grava e depois tira do registro". |
| Queda do motor | Motor falso que levanta `EngineCrashed` na 1ª chamada: a busca é refeita e a resposta vem; que cai duas vezes: `503 engine_failed`, repetida logo depois a mesma resposta (lembrada) e, após 10 s (relógio falso), tenta de novo; `restarts` sobe. **Real:** `kill -9` no PID do Stockfish no meio de uma busca; o pedido seguinte funciona. |
| Motor ausente | `STOCKFISH_PATH` falso: as duas rotas dão `503`/`unavailable`, **`/api/health`, `/api/stats/summary` e `/api/analysis` continuam `200`**. |
| Desligamento | Com uma busca em andamento, `shutdown()` volta em < 5 s e nenhum processo Stockfish fica vivo (conferido por `pgrep`). |
| Privacidade | Teste que troca `socket.socket.connect` por uma exceção e roda `evaluate` e as rotas; `caplog` sem a FEN; hash do resumo das dicas igual com o cache cheio. |
| Migração | `0006` sobre banco da `0005` com dados e downgrade. |

## O que muda fora de `app/services/motor_interativo.py` e de `app/api/engine.py`

| Onde | O quê |
|---|---|
| `services/stockfish.py` | `StockfishEngine(path, depth, threads=1, hash_mb=64, nice=0)`, o método `search(...)` (que detecta motor morto no meio da busca com `analysis.wait()`) e `kill()`; o resto igual |
| `config.py` | as 7 variáveis acima em `Settings` |
| `main.py` | cria o `EngineService`, `engine_factory`/`puzzle_engine_factory` passam `nice=settings.engine_batch_nice`, `interactive_engine_factory` opcional para testes, `shutdown()` no `lifespan`, rotas `engine` |
| `db/models.py`, `db/migrations/versions/0006_*.py` | o modelo e a migração |
| `.env.example`, `README.md`, `backend/README.md` | as variáveis, memória/CPU e a seção "Testar sem rede" |
| `docs/docker-verificacao.md` | passo novo: com análise rodando, `docker compose exec api ps -o pid,ni,args` mostra os motores de fundo com `NI` 10, e `GET /api/engine/eval` responde em segundos |

## Fora do escopo desta etapa

Barra de avaliação e lances filhos da árvore (etapa 10), análise profunda (11, com serviço e rotas próprios), bot e `UCI_Elo` (12, que usa só `submit`),
chat (14), preempção de uma busca longa por outra mais urgente (ver abaixo), uso do cache pela análise das partidas (a etapa 9 decide) e rota para esvaziar o cache.

**Conhecido e deixado para a etapa 11:** com 1 processo e sem preempção, uma análise profunda de 20 s atrasa a barra por até esse tempo. Duas saídas: `ENGINE_INTERACTIVE_WORKERS=2`
(o segundo processo só existe enquanto é usado) ou interromper a busca de prioridade menor (`cancel` e refazer). A base já oferece `priority`, `cancel` e `submit` para qualquer uma.
Decidido na etapa 11: processo próprio para a análise profunda (ver "Etapa 11").


---

# Etapa 9 — Classificação completa e revisão da partida

**Status: implementado (branch `feat/etapa-9`).** Acrescenta nove classes de lance (hoje há três), a precisão da
partida, dois modos de análise (`fast` e `full`), uma rota para completar as partidas já analisadas e a migração **`0007`**. Nenhuma
rota, campo ou significado das etapas 1 a 8 muda: o front atual continua funcionando sem mexer em nada. A tela de revisão é do Bloco F
do front; esta etapa só entrega os dados.

## Ideia em uma frase

Guardar, para cada lance, **três fatos a mais** (quanto o 2º melhor lance perde, se o lance foi um sacrifício e a versão da análise) e
calcular **na consulta** a classe de cada lance (brilhante, excelente, melhor, ótimo, bom, imprecisão, erro, capivarada, chance perdida);
as partidas já analisadas são **completadas** sem refazer a análise nem mexer nos números que já existem (se a versão do motor mudou desde a análise, a partida é refeita por inteiro; ver `POST /api/analysis/complete`).

## Decisões e por quê

| Decisão | Por quê |
|---|---|
| **Campo novo `move_class`**; `classification` não muda (continua `inaccuracy`/`mistake`/`blunder`/`null`) | O front atual trata qualquer `classification` não nula como **erro** (cor de erro, "meus erros", contagem). Dar `best` ou `good` a esse campo pintaria acertos de vermelho. Os ids são os de `frontend/src/classes.ts` mais `missed_opportunity`. |
| A classe continua **calculada na consulta** (ADR-004); no banco ficam só fatos | Mudar um corte no `.env` muda as classes na hora, sem reanálise (aceite do spec). |
| 2ª linha por **busca restrita** (`searchmoves`: todos os lances menos o melhor), **só onde o jogador jogou o melhor lance**, e não MultiPV 2 em todas as posições | Medido (seção "Custo"): a análise completa custa **1,32 ×** a rápida, contra **2,06 ×** com MultiPV 2, e a margem medida é a mesma (média 5,2 contra 5,1 pontos). É o mesmo método da confirmação dos puzzles (`evaluate_moves`). |
| **Não** gravar `is_only_move`; gravar `eval_second_cp/mate` | "Único lance bom" é `perda do 2º melhor ≥ corte`; com o valor do 2º lance gravado, o corte (`CLASS_GREAT_MARGIN`) muda sem reanálise. Desvio do spec (que listava `is_only_move`), a confirmar. |
| `sacrifice_value` **gravado** (material entregue **na peça movida**, em valor de peças, pela regra estática de trocas, sem conferência com a linha do motor); `sacrifice_loss` e `sacrifice_depth` **gravados** (perda e profundidade da busca multipv 4 dedicada ao sacrifício); `is_sacrifice` (consulta) = valor ≥ `CLASS_BRILLIANT_MIN_SACRIFICE`, lance não forçado, não de rei, chance antes até `CLASS_BRILLIANT_MAX_BEFORE` e perda medida < `CLASS_BRILLIANT_MAX_LOSS` | Depende de tabuleiro e motor, não de um corte do `.env`; gravar o valor (e não só verdadeiro/falso) deixa o corte do `brilliant` (`CLASS_BRILLIANT_MIN_SACRIFICE`) mudar sem reanálise. Mudar a regra pede nova `analysis_version`. |
| **Completar** as partidas antigas: só as colunas novas são preenchidas; `eval_*`, `best_*`, `win_chance_loss`, `analyzed_at` e `puzzle_version` **não são tocados** | Medido: duas buscas de profundidade 12 da mesma posição, com o histórico do motor diferente, discordam do melhor lance em **30 %** das posições e mudam a classe de erro (das três antigas) em **8 %** dos lances. Refazer a análise de 857 partidas mexeria nos erros, nos puzzles e nas dicas já geradas. Completar custa ⅓ de uma análise e não mexe em nada disso. |
| `mode=full` (padrão, `ANALYSIS_MODE`) e `mode=fast` | `fast` é a análise de hoje (versão 1: só as classes de erro); `full` é a versão 2. O usuário decide pelo custo. |
| A análise **não usa nem alimenta** `position_evals` (decisão pedida pela etapa 8) | Teria de gravar ~2 linhas por posição de cada partida (≈ 100 mil linhas para 857 partidas) contra o teto de 200 mil, disputando o banco com a análise. Pode voltar em outra etapa. |
| Precisão = média simples da fórmula do Lichess sobre a perda de cada lance, por jogador, **detalhe** (não classe) | Decisão do dono (detalhe discreto). |
| Durante o complemento a partida **continua `done`** (campo `reanalysis` informa o andamento) | Hoje a situação da fila vale mais que a do banco (`analysis_state`): a partida viraria `queued` e a revisão **esvaziaria** enquanto o motor trabalha. |

## Classes

Valores de `move_class` (nove) e nomes na tela:

| `move_class` | Tela | Critério (todos os números em pontos de chance de vitória; cortes em negrito vêm do `.env`) |
|---|---|---|
| `missed_opportunity` | chance perdida | perda ≥ 5, **e** o lance anterior (do adversário) perdeu ≥ **`CLASS_MISSED_OPPONENT_LOSS`** (10), **e** a chance de quem joga **antes** do lance era ≥ **`CLASS_MISSED_MIN_CHANCE`** (50) |
| `blunder` | capivarada | perda ≥ 20 (e não é chance perdida) |
| `mistake` | erro | perda ≥ 10 |
| `inaccuracy` | imprecisão | perda ≥ 5 |
| `brilliant` | brilhante | `sacrifice_value` ≥ **`CLASS_BRILLIANT_MIN_SACRIFICE`** (2), **e** lance medido na busca multipv 4 a **`SACRIFICE_DEPTH`** (18) dentro das 4 linhas, com perda medida < **`CLASS_BRILLIANT_MAX_LOSS`** (3), **e** chance antes entre **`CLASS_BRILLIANT_BAND`** (5) e o **menor** entre `100 − CLASS_BRILLIANT_BAND` (95) e **`CLASS_BRILLIANT_MAX_BEFORE`** (90), **e** chance depois ≥ **`CLASS_BRILLIANT_MIN_AFTER`** (50), **e** o lance não era forçado (pelo menos **`CLASS_BRILLIANT_MIN_LEGAL`** (2) lances legais antes dele) **e** não é lance de rei. **Vale antes de todas as outras classes e não olha a perda guardada** (a medida é a da busca dedicada); lance sem medida (`sacrifice_depth` nulo ou menor que `SACRIFICE_DEPTH`) nunca é `brilliant`. O material que volta na linha do motor **não** veta
| `great` | excelente | perda < 2, **e** foi o melhor lance do motor (`uci == best.uci`), **e** o 2º melhor perde ≥ **`CLASS_GREAT_MARGIN`** (10) para o 1º, **e** o lance **não** é uma recaptura nem captura de dama ou torre |
| `best` | melhor | foi o melhor lance do motor (perda 0) |
| `excellent` | ótimo | perda < 2 |
| `good` | bom | os demais (perda < 5) |

Precedência: **`brilliant` é decidido primeiro** (a linha dele não está no topo da tabela, mas o código a testa antes de todas, sem olhar a perda guardada); depois vale **a primeira linha da tabela que valer**, de cima para baixo, pulando `brilliant`. Perda, chance antes e chance depois são as de
`win_chance_loss`, `win_chance_before` e `win_chance_after` (de quem fez o lance). Detalhes:

- **Chance perdida vale antes de capivarada** (desde a CL-1b): se o lance perdeu ≥ 5, o adversário errou antes (≥ 10) e a chance de quem joga era ≥ 50, o lance é `missed_opportunity`, mesmo com perda ≥ 20. Sem erro do adversário, ou com chance antes abaixo de 50, perda ≥ 20 continua `blunder`. Os cortes 5/10/20 e a curva não mudaram. O adversário "errou" quando o lance dele tem `win_chance_loss` ≥ 10 (a mesma perda que a API já devolve). **A lista de partidas conta capivaradas pela classe e o Painel pela perda: as duas só coincidem quando o rival não tinha errado antes** (o Painel e `errors.blunders` seguem contando perda ≥ 20 e serão alinhados em outra etapa). Quando o lance anterior do adversário foi um Brilhante, o erro dele conta pela perda medida (a mesma que `win_chance_loss` mostra nele), não pela guardada.
- **Posição decidida não é brilhante** (chance antes abaixo de `CLASS_BRILLIANT_BAND` ou acima do menor entre `100 − CLASS_BRILLIANT_BAND` e `CLASS_BRILLIANT_MAX_BEFORE`, padrão 5 a 90) e **sacrifício que termina pior que igual não é brilhante** (chance depois < 50). Em posição já perdida ou já ganha o lance pode ser `great` ou `best`, nunca `brilliant`, **com uma exceção: o mate forçado único** (abaixo). O teto de "já ganho" (90) é um teto a mais: o teto efetivo do `brilliant` é o menor entre ele e `100 − piso` (95 no padrão), então um piso acima de 10 continua apertando a faixa como antes.
- **Exceção, mate forçado único (`CLASSES_CODE_VERSION` 6):** os dois tetos (`CLASS_BRILLIANT_BAND` e `CLASS_BRILLIANT_MAX_BEFORE`) não valem quando quem joga tem **mate forçado a seu favor antes do lance** (`eval_before.mate` positivo para as brancas ou negativo para as pretas, com pelo menos 1), **o lance jogado é o melhor do motor** (só então existe `eval_second`) e o **segundo melhor não tem mate a favor de quem joga ou tem mate pelo menos 2 lances mais longo** (mate em 3 contra mate em 5 vale; contra mate em 4, 3 ou menos, não vale). É a função `has_unique_forced_mate`, calculada só das colunas guardadas (nenhum campo novo nem migração); o resto da regra do `brilliant` continua valendo (peça movida ≥ 2, não rei, ≥ 2 legais, chance depois ≥ 50 e **perda medida < 3 a `SACRIFICE_DEPTH`**). A constante do "pelo menos 2" é `FORCED_MATE_LEAD`, fixa no código. Chance 100 sem mate forçado (só vantagem de peças) continua fora do `brilliant`.
- **Lance forçado e lance de rei não são brilhantes** (desde a regra do Game Review): com **um só lance legal** antes do lance (menos que `CLASS_BRILLIANT_MIN_LEGAL`) não há escolha, logo não há sacrifício; e lance de rei não é sacrifício **de peça** (sem variável). O lance cai para `great`, `best` ou o que valer na tabela. Valem também para `is_sacrifice` (abaixo). Calculado na consulta, a partir do PGN (nada novo é gravado no banco).
- **`great` sem recaptura e sem captura de dama ou torre**: no spec o critério era só "o 2º melhor perde ≥ 10". Medido em 2.352 lances, **129 seriam "excelentes" pelo critério do spec e 41 % deles eram jogadas óbvias** (35 % recapturas, 21 % capturas de dama ou torre, com sobreposição); sem elas, restam 75 (3,2 % dos lances). As jogadas filtradas viram `best`. Recaptura = capturar na casa onde o adversário acabou de capturar. Desvio do spec, a confirmar.
- **Lance único** (só um lance legal) é `best`, nunca `great`.
- **`eval_second` só existe quando o jogador jogou o melhor lance**; nos demais a classe `great` simplesmente não se aplica.
- A margem do 2º lance nunca é negativa (se o motor achar o 2º melhor que o 1º, vale 0).
- `win_chance_loss` já vale 0 quando o lance é o melhor (regra da etapa 2), então `best` não depende de cortes.

**Cortes (`.env`, todos opcionais; valor inválido derruba a subida com mensagem clara, como as demais):**

| Variável | Padrão | Faixa | Para quê |
|---|---|---|---|
| `CLASS_EXCELLENT_LOSS` | 2 | 0,1 a 4,9 | perda máxima de `excellent` e `great`; precisa ser menor que o corte de `inaccuracy` (5). **Não** limita mais `brilliant` nem `is_sacrifice`: o limite deles é `CLASS_BRILLIANT_MAX_LOSS` (3), medido a `SACRIFICE_DEPTH` |
| `CLASS_GREAT_MARGIN` | 10 | 1 a 100 | quanto o 2º melhor lance precisa perder para o 1º |
| `CLASS_BRILLIANT_MIN_SACRIFICE` | 2 | 2 a 9 | material mínimo entregue **na peça movida** para `brilliant` e `is_sacrifice` (2 = bispo ou cavalo por um peão, ou mais) |
| `CLASS_BRILLIANT_BAND` | 5 | 0 a 49 | "posição não decidida": chance antes entre `BAND` e `100 − BAND` (e ainda abaixo de `MAX_BEFORE`) |
| `CLASS_BRILLIANT_MAX_BEFORE` | 90 | 50 a 100 | teto adicional de "já ganho": `brilliant` e `is_sacrifice` só com chance antes de até este valor (**exceto no mate forçado único**, que ignora este teto e a faixa de `BAND`); para o `brilliant` vale o menor entre este e `100 − BAND` (antes só valia `100 − BAND`, 95); `is_sacrifice` nunca teve teto por `BAND` |
| `CLASS_BRILLIANT_MIN_LEGAL` | 2 | 1 a 10 | lance com menos lances legais que isto antes dele (forçado) não é `brilliant` nem `is_sacrifice`; 1 desliga a regra |
| `CLASS_BRILLIANT_MIN_AFTER` | 50 | 0 a 100 | chance mínima depois do sacrifício |
| `CLASS_BRILLIANT_MAX_LOSS` | 3 | 0,1 a 10 | perda máxima, **medida na busca dedicada ao sacrifício**, para o lance ser `brilliant` e `is_sacrifice` |
| `SACRIFICE_DEPTH` | 18 | 12 a 24 | profundidade da busca multipv 4 que mede o sacrifício e a mínima que `sacrifice_depth` precisa ter; **18 e 3 são um par provado** (o 12 e o 5 são um plano B de custo); mudar um sem o outro não foi provado |
| `CLASS_MISSED_OPPONENT_LOSS` | 10 | 1 a 100 | perda do lance do adversário que cria a oportunidade |
| `CLASS_MISSED_MIN_CHANCE` | 50 | 0 a 100 | chance mínima de quem joga antes do lance |

Os três cortes de erro (5, 10 e 20, `THRESHOLDS`) **continuam constantes no código**: os puzzles (`PUZZLE_MIN_CLASS`), as estatísticas e as dicas
dependem deles. O front não fixa nenhum número: lê `thresholds` e `class_rules` (abaixo).

## Sacrifício (`moves.sacrifice_value`)

Regra **conservadora**: falso "brilhante" incomoda mais que "brilhante" que não apareceu. Calculada na análise com python-chess, antes de
virar `brilliant` ainda passa pelos cortes de chance acima. **Desde a etapa 5 a conferência com a linha do motor (recuperação do material) foi retirada e substituída pela medida a `SACRIFICE_DEPTH`** (passos 6 a 8); as medições históricas abaixo (62 lances, 8 que recuperavam o material) são da regra antiga.

1. **Fora da regra:** promoção, roque, lance que dá mate ou afogamento.
2. **Valores:** peão 1, cavalo 3, bispo 3, torre 5, dama 9. O rei só captura se não restar atacante do outro lado.
3. **Troca estática (SEE)** em cada casa onde o adversário pode capturar uma peça (não rei) de quem jogou **depois** do lance. Para cada captura, o adversário
   troca sempre com a peça de menor valor e quem joga recaptura também; vale o melhor saldo para quem captura (ou parar). `risco` = o maior desses saldos.
   O lance **ganho** (`ganho` = valor do que ele captura; 1 numa captura en passant) é descontado.
4. **Assimetria conservadora:** o adversário só usa **peças que podem capturar de fato** (a primeira captura tem de ser um lance legal, então xeque e cravada contam; nas trocas seguintes as peças cravadas dele ficam de fora); quem joga usa **todas** as suas peças para recapturar.
5. **Já pendurado antes não conta:** `risco` calculado também **antes** do lance (sem olhar legalidade, para contar mais); só vale se o risco depois for **maior** que o de antes.
6. **É sacrifício estático** quando, depois do lance, o ganho de quem captura **na casa de destino da peça movida** (troca estática até o fim) menos o que o lance capturou é ≥ 2 **e** o maior risco de qualquer peça própria subiu em relação ao de antes (bispo ou cavalo por um peão, torre por um cavalo, peça de graça). Trocas iguais, peão por peão, "dois peões pela peça" e a peça que só fica exposta porque outra saiu da frente (descoberta) ficam de fora. Esse valor é o `sacrifice_value`.
7. **Medida (só nos candidatos):** o lance com `sacrifice_value ≥ CLASS_BRILLIANT_MIN_SACRIFICE`, pelo menos 2 lances legais antes, que não é de rei, com chance antes entre o piso e o teto e chance depois ≥ 50 (todas as chances guardadas) ganha **uma** busca multipv 4 na posição antes dele, a `SACRIFICE_DEPTH`, com o hash limpo. A perda do lance é medida nessa mesma busca (a do lance menos a da primeira linha, do ponto de vista de quem jogou; o mate tem tratamento próprio): `sacrifice_loss`. O lance fora das 4 linhas grava `sacrifice_loss` nulo; `sacrifice_depth` é a profundidade que a busca **alcançou** (menor que a pedida vale como "não medido"). O material que volta na linha do motor não veta.
8. **O que é gravado:** `sacrifice_value` = o valor do passo 6 (0 quando não é sacrifício), `sacrifice_loss` e `sacrifice_depth` do passo 7 (nulos quando o lance não foi candidato, na versão 1 e nas partidas na versão 2, até serem recalculadas). `is_sacrifice` (na API, calculado na consulta) é verdadeiro com valor ≥ `CLASS_BRILLIANT_MIN_SACRIFICE`, o lance não forçado, não de rei, chance antes de até `CLASS_BRILLIANT_MAX_BEFORE` e perda medida < `CLASS_BRILLIANT_MAX_LOSS`; **nulo** quando o valor chega ao piso e o lance não foi medido. O lance promovido a `brilliant` devolve em `win_chance_loss` a perda medida e `classification` nula, para o front não o marcar como erro; SQL, precisão e puzzles seguem na perda guardada.

Posições fixas para os testes (FEN antes do lance; `S` = regra estática, resultado esperado; todas conferidas com o protótipo e com o Stockfish 16 desta máquina):

| Caso | FEN antes | Lance | `S` |
|---|---|---|---|
| Torre toma h7 e o rei captura | `5rk1/5ppp/8/8/7R/8/5PPP/6K1 w - - 0 1` | `h4h7` | sim |
| Presente grego (bispo em h7) | `r1bq1rk1/pppnbppp/4pn2/3p4/2PP4/2NBPN2/PP3PPP/R1BQ1RK1 w - - 0 9` | `d3h7` | sim |
| Dama vai para casa atacada pelo bispo | `rnbqkbnr/ppp1pppp/3p4/8/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2` | `d1g4` | sim |
| Cavalo toma peão defendido por cavalo | `r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 3` | `f3e5` | sim |
| Bispo para casa atacada pelo peão `a6` | `r1bqkbnr/1ppp1ppp/p1n5/8/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 4` | `f1b5` | sim |
| Réti-Tartakower, `9.Qd8+` (dama por mate) | `rnb1kb1r/pp3ppp/2p5/4q3/4n3/3Q4/PPPB1PPP/2KR1BNR w kq - 0 9` | `d3d8` | sim |
| Troca de peão `exd5` | `rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2` | `e4d5` | não |
| Troca de damas | `3qk3/8/8/8/8/8/8/3QK3 w - - 0 1` | `d1d8` | não |
| Peça que só o cravado poderia capturar | `4k3/4n3/8/8/8/8/2B1R3/4K3 w - - 0 1` | `c2f5` | não |
| Dama que já estava pendurada antes | `rnbqkbnr/pppp1ppp/8/4p3/3QP3/8/PPP2PPP/RNB1KBNR w KQkq - 0 3` | `b1c3` | não |
| Promoção | `8/4P3/8/8/8/2k5/8/K7 w - - 0 1` | `e7e8q` | não |
| Desenvolver cavalo | `rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1` | `g1f3` | não |
| Torre por cavalo e peão (saldo −1) | `r1bq1rk1/ppp2ppp/2n2n2/3pp3/2B5/2N2N2/PPPP1PPP/R1BQR1K1 w - - 0 7` | `e1e5` | não |
| Gambito do rei, peão por peão (`f4 exf4`) | `rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2` | `f2f4` | não |

Conferência com o motor (linha principal depois do lance, profundidade 12, gravada no teste; saldo = material de quem jogou menos o de antes do lance, depois do lance e de cada meio-lance da linha):

| Caso | FEN antes | Lance | Linha do motor | Saldo | Resultado |
|---|---|---|---|---|---|
| Réti, dama por mate | `rnb1kb1r/pp3ppp/2p5/4q3/4n3/3Q4/PPPB1PPP/2KR1BNR w kq - 0 9` | `d3d8` | `e8d8 d2g5 d8e8 d1d8` (mate em 2) | 0, −9, −9, −9, −9 | **sacrifício** (termina em mate). Classe: `great` (o 2º lance vale 59,8 %, margem 40), **não** `brilliant`: a posição já estava decidida (chance antes 100) |
| Presente grego | `r1bq1rk1/pppnbppp/4pn2/3p4/2PP4/2NBPN2/PP3PPP/R1BQ1RK1 w - - 0 9` | `d3h7` | `g8h7 f3g5 h7g8 d1c2 d5c4 e3e4` | +1, −2, −2, −2, −2, −3, −3 | **sacrifício**, mas a classe sai `blunder` (perde 32,5 pontos: o motor não aprova) |
| Armadilha de Legal que dá certo só se o preto errar | `rn1qkbnr/ppp2p1p/3p2p1/4p3/2B1P1b1/2N2N2/PPPP1PPP/R1BQK2R w KQkq - 0 5` | `f3e5` | `d6e5 d1g4 b8c6 g4f3 d8d7 c4b5` | +1, −2, +1, +1, +1, +1, +1 | **não** (recupera: é combinação) |

Medido em 2.352 lances de 24 partidas: **62 lances (2,6 %) passam na regra estática** e **os 8 que ainda cumpriam os cortes de chance foram todos desfeitos pela conferência com o motor**
(todos recuperavam material em até 6 meios-lances). Sem a conferência, esses 8 teriam virado "brilhante" por engano. O custo da regra estática é ≈ 1 ms por lance.
Nenhum brilhante verdadeiro apareceu nessa amostra (partidas de motor fraco); o teste de `brilliant` usa a tabela numérica abaixo, e a **primeira amostra real** (as 857 partidas) dirá quantos brilhantes existem de fato.

## Dados novos (migração `0007`)

| Tabela | Coluna | Tipo | Significado |
|---|---|---|---|
| `game_analyses` | `analysis_version` | inteiro, **obrigatório**, padrão **1** | `1` = análise rápida (só as classes de erro; é o que existe hoje); `2` = completa (as colunas abaixo preenchidas, sacrifício pela regra antiga; **nunca é gravada por código novo**, só existe em partidas antigas até o recálculo); `3` = completa com o sacrifício medido (`sacrifice_loss` e `sacrifice_depth`) |
| `moves` | `eval_second_cp` | inteiro, nulo | avaliação do **2º melhor lance** da posição antes do lance (o melhor entre todos menos o melhor), **ponto de vista das brancas** (como `eval_before_cp`) |
| `moves` | `eval_second_mate` | inteiro, nulo | idem, em mate (nunca junto com `eval_second_cp`: quem grava garante; **sem `CHECK`** no banco, porque um `CHECK` obriga o SQLite a recriar `moves` e apagaria seus gatilhos) |
| `moves` | `sacrifice_value` | inteiro, nulo | material entregue (0 se não foi sacrifício) na versão 2; `NULL` na versão 1 |

- `eval_second_*` só é preenchida quando o jogador **jogou o melhor lance** e a posição tem ao menos dois lances legais; nos outros lances fica `NULL` (não é preciso).
- `down_revision = "0006"`. A migração só acrescenta colunas (com `server_default` 1 em `analysis_version`), não escreve linhas novas e não toca em nada existente.
  A migração é só `ADD COLUMN` (nunca recria `moves` nem `game_analyses`: índices e gatilhos ficam). O downgrade é `DROP COLUMN` (SQLite 3.35 ou mais novo, também sem recriar). Teste: banco da `0006` com dados e gatilhos simulados em `moves` e `game_analyses` (as linhas ficam intactas, na versão 1, e os gatilhos sobrevivem ao upgrade e ao downgrade).
- **Fica de fora de propósito:** `puzzle_version` e `analyzed_at` (completar não refaz puzzles), `position_evals` (a análise não o usa), qualquer tabela nova.
- `python -m app.reclassificar` continua igual (recalcula `phase` e `win_chance_loss` das avaliações gravadas e ignora as colunas novas).

### Migração `0014` (medida do sacrifício, sem mudança visível)

| Tabela | Coluna | Tipo | Significado |
|---|---|---|---|
| `moves` | `sacrifice_loss` | decimal, nulo | perda de chance de vitória do lance medida na busca multipv dedicada ao sacrifício; `NULL` = ainda não medido ou fora das linhas |
| `moves` | `sacrifice_depth` | inteiro, nulo | profundidade que essa busca alcançou; `NULL` = não medido |

- `down_revision = "0013"`. Só `ADD COLUMN` (nunca recria `moves`); o downgrade é `DROP COLUMN`. Nenhuma análise preenche as colunas nesta etapa, nenhuma rota as devolve e `CLASSES_CODE_VERSION` não muda.
- No motor, `evaluate_lines_at(board, count, depth)` faz a busca multipv numa profundidade própria e `LineResult.depth` traz a que a busca alcançou. `moved_piece_sacrifice` (em `services/sacrificio.py`) calcula a entrega da peça movida; ainda não tem chamador.

## Modos de análise e custo

`mode` na análise e na reanálise:

| `mode` | O que faz | `analysis_version` | Custo medido (CPU) |
|---|---|---|---|
| `fast` | a análise de hoje: uma busca por posição, nenhuma classe nova | 1 | 1,00 × |
| `full` | a mesma busca **mais**, em cada posição em que o jogador jogou o melhor lance, uma busca restrita aos outros lances (profundidade igual à da análise), e a conferência de sacrifício dos poucos lances que passam na regra estática | 2 | **1,32 ×** |

Padrão: `full`, ou o que estiver em `ANALYSIS_MODE` (`full` ou `fast`, só em minúsculas, como em `?mode=`; outro valor, inclusive `FULL`, derruba a subida com o nome da variável). `?mode=` de cada chamada vale mais que o `.env`.

**Medido** (Stockfish 16, profundidade 12, `Threads 1`, `Hash 64`, 24 partidas sintéticas de 65 a 160 lances = 2.352 posições, jogadas pelo próprio Stockfish com `UCI_Elo` de 1320 a 1900;
máquina de 4 núcleos com `loadavg` 7 a 9 de outros programas, por isso o tempo de parede é ≈ 1,4 × o de CPU; **a razão entre os métodos é o que vale**; os três motores trabalharam alternados posição a posição, para a carga pesar igual):

| Método | CPU total | CPU por posição | Parede por posição | Razão |
|---|---|---|---|---|
| Uma linha (hoje) | 177,8 s | 0,076 s | 0,105 s | 1,00 × |
| **MultiPV 2** em todas as posições (previsão do spec: 1,3 a 1,6 ×) | 366,0 s | 0,156 s | 0,206 s | **2,06 ×** (parede 1,95 ×) |
| Uma linha + **busca restrita** onde jogou o melhor (proposta) | 235,3 s | 0,100 s | 0,139 s | **1,32 ×** (parede 1,31 ×) |

- A busca restrita roda em **849 das 2.352 posições (36 %)** e custa ≈ 0,097 s de parede cada (≈ 0,025 s de CPU por posição da partida, em média).
- **A previsão do spec (1,3 a 1,6 ×) não se confirmou para MultiPV 2: foi 2,06 ×.** A busca restrita entrega o que a classe precisa (o valor do 2º melhor lance) por ⅔ do custo.
- **A 2ª linha do MultiPV 2 não era pior que a da busca restrita nesta profundidade** (margem média 5,1 e 5,2 pontos; em 124 posições com margem ≥ 10 pelo MultiPV 2, 119 também tinham pela busca restrita). A escolha é por custo e por não mexer
  na linha principal, não por precisão. Conferência em profundidade 18 das 12 maiores margens: 11 se mantiveram (36 a 78 pontos) e **1 desmoronou** (de 50,6 para 8,5; um final de torre e peões): a classe `great` tem risco de falso positivo pequeno
  e conhecido, porque a margem é de profundidade 12 (como todas as avaliações da análise).
- **Estimativa para as 857 partidas** (não há como medir no banco real sem tocá-lo; use o número de lances médio **real** das suas partidas, ≈ 70 a 100):

| Trabalho | CPU por posição | 857 partidas × 80 lances | Com `ANALYSIS_WORKERS=2`, núcleos livres | Com a máquina carregada (× 1,4) |
|---|---|---|---|---|
| **Completar** as partidas já analisadas | 0,025 s (só a busca restrita e a conferência) | ≈ 28 min de CPU | ≈ **14 min** | ≈ 20 min |
| Analisar de novo no modo `full` (não é o que o botão faz) | 0,100 s | ≈ 114 min de CPU | ≈ 57 min | ≈ 80 min |
| Analisar as mesmas no modo `fast` (referência de hoje) | 0,076 s | ≈ 87 min de CPU | ≈ 43 min | ≈ 61 min |

Como a fila de análise e a de puzzles rodam com `nice 10`, o computador continua usável e o motor interativo (barra de avaliação) não espera.

## Completar as partidas já analisadas

O botão **"Reanalisar com a classificação completa"** do front chama `POST /api/analysis/complete` (todas) ou `POST /api/games/{id}/analysis?mode=full` (uma). **Com o mesmo motor da análise original, não se refaz a análise** (com outro, ver o último item da lista):

- Candidatas: partidas `done` com `analysis_version` **1** (completar) ou **2** (recalcular o sacrifício, abaixo), da mais recente para a mais antiga (mesma ordem da fila). Cada partida é gravada **em uma transação**: as colunas novas, `analysis_version = 3`; **nada mais é escrito**.
- O trabalho por partida: lê as avaliações **já gravadas**; para os lances em que o jogador jogou o melhor lance (`uci == best_uci`), uma busca restrita aos outros lances na profundidade `ANALYSIS_DEPTH`;
  a regra estática de sacrifício em todos os lances e, nos candidatos, a medida a `SACRIFICE_DEPTH`.
- **Partida na versão 2 (recálculo do sacrifício):** reescreve `sacrifice_value` em **todos** os lances pela regra estática da peça movida (sem motor), mede só os candidatos (`sacrifice_loss` e `sacrifice_depth`, uma busca multipv 4 a `SACRIFICE_DEPTH` com o hash limpo) e sobe para a versão 3, com a contagem de classes e a chave regravadas **na mesma transação**. **Não toca** em `eval_second_*`, avaliações, melhor lance, `win_chance_loss`, puzzles nem precisão. **Ignora `engine_version`**: trocar de motor não refaz análise das partidas já completas. Partida sem candidato sobe sem abrir motor. Parada, queda do motor ou análise nova no meio deixam a partida na versão 2 (a queda conta em `games_failed`).
- **Retomável:** parar (`POST /api/analysis/stop`), fechar o app ou cair não perde nada; a próxima chamada pega as que ainda estão na versão 1 ou 2. Partida interrompida no meio é descartada, como na análise.
- **Sem apagar nada até concluir** (e nem depois): as colunas antigas nunca são reescritas. **Falha** (motor caiu, PGN ilegível): conta em `games_failed`, **a partida continua como estava** (versão 1, análise `done`; ao contrário da análise nova, não vira `failed`) e entra de novo na próxima chamada.
- Se a partida for **analisada de novo** enquanto o motor trabalha nela (`POST /api/games/{id}/analysis` com `failed`), o resultado do complemento é descartado (compara `analyzed_at`, como a geração de puzzles).
- A mesma fila e o mesmo `ANALYSIS_WORKERS` da análise: **só uma execução por vez** (`409 analysis_in_progress`). `params.kind` diz o que está rodando (`new` ou `complete`).
- **Com o mesmo motor, não mexe em puzzles, estatísticas, árvore nem dicas**: os números que eles usam não mudam. O `outdated` das dicas só muda se a regra do resumo usar algo novo (não usa).
- **Motor de outra versão:** o complemento só vale se `engine.version` gravado na análise for o do motor aberto agora, para não misturar
  avaliações de dois motores sob o nome de um. Se a versão mudou (por exemplo, do Stockfish 16 para o 19), a partida entra na mesma fila como
  **análise nova completa**: é refeita inteira, `engine.version` do detalhe passa a ser o do motor que a analisou e os puzzles dela são gerados
  de novo (como em `POST /api/games/{id}/analysis` com `mode=full`); `params.kind` continua `complete` e a partida conta em `progress` como as outras.
  Se o motor novo falhar nessa partida ou o PGN estiver ilegível, a análise antiga **fica como estava** (nada é apagado).

## Precisão da partida

Nota de 0 a 100 **por jogador** (`game.accuracy.user` e `game.accuracy.opponent`), informativa, **não** é classe. Na etapa 9 só vinha em `GET /api/games/{id}`: calculá-la por consulta lê todos os lances de cada partida da página e deixava a lista até 2,8× mais lenta com `limit=100`. **Desde a etapa 10.1 a lista também traz `accuracy`**, mas lida de colunas guardadas em `game_analyses`, não calculada na consulta (fim do documento); o detalhe continua calculando na hora.

```
precisão do lance = 103,1668 · exp(−0,04354 · perda) − 3,1669      limitada a [0, 100]
precisão do jogador = média simples dos lances dele, uma casa decimal
```

- `perda` é `win_chance_loss` **de quem fez o lance** (ponto de vista dele; mate já tratado na etapa 2: capivarada de mate = perda 100, precisão 0).
- É a fórmula pública do Lichess ([lichess.org/page/accuracy](https://www.lichess.org/page/accuracy), 103,1668·e^(−0,04354·Δ) − 3,1669; o spec arredonda para 103,17, 0,0435 e 3,17; a diferença é de até 0,1 ponto). A média do Lichess para a partida é ponderada; esta versão é **simples** (spec).
- Lance com perda 0 (inclui o melhor lance) vale 100; o jogador sem lances (partida de 1 lance, por exemplo) tem `null`.
- Vale para **qualquer** análise `done` (versão 1 ou 2): só depende da perda. Partida não analisada: `accuracy: null`.
- No **detalhe**, calculada na consulta, em Python, sobre os `moves` da partida (etapa 9: sem coluna nova). Na **lista**, guardada por partida em `game_analyses.accuracy_user`/`accuracy_opponent` (etapa 10.1, migração `0009`).

## Rotas: o que muda

Tudo **acrescenta**; nenhum campo existente muda de nome, tipo ou significado.

### `GET /api/games` e `GET /api/games/{id}`: o item `game`

No **detalhe**, `game` traz também `"accuracy": { "user": 78.4, "opponent": 71.9 }`; a lista só passa a ter o campo na etapa 10.1 (fim do documento).

```json
{
  "id": 481, "analysis_status": "done",
  "errors": { "inaccuracies": 3, "mistakes": 1, "blunders": 2 },
  "analysis_version": 2,
  "reanalysis": null
}
```

| Campo novo | Significado |
|---|---|
| `analysis_version` | `1`, `2` ou `3` (ver acima); `null` se a partida não está `done` |
| `reanalysis` | `null`, `"queued"` ou `"analyzing"`: a partida **já `done`** está na fila de complemento (ou em um motor). Enquanto isso `analysis_status` continua `done` e os lances continuam com as avaliações atuais |
| `accuracy` | `{ "user", "opponent" }` (cada um número ou `null`); `null` se a análise não é `done`. No **detalhe** (`GET /api/games/{id}`) vem desde a etapa 9, calculado na hora. A **lista** (`GET /api/games`) não tinha este campo na etapa 9; ganhou na etapa 10.1 (valor guardado, o mesmo número) |

`analysis_status` **só** vira `queued`/`analyzing` por análise nova, como hoje.

### `GET /api/games/{id}`: acréscimos

```json
{
  "game": { "...": "como acima" },
  "engine": { "version": "Stockfish 16", "depth": 12 },
  "thresholds": { "inaccuracy": 5, "mistake": 10, "blunder": 20 },
  "class_rules": {
    "order": ["brilliant", "great", "best", "excellent", "good", "inaccuracy", "missed_opportunity", "mistake", "blunder"],
    "excellent_loss": 2.0,
    "great_margin": 10.0,
    "brilliant_band": 5.0,
    "brilliant_min_sacrifice": 2,
    "brilliant_min_after": 50.0,
    "missed_opponent_loss": 10.0,
    "missed_min_chance": 50.0,
    "brilliant_min_legal": 2,
    "brilliant_max_before": 90.0,
    "brilliant_max_loss": 3.0,
    "sacrifice_depth": 18
  },
  "review": {
    "available": true,
    "counts": {
      "user":     { "brilliant": 0, "great": 3, "best": 14, "excellent": 8, "good": 6, "inaccuracy": 3, "missed_opportunity": 1, "mistake": 1, "blunder": 1 },
      "opponent": { "brilliant": 0, "great": 1, "best": 12, "excellent": 9, "good": 8, "inaccuracy": 4, "missed_opportunity": 0, "mistake": 2, "blunder": 0 }
    },
    "book": { "user": 4, "opponent": 4 },
    "counts_off_book": {
      "user":     { "brilliant": 0, "great": 3, "best": 10, "excellent": 8, "good": 6, "inaccuracy": 3, "missed_opportunity": 1, "mistake": 1, "blunder": 1 },
      "opponent": { "brilliant": 0, "great": 1, "best": 8, "excellent": 9, "good": 8, "inaccuracy": 4, "missed_opportunity": 0, "mistake": 2, "blunder": 0 }
    }
  },
  "moves": [
    {
      "ply": 27,
      "by_user": true,
      "san": "gxf3",
      "classification": null,
      "move_class": "great",
      "is_sacrifice": false,
      "sacrifice_value": 0,
      "sacrifice_loss": null,
      "sacrifice_depth": null,
      "eval_second": { "cp": -310, "mate": null },
      "second_margin": 41.3,
      "only_move": true,
      "forced": false
    },
    {
      "ply": 28,
      "by_user": false,
      "san": "Nf6",
      "classification": "mistake",
      "move_class": "missed_opportunity",
      "is_sacrifice": false,
      "sacrifice_value": 0,
      "sacrifice_loss": null,
      "sacrifice_depth": null,
      "eval_second": null,
      "second_margin": null,
      "only_move": null,
      "forced": false
    }
  ]
}
```

(O exemplo mostra só os campos novos e `classification`; os lances trazem também todos os campos da etapa 3.)

| Campo | Significado |
|---|---|
| `class_rules` | os cortes **de agora** (do `.env`) e `order`, a ordem das legendas do melhor para o pior. O front não fixa número nem ordem. `thresholds` continua com as três chaves de sempre |
| `review.available` | `true` quando `analysis_version` é 2 ou mais. Falso: `counts` é `null` e todos os `move_class` são `null` (o front usa `classification`, como hoje) |
| `review.counts` | lances de cada lado por `move_class`, **sempre com as nove chaves** (zero quando não há); a soma de cada lado é o número de lances dele |
| `move_class` | uma das nove classes; `null` sem análise `done` **ou** com a versão 1 |
| `is_sacrifice` | verdadeiro quando `sacrifice_value ≥ class_rules.brilliant_min_sacrifice` **e** o lance não era forçado (`class_rules.brilliant_min_legal`), não é lance de rei, a chance antes era de até `class_rules.brilliant_max_before` **e** a perda medida (`sacrifice_loss`) é menor que `class_rules.brilliant_max_loss`: material entregue **que o motor ainda aprova**. Uma peça deixada de graça num lance que perde chance de vitória **não** é sacrifício. `null` na versão 1 e **também** quando o valor chega ao piso e o lance não foi medido (`sacrifice_depth` nulo ou menor que `class_rules.sacrifice_depth`) |
| `sacrifice_value` | **material entregue na peça movida**, em valor de peças (0 quando a regra não achou entrega; o material que volta na linha do motor **não** zera mais), **sem olhar se o lance foi bom**; `null` na versão 1. Para a frase "um sacrifício", use `is_sacrifice`, não este campo |
| `sacrifice_loss` | perda de chance de vitória do lance **medida na busca multipv 4 dedicada ao sacrifício** (uma casa); `null` quando o lance não foi candidato, ficou fora das 4 linhas ou a partida ainda não foi medida. No lance `brilliant`, `win_chance_loss` devolve este valor e `classification` é `null` |
| `sacrifice_depth` | profundidade que essa busca alcançou; `null` quando não houve medida |
| `eval_second` | `{ cp, mate }` do 2º melhor lance, pontos de vista das **brancas**; `null` quando o jogador não jogou o melhor lance, o lance era forçado ou a versão é 1 |
| `second_margin` | quanto o 2º melhor lance perde para o melhor, em pontos de chance **de quem jogou** (nunca negativo, uma casa); `null` quando `eval_second` é `null` |
| `only_move` | `second_margin ≥ class_rules.great_margin` (verdadeiro/falso); `null` quando não há `second_margin`. **Pode ser verdadeiro sem ser `great`** (recaptura, captura de dama ou torre) |
| `forced` | `boolean`, **aditivo**: `true` quando o lance era a **única jogada legal** da posição (`legal_moves == 1`, inclusive xeque com uma só resposta); `false` com 2 ou mais jogadas, em partida na versão 1 ou **não analisada** e em qualquer lance sem análise. **Não é uma classe**: o lance mantém o `move_class` de sempre (em geral `best`), `class_rules.order`, `ClassCounts`, `class_counts`, a chave de regras, a precisão e a classificação antiga não mudam, e a lista de partidas não traz o campo. O front pode mostrar "Forçado" no lugar de "Melhor" só no cartão do lance. Promoção com as quatro peças possíveis não é única jogada. O id `tricky` (Traiçoeiro) fica **reservado** como classe futura, ainda não classificada e não implementada: nenhum lance recebe esse `move_class` hoje |

Compatibilidade: `classification`, `errors`, `win_chance_*`, `best`, `eval_*` e `thresholds` são exatamente os de hoje. Partida não analisada: `review: { "available": false, "counts": null }`,
`move_class`, `is_sacrifice`, `sacrifice_value`, `eval_second`, `second_margin` e `only_move` nulos, `accuracy` (no detalhe e, desde a etapa 10.1, também na lista) e `analysis_version` nulos.

### `GET /api/games/{id}`: livro, frases, efeitos e resumo

```json
{
  "review": {
    "available": true,
    "counts": { "user": { "...": 0 }, "opponent": { "...": 0 } },
    "book": { "user": 4, "opponent": 4 },
    "counts_off_book": { "user": { "...": 0 }, "opponent": { "...": 0 } }
  },
  "moves": [
    {
      "ply": 27,
      "in_book": false,
      "comment": "Esse lance permite Nxe5, que captura a dama em e5.",
      "effects": [ { "kind": "capture", "from": "c6", "to": "e5" } ],
      "badge": { "kind": "fork", "square": "e5", "fallback": "best" }
    }
  ],
  "insights": {
    "headline": "Você jogou abaixo da sua média: precisão 62,4, média 76,4. O ponto mais fraco foi o final.",
    "highlights": [
      { "ply": 23, "san": "Nxf7", "uci": "e5f7", "fen_before": "...", "kind": "fork" }
    ],
    "phase_grades": {
      "user": { "opening": "best", "tactics": "good", "strategy": "excellent", "endgame": null },
      "opponent": { "opening": "excellent", "tactics": "mistake", "strategy": "good", "endgame": null }
    },
    "standing": {
      "games": 212,
      "items": {
        "accuracy": { "better_than": 82 },
        "opening": { "better_than": 64 },
        "middlegame": { "better_than": 71 },
        "endgame": { "better_than": null },
        "blunders": { "better_than": 55 }
      }
    }
  }
}
```

**Lance de livro.** `in_book` é verdadeiro quando o meio-lance está dentro do trecho da partida que segue a base de
teoria, a partida já está indexada e o lance perdeu menos de 10 pontos de chance. Sem análise, vale sem o corte de
perda. `review.book` conta os lances de livro de cada lado (sempre presente). `review.counts_off_book` são as nove
classes **sem** os lances de livro, para a tabela da revisão; `counts` não muda. `counts_off_book` é `null` quando
`review.available` é falso.

**Frase (`comment`).** Só em lance com `classification` (imprecisão, erro, chance perdida ou capivarada), dos dois
lados; `null` nos demais. Vale a primeira regra: o melhor lance dava mate (imediato ou forçado); o melhor lance
capturava uma peça (cavalo, bispo, torre ou dama; peão não conta); a melhor resposta do adversário captura uma
dessas peças (diz qual e a casa); senão, "O melhor lance era X.". Sem melhor lance gravado, `null`.

**Efeitos (`effects`).** Desenho da melhor resposta ao lance com erro: `capture` (captura, inclusive de peão),
`mate` (a resposta dá xeque-mate) e `fork` (a peça da resposta passa a atacar dois alvos; não vem junto de `mate`).
`from` e `to` são as casas da resposta. Lista vazia nos demais lances.

**Selo do lance (`badge`).** O ícone final do lance **jogado**, já escolhido pelo servidor; o front não refaz a regra.
`null` quando não há o que mostrar (sem classe, fora do livro e sem mate). Não confundir com `effects`, que é o que o
adversário ganha **depois** de um erro e desenha a seta.

| Campo | Significado |
|---|---|
| `kind` | `brilliant`, `great`, `best`, `excellent`, `good`, `inaccuracy`, `missed_opportunity`, `mistake`, `blunder` (as nove classes), `book` ou um especial: `mate`, `fork`, `skewer`, `pin`, `hanging`, `queen_sacrifice`, `rook_seventh` (17 valores) |
| `square` | casa de destino do lance (`uci[2:4]`): no roque, a casa final do rei; na promoção, a casa da promoção; no en passant, a casa do peão que captura |
| `fallback` | o selo a desenhar quando o front não tem ícone para `kind`: `book` se o lance é de livro, senão a classe (`move_class`), senão `null`. É `null` quando `kind` já é uma classe ou `book` (o próprio `kind` é o selo final). Valores: as nove classes ou `book` (10) |

Prioridade, aplicada no servidor: (1) especial; (2) `book` (`in_book`); (3) a classe; (4) `null`. Regras do especial:

- `mate`: o lance dá xeque-mate. Vale sempre, também em partida sem análise e em lance ruim.
- `fork`: a peça movida ataca dois alvos **e** não perde material se capturada (cada captura legal no destino é
  trocada até o fim sem ganho para o adversário; atacante cravado não conta). Só em lance de classe `brilliant`,
  `great`, `best`, `excellent` ou `good`: nunca em `inaccuracy`, `missed_opportunity`, `mistake` ou `blunder`, e
  nunca sem `move_class` (partida sem análise ou de versão 1: só `mate` e `book`).
- Nos lances que estão em `insights.highlights`, `kind` é o `kind` do destaque (inclusive `skewer`, `pin`, `hanging`,
  `queen_sacrifice` e `rook_seventh`) e `square` é o destino do lance, para a lista "Desta partida" e o tabuleiro
  dizerem o mesmo. Fora da lista só `mate` e `fork` têm regra própria, então o tabuleiro pode ter ícone em lance que
  a lista não traz (a lista tem teto de 8 e pula captura óbvia), o `mate` da lista é o forçado e o de fora é o
  xeque-mate dado, e o `hanging` da lista inclui salvar a própria peça.
- O front só tem arquivo de ícone para `mate` e `fork`: nos demais especiais desenha o ícone de `fallback`.

**`insights`** é `null` quando `review.available` é falso.

- `headline`: a precisão do usuário na partida contra a média dele (todas as partidas analisadas, inclusive esta):
  diferença de até 5 pontos para mais ou para menos é "se manteve". Depois, a fase de pior perda média, que é
  omitida quando a pior já é `best`.
- `highlights`: até 8 lances do usuário iguais ao melhor do motor, com perda menor que 2 e que não sejam captura
  óbvia (recaptura, ou captura de dama ou torre). `kind` é o tema tático do lance (`mate`, `fork`, `skewer`, `pin`,
  `hanging`). `mate` só quando o lance dá mate ou começa um mate forçado: defender uma ameaça de mate não é destaque
  (o lance ainda entra se tiver outro tema). Sem tema, `queen_sacrifice` (material entregue a partir de 9) ou `rook_seventh` (torre que chega à
  7ª fileira); sem nenhum deles, o lance não entra. Lances seguidos do mesmo mate forçado contam uma vez.
- `phase_grades`: a perda média dos lances de cada lado em cada grupo, virada em classe: menos de 1 `best`, menos de
  2 `excellent`, menos de 5 `good`, menos de 10 `inaccuracy`, menos de 20 `mistake`, senão `blunder`; grupo sem lance,
  `null`. `opening` e `endgame` são as fases do lance; no meio-jogo, `tactics` quando o melhor lance era captura ou
  xeque e `strategy` no resto.
- `standing` ("onde você está"): compara esta partida só com as **outras partidas analisadas do próprio usuário**
  que têm a precisão calculada; `games` é quantas são. `better_than` é a porcentagem (inteiro) delas que foi pior
  que esta naquela medida, com empate valendo metade. `accuracy`: maior é melhor. `opening`, `middlegame`,
  `endgame`: perda média de chance dos lances do usuário na fase, menor é melhor. `blunders`: capivaradas na
  partida, menor é melhor. `null` com menos de 10 partidas comparáveis naquela medida, ou quando esta partida não
  tem lance na fase.

### `POST /api/analysis` (acréscimo)

Nova query opcional **`mode`**: `full` ou `fast` (padrão `ANALYSIS_MODE`). `params` (na resposta e em `GET /api/analysis`) ganha `mode` e `kind`:

```json
"params": { "limit": 100, "time_class": "rapid", "retry_failed": false, "mode": "full", "kind": "new" }
```

`mode` inválido: `422 invalid_parameter`.

### `POST /api/analysis/complete` (novo)

Completa a classificação das partidas `done` na versão 1 e recalcula o sacrifício das da versão 2. Também mede, nas partidas da versão 3, o lance de **mate forçado único** que ainda não foi medido (a partida continua na versão 3 e só esse lance vai ao motor). Responde na hora, `202`, com o formato de `GET /api/analysis` e `params.kind: "complete"`, `params.mode: "full"`.

| Query (opcional) | Valores | Padrão |
|---|---|---|
| `limit` | máximo de partidas, de 1 a 10000 | `100` |
| `time_class` | `bullet`, `blitz`, `rapid`, `daily` | todos |

O front do botão manda `limit=10000`. Sem partidas nas versões 1 ou 2: `202` já com `state: "completed"` e `games_total: 0` (como a análise sem pendências).
**Só com a mesma versão do motor (partidas na versão 1; a versão 2 ignora o motor):** o complemento grava as buscas extras do motor que está aberto agora, então só vale para a
partida cuja análise guardada (`engine.version` de `GET /api/games/{id}`) é dessa mesma versão. Uma partida rápida feita por
outra versão (por exemplo, depois de trocar o Stockfish 16 pelo 19) entra na mesma fila como **análise nova completa**: é
refeita inteira, passa a mostrar a versão do motor novo, e os puzzles dela são gerados de novo. O contrato (`202`, `params.kind`,
`progress`) não muda. O app **não reanalisa em massa** ao trocar de motor: partidas já `done` ficam como estão, cada uma com o
nome do motor que a analisou, e o cache de avaliações guarda a versão na chave (o motor novo nunca lê linha do antigo).
**Erros:** `409 user_not_configured`, `409 analysis_in_progress` (inclui `stopping`), `422 invalid_parameter`, `503 engine_not_found`.

### `GET /api/analysis` (acréscimo)

| Campo novo | Significado |
|---|---|
| `pending_review` | partidas `done` na versão 1 (as que o botão completaria). Em `fast` o número não cai por si |
| `pending_sacrifice` | partidas `done` na versão 2 (as que o botão recalcularia o sacrifício) **mais** as da versão 3 com um lance de mate forçado único ainda sem a medida a `SACRIFICE_DEPTH` (o botão mede só esse lance: os já medidos não são medidos de novo e a partida continua na versão 3). Independente de `pending_review`: uma partida está em um ou no outro, nunca nos dois |
| `params.mode`, `params.kind` | como acima; `null` quando `idle` |

`pending_games` continua igual (partidas **sem** análise). O andamento do botão é `progress` (`games_done`, `games_failed`, `games_total`); a estimativa de tempo
o front calcula de `started_at` e `progress` depois das primeiras partidas.

### `POST /api/games/{id}/analysis` (acréscimo)

Query opcional **`mode`** (`full`/`fast`). A tabela da etapa 3 muda só nesta linha:

| Situação | O que acontece | HTTP |
|---|---|---|
| já `done` com `analysis_version` 1 e **`mode=full` explícito** | **completa** essa partida (entra na frente da fila, como as outras): `reanalysis` vira `queued`/`analyzing`, `analysis_status` continua `done` | 202 |
| já `done` e sem `mode`, ou já na versão 2 | nada (não há reanálise) | 200 |

As demais linhas (fila parada, rodando, `failed`, `stopping`) não mudam; uma partida **sem** análise usa `mode` (ou `ANALYSIS_MODE`). Resposta: `analysis_status` é `queued`, `analyzing` ou `done` e o resto como hoje;
acompanhar por `GET /api/games/{id}` (`reanalysis`).

### O que **não** muda

`/api/stats/*`, `/api/openings/*`, `/api/puzzles/*`, `/api/training/*`, `/api/tips/*` e `/api/engine/*`: formato e regras iguais (nenhuma delas lê as classes novas).

## O que o front do Bloco F precisa

| Para (plano visual) | Já existe | Vem desta etapa |
|---|---|---|
| M01 barra de avaliação por lance | `eval_after` (`cp`/`mate`), `win_chance_after`, `user_win_chance_after`; posição inicial 0 ou 50 | nada |
| M02/M03 ícone e selo de classe, tira de lances | `classification` (só erros) | `move_class` + `class_rules.order`; sem `review.available`, cair em `classification` |
| Contagem de cada classe por jogador (revisão) | `game.errors` (só do usuário) | `review.counts.user` e `.opponent` |
| Precisão da partida (detalhe discreto) | — | `game.accuracy` |
| Cartão do lance: classe, perda, melhor lance, "Ver o melhor lance" (seta) | `win_chance_loss`, `best`, `phase` | `second_margin`, `only_move`, `is_sacrifice` (frases como "o único lance bom" e "um sacrifício") |
| "Jogar variante aqui" | `GET /api/engine/eval` (etapa 8) | análise profunda e variantes são da etapa 11 |
| "Revisar a última partida" (Painel, lista) | `GET /api/games?analyzed=true&limit=1` | — |
| "Reanalisar com a classificação completa" | — | `POST /api/analysis/complete` + `GET /api/analysis` (`pending_review`, `params.kind`, `progress`), e por partida `POST /api/games/{id}/analysis?mode=full` + `game.reanalysis` |
| Gráfico com ícones de classe | `user_win_chance_after` | `move_class` |

Fora desta etapa (planejados na 16): relógio por lance (B05), comparação com o histórico (B06), táticas no tabuleiro (B07, B08).

## Testes e aceite

| Critério (spec) | Como |
|---|---|
| Posição de teste classifica com a classe esperada, inclusive brilhante e excelente | **Tabela de casos numéricos** da função pura `classify_move` (perda, chances, `best?`, 2º lance, `is_sacrifice`, lance e recaptura, perda do adversário) → classe. Um caso por linha da tabela de classes e por exceção: capivarada depois de erro do adversário continua capivarada; `missed_opportunity` com chance antes 49 (não) e 50 (sim); `brilliant` com chance antes 4,9, 5,0, 90,0 e 90,1 e depois 49 e 50, um só lance legal e lance de rei; `great` com margem 9,9 e 10, recaptura, captura de dama, lance único; `best` com perda 0; `excellent` 1,9 e 2,0; `good` 4,9; cada borda dos cortes |
| Sacrifício | As 14 posições da tabela acima (regra estática), a entrega só da peça movida em posições à mão (a conferência com a linha do motor foi retirada na etapa 5) e, com o Stockfish real (teste marcado como de motor real), o Réti `d3d8`: `sacrifice_value` ≥ 2. Uma posição **brilhante** de motor real vem da primeira amostra das 857 partidas (ver "Dúvidas") |
| Mudar um corte no `.env` muda as classes sem reanálise | Mesma partida gravada, duas `Settings` com `CLASS_GREAT_MARGIN` 10 e 50: `GET /api/games/{id}` muda `move_class` e `review.counts`; o banco não é tocado |
| Compatibilidade | Teste de contrato: a resposta nova contém **todos** os campos antigos com os mesmos valores, para partida da versão 1, da 2 e sem análise |
| Completar | Motor falso: só as colunas novas mudam (`eval_*`, `best_*`, `win_chance_loss`, `analyzed_at`, `puzzle_version` iguais antes e depois); a partida continua `done` e `reanalysis` passa por `queued` e `analyzing`; parar e retomar; falha de motor deixa a versão 1 e a análise `done`; partida analisada de novo no meio descarta o resultado; `409` com execução em andamento; sem pendência o `202` já `completed` |
| Precisão | Fórmula contra valores calculados à mão (perda 0 → 100; 2 → 91,4; 5 → 79,8; 10 → 63,6; 20 → 40,0; 50 → 8,5; 100 → 0); ponto de vista das pretas; partida de 1 lance; mate |
| Modos | `fast` não faz busca restrita nem escreve colunas novas (motor falso conta as chamadas); `full` faz uma busca restrita por lance em que se jogou o melhor, e nenhuma em lance forçado; `mode` inválido `422` |
| Migração | `0007` sobre banco da `0006` com dados e gatilhos simulados, e downgrade |
| Custo | `backend/scripts/medir_classificacao.py` (entra na implementação) refaz a medição acima numa amostra e imprime a tabela; a Sonda repete em amostra **real** |
| Mutação | Nos testes novos: cortes trocados, recaptura aceita, `missed_opportunity` depois de capivarada (ordem trocada), mínimo de chance 45 ou `>` no lugar de `>=` nos cortes 5, 10 e 50, conferência do motor desligada, assimetria de cravada, `analyzed_at` ignorado, versão gravada sem as colunas |

## Fora do escopo desta etapa

Relógio, comparação com o histórico e táticas no tabuleiro (etapa 16); "Explicar este lance" com LLM (17); jogar variante e análise profunda (11); classes nas estatísticas, na árvore e nas dicas;
`position_evals` na análise; a tela de revisão em si (Bloco F, front).

## Dúvidas para o dono e riscos

**Decisões que peço para confirmar** (todas respondidas e aprovadas pelo dono, com o ajuste da dúvida 7):

1. `mode=full` como **padrão** (1,32 × o custo de hoje) ou `fast`? Recomendo `full`.
2. **Completar** (com o mesmo motor, não refaz nada, ⅓ do custo, números antigos intactos) em vez de **reanalisar** de verdade (refaz tudo; mudaria ≈ 8 % das classes de erro e os puzzles). Recomendo completar.
3. **Busca restrita** no lugar de MultiPV 2 (1,32 × contra 2,06 ×) e **não gravar `is_only_move`** (gravar o valor do 2º lance). Desvio do spec.
4. **`great` sem recaptura e sem captura de dama ou torre** (35 % + 21 % dos "excelentes" do spec eram jogadas óbvias). Desvio do spec.
5. **`brilliant` exige chance depois ≥ 50**, além de "não decidida" e "não termina perdida" (conservador: um sacrifício que deixa a posição pior que igual não é brilhante).
6. **`missed_opportunity`**: substitui imprecisão, erro e, desde a CL-1b, também a capivarada; exige que o adversário tenha perdido ≥ 10 e que você estivesse com ≥ 50 antes do lance. Decisão do Orquestrador: incluir.
7. **Respondida pelo dono (substituída):** o piso do `brilliant` passou de 3 para 2 (`CLASS_BRILLIANT_MIN_SACRIFICE`) e o sacrifício passou a ser medido na mesma busca (etapa 5 do plano do sacrifício).

**Riscos:**

- **Falso `great`** por avaliação de profundidade 12 (1 em 12 nas maiores margens desmoronou na profundidade 18). Aceito; mitigação futura: confirmar só os `great` candidatos em profundidade 16 a 18 (custo pequeno: 3 % dos lances).
- **Sem brilhante real na amostra:** só dá para calibrar `brilliant` (e `CLASS_BRILLIANT_*`) com as partidas do usuário. **Peço autorização** para rodar a medição e a contagem de classes numa **cópia somente leitura** do banco real (857 partidas), sem tocar em `backend/data`.
- **Tempo:** completar 857 partidas leva ≈ 14 a 20 min (estimativa; amostra sintética, máquina carregada). Medir de novo com partidas reais.
- **Estado da partida durante o complemento** (`reanalysis`) exige que a fila de análise conte "complemento" à parte de "análise nova" (hoje o estado da fila vale mais que o do banco). É o ponto mais delicado da implementação; coberto por teste.
- **A análise `fast` nunca cai sozinha em `pending_review`:** o botão fica disponível enquanto houver partida na versão 1, de propósito.

## Resultado da implementação

Medido com o Stockfish 16 (profundidade 12, `Threads 1`) sobre uma **cópia somente leitura** do banco real (857 partidas, 44.626 lances; a cópia foi apagada ao terminar). A máquina estava com `loadavg` 4 a 15 de outros programas.

| Medida | Resultado |
|---|---|
| Completar as 857 partidas (`POST /api/analysis/complete`, 2 workers) | **1.428 s (≈ 24 min)**, 857 concluídas, 0 falhas, com carga alta |
| Custo por trabalho (20 partidas, 1.132 lances, `scripts/medir_classificacao.py`) | `fast` 1,00 ×, **`full` 1,37 × (CPU) e 1,41 × (parede)**, **completar 0,47 × (CPU)**, ≈ 0,029 s de CPU por lance |
| Estimativa do complemento sem carga | ≈ 23 min de CPU: ≈ 12 min com 2 workers e núcleos livres |
| Lances com 2ª linha gravada | 14.626 de 15.222 em que o jogador jogou o melhor lance (o resto: lance forçado ou fim de partida) |
| Lances com `sacrifice_value` ≥ 2 | 639 de 44.626 (1,4 %); 0 (não sacrifício) nos demais |

Distribuição das classes com os cortes padrão (todos os lances de cada lado; as partidas são as do dono, de nível amador, por isso os erros pesam):

| Classe | Usuário | Adversário |
|---|---|---|
| `brilliant` | 4 (0,02 %) | 7 (0,03 %) |
| `great` | 752 (3,4 %) | 866 (3,9 %) |
| `best` | 6.805 (30,5 %) | 6.789 (30,4 %) |
| `excellent` | 5.172 (23,2 %) | 4.773 (21,4 %) |
| `good` | 3.469 (15,6 %) | 3.465 (15,5 %) |
| `inaccuracy` | 2.300 (10,3 %) | 2.578 (11,6 %) |
| `missed_opportunity` | 644 (2,9 %) | 649 (2,9 %) |
| `mistake` | 1.435 (6,4 %) | 1.567 (7,0 %) |
| `blunder` | 1.734 (7,8 %) | 1.617 (7,3 %) |

Sensibilidade (mesmas partidas, sem reanalisar): `CLASS_GREAT_MARGIN` 7 dá 4,9 % de `great`; 15 dá 2,3 %; `CLASS_BRILLIANT_MIN_SACRIFICE=2` sobe os brilhantes de 4 para 6 (usuário) e de 7 para 11 (adversário). A distribuição não é estranha (`great` ≈ 3 a 4 %, `brilliant` raro), então **os cortes padrão ficaram como estavam**.

Notas de implementação:

- Duas filas de estado: `queue_states()` só tem as partidas de **análise nova**; `completion_states()` tem as que estão sendo **completadas**. É a segunda que alimenta `game.reanalysis`, por isso a partida continua `done` e com os lances durante o complemento.
- `complete_game` grava numa transação só (`analysis_version = 3` condicionado a `analyzed_at` igual ao lido e a versão 1, depois as colunas novas por `(game_id, ply)`, inclusive `sacrifice_loss` e `sacrifice_depth`); `eval_*`, `best_*`, `win_chance_loss`, `analyzed_at` e `puzzle_version` nunca são tocados e a geração de puzzles não é avisada.
- A regra de sacrifício separa a decisão pelos saldos (`recovered_from_trace`, sobre uma lista de inteiros) do rastreio da linha (`material_trace`).
- `scripts/medir_classificacao.py --db <cópia> --games N` refaz a medição de custo (usa `PYTHONPATH=.`).


---

# Etapa 10 — Avaliação na árvore de aberturas, contagem por classe na lista e progresso do repertório

**Status: contrato aprovado pelo dono (decisões em "Decisões", no fim) e corrigido depois da revisão do Crivo (fase 1b). Nada foi implementado.** Só acrescenta: campos novos em três rotas existentes (mais `classes` no detalhe), **uma** rota nova
(`GET /api/openings/position/evals`), cinco variáveis do `.env` (`OPENINGS_EVAL_*`) e a migração `0008`. Nenhum campo, rota ou regra das etapas 1 a 9 muda.

## Ideia em uma frase

A árvore passa a mostrar o que o **motor** acha de cada posição e de cada lance (barra de avaliação, melhores lances, selo "melhor do motor" / "perde X pontos"),
sempre do ponto de vista de quem você joga; e a lista de partidas e o ranking de aberturas deixam de contradizer a revisão (nove classes por partida; repertório por partida e miniatura da linha).

## Decisões e por quê

| Decisão | Por quê |
|---|---|
| A posição mostrada leva `eval` **dentro** de `GET /api/openings/position`; o **polling** e a avaliação dos lances filhos vão numa rota nova e leve, `GET /api/openings/position/evals` | Repetir `/position` a cada 500 ms refaria a agregação da árvore (índice de posições inteiro) só para perguntar "o motor já acabou?". A rota nova só relê a `line` e o cache. |
| A nova rota recebe `line` (UCI) e `moves` (UCI dos filhos): **nunca uma FEN** | A FEN é derivada no servidor. Assim nada novo carrega FEN em URL, log ou corpo de pedido (regra da etapa 8, ADR-017), e o `MaskAccessQuery` continua cobrindo tudo. Não precisa de `POST`. |
| Os lances filhos são **preguiçosos**: só avalia os que o front lista em `moves` (no máximo **12** por chamada) | A árvore pode ter dezenas de filhos (teoria nunca jogada incluída); avaliar todos estouraria a fila de 32 e o motor único. |
| Tudo reaproveita o `EngineService.evaluate` e o cache `position_evals` da etapa 8 (mesma chave `epd`, mesma `engine_version`) | Transposição e voltar à mesma posição são grátis. Nada de motor novo, tabela nova ou rota de motor nova. |
| A posição usa `OPENINGS_EVAL_DEPTH` (14) e os filhos `OPENINGS_EVAL_CHILD_DEPTH` (**12**) | Medido pelo Crivo com 1 worker: com os filhos em 14, a tabela inteira leva 6 s (mediana) a 10 s com a fila de análise ocupada. A barra (a posição) continua em 14. |
| Ponto de vista **sempre da cor do usuário naquela árvore** (`color`) | O `EvalBar` do front já recebe `pov`; com `pov = color` a barra, o número e a chance não precisam de conversão nem de adivinhação. |
| `loss` é a perda **de quem faz o lance** em relação ao melhor lance do motor, e **os dois termos vêm sempre do mesmo método de medição** (ver "Selo por lance") | Medido: o valor da linha do pai e a busca própria do filho diferem em mediana 0,55 ponto (p90 1,93; máx 4,41). Misturar os métodos num mesmo `loss` trocaria "melhor do motor" por "perde X" sem o lance ter mudado. |
| Contagem por classe na lista **guardada por partida** (migração `0008`), calculada pelo **mesmo código** da revisão | Calcular na consulta custa o que a precisão custou (2,8×): as classes dependem de recaptura (PGN) e do lance anterior. Guardar o resultado e a chave das regras mantém "mudar um corte vale sem reanalisar" (ADR-004): corte novo = chave diferente = recontagem em segundo plano. |
| Progresso do repertório por família contado por **partida** | `followed`/`deviated` de `/api/repertoire` são por posição: marcas encadeadas contam a mesma partida várias vezes. |

## Convenção de ponto de vista (item 3)

**Regra única desta etapa: tudo que a árvore devolve de avaliação é do ponto de vista da cor do usuário nesta árvore (`color`, o parâmetro obrigatório).** É diferente de `moves` e de
`/api/engine/eval`, que são das brancas (ADR-003); a conversão é feita **no servidor**, uma vez, e cada objeto de avaliação traz `"pov": "<color>"` para ninguém precisar adivinhar.

| Campo | Significado (sempre para o usuário) |
|---|---|
| `cp` | centipeões; **positivo = bom para o usuário**, negativo = bom para o adversário. `null` em mate |
| `mate` | **positivo = o usuário dá mate em N lances**; **negativo = o usuário leva mate em N lances**; `0` só em xeque-mate no tabuleiro (`terminal: "checkmate"`). Exatamente um entre `cp` e `mate` é nulo (em xeque-mate: `cp` nulo e `mate` 0). **De onde se conta N: ver "Contagem do mate"** |
| `win_pct` | chance de vitória do **usuário**, 0 a 100, uma casa, mesma fórmula da etapa 2 (`100 / (1 + exp(−0,00368208 · cp))`); mate vale 100 ou 0, nunca "99,9" |
| `loss` | pontos perdidos **por quem fez aquele lance** (o usuário se `by_user`, o adversário caso contrário), sempre ≥ 0; ver "Selo por lance". Num lance do adversário, `loss` alto é **bom para você** |
| `best_moves[].win_pct` | a chance **do usuário** se aquele lance for jogado (não a de quem joga) |

**Receita da conversão (para quem for implementar).** Nunca chame `win_chance` com `mate = 0`: `win_chance(Evaluation(mate=0), cor)` devolve **sempre 100** (classificador.py), qualquer que seja a cor, então daria 100 ao usuário mateado.

1. **Posição terminal** (a posição avaliada, ou a de depois do lance, não tem lance legal): sem motor, `source: "rules"`.
   - xeque-mate: `mate = 0`, `cp = null`, **`win_pct = 0` se `board.turn == color`** (quem está na vez foi mateado, e é o usuário) **e `100` caso contrário**;
   - afogamento: `cp = 0`, `mate = null`, `win_pct = 50.0`.
2. **Demais posições:** o motor e o cache guardam das brancas. `cp_usuario = cp_brancas` se o usuário joga de brancas, `−cp_brancas` se de pretas; `mate` idem; `win_pct = win_chance(Evaluation(cp_brancas, mate_brancas), color)` (só com `mate ≠ 0`): `win_chance` **espera os valores das brancas** e faz a troca de cor sozinha, então **não** passe o `cp` já convertido para o usuário (a conversão seria feita duas vezes).
   Quem joga **na posição** não muda o sinal: ele depende só de `color`.

**Contagem do mate (uma convenção só).** O Stockfish conta o mate **a partir da posição que ele avaliou**, e uma linha do MultiPV da posição mostrada é uma avaliação **dela**, não do filho. Para o front não ver o mesmo lance com dois números:

| Onde | A partir de | Observação |
|---|---|---|
| `eval.mate` (a posição) | a posição **mostrada** | é o número do Stockfish para ela (a linha 1 de `best_moves`) |
| `best_moves[].mate` e `moves[].eval.mate` | a posição **depois do lance** | em `best_moves` o servidor converte; em `moves` (busca do filho) já vem assim |

Conversão de uma linha do pai (`s` = o mate da linha **do ponto de vista de quem faz o lance**; `s > 0`: quem joga dá mate em `s`; `s < 0`: quem joga leva mate em `|s|`):
`n = s − 1` se `s > 0`, e `n = |s|` se `s < 0` (quem leva mate precisa dos mesmos `|s|` lances do adversário; quem dá mate gastou um). `n = 0` é xeque-mate no tabuleiro (terminal, receita acima).
O sinal para o usuário é positivo quando **quem dá o mate é o usuário**. Exemplo: o usuário joga de brancas e tem mate em 1 na posição mostrada: `eval.mate = 1`, e o lance do mate sai `best_moves[0].mate = 0` com `win_pct 100` e o filho em `moves[]` sai **igual** (terminal). Um lance de mate em 3 da linha 1 sai `mate 2` nos dois lugares.
**Ordem de verificação de um filho:** terminal (`rules`) primeiro, depois `parent_lines`, depois busca do filho: um lance que dá xeque-mate nunca depende da linha do pai.

## Configuração (`.env`)

Todas opcionais; valor inválido derruba a subida com mensagem clara (como `CLASS_*` e `ENGINE_*`). Entram em `.env.example` (comentadas), no `README.md` e em `config.py`.

| Variável | Padrão | Faixa | Para quê |
|---|---|---|---|
| `OPENINGS_EVAL_DEPTH` | 14 | 8 a 22 | profundidade da avaliação da **posição mostrada** (a barra e `best_moves`) |
| `OPENINGS_EVAL_CHILD_DEPTH` | 12 | 8 a 22 | profundidade da avaliação dos **filhos** e do 1º lance medido como referência do `loss` (ver "Selo por lance"); MultiPV 1 |
| `OPENINGS_EVAL_MULTIPV` | 3 | 1 a 5 | linhas da posição mostrada (`best_moves`) |
| `OPENINGS_EVAL_BEST_LOSS` | 0,5 | 0 a 2 | perda máxima, em pontos, para um lance contar como "melhor do motor" (`best: true`) |
| `OPENINGS_EVAL_NOTABLE_LOSS` | 2 | 0,5 a 10 | a partir de quantos pontos de `loss` a tela deve escrever "perde X pontos". Só é devolvido em `eval.rules`; o servidor não esconde nada por causa dele |

O front **não fixa nenhum número**: lê `eval.rules` (`best_loss`, `notable_loss`), como lê `class_rules` na revisão. Os cortes de erro (5, 10, 20) e `CLASS_*` não mudam e não participam daqui.
`ENGINE_INTERACTIVE_WORKERS` continua **1** (decisão do dono); ver "Tempo esperado".

**Mesma chave de busca nas duas rotas.** A chave do trabalho na fila do motor é `(epd, depth, multipv, time_limit)`. `/position` e `/evals` pedem a posição com **os mesmos** `depth`, `multipv` e `time_limit` (`ENGINE_INTERACTIVE_TIME_LIMIT`); do contrário viram **duas** buscas da mesma posição.

## GET /api/openings/position (acréscimo: `eval`)

Query nova, opcional: `eval` = `on` (padrão) ou `off`. Com `off` o campo `eval` **não vem** e o motor não é tocado (para quem não quer a barra). Qualquer outro valor: `422 invalid_parameter`.
Nada mais na rota muda: mesmos parâmetros, mesmos campos, mesmos erros, mesma agregação.

O que a rota faz com o motor: chama `EngineService.evaluate(..., wait=0, priority=normal)`, que **lê o cache e, se a posição não está** (com a profundidade e o MultiPV pedidos), devolve `pending` na hora (a rota **não espera**) e enfileira a busca.
Quem repete a chamada é a rota leve abaixo, não esta (ver "Como o front deve usar").
**Exceção documentada:** a primeira chamada depois da subida do servidor abre e fecha um Stockfish **na thread da rota** só para ler a versão do motor (medido: ~335 ms, máx 351), porque o cache é por `engine_version` e `peek` não acha nada até a versão ser conhecida.
Por isso a rota usa `evaluate` (que sabe esperar a versão) e **não** `peek`. Uma vez por subida; **não** aquecemos o motor na subida (a etapa 8 decidiu que subir o app não abre Stockfish).

Posição pronta (`color=white`, `line=d2d4,d7d5`; as brancas jogam e o usuário é o das brancas):

```json
{
  "color": "white",
  "fen": "rnbqkbnr/ppp1pppp/8/3p4/3P4/8/PPP1PPPP/RNBQKBNR w KQkq - 0 2",
  "eval": {
    "status": "ready",
    "pov": "white",
    "cp": 22, "mate": null, "win_pct": 52.0,
    "depth": 14, "truncated": false, "source": "cache",
    "terminal": null,
    "best_moves": [
      { "rank": 1, "uci": "c2c4", "san": "c4",  "cp": 22, "mate": null, "win_pct": 52.0, "loss": 0.0, "best": true },
      { "rank": 2, "uci": "g1f3", "san": "Nf3", "cp": 18, "mate": null, "win_pct": 51.7, "loss": 0.4, "best": true },
      { "rank": 3, "uci": "c1f4", "san": "Bf4", "cp": 10, "mate": null, "win_pct": 50.9, "loss": 1.1, "best": false }
    ],
    "rules": { "best_loss": 0.5, "notable_loss": 2.0 }
  }
}
```

(O exemplo mostra só o campo novo; o resto da resposta é o da etapa 4. `loss` de `Nf3`: 52,024 − 51,656 = 0,368 → **0,4**, calculado com as chances sem arredondar; ver "Selo por lance".)

| Campo de `eval` | Tipo | Nulo? | Significado |
|---|---|---|---|
| `status` | `"ready"` \| `"pending"` \| `"unavailable"` | não | ver abaixo |
| `pov` | `"white"` \| `"black"` | não | a cor do usuário (= `color`); de quem são `cp`, `mate`, `win_pct` e os `win_pct` de `best_moves` |
| `cp`, `mate`, `win_pct` | inteiro, inteiro, número | `cp`/`mate` um é nulo (ver convenção); `win_pct` não | a avaliação **da posição mostrada**: a do 1º lance de `best_moves`, com o mate contado **a partir dela**. Em xeque-mate no tabuleiro: `mate: 0` |
| `depth` | inteiro | não | profundidade alcançada (≥ `OPENINGS_EVAL_DEPTH`; menor só se `truncated`). `0` se `terminal` |
| `truncated` | booleano | não | a trava de tempo parou a busca antes da profundidade pedida (a avaliação vale, só é mais rasa) |
| `source` | `"cache"` \| `"engine"` \| `"rules"` | não | de onde veio (`rules`: posição terminal, sem motor) |
| `terminal` | `null` \| `"checkmate"` \| `"stalemate"` | sim | com valor, `best_moves` é `[]`; afogamento: `cp: 0`, `win_pct: 50.0` |
| `best_moves` | lista | não (`[]` possível) | de 1 a `OPENINGS_EVAL_MULTIPV` lances, do melhor para o pior, **só lances distintos** (menos se a posição tem poucos lances legais) |
| `best_moves[].rank` | inteiro ≥ 1 | não | posição no MultiPV |
| `best_moves[].uci`, `.san` | texto | não | o lance (SAN na posição mostrada) |
| `best_moves[].cp`, `.mate`, `.win_pct` | como acima | como acima | avaliação **depois** do lance, para o usuário, com o mate contado **a partir da posição depois do lance** (conversão em "Contagem do mate") |
| `best_moves[].loss` | número ≥ 0, uma casa | não | perda de quem joga na posição em relação ao 1º lance, **pelo método das linhas** (ver "Selo por lance"); o 1º tem `0.0` |
| `best_moves[].best` | booleano | não | `loss ≤ rules.best_loss` (empate com o 1º também é "melhor") |
| `rules` | objeto | não (em `ready` e `pending`) | `{ best_loss, notable_loss }`, ver "Selo por lance" |

**`pending`** (a busca existe mas ainda não terminou; a rota **não espera**):

```json
{
  "status": "pending", "pov": "white",
  "job": { "state": "queued", "queue_position": 2 },
  "retry_after_ms": 500,
  "rules": { "best_loss": 0.5, "notable_loss": 2.0 }
}
```

`job.state`, `job.queue_position` e `retry_after_ms` são os de `/api/engine/eval` (etapa 8). **`job` não traz `waited_ms`** (a rota não espera; a rota leve também não o devolve). Nenhum outro campo de avaliação vem em `pending`.

**`unavailable`** (o motor não pode responder; **a rota continua `200` e a árvore funciona**):

```json
{ "status": "unavailable", "pov": "white", "reason": "engine_not_found",
  "message": "Stockfish não encontrado. A árvore continua funcionando, sem a avaliação do motor." }
```

| `reason` | Quando |
|---|---|
| `engine_not_found` | o Stockfish não abre (o erro fica lembrado por 10 s, como na etapa 8; instalar o Stockfish "pega" sem reiniciar) |
| `engine_failed` | o motor caiu duas vezes seguidas nesta busca, ou a fila de trabalhos sem `ttl` está cheia |

A `message` é fixa por `reason`, em português, sem caminho do Stockfish nem texto de biblioteca. `unavailable` **não** tem `rules`.
Fila do motor cheia com o pedido novo menos importante que os que já esperam **não** é `unavailable`: é `pending` (`queued`), como na etapa 8.

## GET /api/openings/position/evals

Polling da posição e avaliação **preguiçosa** dos lances filhos: o front pede só os que estão visíveis.

| Query | Valores | Padrão |
|---|---|---|
| `color` (obrigatório) | `white`, `black` | — |
| `line` | lances UCI separados por vírgula (a posição de que se fala; como em `/position`) | posição inicial |
| `moves` | lances UCI **desta posição** separados por vírgula, **na ordem em que aparecem na tela** (de cima para baixo); de 0 a 12 (até **80 caracteres**); sem repetição | vazio (só a posição) |
| `wait_ms` | inteiro de 0 a 5000: quanto a chamada pode esperar **a posição** (uma vez, no início); os filhos nunca são esperados | 1000 |

Não há `time_class`, `from` nem `to`: a avaliação do motor não depende das suas partidas. `GET /api/openings/position/evals?color=white&line=d2d4,d7d5&moves=c1f4,a2a3,c2c4`

```json
{
  "color": "white",
  "line": [ { "uci": "d2d4", "san": "d4" }, { "uci": "d7d5", "san": "d5" } ],
  "position": { "status": "ready", "pov": "white", "cp": 22, "mate": null, "win_pct": 52.0, "depth": 14, "truncated": false,
                "source": "cache", "terminal": null,
                "best_moves": [
                  { "rank": 1, "uci": "c2c4", "san": "c4",  "cp": 22, "mate": null, "win_pct": 52.0, "loss": 0.0, "best": true },
                  { "rank": 2, "uci": "g1f3", "san": "Nf3", "cp": 18, "mate": null, "win_pct": 51.7, "loss": 0.4, "best": true },
                  { "rank": 3, "uci": "c1f4", "san": "Bf4", "cp": 10, "mate": null, "win_pct": 50.9, "loss": 1.1, "best": false }
                ],
                "rules": { "best_loss": 0.5, "notable_loss": 2.0 } },
  "moves": [
    { "uci": "c1f4", "san": "Bf4", "by_user": true,
      "eval": { "status": "ready", "pov": "white", "cp": 10, "mate": null, "win_pct": 50.9, "depth": 14, "truncated": false,
                "source": "parent_lines", "terminal": null, "loss": 1.1, "best": false } },
    { "uci": "a2a3", "san": "a3", "by_user": true,
      "eval": { "status": "ready", "pov": "white", "cp": -5, "mate": null, "win_pct": 49.5, "depth": 12, "truncated": false,
                "source": "engine", "terminal": null, "loss": 2.3, "best": false } },
    { "uci": "c2c4", "san": "c4", "by_user": true,
      "eval": { "status": "ready", "pov": "white", "cp": 22, "mate": null, "win_pct": 52.0, "depth": 14, "truncated": false,
                "source": "parent_lines", "terminal": null, "loss": 0.0, "best": true } }
  ],
  "complete": true
}
```

Como os números do exemplo nascem (para o teste e para o leitor):

- `Bf4` e `c4` estão em `position.best_moves`, então **tudo** deles (`cp`, `win_pct`, `depth` 14, `loss`) vem das linhas da posição (`source: "parent_lines"`); `c4`, o 1º lance, tem `loss: 0.0` exato.
- `a3` **não** está em `best_moves`: sua avaliação vem da **busca do filho** a profundidade 12 (`cp −5`, 49,54 → `49.5`, `source: "engine"`). Seu `loss` é medido **só com buscas de filho**, também a profundidade 12:
  o 1º lance (`c4`) tem o filho buscado à parte (aqui, `cp 20`, 51,84) e `loss = 51,84 − 49,54 = 2,30 → 2.3`. Esse `20` **não** é o `22` da linha: é outro método, e por isso nunca se misturam (ver "Selo por lance").
- `moves[].eval.win_pct` de `c4` (52.0, linha do pai) e o 51,8 da referência do `a3` **não** se comparam: cada `loss` usa um método só.

| Campo | Significado |
|---|---|
| `color`, `line` | os pedidos (a `line` com UCI e SAN, como em `/position`) |
| `position` | **o mesmo objeto** que `eval` em `/api/openings/position` (o front troca o estado dele por este a cada resposta) |
| `moves` | um item por lance pedido, **na mesma ordem**: `uci`, `san` (da posição `line`), `by_user` (`true` se o lance é do usuário), `eval` |
| `moves[].eval` | a avaliação da posição **depois do lance**, para o usuário: `status`, `pov`, `cp`, `mate`, `win_pct`, `depth`, `truncated`, `source`, `terminal` (como em `position`), mais `loss` e `best`. O mate é contado a partir da posição depois do lance |
| `moves[].eval.source` | `cache`, `engine`, `rules` (xeque-mate ou afogamento **depois do lance**; verificado primeiro) ou **`parent_lines`**: o lance está entre os `best_moves` da posição, então tudo dele vem das linhas dela, sem busca nova |
| `moves[].eval.depth` | a profundidade do valor exibido: a da busca da posição (`OPENINGS_EVAL_DEPTH` ou a que o cache tinha) em `parent_lines`; **exatamente** `OPENINGS_EVAL_CHILD_DEPTH` nos demais (menor só se `truncated`, e então `loss` é `null`) |
| `moves[].eval.loss` | pontos perdidos **por quem fez o lance**, pelo método do lance (ver "Selo por lance"); **`null` enquanto faltar algum dos dois termos** (a posição, ou a referência do 1º lance), ou se `position` é `unavailable` ou terminal |
| `moves[].eval.best` | `loss ≤ rules.best_loss`, comparando o `loss` **já arredondado** (o que o front vê); `null` quando `loss` é `null` |
| `complete` | `true` quando **nenhum** item (a posição e os lances) está `pending` **e nenhum `loss` espera a referência**: um filho já `ready` (veio do cache) cujo `loss` ainda é `null` só porque a busca do filho do 1º lance não terminou mantém `complete: false`, senão o front pararia de repetir sem nunca receber o `loss` (esclarecimento da implementação) |
| `retry_after_ms` | só quando `complete` é `false` (sempre 500); ausente em `complete: true` |

`eval` de um lance em `pending` traz só `status`, `pov`, `job` e `retry_after_ms`; `job` é `null` quando o filho **ainda não foi enfileirado** (a posição não está pronta e o servidor não sabe se o lance está em `best_moves`). Em `unavailable`, só `status`, `pov`, `reason` e `message` (iguais aos de `position`).
Se a posição está `unavailable`, **todos** os filhos vêm `unavailable` com o mesmo `reason`.

**Como o servidor trata a fila (sem estourar o motor):**

1. Lê `line` e valida `moves` (ver "Erros" e a nota de implementação), depois pede a **posição** (`evaluate`, prioridade `normal`, `OPENINGS_EVAL_DEPTH`, `OPENINGS_EVAL_MULTIPV`) e espera até `wait_ms`. **Só os filhos dependem dela**: eles só são enfileirados quando ela está `ready` (assim não se gasta busca com um lance que já está nas linhas).
2. Para cada filho, na ordem: xeque-mate/afogamento depois do lance (`rules`); senão, se está em `best_moves`, `parent_lines`; senão, uma busca **do filho** (`evaluate`, prioridade `low`, `OPENINGS_EVAL_CHILD_DEPTH`, MultiPV 1, mesmo `time_limit`), cacheável por `epd`.
3. Se algum filho precisa de busca própria, o servidor também pede a busca do **filho do 1º lance** (a referência do `loss`; um trabalho `low` a mais, também no cache e compartilhado com quem abrir aquela posição depois). Se o 1º lance dá xeque-mate, a referência sai de `rules`.
4. **Ordem de enfileiramento, em TODA chamada (inclusive a repetição do polling):** primeiro os filhos que faltam, **de baixo para cima** (do último de `moves` ao primeiro), e **por último a referência do 1º lance**. A fila da etapa 8 atende o pedido **mais recente** entre os de mesma prioridade, e cada repetição renova o "último pedido": repetir de cima para baixo **inverteria** a ordem (medido: 12, 11, …, 1), repetir de baixo para cima a preserva. Resultado: a referência roda primeiro (todo `loss` depende dela), depois a linha de **cima** da tabela, e assim por diante.
5. **Prioridade e expulsão (etapa 8, `_make_room_or_reject`):** um pedido `low` nunca expulsa um de prioridade **maior**; entre pedidos **de mesma prioridade**, com a fila cheia, o pedido novo expulsa o **mais antigo** (um filho rolado para fora da tela, em geral). Um pedido expulso, se repetido, volta à fila **como pedido novo** (o mais recente da sua prioridade, e pode expulsar outro). A fila é de 32; uma chamada põe no máximo 1 (posição) + 12 (filhos) + 1 (referência) = 14.
6. Quem para de repetir a chamada (mudou de posição, fechou a aba) faz os trabalhos expirarem em 10 s sem rodar (etapa 8). Nada precisa ser cancelado.
7. Repetir a chamada com os mesmos `line` e `moves` é idempotente. Mudar `moves` (rolar a tabela) muda só quais filhos entram; os já calculados vêm do cache.

**Tempo esperado (medido; o contrato não promete segundos).** Medido pelo Crivo com o `EngineService` real, **1 worker**, **filhos em profundidade 12** (o padrão), polling de 500 ms como o front, 14 posições, MultiPV 3 na posição e, no pior caso, **12 filhos fora de `best_moves`** (12 buscas mais a referência). Duas rodadas por linha; mediana / p90 / máximo:

| Cenário | Barra (a posição) | Tabela inteira |
|---|---|---|
| máquina ociosa | 1,1 s (máx 2,7 s: a 1ª chamada inclui a sondagem do motor) | **4,1-4,3 s** / 5,2 s / 6,0 s |
| 2 motores de fundo `nice 10` (`ANALYSIS_WORKERS=2`) | 1,6-1,7 s | **5,6-5,9 s** / 6,9-7,0 s / 8,9 s |
| 4 motores de fundo | 2,0 s | **6,7-7,0 s** / 8,0-8,2 s / 9,7 s |
| controle: filhos em profundidade 14, ociosa | 1,1 s | 6,9 s / 7,6 s / 8,6 s |

A profundidade 12 tira ~2,7 s da tabela parada (6,9 s → 4,1 s). Os números são do pior caso: filhos que já estão em `best_moves` ou no cache não custam busca. A barra e a tabela "enchem" aos poucos; o front não deve prometer prazo. Se a tabela com o computador ocupado incomodar, a saída é `ENGINE_INTERACTIVE_WORKERS=2` (sem código), decisão do dono.

**Erros:**

| HTTP | `code` | Quando |
|---|---|---|
| 409 | `user_not_configured` | como nas outras rotas da árvore |
| 422 | `invalid_parameter` | falta `color`; `line` com lance ilegal ou mais de 40 lances; `moves` com mais de 12 itens, repetido (**depois** de padronizar o roque), mal formado ou **ilegal na posição**; `wait_ms` fora da faixa |

Motor ausente ou caído **não** é erro HTTP aqui: cada item vem `unavailable` e a resposta é `200` (`complete: true`). Não há código de erro novo.

**Só a referência falhou (decidido na correção do código):** se a busca do filho do 1º lance (a referência do `loss`) vier `unavailable` mas os filhos tiverem valor (já no cache), eles saem `ready` com `loss: null` e `complete: true`: o `loss` precisa dos dois termos, e esperar mais uma busca que não vem faria o front repetir até desistir. A próxima chamada (outra posição, ou reabrir esta) tenta de novo, porque nada disso fica guardado.

**Nota de implementação (privacidade).** `line` passa por `read_line` (`deps.py`, 40 lances) e **cada lance de `moves` por `parse_move`** (`linha.py`), com o parâmetro `moves` limitado a **80 caracteres** (12 lances de 5 caracteres e 11 vírgulas): ele padroniza o roque (`e1h1` → `e1g1`, e só **depois** disso confere repetição) e **não deixa a FEN na mensagem de erro**. Nunca `board.parse_uci` cru: o `IllegalMoveError` do python-chess traz a FEN na mensagem, que viraria 500 com a FEN no traceback.

## Selo por lance (item 4)

**Regra do método (nunca misturar):** um `loss` sai **inteiro** de um método. Os dois termos (o melhor e o do lance) vêm das **mesmas buscas**.

| O lance… | Termo do lance | Termo do melhor | `source` do lance |
|---|---|---|---|
| está em `position.best_moves` | a linha dele no MultiPV da posição (`OPENINGS_EVAL_DEPTH`) | a linha 1 do **mesmo** MultiPV | `parent_lines` |
| **não** está | a busca do filho dele, a `OPENINGS_EVAL_CHILD_DEPTH` | a busca do **filho do 1º lance**, a `OPENINGS_EVAL_CHILD_DEPTH` | `cache` / `engine` |

- **`loss`** (pontos): `max(0, chance_do_melhor − chance_do_lance)`, com a chance **de quem faz o lance** (`win_pct` se o lance é do usuário, `100 − win_pct` se é do adversário). **As chances entram sem arredondar; só o `loss` é arredondado, em uma casa, no fim** (como `win_chance_loss`, etapa 2). Por isso o `loss` pode diferir em 0,1 da subtração dos `win_pct` exibidos (exemplo: 52,0 − 51,7 = 0,3, mas `loss: 0.4`).
  Exemplo, usuário de brancas, vez das pretas: se o melhor lance das pretas deixa você com 52,0 e outro lance deixa você com 60,9, o lance fraco tem `loss: 8.9` (**para as pretas**), e isso é boa notícia para você.
- **Por quê:** a linha do pai e a busca do filho **não concordam**: medido em 42 lances (14 posições, profundidade 14), a diferença entre os dois valores do mesmo lance tem mediana 0,55 ponto, p90 1,93 e máximo 4,41 (10 de 42 passam de 1 ponto). Com `best_loss` 0,5 e `notable_loss` 2, misturar trocaria "melhor do motor" e "perde X pontos" sem o lance ter mudado. Medindo os dois termos pelo mesmo método, o erro de método sai da conta.
- **Mesma profundidade nos dois termos de uma busca de filho (leitura EXATA do cache).** O cache normal devolve a **maior** profundidade ≥ a pedida; se o filho estivesse no cache em 14 (alguém abriu aquela posição) e a referência em 12, o `loss` misturaria profundidades (medido pelo Crivo em 112 lances: mudaria o selo em 20). Por isso as buscas de **filho** (e a da referência) leem o cache com **profundidade exata** `OPENINGS_EVAL_CHILD_DEPTH` (o cache guarda um conjunto por profundidade, então convivem com os de outras profundidades) e, se faltar, rodam uma busca nova nessa profundidade. O valor exibido do filho é o mesmo usado no `loss`. Busca `truncated` (parou antes da profundidade) **não** serve de termo: `loss: null`. A posição mostrada e `parent_lines` continuam com a leitura normal (um conjunto de linhas vem de uma busca só).
- **Ordem de verificação de um filho (implementação):** (1) xeque-mate ou afogamento depois do lance (`source: rules`, sem motor, sem referência); (2) está em `best_moves` (`parent_lines`); (3) busca do filho. Cada chamada enfileira **de baixo para cima, com a referência por último**, dentro de uma só seção crítica da fila (`EngineService.batch()`), para nenhum worker pegar um pedido antes de todos estarem na fila; assim o 1º lance visível é o 1º a ser servido (a fila serve o pedido mais recente de mesma prioridade primeiro).
- **Consequência (documentada, não é erro):** o `loss` de um lance fora de `best_moves` **não** é comparável, ponto a ponto, ao de um lance de `best_moves` (outro método, outra profundidade); o `loss` de um mesmo lance também pode mudar um pouco se ele entra ou sai de `best_moves` (mudou `OPENINGS_EVAL_MULTIPV`).
- **`best`** (`"melhor do motor"`): `loss ≤ OPENINGS_EVAL_BEST_LOSS` (0,5). Vale para o 1º lance e para empates (no exemplo da etapa 8, `e7e5` e `c7c5` valem 36 cp). **Não** é "é o 1º do MultiPV": dois lances equivalentes são os dois "melhores".
- **Quando escrever "perde X pontos":** `loss ≥ rules.notable_loss` (2,0) e `best` falso. Abaixo disso a tela não escreve nada; o número continua no `title`.
- **Limiar configurável no `.env`**, não fixo no código, como `CLASS_*`; ambos viajam em `rules` e o front não repete número algum.
- **Mesma régua da revisão:** em pontos de chance de vitória, nunca em centipeões. A diferença é que aqui o "melhor" é o do motor nas profundidades acima, não o gravado na análise da partida: os números **podem diferir** um pouco da revisão da mesma posição. Os limiares das classes (5, 10, 20) **não** são aplicados aqui: a árvore não classifica lances, só mede a perda.
- **`loss: null`** enquanto faltar um dos termos (a posição ou a referência pendente), com a posição terminal ou `unavailable`. Nunca se mostra um `loss` provisório de outro método.

## Como o front deve usar (barra e tabela)

1. Ao abrir uma posição: `GET /api/openings/position?color=&line=` (já com `eval`). Se `eval.status` é `ready`, pintar a barra; se `pending`, mostrar a barra em "calculando" (o `EvalBar` já tem o estado).
2. Logo depois (e a cada `retry_after_ms` enquanto `complete` for `false`): `GET /api/openings/position/evals?color=&line=&moves=<os filhos visíveis, de cima para baixo>` e **trocar** o estado da barra e da coluna de avaliação pela resposta. Desistir ao mudar de posição ou após 60 s.
   A **ordem de `moves` é a da tela**: o servidor a usa para que a linha de cima fique pronta primeiro (ver "Como o servidor trata a fila").
3. Rolar a tabela: repetir com os novos visíveis em `moves` (no máximo 12). Quem já foi calculado volta do cache na hora.
4. `unavailable`: esconder a barra e a coluna, mostrar o aviso (`message`); o resto da árvore já funciona.
5. Um filho com `eval` pronto e `loss: null` mostra só a avaliação (sem selo) até o `loss` chegar.

## GET /api/games (acréscimo: `classes`) (item 5)

Cada partida da lista ganha, **aditivo**:

```json
{
  "id": 481, "analysis_status": "done", "analysis_version": 2,
  "errors": { "inaccuracies": 3, "mistakes": 1, "blunders": 2 },
  "classes": {
    "user":     { "brilliant": 0, "great": 3, "best": 14, "excellent": 9, "good": 5, "inaccuracy": 2, "missed_opportunity": 1, "mistake": 0, "blunder": 2 },
    "opponent": { "brilliant": 0, "great": 2, "best": 12, "excellent": 10, "good": 6, "inaccuracy": 3, "missed_opportunity": 0, "mistake": 1, "blunder": 1 }
  }
}
```

Na lista, a resposta ganha também `"classes_index": { "state": "idle", "pending_games": 0 }` (mesma ideia de `index` da etapa 4).
**`classes` também aparece no `game` do detalhe** (`GET /api/games/{id}`), porque o item do detalhe herda o da lista; lá é igual a `review.counts` e **sem `classes_index`**.

| Campo | Tipo | Nulo? | Significado |
|---|---|---|---|
| `classes` | objeto | **sim** | `null` se a partida não é `done`, se `analysis_version` é 1 (sem classes novas), ou **enquanto a contagem desta partida ainda não foi feita** (`classes_index.state: "running"`) |
| `classes.user`, `classes.opponent` | objeto | não | **exatamente** as nove chaves de `class_rules.order`, inteiros ≥ 0; os mesmos números de `review.counts.user` e `review.counts.opponent` do **detalhe** da mesma partida |
| `classes_index.state` | `idle` \| `running` \| `failed` | não | `running`: há partidas `done` na versão 2 cuja contagem está sendo (re)feita **(desde a etapa 10.1, também partidas de qualquer versão sem precisão guardada: ver "Etapa 10.1")**; consultar de novo em alguns segundos. `idle`: a thread terminou (ou nunca foi preciso); **nada mais vai mudar sem nova subida**, então o front não precisa repetir. `failed`: a thread parou por erro (ver o log; é retomada na próxima subida), como `index.state` da etapa 4 |
| `classes_index.pending_games` | inteiro | não | quantas partidas `done` na versão 2 ainda esperam a contagem **(desde a etapa 10.1, a união com as que esperam a precisão: ver "Etapa 10.1")**. **`0` sempre que `idle`**, sem consultar o banco. Em `running` e `failed` vem de **um `COUNT`** sobre `game_analyses` (`status = 'done'`, `analysis_version = 2`, `class_counts_key` nulo ou diferente da atual), sem ler `moves` nem PGN |

**`idle` com partidas sem `classes` (decidido na correção do código):** uma partida cuja contagem **falhou** (erro registrado no log: PGN estragado, por exemplo) fica com `classes: null` e **não é tentada de novo até a próxima subida**; a lista continua dizendo `idle` e `pending_games: 0`. Isto é de propósito: depois que a thread termina, o `COUNT` só poderia achar essas falhas (quem grava uma análise grava a contagem na mesma transação), e custava ~1 ms por chamada, crescendo com o número de partidas, para dar ao front uma espera que nunca termina. O front trata `classes: null` em uma partida `done` versão 2 com `idle` como "sem contagem nova" e mostra os três contadores de erro de sempre.

**Invariantes (viram teste):**

- Para toda partida `done` versão 2 e contada: `classes.user` e `classes.opponent` são **iguais** a `review.counts` do detalhe (mesma função, `build_moves` + `count_classes`; não existe segunda implementação).
- `errors.blunders ≥ classes.user.blunder` e `errors.blunders + errors.inaccuracies + errors.mistakes == classes.user.blunder + classes.user.inaccuracy + classes.user.mistake + classes.user.missed_opportunity` (a oportunidade perdida **substitui** capivarada, erro e imprecisão; **a igualdade vale só quando nenhum Brilhante tem perda guardada ≥ 5**: o Brilhante é decidido pela perda medida e conta em `classes.user.brilliant`, mas `errors` o conta pela perda guardada, então `errors.blunders + errors.inaccuracies + errors.mistakes == classes.user.blunder + classes.user.inaccuracy + classes.user.mistake + classes.user.missed_opportunity + (Brilhantes do usuário com perda guardada ≥ 5)`; `errors` conta pela perda guardada e a classe vem depois da regra de oportunidade perdida, então a lista antiga "contradizia" a revisão e a diferença `errors.blunders − classes.user.blunder` é o número de capivaradas que viraram oportunidade perdida).
- A soma das nove classes de cada lado é o número de lances daquele jogador.

**Como é calculado sem custar o que a precisão custou:**

- Migração `0008`: `game_analyses.class_counts` (texto JSON, nulo) e `game_analyses.class_counts_key` (texto, nulo). A lista já faz `LEFT JOIN game_analyses`; as duas colunas entram na mesma consulta. A lista continua com **3 consultas** (total, página, erros) quando `classes_index` é `idle`, o caso normal; só **durante a recontagem** (`running`) ou depois de uma falha da thread (`failed`) faz uma **4ª**, o `COUNT` de `pending_games`. Nenhuma lê `moves` além do que já lê nem PGN.
- `class_counts_key` é um resumo (hash curto) de `ClassRules` + `THRESHOLDS` + a versão do código das classes (`CLASSES_CODE_VERSION`, hoje **6**: a 4 trazia o Brilhante medido, a 5 a resposta ao Brilhante contada pela perda medida e a 6 o mate forçado único acima do teto de chance). Banco contado na versão anterior é recontado sozinho na subida, sem motor.

**Regra de gravação (uma só, para todos os caminhos que escrevem `game_analyses`):**

| Quem grava | `class_counts` e `class_counts_key` |
|---|---|
| análise **completa** (versão 2: `mode=full`) | a contagem e a chave atual, **na mesma transação** dos lances |
| complemento (`POST /api/analysis/complete`: versão 1 → 2) | a contagem e a chave atual, na mesma transação (já condicionada a `analyzed_at` e versão 1) |
| análise **rápida** (versão 1) e partida `failed` | **`NULL` explícito nas duas colunas**. Reanálise "zera" é exatamente isto: o `_save` põe `NULL`. Não basta omitir: `session.merge(GameAnalysis(...))` **mantém** o valor antigo de uma coluna não informada (provado com `puzzle_version`), e a lista ficaria com a contagem da análise anterior |
| `python -m app.reclassificar` | **`NULL` na chave** (`class_counts_key`) das partidas dos lotes que reescreve, na mesma transação de cada lote (ver abaixo) |
| a thread de recontagem | a contagem e a chave atual, **condicionada** a `analyzed_at` e `analysis_version` iguais aos lidos **e** a `class_counts_key` nula ou diferente da atual (nunca sobrescreve o que uma análise acabou de gravar com a chave certa; `analyzed_at` tem resolução de segundos e os testes congelam o relógio) |

- **`reclassificar`:** `app/reclassificar.py` reescreve `moves.win_chance_loss` e a fase **sem** tocar em `game_analyses`; sem ajuste, a lista continuaria com as classes antigas e divergiria do detalhe para sempre. Por isso, **na mesma transação de cada lote**, ele zera `class_counts_key` das partidas cujos lances reescreveu. É um comando offline: rode com o app parado; **na próxima subida** a recontagem em segundo plano refaz as contagens (a lista mostra `classes: null` e `classes_index.running` até lá). Teste: rodar o reclassificar com uma fórmula diferente, ver a lista voltar `null`, recontar e conferir de novo a igualdade com o detalhe.
- Mudou um `CLASS_*` no `.env` (ou o código das classes): a chave guardada deixa de bater, e uma **thread em segundo plano**, a mesma ideia do preenchimento do índice de posições, recalcula as partidas em lotes (lê PGN e lances de cada uma uma vez). Enquanto não terminou, essas partidas vêm com `classes: null` e o front mostra os três contadores de erro de sempre.
- A migração só **acrescenta duas colunas** (`ADD COLUMN`, nunca `batch_alter_table`: recriar `game_analyses` apagaria os gatilhos) e não escreve linhas; a primeira subida depois dela dispara o preenchimento das partidas já analisadas **na versão 2**. A recontagem grava **um lote de 25 partidas por transação** (um `fsync` por lote, não por partida; cada `UPDATE` continua condicionado a `analyzed_at`, versão e chave, e uma partida que falha na conta não para as outras). Medido numa cópia (por `backup` do SQLite) do banco do dono, 857 partidas, **em HDD**: **21,5 s** (3 de 3 rodadas), contra **77 s** com um commit por partida; só a conta, sem gravar, leva ~15 s. Sem `fsync` (`synchronous=OFF`, como num SSD ou na memória) o commit por partida mediu 16,4 s: o custo era o disco girando, não a conta.
- **Dados reais do dono:** as 857 partidas dele já estão `done` na **versão 2** (conferido numa cópia só de leitura); a primeira subida depois da migração recalcula todas em ~21,5 s (HDD) e a lista mostra `classes: null` e `classes_index.running` até lá. Partida de versão 1 (análise rápida) continua `null` até o complemento (`POST /api/analysis/complete`); não é defeito.

**Meta de custo e como medir:** `GET /api/games?limit=100` com **mediana ≤ 1,10 ×** a da `main` (mesma máquina, mesmo banco sintético, execuções alternadas) e, em termos absolutos, **≤ 5 ms a mais**.
`backend/scripts/medir_lista_partidas.py` (entra na fase de código): banco temporário em `tmp_path` ou `/tmp` (nunca `backend/data`) com 200 partidas `done` versão 2 de ~80 lances; 30 chamadas de `limit=100` em cada versão (a `main` num worktree, a branch no outro, ordem alternada, 3 de aquecimento descartadas), imprime mediana e p95 e a razão.
O mesmo script roda um **controle** (a contagem calculada na consulta, o caminho que **não** vamos usar) e precisa dar bem mais que 2 ×: se não der, o script não está medindo o que importa.

## GET /api/openings/ranking (acréscimo: `fen` e `repertoire`) (item 6)

Cada família ganha, **aditivo**:

```json
{
  "family": "London System", "eco": "D00", "games": 84, "wins": 45, "draws": 6, "losses": 33, "score": 0.5714,
  "line": [ { "uci": "d2d4", "san": "d4" }, { "uci": "d7d5", "san": "d5" }, { "uci": "c1f4", "san": "Bf4" } ],
  "fen": "rnbqkbnr/ppp1pppp/8/3p4/3P1B2/8/PPP1PPPP/RN1QKBNR b KQkq - 1 2",
  "repertoire": { "marked_positions": 3, "followed": 41, "deviated": 17, "not_reached": 26 }
}
```

| Campo | Tipo | Nulo? | Significado |
|---|---|---|---|
| `fen` | texto | não | a posição **depois de `line`** (a linha principal), a mesma FEN que `/api/openings/position?line=<line>` devolveria, para a miniatura. Calculada no servidor ao refazer a `line` (já feito hoje). Vai no **corpo**, nunca em URL nem log |
| `repertoire` | objeto | **sim** | `null` se o usuário **não marcou nenhum lance** na cor `color`; o front não escreve nada sobre repertório nesse caso |
| `repertoire.marked_positions` | inteiro | não | quantas posições marcadas **foram alcançadas** por partidas desta família (com o usuário na vez) |
| `repertoire.followed` | inteiro | não | partidas da família que passaram por ao menos uma posição marcada, com o usuário na vez, e **em todas jogaram o lance marcado** |
| `repertoire.deviated` | inteiro | não | partidas da família que **desviaram** ao menos uma vez (a regra do primeiro desvio, etapa 4: a partida conta **uma vez**, não por marca) |
| `repertoire.not_reached` | inteiro | não | partidas da família que **nunca** passaram por uma posição marcada com o usuário na vez (inclui a partida que terminou na posição marcada) |

- **Por partida, não por posição:** `followed + deviated + not_reached == games`, sempre. Marcas encadeadas (a marca da 5ª jogada e a da 9ª) contam **uma** partida, uma vez.
- "Linha inteira": vale qualquer posição marcada nos **primeiros 40 meios-lances** da partida (limite do índice), dentro ou depois da linha da família. Uma partida que seguiu as 3 marcas e desviou na 4ª é `deviated`.
- **Aviso ao front (não é a contagem de hoje):** `marked_positions` conta as marcas **alcançadas pelas partidas da família** (em qualquer ponto dos 40 primeiros meios-lances), não "N lances marcados nesta linha ou a partir dela", que é o que a tela de ranking mostra hoje (calculado no front a partir de `GET /api/repertoire`). Os dois números podem diferir; o front escolhe qual mostrar.
- Respeita os mesmos filtros do ranking (`time_class`, `from`, `to`) e a mesma regra de partidas (só as já indexadas, sem `Desconhecida`).
- **Consistência com a rota de desvios:** a soma de `deviated` das famílias retornadas é **≤** `total` de `GET /api/repertoire/deviations` com os mesmos filtros (igual quando o índice está completo, o `limit` não corta famílias e não há `Desconhecida`). Teste.
- Custo: **+1 consulta sempre** ("há marcas nesta cor?") e **+2 quando há** (por partida, e as posições marcadas distintas; marcas ⨝ posições ⨝ partidas, a mesma junção de `/api/repertoire/deviations`). Medido pelo Crivo com 50 marcas em 857 partidas: +22 ms. Meta: ≤ 100 ms a mais com 3.000 partidas e 50 marcas (a medir com o mesmo script de medição).

## Compatibilidade (item 8)

| O que muda | O front antigo… |
|---|---|
| `GET /api/openings/position` ganha `eval` (e o parâmetro opcional `eval`) | ignora o campo. **Efeito colateral:** a rota agora consulta o cache e **enfileira uma busca** quando falta (o único chamador hoje é a tela do estudo: ~1 s de CPU por posição aberta, em processo separado da fila de análise); quem não quer isso manda `eval=off` |
| `GET /api/openings/position/evals` | rota nova: nunca é chamada |
| `GET /api/games` ganha `classes` (por partida) e `classes_index`; `GET /api/games/{id}` ganha `classes` no `game` (sem `classes_index`) | ignoram; `errors` não muda |
| `GET /api/openings/ranking` ganha `fen` e `repertoire` | ignoram |
| `GET /api/repertoire` | **não muda**: `followed`/`deviated` continuam por posição (o contrato da etapa 4); o progresso por partida é o do ranking |
| `python -m app.reclassificar` | passa a zerar `class_counts_key` (as classes da lista são recontadas na próxima subida); a saída do comando não muda. Desde a etapa 10.1 zera também `accuracy_key` |
| Migração `0008` | só `ADD COLUMN` em `game_analyses`; downgrade com `DROP COLUMN`; nenhuma linha reescrita; os gatilhos sobrevivem (teste, como na `0007`) |
| `.env` | cinco variáveis opcionais (`OPENINGS_EVAL_*`); sem elas, os padrões acima |
| Nenhuma rota, campo, tipo ou regra existente muda de nome ou significado | |

**Rotas novas e o teste de contrato:** `GET /api/openings/position/evals` está documentada e **ainda não existe**; ela está em `NAO_IMPLEMENTADAS` em `tests/test_contrato_rotas.py`
(como a `analysis/deep` na etapa 9) e sai de lá no commit que a implementar.

## Erros desta etapa

Nenhum código novo. `422 invalid_parameter` e `409 user_not_configured` como nas rotas da etapa 4; a falta do motor é **dado** (`eval.status: "unavailable"`), não erro HTTP.

## Privacidade

- Nenhuma FEN em URL, log ou corpo de **pedido**: a rota nova só recebe `line` e `moves` (UCI), lidos por `read_line` e `parse_move` (que não põem a FEN em mensagem de erro). A FEN aparece **só em corpo de resposta** (`/position` já a devolve; `ranking` ganha `fen`), nunca em log.
- O log de uma avaliação continua o da etapa 8 (profundidade, MultiPV, origem, duração); nada novo registra `line`, `moves`, FEN ou o resultado.
- Nenhuma conexão de rede nova; `position_evals` continua fora do resumo das dicas e do que vai ao LLM. A contagem por classe é número agregado, sem FEN nem lance.

## Banco (migração `0008`)

| Tabela | Coluna | Tipo | Significado |
|---|---|---|---|
| `game_analyses` | `class_counts` | texto (JSON), nulo | `{"user": {…nove…}, "opponent": {…nove…}}` da partida; `NULL`: não calculada |
| `game_analyses` | `class_counts_key` | texto (até 40), nulo | resumo das regras com que foi calculada; nulo ou diferente da chave atual = recontar |

`down_revision = "0007"`. **Aviso de numeração (decidido):** a branch `optimizer` (parada, não mergeada) também vai precisar de `0008`/`0009`; **quem integrar depois renumera** (a ordem do merge decide). Nada em `position_evals`, `moves`, `repertoire_moves` ou `game_positions`.
Sem tabela nova para a avaliação: ela reaproveita `position_evals` (etapa 8), cujo teto e poda continuam valendo.

## Testes e aceite (para a fase de código)

| Critério | Como |
|---|---|
| `eval` da posição: `ready` do cache, `pending` sem esperar o motor, `unavailable` sem Stockfish com a rota em `200` | motor falso; `eval=off` não toca o motor (contador de buscas); posição terminal (mate e afogamento) sem motor; a 1ª chamada depois da subida (sondagem da versão) responde sem erro |
| Ponto de vista | tabela de casos: usuário de brancas e de pretas, vez do usuário e do adversário, mate a favor e contra; `cp`, `mate` e `win_pct` trocam de sinal só com `color`; mutação: inverter a conversão derruba o teste |
| **Xeque-mate no tabuleiro (M2)** | `win_pct = 0` quando `board.turn == color` e `100` no caso contrário, **nas duas cores**; mutação: usar `win_chance(mate=0)` (que dá sempre 100) derruba o teste |
| **Contagem do mate (B2)** | mate em 1 e mate em 3, a favor e contra o usuário, com motor falso: `eval.mate = s` (contado da posição mostrada); `best_moves[k].mate` e `moves[].eval.mate` do mesmo lance **iguais entre si** e iguais a `n` (a partir da posição depois do lance: `n = s − 1` se quem joga dá mate, `|s|` se leva); o lance que dá o mate sai `mate 0` terminal (`rules`) tanto em `best_moves` quanto em `moves` |
| **Profundidade exata (R1)** | com o filho já no cache em profundidade 14 (MultiPV 3) e a referência só em 12: o `loss` usa os dois em 12 (o filho é buscado de novo em 12, `source: "engine"`, e o cache guarda os dois conjuntos); mutação: aceitar profundidades diferentes (leitura `≥`) derruba o teste. Busca `truncated` num dos termos: `loss: null` |
| **`loss` sem misturar métodos (A1)** | motor falso com valores **diferentes** para o mesmo lance na linha do pai e na busca do filho. (a) Lance em `best_moves`: mudar só a busca do filho **não altera** o `loss`; mudar só a linha altera. (b) Lance fora de `best_moves`: mudar só as linhas do pai **não altera** o `loss`; mudar a busca do filho do 1º lance altera. Mutação: calcular um dos termos pelo outro método derruba (a) e (b) |
| `loss` e `best` | lance do adversário (loss é dele), empate com o 1º é `best`, `loss` nunca negativo, arredondado só no fim (caso 52,024 − 51,656 → `0.4`); `loss: null` sem a posição pronta ou com a referência pendente; limiares do `.env` mudam o `best` sem reanalisar |
| **Exemplo da documentação** | um teste monta a resposta do exemplo de `/evals` com o motor falso e espera exatamente o JSON dele (as três linhas em `best_moves`, `c4` e `Bf4` em `parent_lines`, `a3` por busca do filho) |
| **Fila e ordem (M3, B3)** | 12 filhos + posição, 1 worker: a posição antes; a referência do 1º lance antes dos filhos; a linha de cima antes das de baixo. **Duas chamadas seguidas** (polling) com os mesmos `moves` continuam com a linha de cima pronta primeiro (mutação: enfileirar de cima para baixo inverte e derruba). `low` não expulsa trabalho de prioridade **maior**; com a fila cheia de `low`, o `low` novo expulsa o **mais antigo**; mudar `moves` não refaz o que está no cache; 13 filhos dão `422` |
| Mesma chave (N5) | `/position` e `/evals` da mesma posição geram **uma** busca (contador do motor falso): mesmos `depth`, `multipv` e `time_limit` |
| Privacidade e validação (B7) | nenhum `caplog` com FEN, `line` ou `moves`; `moves` com lance ilegal dá `422` **sem FEN** na mensagem e no log; `e1h1` e `e1g1` na mesma lista contam como repetidos; a rota nova não aceita `fen` (parâmetro desconhecido é ignorado, nunca lido) |
| Lista | as invariantes de `classes` contra o detalhe em uma partida com cada uma das nove classes; corte do `.env` muda a chave, a recontagem roda e a lista passa de `null` para o número novo; `classes_index` (em `running`, `pending_games` bate com o `COUNT`; em `idle`, `0` sem consulta; a lista faz 3 consultas parada e 4 durante a recontagem); partida versão 1 e não analisada vêm `null`; `classes` também no `game` do detalhe |
| **Gravação (B5, N4)** | reanálise rápida (v1) e `failed` deixam as duas colunas `NULL` mesmo com contagem anterior (mutação: omitir as colunas no `_save` derruba); complemento grava a contagem; a recontagem não sobrescreve o que uma análise acabou de gravar com a chave atual (relógio congelado) |
| **`reclassificar` (A2)** | com contagens guardadas, rodar `reclassificar` com `win_chance_loss` diferente: `class_counts_key` fica `NULL`, a lista volta `null`, a recontagem refaz e a igualdade com o detalhe vale de novo (mutação: `reclassificar` sem zerar a chave derruba) |
| Custo da lista | `scripts/medir_lista_partidas.py` com a meta acima, relatada com números; o controle precisa dar mais que 2 × |
| **Tempo da árvore (M4)** | `scripts/medir_arvore.py` (fase de código): Stockfish real, 1 worker, 14 posições, ocioso e com 2 e 4 motores de fundo `nice 10`, filhos em profundidade 12 e (controle) 14; mediana e máximo da barra e da tabela completa, no relatório |
| Ranking | `followed + deviated + not_reached == games`; marcas encadeadas contam a partida uma vez; `repertoire: null` sem marcas; soma de `deviated` ≤ `total` da rota de desvios; `fen` igual à de `/position` para a mesma `line` |
| Migração | `0008` sobre banco da `0007` com dados e gatilhos simulados, e downgrade |
| Contrato | `tests/test_contrato_rotas.py` verde |

## Pendências do Bloco F que dependem do back-end (item 7; só listadas)

| Pendência (de `frontend/DESIGN-NOTAS.md`) | Situação |
|---|---|
| Avaliação do motor na tabela "Lances jogados" (coluna reservada) e barra na árvore | **coberto** por `eval` e `/position/evals` |
| Lista de partidas sem as nove classes | **coberto** por `classes` |
| Ranking: progresso do repertório por família e FEN da linha principal | **coberto** por `repertoire` e `fen` |
| `accuracy` na **lista** (até a etapa 10 só no detalhe e "ainda não é exibida") | **ficou fora da etapa 10 (decisão do dono)**; se um dia entrar, a coluna e a chave mudam juntas. **Entrou na etapa 10.1** (pedido do dono em 2026-12-12), com coluna e chave próprias |
| Minutos **medidos** do "Plano de hoje" (hoje estimados no front: 1 min por puzzle a rever, 2 por novo, 5 por partida) | **adiado para a etapa 18 (decisão do dono)**: `puzzle_attempts` não guarda duração; exigiria coluna nova e o front mandar o tempo |
| Linha do ranking é "a mais frequente do usuário", não a "linha ECO da teoria" | só informativo: o contrato diz isso desde a etapa 4 |
| `/jogar` contra o bot (rotas `bot` propostas em `DESIGN-NOTAS.md`) | **etapa 12**, fora desta |

Nada mais do Bloco F depende do back-end: o resto (ícones, esqueletos, selos no tabuleiro, matriz do Treino, FEN no tabuleiro livre, menu) é só do front.

## Decisões

**Respondidas pelo dono (2026-12-11):**

| # | Pergunta | Decisão |
|---|---|---|
| 1 | `eval` em `/position` ligado por padrão? | **Sim** (`eval=on`); `eval=off` existe |
| 2 | Profundidade 14 e MultiPV 3 | **Sim** para a posição; os filhos em 12 (ver M4 abaixo) |
| 3 | Limiares `best_loss` 0,5 e `notable_loss` 2 | **Sim**, no `.env` |
| 4 | Contagem por classe guardada (`0008`, `ADD COLUMN` puro, mesma função da revisão) | **Sim** |
| 5 | `accuracy` na lista | **Não** na etapa 10 (revista na etapa 10.1: passou a entrar) |
| 6 | Minutos medidos no Plano de hoje | **Adiar** (etapa 18) |
| 7 | Rota nova `/position/evals` | **Sim** |
| 8 | Um worker interativo | **Manter 1**; medir com Stockfish real na fase de código |
| 9 | Numeração da migração com a `optimizer` | **Quem integrar depois renumera** |
| 10 | Teto de 12 filhos por chamada | **Sim** |

**Decididas pelo Orquestrador na revisão do contrato:** o `loss` usa sempre o mesmo método nos dois termos (seção "Selo por lance"); os filhos vão a profundidade 12 por padrão (`OPENINGS_EVAL_CHILD_DEPTH`) e a posição segue em 14; `ENGINE_INTERACTIVE_WORKERS` continua 1.

**Resolvidas no texto pelo Fornalha (confirmar na fase de código):** `reclassificar` zera `class_counts_key` e a recontagem acontece na próxima subida; uma convenção só de contagem de mate (a partir da posição depois do lance); o motor **não** é aquecido na subida (a 1ª chamada paga ~335 ms, documentado; aquecer exigiria mudar a decisão da etapa 8); `pending_games` vem de um `COUNT` (4ª consulta da lista, só em `running` e `failed`; `idle` diz `0` sem consultar).

**Em aberto:** nenhuma decisão de escopo. Fica para medir na fase de código: o tempo da tabela com filhos a profundidade 12 e se um segundo worker interativo será necessário (decisão do dono, sem código).


---

# Etapa 10.1 — Precisão da partida na lista de partidas

**Situação:** contrato revisado pelo Crivo (veredito: pode implementar com ajustes, já incorporados); código e testes na branch `feat/etapa-10-1`.

## Ideia em uma frase

Cada item de `GET /api/games` ganha `accuracy` (`{ "user", "opponent" }`), o **mesmo número** que o detalhe da partida já mostra; o valor é calculado uma vez, guardado em `game_analyses` e a lista só lê dois números, como a etapa 10 fez com as classes.

## Decisões e por quê

| # | Decisão | Por quê |
|---|---|---|
| 1 | Guardar `accuracy_user`, `accuracy_opponent` e `accuracy_key` em `game_analyses` (migração `0009`) | Calcular por consulta custou 2,8× na lista (etapa 9: "a lista não paga a conta"): a precisão lê todos os `moves` da partida. Guardar custa a leitura de duas colunas na linha que o `LEFT JOIN` já traz |
| 2 | Chave **própria** (`accuracy_key`), separada de `class_counts_key` | A precisão vale para toda partida `done`, também a de versão 1; as classes só existem na versão 2. Uma chave só deixaria as partidas v1 "pendentes para sempre" (as classes delas são `NULL` de propósito). E mudar um `CLASS_*` do `.env` **não** deve recalcular a precisão: ela não depende desses cortes |
| 3 | A partida de **versão 1 (`done`) também tem `accuracy`** na lista | O detalhe de hoje já devolve `accuracy` numérico para a versão 1: a precisão só precisa de `moves.win_chance_loss`, que a análise rápida grava (coluna `NOT NULL`). Dizer `null` na lista para a v1 quebraria "lista idêntica ao detalhe". O `null` por "sem dados" fica só para a partida cuja precisão **ainda não foi guardada** (caso 3 abaixo) |
| 4 | **Reusar** a thread da recontagem de classes (mesma thread, mesmo lote de 25, mesmo `classes_index`) | Os dois trabalhos leem os `moves` da mesma partida; a precisão sai das mesmas linhas que a contagem já lê (ou, na v1, de uma leitura só dos `moves`, sem PGN). Um segundo mecanismo duplicaria thread, estado, parada e a lição do commit por lote. Detalhes em "Preenchimento das partidas já analisadas" |
| 5 | Nenhum campo novo para o front saber que está pendente | `classes_index` já diz `running`/`idle` e `pending_games`; o front lê a precisão pendente do mesmo jeito que lê `classes: null` |
| 6 | O **detalhe não muda**: continua calculando a precisão dos `moves` na hora, **sem nunca ler o valor guardado**. Como `accuracy` passa a ser campo de `GameItem`, o detalhe monta o item como a lista (sem o valor guardado) e acrescenta o valor calculado com `item.model_copy(update={"accuracy": accuracy_of(...)})`; o `GameDetailItem(**item.model_dump(), accuracy=...)` de hoje daria `TypeError` por argumento repetido | O detalhe já lê os `moves`; manter a conta ao vivo faz dele a referência do teste "lista = detalhe" e nunca mostra número velho |
| 7 | `accuracy` **não** é filtro nem ordenação | Pedido do dono é só mostrar. Ver "Em aberto" |

## `GET /api/games` (acréscimo: `accuracy`)

Cada item de `games[]` ganha, **aditivo**:

```json
{
  "total": 38, "limit": 20, "offset": 0,
  "games": [
    { "id": 481, "analysis_status": "done", "analysis_version": 2,
      "errors": { "inaccuracies": 3, "mistakes": 1, "blunders": 2 },
      "classes": { "user": { "...": "nove chaves" }, "opponent": { "...": "nove chaves" } },
      "accuracy": { "user": 78.4, "opponent": 71.9 } },
    { "id": 480, "analysis_status": "done", "analysis_version": 1,
      "errors": { "inaccuracies": 2, "mistakes": 0, "blunders": 1 },
      "classes": null,
      "accuracy": { "user": 64.2, "opponent": 70.0 } },
    { "id": 479, "analysis_status": "done", "analysis_version": 2,
      "errors": { "inaccuracies": 0, "mistakes": 1, "blunders": 0 },
      "classes": null,
      "accuracy": null },
    { "id": 478, "analysis_status": "pending", "analysis_version": null,
      "errors": null, "classes": null, "accuracy": null }
  ],
  "classes_index": { "state": "running", "pending_games": 312 }
}
```

(Os itens trazem também todos os outros campos de sempre; o exemplo mostra só os que importam aqui. 481: pronta; 480: análise rápida, tem precisão e não tem classes; 479: contagem ainda não chegou, só enquanto `classes_index` diz `running`; 478: não analisada.)

| Campo | Tipo | Nulo? | Significado |
|---|---|---|---|
| `accuracy` | objeto | **sim** | `null` quando a partida não está `done` **ou** quando a precisão dela ainda não foi guardada (`classes_index.state: "running"`, ou `idle`/`failed` depois de uma falha registrada no log). **Segue o `analysis_status` da resposta (o que vem da fila), como `classes`:** partida `done` no banco mas `queued`/`analyzing` na fila (reanálise pedida) tem `analysis_status` `queued`/`analyzing` e `accuracy: null`, na lista **e** no detalhe |
| `accuracy.user`, `accuracy.opponent` | número | **sim** | precisão do jogador, **0 a 100** (pontos percentuais, **não** 0 a 1), com **uma casa decimal**; `null` quando aquele jogador não fez nenhum lance (partida de um lance só: o jogador de pretas não fez lance, então é `user: null` se o usuário é de pretas e `opponent: null` se é de brancas) |

- **Mesmo valor do detalhe, sempre.** `GET /api/games/{id}` devolve em `game.accuracy` exatamente o mesmo `{ user, opponent }` da lista para a mesma partida; a lista nunca mostra número que o detalhe não mostraria no mesmo instante, porque o valor guardado só vale se a chave bate com a fórmula de agora (senão o campo vem `null`).
- **Fórmula e arredondamento (não mudam nesta etapa):** a de `accuracy` da etapa 9. Precisão de um lance: `103.1668 · e^(−0.04354 · perda) − 3.1669`, limitada a 0 a 100 e **arredondada a 2 casas**; precisão do jogador: **média simples** das precisões dos lances dele, **arredondada a 1 casa**. `perda` é `moves.win_chance_loss` (pontos de chance de vitória perdidos por quem jogou: ponto de vista de quem fez o lance, mate tratado pela conversão da etapa 2). O valor guardado é o já arredondado; a lista o devolve sem nova conta.
- **Só lê números.** A lista lê `game_analyses.accuracy_user`, `accuracy_opponent` e `accuracy_key` na mesma linha em que já lê `class_counts`; não faz consulta nova e não lê PGN nem `moves` a mais. `accuracy_key` só serve para saber se o número ainda vale; não vai na resposta.
- **O detalhe** (`GET /api/games/{id}`) continua com `game.accuracy`: o tipo `{ user, opponent }` ou `null` (partida não `done`) não muda. O que o detalhe herda do item da lista é o mesmo tipo; nada a mudar no front para ele.
- **Ordem, filtros, paginação e `total`:** iguais aos de hoje. Parâmetro de query desconhecido continua ignorado: `?accuracy=...` ou `?order=accuracy` **não** filtram nem ordenam.

### Quando `accuracy` é `null` (os três casos)

| Caso | `analysis_status` | `accuracy` | Como o front distingue |
|---|---|---|---|
| 1. Partida **não analisada** ou **em reanálise** | `pending`, `queued`, `analyzing` ou `failed` (o `analysis_status` da fila, mesmo que o banco ainda diga `done`) | `null` | pelo `analysis_status`; fica `null` até a análise terminar |
| 2. Análise **v1 (rápida)** | `done`, `analysis_version: 1` | **número** (decisão 3), não `null` | não há caso especial: a precisão da v1 existe; só `classes` é `null` por ser v1 |
| 3. Precisão **ainda não guardada** | `done` (v1 ou v2) | `null` | `classes_index.state` é `running` (a thread vai preenchê-la) ou `failed` (a thread parou) com `pending_games > 0`: aviso que já existe |

Com `classes_index.state: "idle"`, uma partida `done` com `accuracy: null` é uma partida cuja conta **falhou** e foi registrada no log (dado corrompido): vale a regra de `classes` da etapa 10, **o front não espera por ela** (mostra um traço) e a próxima subida do app tenta de novo. Não existe estado `idle` com trabalho a fazer. **`failed` também não manda repetir a consulta:** a thread parou e nada muda até a próxima subida; o front mostra o aviso que já existe e para. **Só `running` repete a consulta.**

## Armazenamento (migração `0009`)

| Tabela | Coluna | Tipo | Significado |
|---|---|---|---|
| `game_analyses` | `accuracy_user` | real de 8 bytes (`sa.Double`, como `moves.win_chance_loss`), nulo | precisão do usuário já arredondada (1 casa); `NULL` quando não foi calculada **ou** o usuário não fez lance |
| `game_analyses` | `accuracy_opponent` | real de 8 bytes (`sa.Double`, como `moves.win_chance_loss`), nulo | idem, do adversário |
| `game_analyses` | `accuracy_key` | texto (até 40), nulo | resumo da fórmula com que a precisão foi calculada; nulo ou diferente da chave atual = recalcular |

- **Por que a chave e não só "número nulo":** `NULL` no número também é um resultado válido (um jogador sem lances). Só `accuracy_key` diz "calculada com a fórmula de agora". `accuracy_key` igual à atual com os dois números nulos é uma partida de zero lances: **não** é pendente.
- **`accuracy_key`** = hash curto (SHA-1, 16 primeiros caracteres hexadecimais, o mesmo molde de `rules_key`) de: a versão do código da precisão (constante nova, começa em `1`), `ACCURACY_SCALE`, `ACCURACY_DECAY`, `ACCURACY_OFFSET`, as casas de arredondamento por lance (2) e por jogador (1). **Não** entram `ClassRules`, `THRESHOLDS` nem os `CLASS_*` do `.env`: a precisão não depende deles. A constante de versão sobe sempre que a conta mudar sem mudar essas constantes (por exemplo, trocar a média simples por outra).
- `down_revision = "0008"`. **Só `ADD COLUMN`** (três, todas nulas, sem `DEFAULT`, sem `CHECK`); nunca `batch_alter_table` nem recriar `game_analyses` (recriar apaga os gatilhos: a lição da `0007`); nenhuma linha é escrita pela migração; `downgrade` com `DROP COLUMN` das três (se perde só o que se refaz). Os gatilhos sobrevivem ao `upgrade` e ao `downgrade` (teste abaixo). Nada em `moves`, `games` ou outras tabelas.
- **Aviso de numeração:** a branch `optimizer` (parada, não mergeada) também vai precisar de números; **quem integrar depois renumera** (a ordem do merge decide), como já decidido na etapa 10.
- Não há índice novo: a lista não filtra nem ordena por precisão.

## Quem grava e quem invalida

Uma **função só** monta as colunas de cada análise (a que hoje devolve `class_counts`/`class_counts_key` passa a devolver também as três da precisão); todos os caminhos de escrita chamam essa função, nenhum calcula a precisão por conta própria. Falha na conta nunca derruba a gravação da análise (o resultado é `NULL` nas colunas afetadas, com a falha no log, como nas classes).

| Quem grava | `accuracy_user`, `accuracy_opponent`, `accuracy_key` |
|---|---|
| análise **completa** (v2) e análise **rápida** (v1) concluídas | os dois números e a chave atual, **na mesma transação** dos lances (a precisão também sai na v1) |
| partida `failed` | **`NULL` explícito nas três** (como `class_counts`: `session.merge` mantém o valor antigo de coluna não informada, então "omitir" deixaria a precisão da análise anterior) |
| reanálise (qualquer caminho de `_save`) | o mesmo que os dois primeiros ou `failed` acima: **nunca** fica o valor da análise anterior |
| complemento (`POST /api/analysis/complete`, v1 → v2) | os `moves.win_chance_loss` **não mudam**, então a precisão não muda: a função regrava os mesmos números na mesma transação (idempotente) |
| `python -m app.reclassificar` | **`NULL` em `accuracy_key`** das partidas dos lotes que reescreve, na mesma transação do lote, **junto** com `class_counts_key` (ele reescreve `win_chance_loss`, a única entrada da conta) |
| a thread de recontagem | os números e a chave atual, **condicionada** a `status = 'done'`, a `analyzed_at` igual ao lido e a `accuracy_key` nula ou diferente da atual (nunca sobrescreve o que uma análise acabou de gravar). **Não** herda a condição `analysis_version >= 2` do `UPDATE` das classes: a precisão vale também na v1, e com essa condição toda v1 ficaria pendente em toda subida |

**O que invalida a precisão guardada:**

| Evento | Efeito |
|---|---|
| reanálise da partida | regravada na mesma transação (nunca fica a antiga) |
| `python -m app.reclassificar` | `accuracy_key` vira `NULL`; a próxima subida recalcula (lista com `accuracy: null` e `running` até lá) |
| mudança da fórmula (as três constantes, os arredondamentos ou a constante de versão do código da precisão) | a chave guardada deixa de bater: a lista mostra `null` e a thread recalcula na próxima subida do app, **sem reanalisar** |
| mudança de `CLASS_*` ou de `THRESHOLDS` no `.env` | **não invalida** a precisão (invalida só as classes, como na etapa 10) |
| mudança da conversão em chance de vitória (`win_chance`) | muda `moves.win_chance_loss`: exige `reclassificar` (que já invalida) |
| complemento v1 → v2 | **não invalida** |

## Preenchimento das partidas já analisadas (reuso da thread da etapa 10)

**Decisão:** reusar a `ClassCountManager` (a thread da recontagem de classes), o mesmo laço por `game_id` crescente, o mesmo lote de **25 partidas por transação** e o mesmo `classes_index`. Justificativa: ler os `moves` de uma partida é a parte comum; uma segunda thread leria tudo de novo e duplicaria estado, parada e a atenção a `analyzed_at`. Não criamos campo nem rota nova.

Como funciona:

- **Pendente** é toda partida `done` em que: (a) é versão 2 **e** `class_counts_key` é nula ou diferente da atual (o critério de hoje), **ou** (b) qualquer versão **e** `accuracy_key` é nula ou diferente da atual (critério novo).
- Para cada partida pendente a thread lê os `moves` **uma vez**. Se as classes estão pendentes, usa a mesma conta da revisão (PGN + `moves`) e tira a precisão das mesmas linhas; se só a precisão está pendente (o caso das 857 partidas do dono e de toda v1), **não lê o PGN**.
- Cada parte tem a sua falha: o PGN estragado impede só as classes, a precisão da mesma partida é gravada mesmo assim (e o inverso). Cada parte tem o seu `UPDATE`, condicionado a `status = 'done'`, a `analyzed_at` igual ao lido e à chave da **sua** parte (o das classes também a `analysis_version >= 2`, o da precisão **não**); só grava as colunas que estavam pendentes.
- O cursor por `game_id` não volta atrás: partida que falhou fica pendente até a próxima subida (regra de hoje).
- **Primeira subida depois da `0009`:** nenhuma partida tem `accuracy_key`, então a thread recalcula a precisão das 857 do dono, sem tocar nas classes (as chaves de classe batem). Meta a medir na fase de código: **≤ 25 s** para as 857 em HDD (só leitura dos `moves` e um `fsync` por lote de 25; **estimativa, ainda não medida**; as classes sozinhas levaram 21,5 s com PGN).

### `classes_index` (muda o significado, não o formato)

```json
"classes_index": { "state": "running", "pending_games": 312 }
```

| Campo | O que passa a valer |
|---|---|
| `state` | `running`: há partidas com **classes ou precisão** pendentes (a thread está trabalhando); `idle`: a thread terminou, nada mais muda sem nova subida; `failed`: a thread parou por erro (retomada na próxima subida; **o front não repete a consulta**). O front que já espera `classes` também espera `accuracy`: **o mesmo aviso**; o polling de alguns segundos vale só em `running`; nenhum campo novo |
| `pending_games` | partidas `done` com classes **ou** precisão pendentes (a **união**, cada partida conta uma vez): `0` sempre que `idle`, sem consultar o banco; em `running`/`failed`, **um** `COUNT` sobre `game_analyses` (`status = 'done'` e a condição (a) **ou** (b) acima), sem ler `moves` nem PGN |

Como o front sabe que a precisão está pendente: `accuracy: null` numa partida `done` **com** `classes_index.state: "running"` (ou `failed`). Com `running`: mostrar um espaço reservado (esqueleto) e consultar de novo em alguns segundos. Com `idle` ou `failed`: mostrar um traço (e, em `failed`, o aviso que já existe) e **não** repetir a consulta. O estado `running` na primeira subida após a `0009` vale também para quem só esperava classes: a lista traz as classes já guardadas (`classes` continua preenchido) enquanto `accuracy` chega por partida.

## Custo da lista (meta e como medir)

- **Consultas:** continuam **3** com `classes_index` `idle` (total, página, erros) e **4** em `running`/`failed` (o `COUNT` de `pending_games`). **Nenhuma consulta nova**, nenhuma leitura de PGN e nenhuma leitura de `moves` além da que `errors` já faz hoje. O que cresce é só: três colunas a mais na linha da página e um objeto `Accuracy` por item na resposta.
- **Meta:** `GET /api/games?limit=100` com **mediana ≤ 1,5 ms a mais** (tempo de CPU da thread, por página de 100) que a base desta etapa (a `main` em `966b937`, que já traz a etapa 10), no mesmo banco sintético, com execuções alternadas, com `accuracy` como objeto `Accuracy` aninhado (o mesmo tipo do detalhe; **sem** `TypedDict` e **sem** `model_construct`). **Por que 1,5 e não 0,3:** o Crivo mediu, só no Pydantic, que o campo `None` já custa +0,30 a +0,38 ms e o `Accuracy` aninhado +0,86 a +0,96 ms; nenhuma forma cabe em 0,3. A meta anterior, de 1,0 ms, foi revista pelo Orkestrador depois da medição da fase de código: **medido +0,85 a +1,1 ms** de mediana por página de 100, com a máquina carregada. O total da lista segue **abaixo do limite absoluto de 5 ms** da etapa 10 (+2,3 ms da etapa 10 e +0,85 a +1,1 ms desta).
- **Como medir (fase de código):** estender `backend/scripts/medir_lista_partidas.py` (banco sintético em `/tmp`, nunca `backend/data`; 200 partidas `done` v2 de ~80 lances; 3 chamadas de aquecimento descartadas e 30 medidas; mediana e p95 em ms de **tempo de CPU da thread**, `list_games` + `model_dump_json`, sem HTTP; ordem alternada base/ramo). Incluir partidas v1 na mistura. O **controle** refaz a precisão por consulta (`accuracy_of` sobre os `moves` das 100 partidas, o caminho que **não** usamos) e precisa dar **mais de 2×** a mediana guardada; senão o script não mede o que importa.
- **Se a meta estourar:** relatar o número e a causa ao orquestrador antes de aceitar; não trocar a forma do campo por conta própria.

## Compatibilidade

| O que muda | O front antigo… |
|---|---|
| `GET /api/games` ganha `accuracy` em cada item | ignora o campo |
| `GET /api/games/{id}`: `game.accuracy` | **não muda** (mesmo tipo, mesmo valor, ainda calculado dos `moves`) |
| `classes_index.pending_games` e `state` passam a contar também a precisão | o front antigo só usa `classes_index` para esperar `classes`: espera um pouco mais na primeira subida depois da `0009` (alguns segundos) e para em `idle`, como antes |
| `python -m app.reclassificar` | passa a zerar também `accuracy_key`; a saída do comando não muda |
| Migração `0009` | só `ADD COLUMN` (três) em `game_analyses`; `downgrade` com `DROP COLUMN`; nenhuma linha reescrita; gatilhos sobrevivem (teste) |
| `.env` | nada novo |
| Ordem, filtros, paginação, `total`, `errors`, `classes`, erros HTTP | **iguais** (`accuracy` não é filtro nem ordenação) |
| Nenhuma rota, campo, tipo ou regra existente muda de nome ou significado | |

**Erros:** nenhum código novo; `409 user_not_configured` e `422 invalid_parameter` como em `GET /api/games`. **Privacidade:** a precisão é número agregado por partida: sem FEN, sem lance, nada novo em log (a falha de conta registra só o `id` da partida, como a das classes); nenhuma conexão nova; a precisão **não** entra no resumo das dicas nem no que vai ao LLM nesta etapa.

## Testes (nomes e o que provam; para a fase de código)

| Teste | O que prova |
|---|---|
| `test_precisao_da_lista_igual_a_do_detalhe_em_todas_as_partidas` | num banco de teste com partidas v1, v2, de um lance só, com mate, nas duas cores e de vários tamanhos: depois do preenchimento, **para cada** partida `done`, `list.accuracy == detail.game.accuracy` **com `==`** (sem tolerância). Mutação: truncar em vez de arredondar na gravação, ou arredondar a conta do lance a 1 casa, derruba |
| `test_precisao_nula_nos_tres_casos` | caso 1: `pending`, `queued`, `analyzing` e `failed` dão `null`; caso 2: `done` v1 **preenchida** dá número igual ao do detalhe; caso 3: `done` com `accuracy_key` nula, ou diferente da atual, dá `null` e o detalhe da mesma partida traz número (por isso a lista só mostra com chave que bate) |
| `test_partida_sem_lances_tem_precisao_com_dois_nulos_e_nao_fica_pendente` (T1) | partida `done` de zero lances: `accuracy = {user: null, opponent: null}` (o objeto, não `null`) com chave atual; partida de um lance, usuário de brancas: `{user: x, opponent: null}`; de pretas: `{user: null, opponent: x}`. Nenhuma entra em `pending_games` |
| `test_detalhe_calcula_ao_vivo_e_ignora_o_valor_guardado` (T2) | grava um valor **errado** com a chave atual: a lista mostra o guardado (errado) e o detalhe mostra o calculado dos `moves`. Prova que o detalhe é a referência ao vivo (mutação: o detalhe ler o guardado derruba) |
| `test_precisao_some_da_lista_e_do_detalhe_quando_a_fila_reanalisa_a_partida` (T3) | partida `done` no banco com precisão guardada e na fila (`queued`/`analyzing`): lista e detalhe dão `accuracy: null` e o mesmo `analysis_status` |
| `test_chave_da_precisao_canario_da_conta` (T4) | valores de ouro gravados no teste: `game_accuracy` de perdas fixas (inclui 0, 100, fracionárias e lista vazia) e a `accuracy_key` de hoje. Se alguém mudar a conta (média, clamp, arredondamento) sem subir a constante de versão da chave, o teste falha e a mensagem manda subir a versão |
| `test_failed_da_thread_nao_pede_nova_consulta` (T6) | com a thread em `failed`, `pending_games > 0` e `accuracy: null`; o contrato do front é "só `running` repete" (teste documental: a resposta traz `state: "failed"`, o único sinal que o front usa) |
| `tests/test_classes_rotas.py` (linhas ~155 e ~164) | afirmam hoje `"accuracy" not in item` na lista; **mudam de propósito** para `accuracy` presente (objeto ou `null`) |
| `test_os_24_gatilhos_sobrevivem_ao_upgrade_ao_downgrade_e_ao_upgrade_de_novo` | injeta os 24 gatilhos de revisão por tabela (8 tabelas × insert/update/delete) e a tabela de contadores num banco da `0008`; `upgrade head` → `downgrade` → `upgrade head` mantém os **mesmos 24** e os contadores intactos (DDL não dispara gatilho); um `UPDATE` depois ainda soma 1. Mutação: `batch_alter_table(recreate='always')` na migração derruba |
| `test_banco_da_revisao_anterior_sobe_sem_perder_nada_com_as_colunas_nulas_e_desce` | banco da `0008` com dados: as três colunas nascem nulas, nenhuma linha muda, `alembic check` limpo, o downgrade as remove e o upgrade as devolve |
| `test_a_migracao_so_acrescenta_colunas_e_aponta_para_a_anterior` | o arquivo da `0009` tem 3 `add_column`, 3 `drop_column`, nenhum `batch_alter_table`, `create_table` ou `CHECK`, e `down_revision = '0008'` |
| `test_gravacao_unica_analise_v1_v2_complemento_e_failed` | a função que calcula a precisão (espiada) é chamada pelo complemento, pela análise v1 e pela v2 e **não** pelo `failed`; o `failed` deixa as colunas de classe e de precisão `NULL` |
| `test_reanalise_rapida_e_completa_nao_deixam_precisao_antiga` | partida com precisão guardada: reanálise rápida (v1) vira o número novo e as classes ficam `NULL`; a completa (v2) regrava e lista = detalhe; `failed` deixa as **três** `NULL` e a lista dá `null`. Mutação: omitir as colunas no `failed` derruba |
| `test_reclassificar_zera_a_chave_da_precisao_e_a_recontagem_a_refaz` | `reclassificar` com fórmula de perda diferente: `accuracy_key` vira `NULL`, a lista volta `accuracy: null`, a recontagem refaz e a igualdade com o detalhe volta. Mutação: `reclassificar` sem zerar derruba |
| `test_chave_da_precisao_independe_dos_cortes_de_classe_e_muda_com_cada_fator_da_conta` | `CLASS_*` e `THRESHOLDS` mudam a chave das classes e **não** a da precisão; cada fator da conta sozinho (versão do código, as três constantes e os dois arredondamentos) muda `accuracy_key` |
| `test_mudar_o_corte_de_classe_nao_invalida_a_precisao` | com outro `CLASS_EXCELLENT_LOSS` e a recontagem parada em `running`: `classes` é `null` e `accuracy` continua o número guardado |
| `test_recontagem_preenche_a_precisao_das_partidas_antigas_sem_refazer_as_classes` | banco com partidas `done` (v1 e v2) sem `accuracy_key`: `idle` ao final, todas com a chave atual, igualdade com o detalhe; as classes **não** foram regravadas (mesmas chaves) |
| `test_recontagem_e_retomavel_e_grava_um_lote_por_transacao` | parar a thread no meio (`stop`) e subir de novo: termina sem refazer o que já tem chave atual; com 60 partidas, 3 transações de escrita (25+25+10); partida que falha não para as outras e fica pendente até a próxima subida |
| `test_pending_games_e_a_uniao_de_classes_e_precisao_e_nao_conta_v1_com_precisao_atual` (T5) | cinco grupos, com uma partida v1 de `accuracy_key` atual e classes nulas que **não** conta (mutação: tirar `analysis_version >= 2` do critério das classes derruba); quatro grupos (nada pendente, só classes, só precisão, as duas): `pending_games` conta cada partida uma vez; uma partida `failed`, sem chave nenhuma, também não conta (mutação: tirar `status = 'done'` de `pending_condition` derruba); `idle` diz `0` sem consultar o banco; `failed` e `running` usam um `COUNT` |
| `test_mudar_a_versao_da_precisao_recalcula_as_partidas_com_a_chave_antiga` | subir `ACCURACY_CODE_VERSION` torna pendentes as partidas (v1 e v2) com a chave antiga: lista com `accuracy: null` e `running`; a recontagem grava a chave nova e a igualdade com o detalhe volta. Mutação: `accuracy_pending` olhar só a chave nula derruba |
| `test_falha_de_uma_parte_nao_impede_a_outra` | PGN corrompido: `accuracy` gravada, `classes` ficam `null` e `idle` não espera; o inverso por injeção de falha na conta da precisão |
| `test_recontagem_nao_sobrescreve_analise_nova_da_precisao` | com o relógio congelado, uma análise nova gravada durante a recontagem não é pisada (condição de `analyzed_at`) |
| `test_a_precisao_vale_na_v1_e_nao_herda_a_condicao_da_versao_2` | `_count_one` grava a precisão de uma partida v1 e deixa as classes `NULL` |
| `test_precisao_nao_poe_fen_nem_nomes_no_log` | `caplog` em `DEBUG` durante a recontagem sem FEN |
| `test_lista_nao_faz_consulta_nova_nem_le_moves_ou_pgn_por_causa_da_precisao` | contador de consultas: 3 em `idle`, 4 em `running`; nenhuma lê `moves.*` além de `errors` nem a coluna `pgn` |
| `test_precisao_nao_filtra_nem_ordena` | `?accuracy=80`, `?order=accuracy`, `?sort=accuracy` dão a mesma resposta (mesma ordem e `total`) de uma consulta sem eles |
| `test_contrato_rotas` | `tests/test_contrato_rotas.py` continua verde (esta seção só cita `GET /api/games`, `GET /api/games/{id}` e `POST /api/analysis/complete`, que existem) |
| `scripts/medir_lista_partidas.py` (medição, não teste) | a meta de custo acima (≤ +1,5 ms), com mediana, p95 e o controle > 2×, mais o tempo da primeira recontagem em cópia do banco real (só agregados), no relatório da fase 2 |

## Em aberto / decisões que dependem do dono

| # | Pergunta | Recomendação (não decidida) |
|---|---|---|
| 1 | A **partida de análise rápida (v1)** deve mostrar precisão na lista? Tecnicamente já mostra no detalhe. A conta é a mesma (só depende de `moves.win_chance_loss`, gravado nos dois modos). Não afirmamos que a v1 e a v2 da mesma partida deem exatamente a mesma precisão: no `full` há buscas extras no mesmo motor | **Mostrar** (idêntico ao detalhe, que já mostra). Se o dono preferir esconder na v1, é uma linha a mais na consulta e no teste do caso 2; precisa ser dito antes da fase de código |
| 2 | **Ordenar ou filtrar** a lista por precisão (ex.: "minhas piores partidas") | Fora desta etapa. Se vier, é índice novo em `game_analyses` e um parâmetro novo, em outra etapa |
| 3 | **Onde** o front mostra (coluna da lista, topo da revisão): decisão visual do dono; o back não depende dela. O topo da revisão já tem o dado (`game.accuracy` do detalhe) | O front decide com o dono |
| 4 | Meta de custo da lista | **Resolvida:** +1,5 ms por página de 100 com `Accuracy` aninhado (medido: +0,85 a +1,1 ms com a máquina carregada; a de 0,3 ms não cabe em nenhuma forma do campo). Fica aqui só como registro |

## Riscos que o contrato já aponta

- **Pydantic por item:** 100 objetos `Accuracy` aninhados custam mais do que as três colunas lidas (o Crivo mediu +0,86 a +0,96 ms por página; campo `None` já custa +0,30 a +0,38). Por isso a meta é de +1,5 ms (medido: +0,85 a +1,1 ms). Não usar `TypedDict` nem `model_construct`.
- **`GameItem` e `GameDetailItem`:** `GameDetailItem` herda `GameItem` e hoje acrescenta `accuracy`; ao mover o campo para `GameItem`, o detalhe precisa continuar enchendo com o valor calculado (e não o guardado) sem passar o campo duas vezes.
- **Ordem da subida:** a thread só roda depois da migração; entre a `0009` e o fim da recontagem a lista responde com `accuracy: null` e `running`. É o mesmo comportamento das classes na `0008`.
- **v1 mostrada na lista:** é decisão técnica (igualdade com o detalhe); o dono pode preferir esconder; ver a decisão em aberto 1.

---

# Etapa 11 — Análise profunda sob demanda

**Status: implementado no back (contrato aprovado com ajustes pelo Crivo); código em revisão, front por fazer.** Acrescenta três rotas (`POST`, `GET` e `DELETE` em `/api/analysis/deep`), sete
variáveis do `.env` (`ENGINE_DEEP_*`), um segundo serviço de motor e um teto de 1 MB para o corpo das requisições. **Não há migração**: o cache
`position_evals` da etapa 8 já guarda o que é preciso. As únicas mudanças no que já existe são o teto do corpo e a exceção de gravação de busca truncada
descrita em "Cache".

## Ideia em uma frase

O botão "Análise profunda" (revisão, árvore e puzzle terminado) manda a posição, recebe um id e acompanha, por polling, de 3 a 5 variantes
com avaliação, chance de vitória e perda, que vão ficando mais fundas; um Stockfish **só para isso** faz a busca, sem tocar na barra nem na fila.

## Decisões e por quê

| Decisão | Por quê |
|---|---|
| Processo Stockfish **próprio** da análise profunda, **um só**, com fila própria de 2 | Há 1 motor interativo e a barra e a tabela da árvore dependem dele. Uma busca de dezenas de segundos nele as travaria. Fatiar ou interromper a busca (preempção) perderia o trabalho feito (`ucinewgame` e tabela de transposição) e complicaria o serviço da etapa 8. |
| `nice` próprio, `ENGINE_DEEP_NICE` = 5 | Ordem de CPU quando há disputa: interativo (0) > profunda (5) > fila e puzzles (10). |
| A posição entra como **`fen` no corpo** do `POST`, e só assim | As três telas já têm a FEN da posição mostrada (inclusive dentro de uma variante, que não é lance de partida nenhuma). `line` e (partida, lance) seriam três validações e três jogos de teste para o mesmo resultado. No corpo, a FEN não vai a URL nem a log de acesso. Como na etapa 8, **sem histórico**: repetição e regra dos 50 lances não entram (é a chave do cache). |
| Resposta por **polling** com id | Mesmo jeito das etapas 8 e 10; sem WebSocket. O id só existe na memória do servidor. |
| Só se publica **iteração completa** (todas as variantes na mesma profundidade) | A perda compara duas avaliações, e a regra da etapa 10 vale aqui: os dois termos saem da mesma busca e da mesma profundidade. |
| Avaliação **das brancas**, como `moves` e `/api/engine/eval` (ADR-003) | O front reaproveita o tipo de linha (`EngineLine`) e a barra que já usa. Na árvore, que mostra o ponto de vista do usuário, o front inverte quando `color` é `black` (`cp`, `mate`: sinal trocado; chance: `100 - valor`). |
| Sem FEN por passo da variante | O front já tem `chess.js`: aplica a `pv` em UCI a partir de `fen`. |
| O **servidor não bloqueia posições de puzzle** | A revisão da partida ("Ver o melhor lance"), a árvore e `/api/engine/eval` já mostram o melhor lance de qualquer posição, então o bloqueio não protegia nada, e ainda dava para contorná-lo pelas posições filhas. No Treino a regra é do front: o botão só aparece **depois de o puzzle terminar** (acerto ou "ver solução"). O motor não conhece o treino. |

## Parâmetros e limites

| Parâmetro | Onde | Faixa | Padrão |
|---|---|---|---|
| `depth` | corpo do `POST` (opcional) | 20 a 24 | `ENGINE_DEEP_DEPTH` |
| `multipv` | corpo do `POST` (opcional) | 3 a 5 | `ENGINE_DEEP_MULTIPV` |
| tempo máximo por consulta | só no `.env` | 10 a 600 s | `ENGINE_DEEP_TIME_LIMIT` |
| variantes por linha | fixo | até **12** meios-lances | — |
| buscas simultâneas | fixo | **1** | — |
| esperando na fila | `.env` | 1 a 8 | 2 |
| buscas novas aceitas | fixo | **30 por minuto** | — |
| abandono (ninguém consulta) | fixo | **15 s** | — |
| ids terminados guardados | fixo | 10 min, até 32 | — |
| processo parado | fixo | fecha após 60 s sem trabalho | — |

| Variável (`.env`) | Padrão | Faixa |
|---|---|---|
| `ENGINE_DEEP_DEPTH` | 20 | 20 a 24 |
| `ENGINE_DEEP_MULTIPV` | 3 | 3 a 5 |
| `ENGINE_DEEP_TIME_LIMIT` | 120 | 10 a 600 |
| `ENGINE_DEEP_HASH_MB` | 128 | 16 a 1024 |
| `ENGINE_DEEP_THREADS` | 1 | 1 a 4 |
| `ENGINE_DEEP_NICE` | 5 | 0 a 19 |
| `ENGINE_DEEP_QUEUE` | 2 | 1 a 8 |

Valor inválido derruba a subida com mensagem clara, como as demais (`read_int`). Entram em `.env.example`, `README.md` e `config.py`.
Os inteiros do corpo são estritos: `"22"` em texto é `422`.

**Tempo estourado:** a busca para e o trabalho termina `done` com `partial: true`, com as variantes da última iteração completa (`depth` menor que
`requested_depth`). Não é erro. Se nenhuma iteração se completou (motor muito lento), termina `failed` com `engine_failed`.

## Rotas

Nenhuma exige `CHESSCOM_USERNAME`. As respostas de sucesso vêm com `Cache-Control: no-store` e todas passam pela proteção de "Segurança da API".

| Rota | Para quê | Sucesso |
|---|---|---|
| `POST /api/analysis/deep` | pede a análise (ou reencontra a mesma) | `200` com o objeto da análise |
| `GET /api/analysis/deep/{id}` | estado e resultado parcial (renova o prazo de abandono) | `200` com o objeto |
| `DELETE /api/analysis/deep/{id}` | cancela | `204`, sem corpo |

Corpo do `POST` (`application/json`):

| Campo | Tipo | Obrigatório | Significado |
|---|---|---|---|
| `fen` | texto, até 100 caracteres | sim | a posição (FEN completa ou as 4 primeiras partes) |
| `depth` | inteiro 20 a 24 | não | profundidade |
| `multipv` | inteiro 3 a 5 | não | número de variantes |

`{id}` é um texto aleatório de até 32 caracteres, sem relação com a posição.

```json
{ "fen": "r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3", "depth": 22, "multipv": 3 }
```

## O objeto da análise

`POST` e `GET` devolvem **o mesmo formato**. Recém-pedida, na fila:

```json
{
  "id": "q3JvK8mTn0aWc2Rf",
  "status": "queued",
  "partial": false,
  "fen": "r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 0 1",
  "epd": "r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R b KQkq -",
  "turn": "black",
  "requested_depth": 22,
  "requested_multipv": 3,
  "depth": 0,
  "source": "engine",
  "engine": "Stockfish 16",
  "terminal": null,
  "queue_position": 1,
  "elapsed_ms": 0,
  "time_limit_ms": 120000,
  "lines": [],
  "error": null,
  "retry_after_ms": 1000
}
```

Rodando, já com um resultado parcial (as linhas têm o formato final; os valores são ilustrativos):

```json
{
  "id": "q3JvK8mTn0aWc2Rf",
  "status": "running",
  "partial": true,
  "fen": "r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 0 1",
  "epd": "r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R b KQkq -",
  "turn": "black",
  "requested_depth": 22,
  "requested_multipv": 3,
  "depth": 18,
  "source": "engine",
  "engine": "Stockfish 16",
  "terminal": null,
  "queue_position": null,
  "elapsed_ms": 4200,
  "time_limit_ms": 120000,
  "lines": [
    { "rank": 1, "eval": { "cp": 25, "mate": null }, "white_win_chance": 52.3, "loss": 0.0,
      "move": { "uci": "a7a6", "san": "a6" },
      "pv": [ { "uci": "a7a6", "san": "a6" }, { "uci": "b5a4", "san": "Ba4" }, { "uci": "g8f6", "san": "Nf6" }, { "uci": "e1g1", "san": "O-O" },
              { "uci": "f8e7", "san": "Be7" }, { "uci": "f1e1", "san": "Re1" }, { "uci": "b7b5", "san": "b5" }, { "uci": "a4b3", "san": "Bb3" },
              { "uci": "d7d6", "san": "d6" }, { "uci": "c2c3", "san": "c3" } ] },
    { "rank": 2, "eval": { "cp": 28, "mate": null }, "white_win_chance": 52.6, "loss": 0.3,
      "move": { "uci": "g8f6", "san": "Nf6" },
      "pv": [ { "uci": "g8f6", "san": "Nf6" }, { "uci": "e1g1", "san": "O-O" }, { "uci": "f6e4", "san": "Nxe4" }, { "uci": "d2d4", "san": "d4" },
              { "uci": "e4d6", "san": "Nd6" }, { "uci": "b5c6", "san": "Bxc6" }, { "uci": "d7c6", "san": "dxc6" }, { "uci": "d4e5", "san": "dxe5" },
              { "uci": "d6f5", "san": "Nf5" }, { "uci": "d1d8", "san": "Qxd8+" } ] },
    { "rank": 3, "eval": { "cp": 45, "mate": null }, "white_win_chance": 54.1, "loss": 1.8,
      "move": { "uci": "f8c5", "san": "Bc5" },
      "pv": [ { "uci": "f8c5", "san": "Bc5" }, { "uci": "c2c3", "san": "c3" }, { "uci": "g8f6", "san": "Nf6" }, { "uci": "e1g1", "san": "O-O" },
              { "uci": "e8g8", "san": "O-O" }, { "uci": "d2d4", "san": "d4" }, { "uci": "c5b6", "san": "Bb6" }, { "uci": "f1e1", "san": "Re1" },
              { "uci": "d7d6", "san": "d6" }, { "uci": "h2h3", "san": "h3" } ] }
  ],
  "error": null,
  "retry_after_ms": 1000
}
```

Terminada: o mesmo objeto com `"status": "done"`, `"partial": false`, `depth` ≥ `requested_depth` e **sem** `retry_after_ms` (que também não vem em `cancelled` nem em `failed`).

| Campo | Significado |
|---|---|
| `status` | `queued`, `running`, `done`, `cancelled` ou `failed`. Só `queued` e `running` pedem nova consulta |
| `partial` | `true` quando há linhas e `depth < requested_depth` (rodando, parada pelo tempo ou cancelada) |
| `fen`, `epd`, `turn` | a posição canônica (relógios zerados; en passant só se legal) e quem joga nela |
| `depth` | profundidade das `lines`; `0` enquanto não há nenhuma (e em posição terminal). É o **progresso**: `depth` de `requested_depth` |
| `source` | `cache` (nada rodou), `engine` ou `rules` (posição terminal) |
| `engine` | versão do motor; `null` se `rules` |
| `terminal` | `null`, `checkmate` ou `stalemate` |
| `queue_position` | 1 = a próxima; `null` fora de `queued` |
| `elapsed_ms`, `time_limit_ms` | tempo gasto pelo motor e o teto (`elapsed_ms` é `0` em `cache` e `rules`) |
| `lines` | até `requested_multipv` variantes, da melhor para a pior, primeiros lances distintos. **`rank` é o número da lista e da seta** |
| `lines[].eval` | `{ cp, mate }` das **brancas**, exatamente um nulo. `mate` positivo: as brancas dão mate em N lances, **contados a partir da posição analisada**; negativo: as pretas |
| `lines[].white_win_chance` | 0 a 100, uma casa, `100 / (1 + exp(−0,00368208 · cp))`; mate: 100 ou 0 |
| `lines[].loss` | pontos de chance de vitória que **quem joga na posição** perde com esta linha em vez da 1ª: `max(0, chance_da_1ª − chance_desta)`, com as chances sem arredondar e uma casa no fim. A 1ª tem `0.0`. No MultiPV as linhas 2 em diante recebem menos esforço do motor e podem sair um pouco subavaliadas: a perda delas tende a ser um pouco maior que a real |
| `lines[].move`, `lines[].pv` | o primeiro lance (igual a `pv[0]`) e a variante, em UCI e SAN, **até 12 meios-lances**. Normalmente de 8 a 12; pode vir **mais curta** (mate, empate, motor ou cache com linha curta) |
| `error` | `null`, ou `{ "code", "message" }` quando `failed` |

**Casos de borda:**

- **Menos lances legais que `multipv`:** `lines` tem um item por lance legal; `partial` continua falando só de profundidade.
- **Posição terminal:** o `POST` já responde `done`, sem motor, sem fila e sem contar na taxa:
  ```json
  { "id": "Wm1c0pQe7ZtB4yHd", "status": "done", "partial": false, "fen": "7k/5Q2/6K1/8/8/8/8/8 b - - 0 1", "epd": "7k/5Q2/6K1/8/8/8/8/8 b - -",
    "turn": "black", "requested_depth": 22, "requested_multipv": 3, "depth": 0, "source": "rules", "engine": null, "terminal": "stalemate",
    "queue_position": null, "elapsed_ms": 0, "time_limit_ms": 120000, "lines": [], "error": null }
  ```
- **Mate:** em `6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1` a 1ª linha é `{ "rank": 1, "eval": { "cp": null, "mate": 1 }, "white_win_chance": 100.0, "loss": 0.0, "move": { "uci": "d1d8", "san": "Rd8#" }, "pv": [ { "uci": "d1d8", "san": "Rd8#" } ] }` e uma 2ª linha com `cp` 610 tem `white_win_chance: 90.4` e `loss: 9.6`.

## Concorrência, fila e memória

`DeepAnalysisService`, separado do `EngineService`: uma thread dona de **um** processo (`ENGINE_DEEP_THREADS`, `ENGINE_DEEP_HASH_MB`, `ENGINE_DEEP_NICE`, nascido com
`nice -n`, como os motores de fundo). Divide com o resto a CPU, **a mesma instância de `EvalCache`** do `EngineService` (o teto e a poda contam o conjunto inteiro;
duas instâncias passariam do teto) e a versão do motor.

| Consumidor | Processos | `nice` | Quando |
|---|---|---|---|
| Interativo (barra, árvore) | 1 | 0 | enquanto alguém espera |
| **Análise profunda** | **1** | **5** | enquanto há pedido |
| Fila de análise e puzzles | 2 + 1 | 10 | enquanto há partidas |

- **Pior caso de CPU:** 5 processos em 4 núcleos; o `nice` decide quem cede. Só **um núcleo** vai para a análise profunda (com `Threads` 1).
- **Memória:** o Stockfish 16 ocupa cerca de **140 MB além do hash** (medidos 152, 201 e 267 MB residentes com `Hash` 16, 64 e 128). Pior caso real com os 5 processos:
  **cerca de 1,1 a 1,2 GB**. O processo da análise profunda só existe enquanto é usado e nos 60 s seguintes.
- **Fila:** 1 rodando e até `ENGINE_DEEP_QUEUE` (2) esperando, **em ordem de chegada**, sem expulsar ninguém.
- **Segundo pedido diferente:** entra na fila (`queued`, `queue_position: 1`). Fila cheia: `429 deep_queue_full`, nada é enfileirado.
- **Pedido igual** (mesma posição, `depth` e `multipv`) a um que está `queued`, `running` ou `done`: devolve **o mesmo id**, sem nova busca.
  `cancelled` e `failed` não são reaproveitados.
- **Ids:** acerto de cache e posição terminal também criam um id `done`, e contam no teto de 32 terminados.
- **Taxa:** no máximo 30 **buscas novas** por minuto (acerto de cache, pedido repetido, posição terminal e pedido recusado não contam): `429 deep_rate_limited`, com `Retry-After`.

**Critério de "não trava o resto do site":** com a análise profunda rodando e 3 motores de fundo buscando, a mediana e o p95 de `GET /api/engine/eval`
(profundidade 14, MultiPV 3, posições fora do cache, N ≥ 20) ficam em no máximo **1,5×** os medidos sem a análise profunda, na mesma máquina, e o p95 abaixo de 3 s.

## Cancelamento, abandono e reinício

| Situação | O que acontece |
|---|---|
| `DELETE` de um pedido na fila | sai da fila na hora; nenhum motor abre por ele |
| `DELETE` de um pedido rodando | a vaga é liberada **antes da resposta** e o motor recebe `stop` (UCI); um `GET` seguinte mostra `cancelled` com a última iteração completa |
| `DELETE` de um já terminado | nada muda; `204` |
| `DELETE`/`GET` de id desconhecido | `404 analysis_not_found` |
| Ninguém consulta por 15 s (aba fechada, navegou) | como um `DELETE`. O front **deve** mandar o `DELETE` ao sair da posição; o prazo é a rede de segurança |
| Motor mudo (5 s além do tempo máximo, ou 5 s sem obedecer ao `stop`) | é morto |
| Motor cai | processo novo e a busca recomeça **uma vez** (as linhas já publicadas ficam até a nova busca passar delas). Cair de novo: `failed` com `engine_failed`. Busca cancelada não recomeça. A segunda tentativa ganha o tempo máximo inteiro (pior caso ~2 × (`ENGINE_DEEP_TIME_LIMIT` + 5 s)); se parar por tempo abaixo da primeira, a resposta mantém as linhas mais fundas e o cache grava as da segunda (se ≥ 20) |
| Desligar o app | cancela a fila, `stop` na busca e fecha o processo; nenhum Stockfish sobra |
| Reiniciar o servidor | os ids somem (`404`); o que foi gravado no cache volta na hora num novo `POST` |
| Análise terminada | guardada 10 min (até 32); depois `404`, e um novo `POST` lê o cache |

## Cache

Reaproveita `position_evals` **sem migração**: o esquema da `0006` é `(epd, depth, rank, engine_version)` com `pv_uci` de até 16 meios-lances, sem limite de
`rank` nem de `depth`, então `MultiPV` 5 e profundidade 24 cabem como estão. A `0010` **não** é usada.

- **Acerto:** a regra da etapa 8 (`depth` guardado ≥ o pedido, com todas as `rank` de 1 até `min(multipv, lances legais)`; vale o maior). O `POST` já responde `done`,
  `source: "cache"`, sem fila nem motor.
- **Gravação:** ao fim da busca (completa, parada pelo tempo, cancelada ou abandonada), grava **a última iteração completa** se ela tem `depth` ≥ 20.
  Busca que caiu não grava. Diferente da etapa 8 (lá a cancelada não grava): aqui cada iteração completa é um resultado inteiro. A regra "um conjunto vem de uma
  busca só e nunca encolhe" não muda.
- **Só conjunto completo serve:** para a análise profunda não misturar profundidades, o motor interativo **deixa de gravar** uma busca parada pelo tempo que
  alcançou 20 ou mais (ver "Regras" do cache, etapa 8).
- **Parada pelo tempo não serve um pedido mais fundo do que o alcançado:** por isso o resultado parcial fica na memória (10 min) e o mesmo pedido o
  reencontra em vez de rodar outra vez para parar no mesmo lugar.
- **Efeito nas outras telas:** a barra e a árvore passam a achar no cache essas avaliações mais fundas (elas já aceitam profundidade maior). Os filhos da árvore
  usam profundidade exata e não mudam.
- Erro do banco não derruba a análise (como na etapa 8).

## Erros desta etapa

| HTTP | `code` | Quando | `message` |
|---|---|---|---|
| 403 | `forbidden_origin` / `forbidden_host` | outro site | a de "Segurança da API" |
| 404 | `analysis_not_found` | id desconhecido ou expirado | "Análise não encontrada. Peça de novo." |
| 413 | `payload_too_large` | corpo acima de 1 MB (vale para todo o `/api`) | "O corpo da requisição é grande demais." |
| 422 | `invalid_parameter` | corpo ausente ou que não é JSON; `fen` ausente ou com mais de 100 caracteres; `depth` ou `multipv` fora da faixa ou que não são inteiros | a padrão, só com o nome do campo |
| 422 | `invalid_fen` | a FEN não se lê ou a posição é ilegal | como na etapa 8 |
| 429 | `deep_queue_full` | fila cheia | "Já há análises profundas na fila. Cancele uma ou espere terminar." |
| 429 | `deep_rate_limited` | mais de 30 buscas novas em 1 min (cabeçalho `Retry-After` em segundos) | "Muitos pedidos de análise. Espere um pouco." |
| 503 | `engine_not_found` | o Stockfish não abre (no `POST`) | a da etapa 2 |
| 503 | `engine_failed` | o servidor está desligando | "O motor está desligando. Tente de novo em instantes." |

**Não há `409`** nestas rotas. Motor que cai **durante** a busca não é erro HTTP: é `status: "failed"` com `error.code: "engine_failed"` (ou `engine_not_found`).

## Privacidade e segurança

- A FEN vai **no corpo** e volta no corpo: nunca em URL, log de acesso ou mensagem de erro (FEN lida com `parse_position`, mensagens fixas).
  Log do app: só `depth`, `multipv`, resultado e duração. **Erro inesperado registra só o tipo da exceção**, nunca o traceback (o python-chess põe a FEN na
  mensagem de várias exceções); o motor interativo passa a fazer o mesmo.
- Os filtros `HideFen` e `hide_parameters` da etapa 8 já cobrem o motor novo. O nginx não muda (a URL não leva posição).
- Sem login: a CPU é limitada por construção (1 processo, 1 núcleo, tempo máximo, fila de 2, 30 buscas novas por minuto), o corpo tem teto de 1 MB também fora
  do nginx e outros sites levam `403`.
- Nada daqui abre conexão de rede nem vai ao LLM.

## O que o front precisa

1. **Botão** "Análise profunda" na revisão da partida, na árvore e no Treino, **no Treino só depois de o puzzle terminar** (acerto ou "ver solução"). Antes
   disso o botão não existe.
2. **Só por clique.** O `POST` leva o `fen` da posição mostrada, sem `depth` nem `multipv` na primeira vez (os padrões voltam em `requested_*`, para iniciar os
   controles: profundidade 20 a 24, variantes 3 a 5). **O painel nunca pede de novo sozinho:** ao mudar de posição (lance da partida, outra linha da árvore,
   outro puzzle) a análise anterior é encerrada e o botão volta. Assim navegar não gasta a taxa de 30 por minuto.
3. **Percorrer uma variante não é mudar de posição:** a posição analisada continua sendo a raiz, o polling continua e **nada é cancelado**.
4. **Sair** (mudar de posição, fechar o painel, desmontar a tela): parar o polling e mandar o `DELETE` (em `pagehide`, `fetch` com `keepalive`). Antes de um
   `POST` novo, **esperar o `DELETE` anterior responder** (ou falhar). Se ainda assim o `POST` chegar antes, ele entra na fila (há pelo menos uma vaga além da
   que roda) e não dá `deep_queue_full`.
5. **Polling:** enquanto `status` for `queued` ou `running`, `GET` depois de `retry_after_ms`, sem prazo próprio. Ao voltar a ficar visível, consultar na hora.
6. **Aba oculta:** o navegador pode reduzir os timers a 1 por minuto e o servidor cancelar por abandono. Um `cancelled` que o usuário não pediu mostra
   "Análise interrompida" e o botão "Analisar de novo"; **nunca** um `POST` automático (o que passou de 20 volta do cache no clique).
7. **Duas abas** na mesma posição e com os mesmos parâmetros dividem o id: o `DELETE` de uma cancela a outra, que cai no mesmo "Análise interrompida".
8. **Estados e erros:**

   | Resposta | Tela |
   |---|---|
   | `queued` | "Na fila (posição N)"; continua consultando |
   | `running` | variantes que já existem e "profundidade D de N"; continua consultando |
   | `done` | para; com `partial`, mostra "resultado parcial" |
   | `cancelled` não pedido | "Análise interrompida" e "Analisar de novo" (as variantes já recebidas ficam) |
   | `failed` | `error.message` e "Tentar de novo" |
   | `GET` `404 analysis_not_found` | "A análise expirou" e "Analisar de novo" (as variantes já recebidas ficam); sem `POST` automático |
   | `POST` `429 deep_queue_full` | a `message`; o botão continua; sem nova tentativa automática |
   | `POST` `429 deep_rate_limited` | a `message`; botão desligado por `Retry-After` segundos |
   | `503 engine_not_found` / `engine_failed` | a `message`; o resto da tela segue igual |
   | `422` / `413` | a `message` (não deve acontecer: é defeito do front) |
   | `DELETE` `404` | ignorar |
   | falha de rede no `GET` | tentar de novo até 3 vezes; depois "Sem resposta" com um botão que retoma o **mesmo id** |

9. **Lista:** `rank`, chip da avaliação (`eval`), `white_win_chance`, `loss` e a `pv` em SAN. **Setas:** `lines[i].move` (casas tiradas do UCI), com o número `rank`.
10. **Percorrer a linha:** partir de `fen` e aplicar `pv[0..n].uci` no `chess.js`; avançar e voltar só mexem nesse índice. A barra mostra o `eval` da **variante
    escolhida** (o mesmo em todos os passos); ao sair da variante, volta à barra da posição. A ordem das linhas pode mudar entre respostas: durante a navegação,
    fixe a variante pelo `move.uci`, não pelo `rank`.
11. **Rótulos:** "Profunda · profundidade N" (`depth`) para este painel e "Rápida" para o que já existe (avaliação da partida, profundidade 12; barra, 14).

## Custos medidos

Stockfish 16 instalado, **1 processo**, `Threads` 1, `Hash` 128, `nice` 5, 4 núcleos, limite de 300 s; posições de teste fixas; **uma rodada por linha**.
A máquina não estava parada: havia um QA de navegador e outros programas (carga de 1 minuto entre 3,1 e 4,1). Cada tempo é o instante, dentro de uma
busca até a profundidade 24, em que todas as variantes completaram 20, 22 e 24 (com `Threads` 1 o aprofundamento é o mesmo de uma busca que para ali).

| Posição | MultiPV | d20 | d22 | d24 |
|---|---|---|---|---|
| abertura (Ruy Lopez, lance 3) | 3 | 14,1 s | 29,8 s | 45,7 s |
| meio-jogo tático ("Kiwipete") | 3 | 16,8 s | 32,9 s | 52,2 s |
| final de torres | 3 | 5,6 s | 6,6 s | 8,7 s |
| abertura | 5 | 23,0 s | 36,8 s | **72,6 s** |
| meio-jogo tático | 5 | 15,7 s | 33,6 s | 59,8 s |
| final de torres | 5 | 4,9 s | 6,3 s | 11,6 s |

- **d20 é lento com a máquina ocupada:** de 5 s (final) a cerca de 30 s (abertura e meio-jogo). O Crivo mediu 26,4 s na abertura com MultiPV 3 e carga de 5,4
  a 5,7. Trate os números como ordem de grandeza.
- **Comprimento das variantes:** das 72 linhas observadas nos marcos, 71 tinham 14 meios-lances ou mais e 1 tinha só 2.
- **Padrões:** profundidade **20**, MultiPV **3**, tempo máximo **120 s** (cobre o pior caso medido, 73 s, com folga).
**Latência da barra com a análise profunda rodando** (o critério de "Concorrência"): app de verdade, banco temporário, 3 motores de fundo (`nice` 10),
`ENGINE_DEEP_NICE` 5, profunda em d24 com MultiPV 5, `GET /api/engine/eval` d14 com MultiPV 3, 24 posições por rodada, rodadas alternadas (sem, com, com, sem),
em 2026-12-12 das 20:02 às 20:05, com um QA de navegador e outros programas na máquina (carga de 1 minuto de 3,5 a 9,6). Uma execução.

| | N | mediana | p95 | máx |
|---|---|---|---|---|
| sem a análise profunda | 48 | 1,72 s | 3,51 s | 6,02 s |
| com a análise profunda (rodando em 48 de 48) | 48 | 1,78 s | 4,34 s | 5,47 s |

**Razão com/sem: mediana 1,04×, p95 1,24× (meta 1,5×, cumprida).** O teto absoluto de p95 < 3 s **não** foi cumprido nesta carga, **nem sem a análise profunda**
(3,51 s): vem da máquina ocupada e dos 3 motores de fundo, não dela.

- **Regra para o código:** montar a iteração completa a partir das linhas que o motor manda, uma a uma, e não do `analysis.multipv` agregado do python-chess,
  que junta profundidades diferentes.

## Testes do contrato (nomes e o que provam)

Motor falso, sem rede, salvo os marcados "real". O motor falso imita o padrão de impressão do Stockfish (cada variante reimprime todas as linhas, misturando
profundidades `d` e `d-1`, com `lowerbound`/`upperbound` só na linha em busca).

| Teste | Prova |
|---|---|
| `test_post_devolve_id_e_termina_com_tres_variantes` | o caminho feliz e o formato do objeto |
| `test_parametros_fora_da_faixa_dao_422_sem_fen_na_mensagem` | limites de `depth`, `multipv`, `fen` longa ou ilegal, inteiro em texto |
| `test_pedido_repetido_nao_roda_o_motor` | mesmo id na fila, rodando, terminado e parcial |
| `test_dez_pedidos_iguais_ao_mesmo_tempo_viram_uma_busca` | corrida na criação do id |
| `test_cache_mais_fundo_responde_sem_motor` | `depth` maior e `multipv` 5 guardado servem um pedido de 3; menor não serve |
| `test_multipv_3_nao_encolhe_o_conjunto_de_5` | "nunca encolhe" |
| `test_so_publica_iteracao_completa` | profundidades misturadas e linhas com bound não entram |
| `test_perda_usa_as_linhas_da_mesma_busca_e_quem_joga` | conta com as pretas na vez, sem arredondar antes |
| `test_mate_terminal_e_menos_lances_que_multipv` | casos de borda; terminal não abre motor nem conta na taxa |
| `test_variante_cortada_em_12_e_em_san` | formato da `pv` |
| `test_tempo_estourado_marca_partial_e_grava_o_que_completou` | limite de tempo e gravação no cache |
| `test_interativo_nao_grava_truncada_de_20_ou_mais` | o cache não serve profundidades misturadas |
| `test_cancelar_rodando_manda_stop_e_grava` | o motor é interrompido e a iteração completa vai ao cache |
| `test_cancelar_na_fila_nao_abre_motor` | cancelamento antes de rodar |
| `test_delete_libera_a_vaga_para_o_post_seguinte` | `DELETE` e `POST` em qualquer ordem, sem `deep_queue_full` |
| `test_abandono_sem_consulta_para_o_motor` | aba fechada (relógio falso) |
| `test_motor_mudo_e_morto_pela_vigia` | tempo máximo e `stop` ignorado |
| `test_segundo_pedido_espera_e_o_quarto_leva_429` | fila, ordem de chegada e `deep_queue_full` |
| `test_limite_de_buscas_por_minuto` | `deep_rate_limited` e `Retry-After`; cache e repetido não contam |
| `test_analise_profunda_presa_nao_trava_a_barra` | com o motor profundo trancado, `/api/engine/eval` responde `ready` |
| `test_cache_e_o_mesmo_do_motor_interativo` | uma instância só; o teto vale com os dois gravando |
| `test_queda_refaz_uma_vez_e_duas_falham` | queda do motor: a profundidade publicada não diminui com a busca nova recomeçando em d1; sem gravar; novo `POST` depois de `failed` |
| `test_motor_ausente_503_e_o_resto_funciona` | sem Stockfish |
| `test_id_desconhecido_ou_expirado_404` | reinício, expiração e teto de 32 |
| `test_desligar_fecha_o_processo` | nenhum processo sobra |
| `test_log_e_erros_sem_fen` | privacidade, inclusive o erro inesperado |
| `test_outro_site_leva_403_nas_tres_rotas` | proteção de origem |
| `test_corpo_grande_leva_413` | teto do corpo, com e sem `Content-Length` |
| `test_fen_ruim_ou_ilegal_da_422_invalid_fen` | mensagem fixa, sem a FEN |
| `test_rotas_devolvem_429_com_retry_after` | envelope e cabeçalho dos dois 429 |
| `test_rotas_devolvem_404_para_id_desconhecido` | envelope do 404 |
| `test_cancelar_pela_rota_responde_204_sem_corpo` | o `DELETE` |
| `test_motor_que_some_depois_do_post_vira_failed` | `engine_not_found` durante a busca |
| `test_processo_parado_fecha_depois_do_tempo_ocioso` | a memória volta |
| `test_erro_inesperado_do_interativo_tambem_nao_leva_a_fen` | o log do motor da etapa 8 |
| `test_config_da_analise_profunda` | padrões e faixas do `.env` |
| `test_real_menos_lances_que_multipv_tambem_publica` (real) | um lance legal com `MultiPV` 5 |
| `test_real_nasce_com_nice_em_todas_as_threads` (real) | `/proc/PID/task/*/stat` |
| `test_real_iteracao_completa` (real) | parar no meio: mesma profundidade em todas as linhas |
| `test_real_motor_mudo_e_morto` (real) | processo congelado é morto e a análise não trava a fila |
| `test_real_cancelada_grava_e_nao_encolhe` (real) | gravação da cancelada e a regra "nunca encolhe" |
| `test_real_desligar_nao_deixa_processo` (real) | `stop` e desligamento com o Stockfish instalado |

`tests/test_contrato_rotas.py` confere as três rotas contra o app (nenhuma fica em `NAO_IMPLEMENTADAS`).

## Em aberto / decisões

Decididas pelo Orkestrador, valendo até o dono dizer o contrário: profundidade padrão **20** e **sem** o botão no "Jogar livre" nesta etapa.

Para o dono, fora desta etapa: a revisão da partida, a árvore e `/api/engine/eval` mostram o melhor lance de posições que são puzzles. Se isso incomodar, é uma
decisão que atravessa as três telas, não só a análise profunda.

# Rating da partida — desempenho estimado por partida

Para cada lado de uma partida analisada: a precisão no método da curva, a precisão esperada para o rating do jogador, a diferença em pontos percentuais e, quando a publicação permite, um desempenho estimado em rating ("≈ N"). É uma rota nova e aditiva: `GameItem`, `GameDetail`, `Accuracy`, `classes`, `errors` e a lista de partidas (3 / 4 consultas) não mudam.

## Rota do rating da partida

| Rota | Para quê | Sucesso |
|---|---|---|
| `GET /api/game-ratings?ids=12&ids=13` | estimativa das partidas pedidas, na ordem pedida | `200` com `GameRatings` |

- `ids`: de 1 a 100 inteiros positivos (repetidos valem, e cada um gera um item). Sem `ids`, com mais de 100, com 0, negativo ou texto: `422`.
- Exige `CHESSCOM_USERNAME` (`409 user_not_configured`). Resposta com `Cache-Control: no-store`.
- Partida de outro usuário responde **igual** a inexistente: item `not_found`, nunca `404`.
- Nunca `500` por causa da curva: uma curva que não passa na validação vira `curve_invalid` em todos os itens.

## Resposta de GET /api/game-ratings

```json
{
  "version": "rp1.1.1.p1",
  "publication": "label",
  "publication_configured": "label",
  "anchor": "recorded",
  "median_adjust": 0.0,
  "mate_zero_compat_colab": false,
  "items": [
    {
      "game_id": 12,
      "status": "ok",
      "reason": null,
      "user": {
        "status": "ok", "reason": null,
        "anchor_rating": 640, "recorded_rating": 640,
        "accuracy": 71.4, "expected_accuracy": 64.2, "diff_pp": 7.2,
        "estimate": null, "bound": null, "floor_applied": false, "band": null,
        "curve_platform": "chesscom", "curve_depth": 14, "analysis_depth": 12,
        "warnings": ["depth_below_curve"]
      },
      "opponent": {
        "status": "unavailable", "reason": "no_rating",
        "anchor_rating": null, "recorded_rating": null,
        "accuracy": 58.9, "expected_accuracy": null, "diff_pp": null,
        "estimate": null, "bound": null, "floor_applied": false, "band": null,
        "curve_platform": "chesscom", "curve_depth": 14, "analysis_depth": 12,
        "warnings": ["depth_below_curve"]
      }
    }
  ]
}
```

| Campo | Significado |
|---|---|
| `version` | `rp1.<versão da curva>.p1`: código da estimativa, curva carregada (`invalid` se não carregou) e precisão |
| `publication` | o nível **efetivo** desta resposta: `off`, `label` ou `full` |
| `publication_configured` | o nível pedido em `RATING_PUBLICATION`; `full` com curva < 1.1 sai como `label` |
| `anchor` | `recorded` (rating gravado na partida, o padrão) ou `before_reconstructed` (ver "Âncora") |
| `median_adjust` | pontos somados à estimativa antes de arredondar (`RATING_MEDIAN_ADJUST`, padrão 0) |
| `mate_zero_compat_colab` | como o mate no tabuleiro foi contado: `false` com a curva 1.1 (a carregada), `true` só se a curva carregada for a 1.0 (ver "Mate no tabuleiro") |
| `items[].status`, `reason` | `ok` ou `unavailable` com o motivo do item (tabela abaixo); com motivo, `user` e `opponent` são `null` |
| `anchor_rating` | o rating usado como R na estimativa |
| `recorded_rating` | o rating gravado na partida (pode diferir do usado na âncora `before_reconstructed`) |
| `accuracy` | precisão do lado **no método da curva**, uma casa. **Não** é `GameItem.accuracy` (a exibida, média simples), que fica 13 a 17 pontos acima; na tela, use outro nome |
| `expected_accuracy`, `diff_pp` | precisão esperada para `anchor_rating` e a diferença, uma casa |
| `estimate` | múltiplo de 50, nunca abaixo de 100; só com `publication = full` |
| `bound` | `lower` = o desempenho foi **pelo menos** este número (saturou por cima); `upper` = **no máximo** este número (saturou por baixo ou bateu no piso); `null` sem saturação |
| `floor_applied` | `true` quando a conta deu menos de 100 e o número mostrado é 100 (vem com `bound = upper`) |
| `band` | faixa típica `{low, high}` = rating arredondado a 50 ± 250 (`low` nunca abaixo de 100); só com `full`. É a faixa típica das partidas, **nunca** "faixa de confiança" |
| `curve_platform`, `curve_depth` | curva usada (`chesscom`, d14) |
| `analysis_depth` | profundidade da análise gravada; abaixo da curva vem o aviso `depth_below_curve` |

Com o lado `unavailable`, `expected_accuracy`, `diff_pp`, `estimate`, `bound` e `band` são `null`. `accuracy` vem preenchida sempre que a precisão foi calculada (inclusive em `short_game` e `daily_not_in_sample`) e é `null` em `invalid_accuracy` quando o valor não é um número finito (uma precisão finita fora de 0 a 100 vem preenchida, com o mesmo motivo). `user` e `opponent` são independentes: o rating nulo de um lado não tira o outro.

### Motivos

| Nível | `reason` | Quando |
|---|---|---|
| item | `publication_off` | `RATING_PUBLICATION=off`: nada é calculado e o banco nem é consultado |
| item | `curve_invalid` | a curva não carregou ou não passou na validação |
| item | `not_found` | id inexistente ou de outro usuário |
| item | `not_analyzed` | sem análise gravada |
| item | `analysis_failed` | análise `failed` |
| item | `incomplete_evaluations` | lances fora de 1..n, avaliação vazia ou com cp e mate juntos, ou o depois de um lance diferente do antes do seguinte |
| lado | `daily_not_in_sample` | partida `daily`: a amostra da curva não tem esse ritmo |
| lado | `short_game` | menos de 20 meios-lances na partida (10 por lado), como na amostra da curva |
| lado | `no_rating` | sem rating âncora (nulo, ou sem partida anterior na âncora `before_reconstructed`) |
| lado | `rating_out_of_grid` | rating fora da grade da curva (Chess.com: 200 a 2900): não há extrapolação |
| lado | `invalid_accuracy` | precisão que não é número finito entre 0 e 100 |

## Publicação do rating da partida

`RATING_PUBLICATION` (`.env`), padrão **`label`**:

| Nível | O que a resposta traz |
|---|---|
| `off` | todo item `publication_off`, sem números |
| `label` | precisão, precisão esperada e diferença; `estimate`, `bound` e `band` nulos e `floor_applied` falso |
| `full` | também `estimate`, `bound`, `floor_applied` e `band`; **só** com uma curva de versão ≥ 1.1 (com a 1.0, a resposta sai `label` e `publication_configured` diz `full`) |

O app carrega a maior versão de curva disponível em `app/curva_precisao/` (hoje a 1.1; a 1.0 fica guardada) e aceita só as versões listadas em `ARQUIVOS_CURVA`; outra vira `curve_invalid` (`app/curva_precisao/ORIGEM.md`).

O padrão segue a regra de validação do plano. Com a curva 1.1, as medições passam em fidelidade, entrada, profundidade e resultado, mas falham em saturação (≈ 39% dos lados no limite), estabilidade e concordância de sinal com o Chess.com. Na tela, mostre "acima / em linha / abaixo do esperado" com a diferença em pp.

## A estimativa do rating da partida

`estimate = arredondar_50( R + λ · clip((precisão − esperada(R)) / inclinação(R), −1000, 1000) + median_adjust )`, com piso de 100.

- `esperada` e `inclinação` são interpoladas linearmente na grade da curva; λ = 0,285 no Chess.com com a curva 1.1 (0,273 na 1.0). O meio arredonda para cima.
- O desvio é limitado a ±1000 antes do λ, e um desvio de ±1000 ou mais vem com `bound`. Com a curva 1.1, o teto é 1000·λ ≈ ±285 (0,285 no Chess.com, 0,284 na Lichess); somado ao arredondamento a múltiplos de 50 (até 25), o número fica a no máximo cerca de **±300** pontos (até 310) do rating âncora.
- `RATING_MEDIAN_ADJUST` (até ±300) soma ao desvio e pode passar desse limite. O piso de 100 vale sempre, mesmo quando a conta dá menos.
- `estimate` é uma **estimativa** a partir da precisão de uma partida, não uma medida exata do rating.
- `median_adjust` fica em **0** enquanto a publicação for `label`, que não mostra a estimativa. Os −121 (Chess.com) e −52 (Lichess) aprovados vieram da curva 1.0, com o defeito do mate. Com a curva 1.1, a mediana de `estimate − R` nas partidas do app é cerca de +80 no Chess.com.

## Âncora do rating da partida

`RATING_ANCHOR`, padrão **`gravado`** (`anchor = recorded`): R é o rating gravado na partida, o mesmo tipo de rating com que a curva foi feita.

- **Limite honesto:** no Chess.com, o rating gravado (o do arquivo mensal da API) é o de **depois** da partida. Parte do resultado entra na âncora, assim como entrou na curva 1.0 e na 1.1. A precisão e o "acima / abaixo do esperado" valem como indicador do jogo, não como medida do resultado.
- `antes_reconstruido` (`anchor = before_reconstructed`), alternativa testada:
  - **usuário:** o rating gravado na partida anterior do mesmo usuário no mesmo ritmo;
  - **adversário:** o rating gravado dele menos a variação do usuário nesta partida (aproximação: as variações dos dois lados não são idênticas);
  - sem partida anterior, os dois lados ficam `no_rating`, sem chute.
  - Não vaza o resultado, mas é incoerente com a curva, que usou o rating de depois no Chess.com.

## Mate no tabuleiro (rating da partida)

A curva 1.0 conta a posição final em xeque-mate como perdida para as brancas, mesmo quando foram elas que deram o mate. Isso tira dezenas de pontos da precisão de quem vence dando mate de brancas. A curva 1.1 corrige isso.
- O app grava essa posição como `moves.eval_after_mate = 0`, sem sinal e sem chamar o motor; o mate vale para quem deu o mate, decidido pela cor que tem a vez.
- O modo acompanha a versão da curva carregada (`MATE_ZERO_COMPAT_POR_VERSAO` em `services/rating_partida.py`): corrigido com a 1.1 e reproduzindo o defeito só se a carregada for a 1.0, para ficar coerente com ela. A resposta informa em `mate_zero_compat_colab`.

## Consultas e custo do rating da partida

- **Com `label` ou `full`, 2 consultas por chamada**, qualquer que seja o número de ids:
  1. as partidas pedidas do usuário, com a análise (e, na âncora `before_reconstructed`, o rating anterior numa subconsulta);
  2. as 6 colunas de avaliação de `moves`, **só** das partidas pedidas já analisadas.
- Com `off` ou curva inválida: nenhuma consulta.
- Nada é gravado: a estimativa é calculada a cada chamada.
- Custo medido: ver o relatório da etapa. O gatilho para passar a gravar por partida é p95 > 150 ms com 100 ids.

## Privacidade do rating da partida

A resposta não traz FEN, PGN, lances, nome de adversário nem URL: só números por id.
