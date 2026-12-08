# API — Etapas 1 a 3

Contrato entre front e back.

- **Etapa 1** (baixar partidas, SQLite, estatísticas de abertura): aprovada e implementada em `backend/`.
- **Etapa 2** (análise com Stockfish e classificação de erros): aprovada e implementada em `backend/`.
  Não altera nada da etapa 1.
- **Etapa 3** (lista de partidas, tabuleiro e erros): aprovada e implementada em `backend/`.
  Está no fim do documento; só acrescenta, sem mudar as rotas anteriores.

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

O PGN do Chess.com traz `ECO` (código, ex.: `B70`) e `ECOUrl`, mas **não** traz header com o nome
(confirmado em dezembro de 2026 numa amostra de 119 partidas). Atenção: o campo `eco` do JSON do
Chess.com é uma URL, não o código.

- O nome sai do final do `ECOUrl`, sem a sequência de lances:
  `.../openings/Scandinavian-Defense-Mieses-Kotrc-Main-Line-4.g3-Nf6` → "Scandinavian Defense Mieses Kotrc Main Line".
- A família é o nome cortado no primeiro "Defense", "Game", "Opening", "Gambit", "Attack" ou "System".
  É uma aproximação e **fragmenta** algumas aberturas: o London System, por exemplo, pode aparecer
  espalhado em famílias como "London System", "Queens Pawn Opening" e "Indian Game". Fica assim até a
  etapa 4 (árvore de aberturas).
- Os nomes ficam em inglês e sem apóstrofos nem hífens originais (vêm assim da URL).
- Sem abertura identificável: `name: "Desconhecida"`, `eco: null`.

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
