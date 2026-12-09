# API — Etapas 1 a 5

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

## Como o front chega no back (desenvolvimento)

| Serviço | Endereço |
|---|---|
| Back (FastAPI) | `http://127.0.0.1:8000` |
| Front (Vite) | `http://localhost:5173` |

O front chama sempre caminhos relativos (`/api/...`) e o Vite repassa ao back. Assim não é preciso CORS.

```ts
// frontend/vite.config.ts
server: {
  port: 5173,
  proxy: { "/api": "http://127.0.0.1:8000" },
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
| 409 | `user_not_configured` | `CHESSCOM_USERNAME` vazio |
| 409 | `sync_in_progress` | pediram sincronização com outra rodando |
| 409 | `analysis_in_progress` | pediram análise com outra rodando (etapa 2) |
| 422 | `invalid_parameter` | filtro inválido (inclui `from` depois de `to`) |
| 500 | `internal_error` | falha inesperada |
| 503 | `engine_not_found` | Stockfish não encontrado ou não responde (etapa 2) |

Falhas do Chess.com (usuário inexistente, rate limit) acontecem dentro da sincronização em background,
então **não** viram erro HTTP: aparecem em `GET /api/sync`, no campo `error`.

**Banco vazio não é erro:** os endpoints de consulta respondem `200` com zeros, `null` e listas vazias.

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
  }
}
```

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
  }
}
```

**Erros:** `409 user_not_configured`, `422 invalid_parameter`.

---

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
    { "name": "Sicilian Defense", "eco": "B70", "color": "black", "games": 38, "wins": 17, "draws": 3, "losses": 18, "score": 0.4868 },
    { "name": "Caro Kann Defense", "eco": "B12", "color": "black", "games": 21, "wins": 11, "draws": 1, "losses": 9, "score": 0.5476 }
  ]
}
```

`eco` é o código **mais frequente** do grupo (um grupo pode reunir vários).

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
  "params": { "limit": 100, "time_class": "rapid", "retry_failed": false },
  "progress": { "games_total": 100, "games_done": 12, "games_failed": 0 },
  "error": null,
  "engine": { "available": true, "version": "Stockfish 16", "depth": 12 },
  "pending_games": 3088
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
      "analysis_status": "done",
      "errors": { "inaccuracies": 3, "mistakes": 1, "blunders": 2 }
    }
  ]
}
```

- `total` é o número de partidas que passam nos filtros (para a paginação).
- `errors` conta só os lances do usuário; é `null` quando `analysis_status` não é `done`.
- `user_rating`, `opponent_rating` e `eco` podem ser `null`.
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
      ]
    }
  ],
  "index": { "state": "idle", "total_games": 3200, "pending_games": 0 }
}
```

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
  "progress": null
}
```

| Campo | Significado |
|---|---|
| `kind` | tipo do puzzle; hoje sempre `own_mistake` |
| `fen`, `color` | posição antes do erro; `color` é quem joga (o usuário): orienta o tabuleiro |
| `last_move` | lance do adversário que levou à posição, para destacar; `null` se não houver (usuário de brancas no lance 1) |
| `phase` | `opening`, `middlegame` ou `endgame` |
| `theme` | `mate`, `fork`, `skewer`, `pin`, `hanging` ou `other` |
| `loss`, `classification` | perda do erro original, em pontos, e a classe **calculada na consulta** (pode ser `null` se os limites mudaram depois) |
| `opening` | ver "Fase, abertura e tema"; `null` fora dos 40 primeiros meios-lances |
| `locked` | `true` se ainda não está desbloqueado na trilha (não impede tentar) |
| `progress` | `null` = novo; senão o objeto abaixo |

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
    "end_time": "2026-12-02T20:15:00Z", "opponent": "adversario", "result": "loss", "time_class": "rapid"
  },
  "engine": { "version": "Stockfish 16", "depth": 14 }
}
```

`game` e o `ply` do puzzle permitem abrir a partida no lance do erro (`GET /api/games/{id}`). Puzzle `discarded` **não existe**
para a API (`404`).
**Erros:** `404 puzzle_not_found` (inexistente, descartado ou de partida de outro usuário), `409 user_not_configured`,
`422 invalid_parameter` (`id` que não é número, `today` inválido).

## POST /api/puzzles/{id}/attempts

Registra uma tentativa. Corpo: **ou** `move` **ou** `give_up`, e `today` opcional.

```json
{ "move": "g7g6", "today": "2026-12-09" }
```

```json
{ "give_up": true }
```

- `move`: lance em UCI (`e2e4`; promoção com a letra, `e7e8q`; roque como `e1g1`; maiúsculas são aceitas). Validado no servidor contra
  o FEN do puzzle. Lance ilegal **não é tentativa**: `422 illegal_move`, nada é gravado.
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
  "today": "2026-12-09"
}
```

Resposta, **erro** (`correct: false`, lance legal mas não é a solução): `solution`, `line` e `mistake` vêm
`null`, para o usuário **poder tentar de novo**; `counted` diz se este erro foi o que valeu no dia.
Quem desiste (`give_up`) recebe a solução, `correct: false`, `gave_up: true`, `move: null`.

| Campo | Significado |
|---|---|
| `correct` | `move` é igual a `solution` |
| `counted` | `true` se esta foi a primeira tentativa do dia do puzzle e mexeu na caixa |
| `solution`, `line` | só em acerto ou `give_up`; `line` começa pela solução (variação principal do motor) |
| `mistake` | o lance que o usuário jogou na partida (só junto da solução) |
| `progress` | estado **depois** desta tentativa (o novo, se contou) |

**Erros:** `404 puzzle_not_found`, `409 user_not_configured`, `422 illegal_move` (lance ilegal na posição),
`422 invalid_parameter` (UCI malformado, corpo errado, `today` inválido).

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
      "due": 3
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
- Mapa vazio: `trails: []` e zeros. **Erros:** `409 user_not_configured`, `422 invalid_parameter`.

## GET /api/training/stats

Estatísticas simples de treino. Query: `days` (1 a 90, padrão 30) e `today`. Só tentativas **contadas**, de **todos** os puzzles, inclusive os que depois foram descartados numa regeração (o histórico de treino não some); o tema é o gravado no puzzle.

```json
{
  "generation": { "state": "idle", "total": 420, "pending": 0, "error": null, "skipped": 0 },
  "today": "2026-12-09",
  "reviewed": 48,
  "correct": 33,
  "accuracy": 0.6875,
  "streak_days": 4,
  "by_day": [ { "date": "2026-12-08", "reviewed": 10, "correct": 7 }, { "date": "2026-12-09", "reviewed": 6, "correct": 5 } ],
  "by_theme": [ { "theme": "hanging", "reviewed": 20, "correct": 11, "accuracy": 0.55 } ]
}
```

`reviewed`/`correct`: tentativas contadas na janela; `accuracy` = `correct / reviewed` (`null` sem
tentativas). `streak_days`: dias seguidos com ao menos uma tentativa contada, terminando em `today`
(ou em ontem, se hoje ainda não treinou). `by_day`: todos os dias da janela, com zeros, do mais antigo ao mais novo.
`by_theme`: só temas com tentativa (puzzle descartado mantém o tema que tinha). Sem treino ainda: zeros, `accuracy: null`, listas com os dias zerados
(`by_theme: []`).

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
| tabela `puzzles` | `id`; `kind` (texto, padrão `own_mistake`); `game_id` (FK, `ON DELETE CASCADE`, **nulo** para tipos sem partida); `ply` (nulo idem); único `(kind, game_id, ply)`; `status` (`ready`\|`discarded`); `discard_reason` (nulo se `ready`); `fen`, `epd`, `color`, `phase`, `theme`; `loss` (cópia de `moves.win_chance_loss`, nulo se não houver); `mistake_uci`, `mistake_san`; `last_move_uci`, `last_move_san` (nulos se não há); `solution_uci`; `line_uci` (UCI separados por espaço); `eval_best_cp`/`eval_best_mate`, `eval_second_cp`/`eval_second_mate` (**brancas**, um dos dois, como em `moves`); `opening_line` (UCI com vírgulas, nulo se `ply` > 40); `engine_version`, `depth` (nulos se não houve motor), `generation` (versão de geração do puzzle), `generated_at` |
| índices de `puzzles` | `(status, phase, theme)`; `(epd)`; `(game_id)` |
| tabela `training_progress` | `puzzle_id` (PK e FK, `CASCADE`); `box` (1 a 5); `due_on` (data); `attempts`, `hits` (só contadas); `first_seen_on`, `last_counted_on` (datas); `updated_at` |
| índice de `training_progress` | `(due_on)` |
| tabela `puzzle_attempts` | `id`; `puzzle_id` (FK, `CASCADE`); `attempted_at` (UTC); `attempted_on` (data usada); `move_uci` (nulo em `give_up`); `result` (`correct`\|`wrong`\|`gave_up`); `counted` (bool) |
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
