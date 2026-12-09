# API — Etapas 1 a 4

Contrato entre front e back.

- **Etapa 1** (baixar partidas, SQLite, estatísticas de abertura): aprovada e implementada em `backend/`.
- **Etapa 2** (análise com Stockfish e classificação de erros): aprovada e implementada em `backend/`.
  Não altera nada da etapa 1.
- **Etapa 3** (lista de partidas, tabuleiro e erros): aprovada e implementada em `backend/`.
  Só acrescenta, sem mudar as rotas anteriores.
- **Etapa 4** (árvore de aberturas): aprovada e implementada em `backend/`. Está no fim do documento.
  Rotas novas; nas antigas o formato não muda, mas os nomes de abertura mudam.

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
