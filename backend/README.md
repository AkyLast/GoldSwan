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
| `app/api/` | rotas (`health`, `sync`, `analysis`, `stats`, `games`, `openings`, `repertoire`, `puzzles`, `training`), dependências e erros |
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
| `app/services/puzzles.py` | puzzles de uma partida: candidatos, regra do lance único, gravação |
| `app/services/temas.py` | tema tático por heurística (funções puras sobre python-chess) |
| `app/services/geracao_puzzles.py` | `PuzzleManager`: gera puzzles em segundo plano, um motor |
| `app/services/treino.py` | tentativas, caixas de Leitner, fila do dia, trilhas, estatísticas |
| `app/reclassificar.py` | recalcula perdas e fases sem o motor |
| `app/db/` | conexão e tabelas (`games`, `game_positions`, `repertoire_moves`, `archive_months`, `sync_info`, `game_analyses`, `moves`, `puzzles`, `training_progress`, `puzzle_attempts`) |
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

**Ainda fora**: reanálise em outra profundidade e o Explorador do Lichess.

## Puzzles e treino (etapa 5)

O contrato (rotas e regras) está em [`../docs/API.md`](../docs/API.md), seção "Etapa 5".

**A ideia**: cada erro do usuário (`moves.win_chance_loss` na classe mínima ou pior) é reanalisado. Só vira
puzzle se tiver **um único lance certo**; senão fica gravado como `discarded` com o motivo. O tema (`mate`,
`fork`, `skewer`, `pin`, `hanging`, `other`) sai de heurísticas em `services/temas.py`, uma função por regra.

**Lance único em dois passos** (`judge` e `confirm` em `services/puzzles.py`). MultiPV 2 em profundidade
rasa subestima o 2º lance (o caso do puzzle #47 do QA: `g1f2` valia +95 cp na prof. 14 e ~+330 na prof. 20).
Por isso: (1) `judge`, MultiPV 2 em `PUZZLE_DEPTH` (14), é o filtro barato; (2) quem passou é confirmado por
`confirm` em `PUZZLE_VERIFY_DEPTH` (18) com duas buscas de uma linha usando `searchmoves`: o melhor lance
sozinho e "todos os outros". A margem tem de continuar >= `PUZZLE_MARGIN`, senão `discarded` /
`not_unique_deep`. Escolhi `searchmoves` em vez de "profundidade + N": o 2º lance é medido de verdade, não
inferido. O #47 (`r6k/4N1pp/p4p2/P4N1P/1p2R3/8/2P4P/1Rbr2K1 w`) passa no passo 1 e cai no passo 2 (teste real).

**Critérios no `.env`** (`PUZZLE_MIN_CLASS`, `PUZZLE_MAX_PER_GAME`, `PUZZLE_MARGIN`, `PUZZLE_DEPTH`,
`PUZZLE_VERIFY_DEPTH`): entram na *versão de geração* (`PuzzleParams.version`, ex.: `1:mistake=10:3:10:14:18`;
a margem usa `repr`, sem perda: 10.000001 != 10), gravada em `game_analyses.puzzle_version` junto com os
puzzles da partida. Mudou um parâmetro e reiniciou: toda partida vira pendente e os puzzles são refeitos, sem
baixar nada. Mudou a regra de tema ou de descarte no código: aumente `PUZZLE_GEN_VERSION`. `PUZZLE_VERIFY_DEPTH`
menor que `PUZZLE_DEPTH` é recusado na subida.

**Geração** (`services/geracao_puzzles.py`): uma thread, um Stockfish, das partidas mais novas para as mais
antigas. Por partida: lê os lances e o `analyzed_at` (conexão fechada), usa o motor sem transação aberta, grava
os puzzles e a versão numa transação curta. É disparada quando o app sobe e a cada partida que a análise termina.
- **Corrida com reanálise**: a gravação começa por `UPDATE game_analyses ... WHERE game_id AND analyzed_at = <lido>`;
  se ninguém bateu (rowcount 0) levanta `StaleAnalysis`, faz rollback e a partida volta a pendente. Limite: `analyzed_at`
  tem granularidade de segundos; duas reanálises no mesmo segundo não se distinguem.
- **Motor que cai**: tenta de novo uma vez com motor novo; falhou de novo, a partida é pulada nesta execução. Terminou com
  puladas: `state="failed"`, `error="games_skipped"`, `skipped=N` (nunca `idle` com pendentes). A próxima execução tenta de novo.
- **Desligamento**: `stop()` marca `_closed`; depois disso `start()` não faz nada. O `lifespan` encerra a análise **antes**
  (é ela quem dispara a geração) e o motor é fechado fora do `_lock`.
- A thread só se declara terminada **dentro do `_lock`**, depois de olhar o banco outra vez: impede esquecer uma partida
  analisada no instante em que ela encerra.
- Custo medido (24 partidas sintéticas, Stockfish real): 2,3 s por partida, ~0,9 s por candidato (passo 1 + confirmação
  quando passa). A confirmação sozinha: ~0,7–1,0 s por candidato aprovado no passo 1.

**Reanálise zera a versão**: `AnalysisManager._save` grava `puzzle_version=""`. Os puzzles da partida são refeitos; os que
deixam de valer viram `discarded` (mantêm tema, solução e progresso; nada é apagado — o progresso só some se a solução de um
puzzle `ready` mudou). Se a reanálise falha, os puzzles dessa partida somem das rotas (filtro por análise `done`) e voltam
com ela. Candidato que o motor não conseguiu julgar não rebaixa o puzzle antigo.

**Treino** (`services/treino.py`): `load_overview` traz uma linha leve por puzzle (Core, sem ORM) e as regras (desbloqueio,
ordem da fila, caixas) ficam em Python. Com 10 mil puzzles: listas/fila/mapa ~0,2–0,25 s (o SQL cru já gasta ~0,09 s),
estatísticas ~0,06 s, `GET /api/puzzles/{id}` ~0,02 s (`load_single` conta só a trilha dele), tentativa ~0,08 s.
A tentativa só conta uma vez por dia e de forma atômica (`INSERT ... ON CONFLICT DO NOTHING` / `UPDATE ... WHERE last_counted_on`
conferindo `rowcount`), então duas abas ao mesmo tempo não contam duas vezes. As estatísticas incluem tentativas de puzzles
descartados depois.

**`kind`**: hoje só `own_mistake`. Colunas específicas desse tipo (`game_id`, `ply`, `loss`...) são opcionais
na tabela, para outros tipos entrarem sem migração destrutiva. As rotas de agregação ainda não filtram por tipo.

**Em testes**: `create_app(..., puzzle_engine_factory=lambda: motor)`, com um objeto que tenha `name`,
`new_game()`, `evaluate_lines(board, count) -> list[LineResult]`, `evaluate_moves(board, moves, depth)` e `close()` (veja `FakeLineEngine` em
`tests/puzzle_support.py`). Espere com `app.state.puzzle_manager.wait()`. O `with TestClient(app)` dispara a
geração ao subir: partidas semeadas com puzzles à mão precisam de `puzzle_version` igual à versão atual
(`PuzzleParams().version`), senão a geração as refaz. O tempo nas rotas vem do relógio injetado (`clock`).
