# API — Etapa 1

Contrato entre front e back. Cobre baixar partidas, salvar no SQLite e estatísticas básicas de abertura.
**Status: aprovado e implementado em `backend/`.**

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
| 405 | `method_not_allowed` | método não aceito no caminho |
| 409 | `user_not_configured` | `CHESSCOM_USERNAME` vazio |
| 409 | `sync_in_progress` | pediram sincronização com outra rodando |
| 422 | `invalid_parameter` | filtro inválido (inclui `from` depois de `to`) |
| 500 | `internal_error` | falha inesperada |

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
