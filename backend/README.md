# Back-end do GoldFish

API FastAPI que baixa as partidas do Chess.com para um SQLite, calcula estatísticas de abertura,
analisa os lances com o Stockfish, entrega as partidas lance a lance para o tabuleiro e monta a árvore de
aberturas com o repertório do usuário.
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

curl "http://127.0.0.1:8000/api/games?limit=5"                # lista de partidas
curl http://127.0.0.1:8000/api/games/1                        # lances de uma partida
curl -X POST http://127.0.0.1:8000/api/games/1/analysis       # analisar só ela, já

curl "http://127.0.0.1:8000/api/openings/ranking?color=white"                 # aberturas por família
curl "http://127.0.0.1:8000/api/openings/position?color=white&line=d2d4,d7d5" # um nó da árvore
curl -X PUT http://127.0.0.1:8000/api/repertoire -H 'Content-Type: application/json' \
     -d '{"color":"white","line":["d2d4","d7d5"],"move":"c1f4"}'              # marcar um lance
curl "http://127.0.0.1:8000/api/repertoire/deviations?color=white"            # onde você desviou
```

Rode um único processo do servidor: o andamento da sincronização, da análise e do preenchimento fica em memória.

## Onde cada coisa fica

| Caminho | Conteúdo |
|---|---|
| `app/main.py` | `create_app`: liga configuração, banco, serviços e rotas |
| `app/config.py` | leitura do `.env` da raiz |
| `app/schemas.py` | formatos das respostas |
| `app/api/` | rotas (`health`, `sync`, `analysis`, `stats`, `games`, `openings`, `repertoire`), dependências e erros |
| `app/services/chesscom.py` | cliente HTTP do Chess.com (User-Agent, espera em 429) |
| `app/services/partidas.py` | JSON do Chess.com → linha de `games`; o que é ignorado |
| `app/services/aberturas.py` | base de teoria: posições, nomes e regra de família |
| `app/services/indice.py` | uma partida: do PGN ao nome, às posições e à saída da teoria |
| `app/services/preenchimento.py` | indexa em segundo plano as partidas já salvas |
| `app/services/linha.py` | a "linha" (lances desde o início) que identifica uma posição |
| `app/services/arvore.py` | ranking, uma posição da árvore e as partidas dela |
| `app/services/repertorio.py` | marcas de repertório e desvios |
| `app/aberturas_base/` | cópia versionada de `lichess-org/chess-openings` (CC0; ver `ORIGEM.md`) |
| `app/services/sincronizacao.py` | download em background e controle de meses |
| `app/services/estatisticas.py` | resumo e aberturas |
| `app/services/classificador.py` | chance de vitória, perda, classificação e fase (funções puras) |
| `app/services/stockfish.py` | conversa com o motor |
| `app/services/analise.py` | uma partida: do PGN aos lances avaliados |
| `app/services/fila_analise.py` | análise em background: fila, motores, parar, falhas |
| `app/services/estatisticas_erros.py` | resumo de erros e piores lances |
| `app/services/consulta_partidas.py` | lista paginada e detalhe (lances e FENs saem do PGN) |
| `app/reclassificar.py` | recalcula perdas e fases sem o motor |
| `app/db/` | conexão e tabelas (`games`, `game_positions`, `repertoire_moves`, `archive_months`, `sync_info`, `game_analyses`, `moves`) |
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
retomável. Parar esvazia a fila e é conferido entre uma posição e outra. Se o motor cair, a partida é tentada mais uma vez;
caindo de novo, vira `failed`; três falhas de motor seguidas encerram a execução (`retry_failed=true` as
recupera). Ao desligar o servidor, a análise para e os motores são fechados. Cada posição tem uma trava de
30 s, para um motor travado não prender a fila; só é atingida em profundidades muito altas.

**Pedido de uma partida** (`POST /api/games/{id}/analysis`): ela vai para a frente da fila. Para não haver
corrida, a fila, as partidas nos motores, o número de threads e o estado só mudam com o mesmo cadeado:

- uma partida sai da fila e entra "no motor" de uma vez, e só sai do motor **depois** do commit;
- uma thread só termina se, com o cadeado, a fila estiver vazia (um pedido que chegue enquanto o motor
  fecha ainda é atendido por ela);
- quem lê a situação consulta primeiro a memória (`queue_states`) e depois o banco, nessa ordem. Ao
  contrário, uma partida recém-gravada poderia parecer `pending` por um instante.

**Lista de partidas**: sempre três consultas (total, página e contagem de erros), sem uma consulta por partida.

## Árvore de aberturas e repertório

O contrato (rotas e regras) está em [`../docs/API.md`](../docs/API.md), seção "Etapa 4".

**A ideia**: uma posição é a sua EPD (os 4 primeiros campos da FEN). Para cada partida, `game_positions`
guarda uma linha por posição visitada (até 40 meios-lances) com o lance feito nela. A árvore é uma consulta
"todas as linhas com esta EPD", somada na hora: não há tabela de totais, e por isso os filtros e as
transposições saem de graça.

**Tabelas (migração `0003`)**

- `game_positions`: `game_id`, `ply`, `epd`, `uci`, `san`; índice por `epd`.
- `repertoire_moves`: um lance por `(username, color, epd)`, com a linha usada ao marcar.
- colunas novas em `games`: `index_version`, `family_line`, `theory_plies` e `theory_exit_*`.

A migração só acrescenta colunas e tabelas (cerca de 1 s com 10 mil partidas). O preenchimento é separado.

**Preenchimento** (`services/preenchimento.py`): uma thread iniciada quando o app sobe. Lê um lote de 100
partidas, calcula sem transação aberta e grava numa transação curta, para a sincronização e a análise
conseguirem escrever no meio. A partida só ganha `index_version` junto com as posições, então parar a
qualquer momento é seguro. Desligar o servidor espera no máximo 2 s.

**Mudou a base ou a regra de nome/posições?** Aumente `INDEX_VERSION` em `services/indice.py`: as partidas
são reindexadas na próxima subida, sem baixar de novo.

**Em testes**: o preenchimento começa com `with TestClient(app)`; espere com
`app.state.index_manager.wait()`. Partidas inseridas à mão com nomes inventados precisam de
`index_version=INDEX_VERSION`, senão são recalculadas a partir do PGN. Para criar partidas já indexadas,
use `indice.apply_index(game)`.

**Ainda fora**: tema tático, puzzles, reanálise em outra profundidade e o Explorador do Lichess.
