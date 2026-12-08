# Back-end do GoldFish

API FastAPI que baixa as partidas do Chess.com para um SQLite, calcula estatísticas de abertura e
analisa os lances com o Stockfish.
O contrato com o front está em [`../docs/API.md`](../docs/API.md).

## Instalar e rodar

Precisa do [uv](https://docs.astral.sh/uv/) (ele instala o Python 3.12 se faltar) e, para a análise, do
Stockfish (no Ubuntu: `sudo apt install stockfish`). Sem ele o resto funciona normalmente.

```bash
cp ../.env.example ../.env      # na raiz: preencha CHESSCOM_USERNAME
cd backend
uv sync                         # cria .venv e instala as dependências
uv run uvicorn app.main:create_app --factory --reload
```

A API sobe em `http://127.0.0.1:8000`; a documentação interativa fica em `/docs`.

```bash
curl -X POST http://127.0.0.1:8000/api/sync    # baixa as partidas em background
curl http://127.0.0.1:8000/api/sync            # acompanha o progresso
curl http://127.0.0.1:8000/api/stats/summary

curl -X POST "http://127.0.0.1:8000/api/analysis?limit=20"   # analisa as 20 mais recentes
curl http://127.0.0.1:8000/api/analysis                      # progresso
curl -X POST http://127.0.0.1:8000/api/analysis/stop         # parar (dá para continuar depois)
curl http://127.0.0.1:8000/api/stats/errors
curl http://127.0.0.1:8000/api/stats/worst-moves
```

Rode um único processo do servidor: o andamento da sincronização e da análise fica em memória.

## Onde cada coisa fica

| Caminho | Conteúdo |
|---|---|
| `app/main.py` | `create_app`: liga configuração, banco, serviços e rotas |
| `app/config.py` | leitura do `.env` da raiz |
| `app/schemas.py` | formatos das respostas |
| `app/api/` | rotas (`health`, `sync`, `analysis`, `stats`), dependências e erros |
| `app/services/chesscom.py` | cliente HTTP do Chess.com (User-Agent, espera em 429) |
| `app/services/partidas.py` | JSON do Chess.com → linha de `games`; o que é ignorado |
| `app/services/aberturas.py` | nome e família da abertura a partir do `ECOUrl` |
| `app/services/sincronizacao.py` | download em background e controle de meses |
| `app/services/estatisticas.py` | resumo e aberturas |
| `app/services/classificador.py` | chance de vitória, perda, classificação e fase (funções puras) |
| `app/services/stockfish.py` | conversa com o motor |
| `app/services/analise.py` | uma partida: do PGN aos lances avaliados |
| `app/services/fila_analise.py` | análise em background: fila, motores, parar, falhas |
| `app/services/estatisticas_erros.py` | resumo de erros e piores lances |
| `app/reclassificar.py` | recalcula perdas e fases sem o motor |
| `app/db/` | conexão e tabelas (`games`, `archive_months`, `sync_info`, `game_analyses`, `moves`) |
| `app/db/migrations/` | migrações do Alembic (histórico do esquema) |
| `data/treinador.db` | banco (criado ao subir; não vai para o git) |
| `tests/` | testes (`uv run pytest`) |

## Mudar o banco (migrações)

O esquema é versionado com [Alembic](https://alembic.sqlalchemy.org/). Ao subir, o app aplica
`upgrade head` no `DATABASE_URL` configurado; não é preciso rodar nada à mão.

Para criar uma migração depois de alterar `app/db/models.py`, dentro de `backend/`:

```bash
uv run alembic upgrade head                                  # banco na versão atual
uv run alembic revision --autogenerate -m "o que mudou"      # gera o arquivo em app/db/migrations/versions/
# leia e ajuste o arquivo gerado: o autogenerate não adivinha tudo (renomear coluna vira apagar + criar)
uv run alembic upgrade head                                  # aplica
uv run alembic check                                         # confirma que modelos e banco batem
```

Dê nome às constraints novas pelo padrão de `NAMING_CONVENTION` (é automático). Coluna `NOT NULL`
nova em tabela com dados precisa de `server_default`. Não edite uma migração que já foi commitada:
crie outra.

## Para entender o fluxo

`POST /api/sync` → `SyncManager` abre uma thread → lista os meses → baixa só os que não estão fechados
→ `to_game` converte cada partida → um commit por mês. Um mês é "fechado" um dia depois de terminar.

O banco guarda o PGN completo e o JSON original de cada partida, então a análise com Stockfish
não precisa baixar nada de novo.

## Testar sem rede

```python
app = create_app(
    Settings(username="alguem", database_url="sqlite:////caminho/temporario.db"),
    client_factory=lambda: ChessComClient(transport=httpx.MockTransport(handler), sleep=lambda _: None),
    clock=lambda: datetime(2026, 12, 8, tzinfo=UTC),
)
# depois de POST /api/sync, espere a thread:
app.state.sync_manager.wait()
```

Use um arquivo SQLite temporário, não `:memory:` (a sincronização roda em outra thread).

O motor também é injetável: `create_app(..., engine_factory=MotorFalso)`, com um objeto que tenha
`name`, `new_game()`, `evaluate(board) -> PositionResult` e `close()`. Para simular queda, levante
`EngineCrashed` em `evaluate`; para motor ausente, `EngineNotFound` na fábrica. Depois do
`POST /api/analysis`, espere com `app.state.analysis_manager.wait()`.

## Análise com Stockfish

O contrato (rotas e regras) está em [`../docs/API.md`](../docs/API.md).

**Configuração (`.env`)**

| Variável | Padrão | Uso |
|---|---|---|
| `STOCKFISH_PATH` | vazio | caminho do motor; vazio procura `stockfish` no PATH e depois `/usr/games/stockfish` |
| `ANALYSIS_DEPTH` | `12` | profundidade da busca, de 1 a 20 (15 leva quase 4 vezes mais que 12) |
| `ANALYSIS_WORKERS` | `2` | motores em paralelo, 1 thread cada (nesta máquina de 4 núcleos, mais que 2 quase não ajuda) |

**Tabelas (migração `0002`)**

- `game_analyses`: uma linha por partida processada: `game_id`, `status` (`done`/`failed`), mensagem de
  erro, versão do motor, profundidade e data.
- `moves`: um lance por linha, **dos dois jogadores**: `game_id`, `ply`, número, cor, SAN, UCI, FEN antes,
  `cp` e `mate` antes e depois, melhor lance (UCI e SAN), fase e perda de chance.

**Avaliação**: sempre do ponto de vista das **brancas**; cada linha tem `cp` **ou** `mate` preenchido
(`mate` positivo: as brancas dão mate). Cada posição é analisada uma vez só e vale como "depois" de um lance
e "antes" do seguinte. O motor recebe a sequência de lances, e não só a FEN, para enxergar repetições.

**Posições terminais** não vão para o motor:

- xeque-mate: `mate = 0`. Zero não tem sinal, mas o vencedor é sempre quem fez o lance (chance 100);
- afogamento, material insuficiente, 75 lances e quíntupla repetição: `cp = 0`.

Abandono e tempo esgotado não são terminais no tabuleiro: a última posição é analisada normalmente.

**Reclassificar sem reanalisar**: a classificação não é gravada; sai da perda de chance comparada com os
limites em `services/classificador.py`. Mudar um limite vale na hora (depois de reiniciar). Se a fórmula da
chance ou a regra de fase mudarem, `uv run python -m app.reclassificar` recalcula essas colunas a partir de
`cp`/`mate` e da FEN, sem abrir o Stockfish.

**Execução**: threads em background, como na sincronização; cada uma tem seu motor e grava uma partida por
transação. A fila é "partidas sem linha em `game_analyses`, mais recentes primeiro", por isso a análise é
retomável. Parar é conferido entre uma posição e outra. Se o motor cair, a partida é tentada mais uma vez;
caindo de novo, vira `failed`; três falhas de motor seguidas encerram a execução (`retry_failed=true` as
recupera). Ao desligar o servidor, a análise para e os motores são fechados. Cada posição tem uma trava de
30 s, para um motor travado não prender a fila; só é atingida em profundidades muito altas.

**Fora desta etapa**: tema tático, puzzles, visualização no tabuleiro e reanálise em outra profundidade.
