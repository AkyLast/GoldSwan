# Back-end do GoldFish

API FastAPI que baixa as partidas do Chess.com para um SQLite, calcula estatísticas de abertura,
analisa os lances com o Stockfish, entrega as partidas lance a lance para o tabuleiro e monta a árvore de
aberturas com o repertório do usuário.
O contrato com o front está em [`../docs/API.md`](../docs/API.md).

## Instalar e rodar

> **Só quer usar o app?** Use o Docker: `docker compose up -d --build` na raiz (guia no [`../README.md`](../README.md)).
> Esta seção é para desenvolver o back sem Docker. No Docker a imagem é a [`Dockerfile`](Dockerfile) desta pasta
> (Python 3.12, Stockfish 19 oficial com o do Debian de reserva, uv com `--frozen --no-dev`, usuário sem privilégios); o `DATABASE_URL` e o
> `STOCKFISH_PATH` e o `STOCKFISH_FALLBACK_PATH` do `.env` são ignorados lá (o `docker-compose.yml` fixa o banco em `/data` e usa o motor da imagem).

Precisa do [uv](https://docs.astral.sh/uv/) (ele instala o Python 3.12 se faltar) e, para a análise, do
Stockfish: o 19 oficial ([como instalar](../README.md#o-motor-stockfish)) ou o do sistema (`sudo apt install stockfish`). Sem ele o resto funciona normalmente.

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

### Medida de desempenho com bancos grandes (opcional)

Os testes de tempo do índice (`tests/test_fase3_indice.py`) precisam de bancos SQLite sintéticos grandes
(`m900.db` e `m3000.db`) que não ficam no repositório. Para rodá-los, aponte a variável de ambiente
`GOLDFISH_MEDIDA_DIR` para a pasta que contém esses arquivos; o teste só abre cópias de leitura deles.
Sem a variável (como no CI do GitHub, que nunca a define) esses testes são pulados, e o resto da suíte
não depende deles.

```bash
GOLDFISH_MEDIDA_DIR=/pasta/com/os/bancos .venv/bin/python -m pytest tests/test_fase3_indice.py -q
```

### Testes com rótulos locais (opcional)

`tests/test_brilhante_rotulos_locais.py` e `tests/test_classes_rotulos_locais.py` conferem as regras de classe
contra casos reais guardados fora do repositório (`casos_brilhante.json` e `casos_erro.json`). Para rodá-los,
aponte `GOLDFISH_ROTULOS_DIR` para a pasta que contém esses arquivos. Sem a variável (como no CI, que nunca a
define) os dois arquivos são pulados.

```bash
GOLDFISH_ROTULOS_DIR=/pasta/com/os/casos .venv/bin/python -m pytest tests/test_brilhante_rotulos_locais.py -q
```

## Análise com Stockfish

O contrato (rotas e regras) está em [`../docs/API.md`](../docs/API.md).

**Configuração (`.env`)**

| Variável | Padrão | Uso |
|---|---|---|
| `STOCKFISH_PATH` | vazio | caminho do motor; vazio procura `stockfish` no PATH e depois `/usr/games/stockfish` |
| `STOCKFISH_FALLBACK_PATH` | vazio | reserva, usada só quando o principal não abre |
| `ANALYSIS_DEPTH` | `12` | profundidade da busca, de 1 a 20 (15 leva quase 4 vezes mais que 12) |
| `ANALYSIS_WORKERS` | `2` | motores em paralelo, 1 thread cada (nesta máquina de 4 núcleos, mais que 2 quase não ajuda) |
| `ANALYSIS_MODE` | `full` | `full` (versão de análise 2: nove classes) ou `fast` (versão 1); `?mode=` da rota vale mais |
| `CLASS_*` | ver `.env.example` | cortes das classes novas; valem na consulta, sem reanalisar |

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

## Catálogo de puzzles do Lichess (opcional)

O app não baixa nada. Baixe `lichess_db_puzzle.csv.zst` (CC0) em <https://database.lichess.org/> para qualquer
pasta e importe uma parte dele, dentro de `backend/`:

```bash
uv run python -m app.importar_lichess CAMINHO        # .csv.zst, .csv ou - (entrada padrão)
uv run python -m app.importar_lichess CAMINHO --ensaio   # só conta, sem abrir o banco
uv run python -m app.importar_lichess CAMINHO --por-abertura 100   # cota por família de abertura (0 desliga)
```

No Docker: `docker compose run --rm -v "/pasta:/in:ro" api python -m app.importar_lichess /in/lichess_db_puzzle.csv.zst`.

Padrão: até 500 puzzles em cada um dos 42 temas, divididos entre faixas de 200 pontos de rating de 600 a 2599,
com popularidade 90 ou mais, 1000 partidas ou mais e desvio de rating até 90, mais a cota de 100 por família de
abertura (cerca de 29 mil puzzles; 21 mil só pelos temas com `--por-abertura 0`; a importação real levou 88 s). Tudo é ajustável: `--por-tema`, `--rating`, `--popularidade-min`, `--partidas-min`,
`--desvio-max`, `--semente` e `--sha256` (recusa um arquivo diferente do esperado).

Cada puzzle escolhido é conferido com o `python-chess` (posição, lances legais e mate quando a tag promete).
Rodar de novo troca o catálogo; o que você já treinou fica. O arquivo do Lichess nunca entra no repositório.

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

## Dicas com LLM (etapa 6)

O contrato (rotas, resumo, regras de validação) está em [`../docs/API.md`](../docs/API.md), seção "Etapa 6".

**A ideia em uma linha**: o LLM só *interpreta* números que o servidor já calculou; o servidor confere tudo o que o
modelo devolve. Nada é enviado sem o clique em "Gerar dicas", e o texto exato do que seria enviado está em
`GET /api/tips/summary`. Desligado por padrão (`LLM_PROVIDER=none`): o resto do app não muda.

### Configurar (`.env`)

| Variável | Para quê |
|---|---|
| `LLM_PROVIDER` | `none` (padrão), `openai_compat` (Ollama, LM Studio, vLLM, OpenAI...) ou `anthropic` |
| `LLM_MODEL`, `LLM_BASE_URL`, `LLM_API_KEY` | o que o provedor pede; veja os comentários no `.env.example` |
| `LLM_TIMEOUT_SECONDS`, `LLM_MAX_OUTPUT_TOKENS` | espera máxima (1–600) e limite de tokens da resposta (200–21000, padrão 16000: o pensamento do modelo gasta o mesmo limite) |
| `TIPS_MAX`, `TIPS_KEY_POSITIONS` | máximo de dicas (1–10) e posições-chave com FEN no resumo (0–20; 0 = nenhuma) |

Exemplos: Ollama local `LLM_PROVIDER=openai_compat`, `LLM_BASE_URL=http://localhost:11434/v1`, `LLM_MODEL=llama3.1`
(destino em `localhost`: não pede confirmação de envio). Anthropic: `LLM_PROVIDER=anthropic` e `LLM_API_KEY=...`
(modelo padrão `claude-sonnet-5-5`). "Local" é **só loopback** (`localhost`, `127.0.0.0/8`, `::1`): um servidor na sua rede
interna conta como remoto e pede `confirm_send`. `http://` com chave para fora da máquina é recusado
(`problem: insecure_base_url`): use `https://`.

### Onde cada coisa fica

| Arquivo | O que faz |
|---|---|
| `services/dicas_resumo.py` | monta o resumo **determinístico** (JSON canônico, hash, estimativa de tokens, corte por orçamento) e o cache de leitura |
| `prompts/dicas_v2.md` + `services/dicas.py` | prompt versionado em pt-BR (a v2 é a atual; a `dicas_v1.md` fica para o histórico); lote, reaproveitamento por hash, ações resolvidas pelo servidor, voto |
| `services/dicas_validacao.py` | as regras anti-alucinação (abaixo) |
| `services/llm.py` | configuração e os dois clientes HTTP (`httpx`, sem SDK), redação da chave |
| `services/geracao_dicas.py` | `TipsManager`: geração em segundo plano, uma por vez, estado em memória |
| `api/tips.py` | as rotas |

### Por que o modelo só devolve ids

Cada item citável do resumo tem um `id` (`phase.opening`, `trail.middlegame.fork`, `opening.white.london-system`, `kp.3`...).
O modelo cita ids; **o servidor** monta o destino do botão (partida e lance, linha da abertura, trilha) e o texto fixo
do botão. Assim o modelo não consegue mandar o usuário para uma partida ou posição que não existe, e FEN/UCI não
precisam voltar na resposta.

### Regras de descarte (cada uma tem teste em `tests/test_dicas_validacao.py`)

A dica **inteira** é descartada (rigor alto, não se conserta texto): `malformed` (campos/tipos/tamanhos),
`unknown_source` (id que não está no resumo), `unknown_action` (ação ou `ref` inexistente), `number_not_in_summary`
(número no texto sem correspondente no resumo, tolerância 0,05; aceita arredondar para 0/1/2 casas, porcentagem e
"1.200"/"27,4"; inteiros de 0 a 3 são livres), `move_not_in_summary` (lance em SAN de peça ou roque que não aparece
nas strings do resumo, ou qualquer FEN) e `over_limit` (acima de `TIPS_MAX`, depois de ordenar por prioridade).
Resposta que não é JSON válido, ou em que nenhuma dica sobrou, ganha **uma** nova tentativa (com um aviso no fim da
mensagem); falhando de novo: `invalid_response` / `no_valid_tips`. Erro de rede, de chave ou tempo esgotado **não** é
repetido (gastaria outra chamada para o mesmo erro).

### Provedores (formato conferido na documentação de cada API)

- `openai_compat`: `POST {base}/chat/completions`, `Authorization: Bearer` só se houver chave, `max_completion_tokens` em
  `api.openai.com` e `max_tokens` nos outros (Ollama/LM Studio/vLLM); texto em `choices[0].message.content`.
- `anthropic`: `POST {base}/v1/messages`, cabeçalhos `x-api-key` e `anthropic-version: 2026-10-21`; texto nos blocos
  `type: "text"` de `content`.
- Nenhum dos dois leva `temperature` (modelos novos rejeitam). Sem `response_format`/`tools`: o JSON é pedido no prompt
  e conferido pelo servidor, o que funciona em qualquer servidor compatível.
- Anthropic: `output_config: {effort: low}` só para os modelos que o aceitam (`supports_effort`: família 5, Opus 4.6–4.8,
  Sonnet 4.6); Haiku 4.5 e anteriores recusam o campo. `stop_reason` `max_tokens` e `refusal` (OpenAI: `length`, `refusal`,
  `content_filter`) viram `provider_truncated` e `provider_refused`, sem nova tentativa.
- **Proxy:** destino local usa `httpx.Client(trust_env=False)` (um `HTTP_PROXY` não leva o resumo de `localhost` para fora);
  destino externo respeita `HTTPS_PROXY`/`NO_PROXY` e o `/status` avisa em `destination.via_proxy`. Conexão 10 s, leitura
  `LLM_TIMEOUT_SECONDS`. Redirecionamento nunca é seguido.
- **O que pode ter saído:** `ConnectError`/`ConnectTimeout` = nada saiu (`data_may_have_been_sent: false`); qualquer falha depois de
  aberta a conexão (`ReadError`, `RemoteProtocolError`, erro HTTP...) = pode ter saído.
- **Logs:** uma linha INFO por chamada (`provider`, `model`, resultado, duração, bytes). Nada de corpo, FEN ou chave.

### A chave nunca aparece

`LLMConfig.api_key` e `Settings.llm_api_key` têm `repr=False`; a mensagem de erro do provedor passa por `redact` (troca a
chave por `***` e corta em 200 caracteres); o erro do `httpx` é descartado (o `LLMError` é levantado **fora** do `except`,
então `__cause__` e `__context__` ficam vazios e o traceback não carrega a URL/cabeçalhos); o log de erro inesperado passa
por `scrub`; a chave não vai para o banco (só `provider` e `model`). `tests/test_dicas_chave.py` provoca cada falha com a
chave dentro do corpo do erro e varre respostas, `caplog` em DEBUG, repr, traceback e os bytes do arquivo do banco.

### Geração em segundo plano

`POST /api/tips/generate` responde `202` e a thread faz o resto (ou `200` com `reused: true`, que **não** é uma geração: devolve
`generation` neutro e esquece o `result` da anterior); o front consulta `generation` em `GET /api/tips/status`.
Uma por vez (`start()` decide dentro do `_lock`, a rota só adianta o erro). **Nenhuma transação fica aberta durante a
chamada ao provedor** (que pode levar minutos): lê o banco, fecha, chama, e grava o lote numa transação curta; por isso
não há `database is locked` (há teste escrevendo no banco no meio da chamada). `stop()` marca `_closed` e a thread é
`daemon`: desligar o app não espera o provedor. Falha não apaga as dicas antigas.

### Custo do resumo e o cache de leitura

Medido com 10 mil partidas analisadas sintéticas (600 mil lances, 10 mil puzzles): montar o resumo ~2,3 s, quase tudo
nos `GROUP BY` sobre `moves`. Para `GET /summary` e `GET /tips` (`outdated`) há o `SummaryCache`: reaproveita enquanto a
impressão digital do banco (`fingerprint`: contagens, **soma de `win_chance_loss`**, puzzles por status...) não muda; medido
**~230 ms** quente (a soma sobre os lances é quase tudo disso). A **geração nunca lê o cache, mas grava nele** o que montou:
uma mudança que a impressão digital não vê custa no máximo UM `409 summary_changed`, que já devolve o hash novo. Se um dia o banco for maior, a saída é uma tabela agregada
mantida na análise; não valia a complexidade agora.

### Testar sem rede

Nenhum teste fala com provedor real. `tests/dicas_support.py` tem `FakeLLM` (devolve textos programados, grava as chamadas,
pode levantar `LLMError`) e `build_tips_app`. Por padrão `build_app(...)` usa `ForbiddenLLM`, que **falha** se qualquer
código chamar o provedor sem que o teste tenha pedido. Os clientes de verdade são testados com `httpx.MockTransport`
(`tests/test_llm_clientes.py`: URL, cabeçalhos, corpo, parse e erros).

```bash
.venv/bin/python -m pytest tests/test_dicas_*.py tests/test_llm_clientes.py tests/test_migracao_0005.py tests/test_config_dicas.py -q
```

### Cuidados que já mordemos

- **Docker:** dentro do container `localhost` é o container, então um modelo no seu computador é `http://host.docker.internal:PORTA/v1`; como isso não é loopback, o app o trata como destino externo e pede `confirm_send` (de propósito). `docker compose restart` não relê o `.env`: use `docker compose up -d`. Os arquivos de Docker são conferidos sem o daemon por `tests/test_docker_estatico.py`; o build real está em `../docs/docker-verificacao.md`.

- **Nunca rode `alembic`, `python -m app...` ou o app sem `DATABASE_URL` apontando para fora de `backend/data/`**: o padrão
  (`sqlite:///data/treinador.db`) cria `backend/data/treinador.db` no diretório atual. Para conferir migração use
  `DATABASE_URL=sqlite:////tmp/x.db`. Nenhum teste usa o padrão: o `conftest.py` tem um fixture automático que falha, pelo nome do teste, se `backend/data/` for criado.
- Lista `{"tips": []}` é sucesso sem lote, não `no_valid_tips`.
- Dicas são por `username` (colunas e filtros); o número do lote é global.
- **Mudar o texto do prompt = arquivo novo + `PROMPT_VERSION` novo** (`dicas_v3.md`...). Nunca edite o arquivo de uma versão já usada: o
  lote guarda só o número da versão, e o reaproveitamento só vale para a mesma versão. Os lotes antigos não são apagados.
  O prompt só pede (glossário, diversidade, ação coerente com a fonte); **quem garante é o validador**, que não mudou. Antes de
  citar um campo no glossário, confira que ele existe no resumo: `tests/test_dicas_prompt_v2.py` falha se o prompt falar de campo inexistente.
- O resumo traz os nomes de abertura em inglês (`family`) e o prompt manda copiá-los como estão; traduzir exigiria um mapa no servidor.
- **Booleano de corpo é `StrictBool`**: `bool` do pydantic aceita `"yes"`, `"on"`, `"true"` e `1` como verdadeiro. Em `confirm_send` isso
  seria enviar dados sem o usuário ter dito sim. Todo campo booleano de corpo (`confirm_send`, `force`, `give_up`) é estrito.
- **Todo inteiro de rota/consulta tem teto** (`2**63 - 1`): sem ele o SQLite levanta `OverflowError` e o usuário vê 500. O teste
  `test_nenhum_parametro_inteiro_sem_teto_no_openapi` varre o OpenAPI e pega o próximo que esquecermos.
- **O logger `app` precisa de nível INFO**: num `uvicorn` normal ele herda WARNING do raiz e o log por chamada do LLM sumia.
  `app/logging_setup.py` põe INFO e só adiciona handler se ninguém tiver um (sem duplicar sob pytest/uvicorn).
- **Redirecionamento (3xx) do provedor** não é seguido nem repetido, tem mensagem própria e nunca repete o `Location` (pode ter token).
- **Linha adulterada em `tips`** é pulada na listagem com WARNING sem conteúdo (`dicas.readable_tip`), em vez de derrubar a tela com 500.
- **`no_valid_tips` traz `result.discard_reasons`** (contagem por motivo) e a mensagem cita o motivo dominante.

**Ainda fora**: chat livre, análise de posição pelo LLM, geração automática, streaming.

## Motor interativo e cache de avaliações (etapa 8)

Contrato: [`../docs/API.md`](../docs/API.md), "Etapa 8". Base das etapas 10, 11, 12 e 14: um Stockfish **só para quem está
esperando na tela**, separado da fila de análise, mais a tabela `position_evals` (migração `0006`).

| Onde (em `app/`) | O que é |
|---|---|
| `services/motor_interativo.py` | `EngineService`: threads (uma por processo Stockfish), fila curta com prioridade, `evaluate`, `peek`, `evaluate_moves`, `submit`, `cancel`, `status`, `shutdown` |
| `services/avaliacoes.py` | `EvalCache`: regra de acerto, gravação do conjunto de linhas e poda do teto |
| `services/stockfish.py` | `StockfishEngine.search(...)` (com `StopFlag`), `threads`/`hash_mb`/`nice` no construtor, `kill()` |
| `api/engine.py` | `GET /api/engine/status` e `GET /api/engine/eval` |
| `logging_setup.py` | `MaskPositionQuery`: o log de acesso do uvicorn não imprime a FEN de `/api/engine/eval` |

Variáveis: `ENGINE_INTERACTIVE_WORKERS`, `_THREADS`, `_HASH_MB`, `_QUEUE`, `_TIME_LIMIT`, `ENGINE_BATCH_NICE` e
`ENGINE_CACHE_MAX_ROWS` (tabela no `README.md` da raiz).

**Testar sem rede e sem Stockfish:** `create_app(..., interactive_engine_factory=FakeEngines())` (`tests/motor_support.py`): o motor
falso só precisa de `name`, `search(board, depth, multipv, time_limit, stop, root_moves=None)` (devolve `list[SearchLine]` ou `None`
se `stop` chegou) e `close()`; `kill()` é opcional. `FakeEngines` também trava a busca (`block()`/`release()`), simula queda
(`crash_first`), motor ausente (`missing`) e motor mudo (`deaf`). O serviço aceita um relógio falso (`clock=`) para expirar trabalhos.
A análise profunda (etapa 11) tem fábrica própria: `create_app(..., deep_engine_factory=FakeDeepEngines())` (`tests/profunda_support.py`).
Com Stockfish de verdade: `tests/test_motor_stockfish_real.py` (pulado se não houver) e `scripts/medir_motor_interativo.py`, que mede
o aceite com a fila de análise rodando (banco sintético em `/tmp`).

### Cuidados que já mordemos (etapa 8)

- **Regra anticorrida do serviço:** fila, registro de trabalhos, estados e contadores só mudam sob `_cond`. O trabalho grava no cache e
  **só depois** sai do registro; e consulta o cache outra vez logo antes de buscar. Quem mexer nessa ordem volta a ter busca duplicada.
- **Processo morto no meio da busca não levanta erro sozinho:** com `analysis()`, o python-chess só encerra o laço com o que já veio.
  Sem `analysis.wait()` (que levanta `EngineTerminatedError`) a queda viraria "parou pelo tempo" e gravaria linhas rasas no cache.
- O `stop` de um motor que já morreu levanta erro: `StopFlag` chama os callbacks dentro de `try`, para `cancel()` e o desligamento nunca falharem por isso.
- **Apagar muitas linhas de uma vez trava o SQLite** (30 mil linhas = ~16 s): a poda é de no máximo 500 por escrita, e o contador de linhas é mantido em memória.
- Um conjunto `(epd, depth)` vem sempre de UMA busca (apaga e regrava); misturar o rank 1 de uma com o rank 2 de outra podia repetir o mesmo lance.
- **`nice` é por thread no Linux:** `os.setpriority(PRIO_PROCESS, pid)` depois de abrir só atinge a thread principal do Stockfish (a de busca fica em 0; visto em `/proc/PID/task/*/stat`). Por isso o motor **nasce** com `nice -n N` (o `exec` mantém o PID) e os testes e scripts conferem TODAS as threads (`tests/motor_support.nices_of`). Efeito medido (4 núcleos): com 4 ou mais motores de fundo, a latência do interativo cai de 0,55–0,93 s para ~0,36 s de mediana; com 3 não muda nada (sobra núcleo). Números e método em `docs/API.md`, etapa 8, "Medido".
- **A FEN pedida nunca vai a log** (4 caminhos, todos filtrados e testados): o log do app só registra `depth`, `multipv`, origem e duração; o log de acesso do uvicorn perde a query de TODA linha (`MaskAccessQuery`, não só da rota: comparar caminho falha com `%65`, `//`, maiúsculas); o python-chess loga a FEN em ERROR quando o motor manda PV ilegível (`HideFen` no logger `chess.engine`); erros do SQLAlchemy não mostram parâmetros (`hide_parameters=True`); no Docker, o nginx loga sem query (`frontend/nginx.conf`).
- **Erro de banco ao gravar o cache não pode derrubar a avaliação**: o serviço devolve o resultado calculado, só registra o tipo do erro e não mexe no motor. A vigia de tempo cobre só a `search`.
- Resultado concluído de rota fica guardado `ttl` s (`_finished`): sem isso, um polling que chega logo depois do fim de uma busca truncada (que não é acerto de cache) recomeçaria 30 s de busca.

### Proteção contra outros sites (`app/security.py`)

Middleware em toda requisição: `Sec-Fetch-Site` diferente de `same-origin`/`none`, ou `Origin` de host não aceito (inclui `null`) → `403 forbidden_origin`; `Host` fora de `localhost`/`127.0.0.1`/`[::1]` (qualquer porta) e de `API_ALLOWED_HOSTS` → `403 forbidden_host`. Sem `Sec-Fetch-Site` nem `Origin` passa (curl, testes). Detalhes e motivo (CSRF, DNS rebinding) em `docs/API.md`, "Segurança da API", e no `README.md` raiz.
- **Testes:** o `TestClient` usa `Host: testserver`; `tests/conftest.py` o acrescenta à lista só durante os testes (fixture autouse). Em scripts fora do pytest use `TestClient(app, base_url="http://127.0.0.1:8000")`.
- O healthcheck do Compose (`127.0.0.1:8000`) e o proxy do Vite (`changeOrigin: false` em `frontend/vite.config.ts`: repassa `Host`, `Sec-Fetch-Site` e `Origin`) continuam passando; conferido, e o healthcheck tem teste estático.

**Classificação completa (etapa 9)**

- `services/classes.py` (puro): `classify_move` (as nove classes, na ordem de precedência do contrato), `ClassRules`
  (os cortes do `.env`), margem do 2º lance, jogada óbvia (recaptura ou captura de dama/torre) e a precisão.
- `services/sacrificio.py` (puro): regra estática de trocas (SEE) e conferência com a linha do motor.
- `services/analise.py`: no modo `full`, cada lance em que o jogador jogou o melhor ganha uma busca restrita aos
  outros lances (`evaluate_moves`) e os candidatos a sacrifício ganham a conferência da linha do motor.
- A classe é calculada na consulta (`services/consulta_partidas.py`): `moves` guarda só fatos
  (`eval_second_*`, `sacrifice_value`) e `game_analyses.analysis_version` (1 rápida, 2 completa).
- **Completar** (`POST /api/analysis/complete`): preenche só as colunas novas das partidas na versão 1, sem tocar
  em avaliações, melhores lances, puzzles nem estatísticas. É retomável e a partida segue `done` (`game.reanalysis`).

## Rating da partida

`GET /api/game-ratings?ids=…` estima, para cada lado de cada partida analisada, o desempenho em rating, a partir da precisão e de uma curva rating → precisão esperada. Contrato completo: `docs/API.md`, seção "Rating da partida".

| Arquivo | Papel |
|---|---|
| `app/curva_precisao/accuracy_curve_v1_1.json`, `accuracy_curve_v1.json` e `ORIGEM.md` | as curvas 1.1 (a usada) e 1.0 (só agregados) e de onde vieram |
| `app/services/precisao_partida.py` | a precisão no método da curva, a partir das avaliações gravadas em `moves` (sem reanalisar) |
| `app/services/rating_partida.py` | carrega e valida a curva e calcula a estimativa ancorada |
| `app/services/rating_partida_leitura.py` | lê as partidas pedidas (2 consultas) e monta a resposta |
| `app/api/rating_partida.py`, `app/rating_partida_schemas.py` | a rota e os formatos |

| Variável | Padrão | Efeito |
|---|---|---|
| `RATING_PUBLICATION` | `label` | `off`, `label` (sem número de rating) ou `full` (só com curva ≥ 1.1; com a 1.0 sai `label`) |
| `RATING_MEDIAN_ADJUST` | `0` | pontos somados antes de arredondar (−300 a 300); fica em 0 enquanto a publicação for `label`. Os −121/−52 aprovados foram medidos na curva 1.0, com o defeito do mate; com a 1.1 a mediana do Chess.com pede cerca de −80 |
| `RATING_ANCHOR` | `gravado` | `gravado` ou `antes_reconstruido` |

O que convém saber antes de mexer:

- **A precisão do rating não é a precisão exibida na lista e na revisão.** É a média entre a harmônica e a ponderada por volatilidade, como na curva, e fica 13 a 17 pontos abaixo da exibida.
- **Âncora:** a curva usou o rating gravado da partida. No Chess.com, ele é o de **depois** da partida, então parte do resultado entra na âncora, na curva 1.0 e na 1.1 também. Por isso o "acima/abaixo do esperado" vale como indicador do jogo, não como medida do resultado. `antes_reconstruido` usa o rating da partida anterior do mesmo usuário no mesmo ritmo (sem anterior: `no_rating`). O do adversário sai do rating dele menos a variação do usuário, uma aproximação.
- **Versão da curva:** o app carrega a maior versão disponível (`ARQUIVOS_CURVA`, hoje a 1.1); outra versão vira `curve_invalid` (`ORIGEM.md`).
- **Mate no tabuleiro:** a curva 1.0 contava a posição final em mate como perdida para as brancas mesmo quando foram elas que deram o mate; a 1.1 corrige. O modo acompanha a versão carregada (`MATE_ZERO_COMPAT_POR_VERSAO`), e o padrão de `MATE_ZERO_COMPAT_COLAB` em `precisao_partida.py` é o corrigido.
- **Profundidade:** a curva é d14 e o app analisa em d12. Medido em 100 partidas no mesmo motor: −0,25 pp em média, abaixo do arredondamento de 50. A resposta traz o aviso `depth_below_curve`.
