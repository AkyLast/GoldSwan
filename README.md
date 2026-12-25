# GoldFish: treinador de xadrez pessoal

O GoldFish lê **todas as suas partidas do Chess.com**, analisa cada lance com o Stockfish e mostra **onde você
perde pontos de verdade**: em que aberturas, em que fase da partida, com que tipo de tática. Depois transforma os
seus próprios erros em exercícios para treinar. Tudo roda no seu computador, com os dados num único arquivo.

É para quem joga bastante no Chess.com e quer um plano de estudo baseado nos **seus** erros, não em dicas
genéricas. Não é preciso saber programar para usar; para mexer no código, veja
[Rodar sem Docker, para desenvolver](#rodar-sem-docker-para-desenvolver).

## O que ele faz hoje

| Tela | O que você faz nela |
|---|---|
| **Painel** | Sincroniza as partidas do Chess.com e inicia a análise. Mostra resultado por cor e ritmo, as aberturas em que você mais joga, onde estão os erros por fase e as piores jogadas. |
| **Partidas** | Lista com filtros (cor, resultado, ritmo, abertura, período). Cada partida abre num tabuleiro lance a lance, com gráfico da chance de vitória, lances classificados (imprecisão, erro, erro grave) e o melhor lance do motor. |
| **Aberturas** | Ranking por família de abertura, árvore de lances com as partidas reais sobre a teoria, onde você **sai da teoria** e onde **desvia do seu repertório**. Você marca um lance por posição como seu repertório (nada é inferido). |
| **Treino** | Cada erro seu vira um **puzzle** (a posição antes do erro; você acha o melhor lance). Os puzzles ficam em **trilhas** por fase e tema (garfo, raio-x, cravada, peça pendurada, mate), com **repetição espaçada** (caixas de Leitner) e a tentativa do dia. |
| **Dicas** (opcional) | Um modelo de linguagem (Claude, OpenAI, Ollama...) lê um **resumo de estatísticas** já calculado e sugere o que estudar. Fica **desligado** até você configurar. Nada sai do seu computador sem você clicar e confirmar. |

O cálculo (erros, estatísticas, puzzles) é todo feito pelo programa, de forma determinística. O modelo de linguagem,
se você ligar, só **interpreta** os números; o servidor confere tudo o que ele devolve.

## Início rápido com Docker

Precisa do [Docker](https://docs.docker.com/get-docker/) com o Compose v2 (o comando `docker compose`). Três passos:

> **Ícones não incluídos.** Os selos de classe e os ícones do menu não estão neste repositório (a licença deles não foi
> verificada). Antes de construir a tela, coloque os seus em `frontend/src/assets/icons/`, com os nomes listados em
> [`frontend/THIRD_PARTY.md`](frontend/THIRD_PARTY.md). Sem eles, `npm run build`, parte dos testes do front e a imagem
> `web` do Docker falham. O back-end funciona sem eles ([rodar sem Docker](#rodar-sem-docker-para-desenvolver)).

```bash
cp .env.example .env              # 1. crie o seu .env
# 2. abra o .env e preencha CHESSCOM_USERNAME=seu_usuario (o nome público no Chess.com; não precisa de senha)
docker compose up -d --build      # 3. constrói e sobe (a primeira vez leva alguns minutos)
```

Abra **<http://127.0.0.1:8080>**. Na primeira visita, clique em **Sincronizar partidas** e depois em **Analisar partidas**
(veja [o fluxo de uso](#fluxo-de-uso-real)).

Comandos do dia a dia:

```bash
docker compose ps                 # os dois serviços devem aparecer como "healthy"
docker compose logs -f api        # o que o servidor está fazendo (e erros)
docker compose stop               # para (os dados ficam guardados)
docker compose up -d              # volta; também aplica mudanças feitas no .env
docker compose down               # remove os containers; os dados ficam (só `down -v` apaga o banco)
```

**Mudou o `.env`** (usuário, profundidade, provedor de LLM...)? Rode `docker compose up -d`: ele recria a `api` com os
valores novos. `docker compose restart` **não** relê o `.env`.

### O que sobe

| Serviço | O que é | Porta |
|---|---|---|
| `web` | nginx servindo o front já compilado e repassando `/api` para a `api` (as fontes vêm no próprio build: nada de CDN) | **`127.0.0.1:8080`**, a única que sai do Docker |
| `api` | FastAPI + Stockfish, rodando como usuário sem privilégios | nenhuma publicada; só o `web` fala com ela |

O banco SQLite fica num **volume nomeado** (`goldfish_data`, montado em `/data` dentro da `api`). Por quê um volume
nomeado e não uma pasta `./data`: o Docker entrega o volume já com o dono certo para o usuário sem privilégios (sem
dor de UID/GID no Linux, sem pasta criada como `root`) e o SQLite com WAL funciona bem nele em Linux, Mac e Windows,
o que não é garantido numa pasta compartilhada com o Mac/Windows. Sobrevive a `docker compose down` e a
reconstruir as imagens. O backup é um comando ([Dados e backup](#dados-e-backup)).

### Atualizar

```bash
git pull
docker compose up -d --build      # reconstrói só o que mudou; o banco migra sozinho ao subir
docker compose build --pull       # (de vez em quando) traz as imagens base atualizadas: Python, Node, nginx e o Stockfish de reserva
```

As versões base estão fixadas até a série nos `Dockerfile`s (`python:3.12-slim-trixie`, `node:24-bookworm-slim`,
`nginxinc/nginx-unprivileged:1.27-alpine`). O Stockfish 19 também é fixo: vem do
[release oficial `sf_19`](https://github.com/official-stockfish/Stockfish/releases/tag/sf_19), com o endereço e o SHA256 escritos no
[`backend/Dockerfile`](backend/Dockerfile); se o arquivo não conferir ou o motor não responder "Stockfish 19", a
construção falha. Veja [O motor (Stockfish)](#o-motor-stockfish) para a reserva e para trocar de versão.

### No Windows (Docker Desktop)

> Este caminho **ainda não foi testado num Windows de verdade**. Os arquivos foram preparados para ele: o git entrega
> tudo com fim de linha LF, também no Windows (`.gitattributes`), e o banco fica num volume do Docker, sem depender de
> pasta nem de permissão do Windows.

Instale o [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) com o WSL 2 e use o
**PowerShell** na pasta do projeto. Vale o mesmo aviso dos ícones do [Início rápido](#início-rápido-com-docker):

```powershell
Copy-Item .env.example .env
notepad .env                      # preencha CHESSCOM_USERNAME e salve
docker compose up -d --build
```

Os outros comandos `docker compose` deste README são iguais no PowerShell. Edite o `.env` no Bloco de Notas, e não com
`>>`: no Windows PowerShell 5.1 ele grava em UTF-16 e estraga o arquivo.

O `scripts/db-docker.sh` é um script de bash. No PowerShell, use estes comandos. **Backup**, com o app ligado:

```powershell
New-Item -ItemType Directory -Force backups
docker compose exec -T api python -c "import sqlite3; a = sqlite3.connect('/data/treinador.db'); b = sqlite3.connect('/tmp/copia.db'); a.backup(b); b.close(); a.close()"
docker compose cp api:/tmp/copia.db backups/meu-backup.db
```

Não faça o backup com `>`: o PowerShell 5.1 estraga arquivos binários.

**Restaurar** apaga o banco atual, então faça um backup dele antes, com outro nome. O arquivo é conferido antes da troca:

```powershell
docker compose stop api
docker compose run --rm --no-deps -v "${PWD}\backups:/in:ro" api python -c "import os, shutil, sqlite3; o = '/in/meu-backup.db'; d = '/data/treinador.db'; assert sqlite3.connect('file:' + o + '?mode=ro&immutable=1', uri=True).execute('PRAGMA integrity_check').fetchone()[0] == 'ok'; shutil.copyfile(o, d + '.novo'); [os.remove(d + s) for s in ('-wal', '-shm') if os.path.exists(d + s)]; os.replace(d + '.novo', d); print('Banco restaurado.')"
docker compose up -d
```

### Puzzles do Lichess no Docker (opcional)

O app não baixa o catálogo. Baixe `lichess_db_puzzle.csv.zst` (CC0) em <https://database.lichess.org/> para uma pasta
qualquer. Ela entra no container só para leitura e o arquivo não vai para a imagem. Pare a `api` antes, para ela não
disputar o banco com a importação:

```bash
docker compose stop api
docker compose run --rm --no-deps -v "$HOME/Downloads:/in:ro" api python -m app.importar_lichess /in/lichess_db_puzzle.csv.zst
docker compose up -d
```

```powershell
docker compose stop api
docker compose run --rm --no-deps -v "${HOME}\Downloads:/in:ro" api python -m app.importar_lichess /in/lichess_db_puzzle.csv.zst
docker compose up -d
```

No Linux, o arquivo precisa ser legível por outros usuários (`chmod a+r`), assim como a pasta (`chmod a+rx`). As opções
de filtro e o modo `--ensaio`, que só conta, estão em
[`backend/README.md`](backend/README.md#catálogo-de-puzzles-do-lichess-opcional).

### Instalar uma versão publicada

Cada versão marcada (`vX.Y.Z`) gera uma [Release](https://github.com/AkyLast/GoldSwan/releases) e duas imagens
prontas no GitHub Container Registry: `ghcr.io/akylast/goldswan-api` e `ghcr.io/akylast/goldswan-web`, com a tag da
versão (`1.2.3`, sem o `v`) e `latest`. Elas só são publicadas depois de construídas e testadas no próprio GitHub
(sobem juntas, `/api/health` responde pelo `web` e o Stockfish analisa dentro da `api`). Nada é instalado em servidor:
você roda no seu computador. O arquivo [`docker-compose.images.yml`](docker-compose.images.yml) usa essas imagens sem
construir nada e abre a porta **só em `127.0.0.1`** (para abrir à rede local, use o `docker-compose.yml` e
[construa](#abrir-para-a-rede-local)).

```bash
git clone --depth 1 --branch v1.2.3 https://github.com/AkyLast/GoldSwan.git goldfish && cd goldfish
cp .env.example .env
```

No `.env`, preencha `CHESSCOM_USERNAME` e acrescente estas duas linhas (a primeira faz `docker compose` e
`scripts/db-docker.sh` usarem as imagens publicadas; a segunda fixa a versão):

```bash
COMPOSE_FILE=docker-compose.images.yml
GOLDFISH_VERSION=1.2.3
```

```bash
docker compose pull               # baixa as imagens da versão
docker compose up -d              # sobe; abra http://127.0.0.1:8080
```

Sem `GOLDFISH_VERSION`, vale `latest` (a versão mais nova publicada). Prefira fixar: assim você sabe o que roda e
atualiza quando quiser. O projeto Compose continua `goldfish`: o banco é o mesmo volume `goldfish_data`, com ou sem as
imagens publicadas.

**Atualizar** (sempre com backup antes, porque o banco migra sozinho ao subir a versão nova e não volta):

```bash
scripts/db-docker.sh backup backups/antes-da-1.3.0.db
# no .env: GOLDFISH_VERSION=1.3.0
docker compose pull
docker compose up -d
```

**Voltar para a anterior**: a versão antiga não abre um banco que a nova já migrou. Volte a versão **e** o banco
do backup feito antes de atualizar (o que foi gravado depois dele se perde):

```bash
# no .env: GOLDFISH_VERSION=1.2.3
docker compose pull
scripts/db-docker.sh restore backups/antes-da-1.3.0.db
docker compose up -d
```

As linhas `# no .env:` acima são para editar o arquivo, não para colar no terminal. Para atualizar também
`docker-compose.images.yml` e `scripts/db-docker.sh`, troque a pasta pela da versão nova (`git fetch --tags` e
`git checkout v1.3.0`); o seu `.env` não está no git e fica.

**O que vem nas imagens.** Os **ícones saem em branco**: a imagem `web` é construída com ícones neutros (um pixel
transparente), porque os ícones do app não estão no repositório; para os seus, construa a imagem você mesmo com o
`docker-compose.yml` ([Início rápido](#início-rápido-com-docker)). As imagens publicadas são
para x86-64. A imagem `api` traz o **Stockfish 19** oficial (código em
<https://github.com/official-stockfish/Stockfish/tree/sf_19>, licença em `/opt/stockfish/Copying.txt` dentro da imagem), o **Stockfish
do Debian trixie** como reserva (pacote-fonte em <https://packages.debian.org/source/trixie/stockfish>) e o **python-chess** (o pacote `chess`, versão do
`backend/uv.lock`, código em <https://github.com/niklasf/python-chess>), todos sob a licença **GPL-3.0**. As duas
imagens não trazem `.env`, banco, backups nem arquivos internos do projeto; o `.env` entra só em execução pelo
`env_file`.

### Abrir para a rede local

**O GoldFish não tem login.** Quem alcançar a porta vê todas as suas partidas, dispara sincronizações e, se o
LLM estiver ligado, pode mandar o resumo ao provedor com a sua chave. Por isso o padrão é abrir **só em
`127.0.0.1`** (este computador).

Para acessar do celular ou de outro computador da sua casa, **conscientemente**, ponha no `.env`:

```bash
GOLDFISH_BIND=0.0.0.0       # abre para a rede inteira; na sua casa, com Wi-Fi de confiança
GOLDFISH_PORT=8080
API_ALLOWED_HOSTS=192.168.0.10,meupc.local   # o(s) nome(s) ou IP(s) que você vai digitar no navegador
```

e rode `docker compose up -d`. Acesse por `http://IP-DO-SEU-COMPUTADOR:8080`. **`API_ALLOWED_HOSTS` é obrigatória**
para isso: a API só atende `localhost`, `127.0.0.1` e `[::1]` e responde `403 forbidden_host` para qualquer outro
endereço (é a proteção contra páginas de outros sites; veja "Proteção contra outros sites" abaixo). Liste só o nome ou
IP, sem porta nem `http://`, separados por vírgula. Não faça isto em rede pública
(café, trabalho, faculdade) nem exponha a porta na internet. Prefira um endereço só da sua rede
(`GOLDFISH_BIND=192.168.0.10`) e, se precisar de acesso de fora, passe por uma VPN (Tailscale, WireGuard).

### Proteção contra outros sites (CSRF e DNS rebinding)

Como o app não tem login e escuta em `127.0.0.1`, uma página qualquer da internet aberta no **seu** navegador poderia
mandá-lo chamar `http://127.0.0.1:8000/api/...` (por exemplo, `POST /api/sync`, ou gastar a CPU em
`/api/engine/eval`). Toda a API recusa com `403`:

- requisições que o navegador marca como vindas de **outro site** (`Sec-Fetch-Site` diferente de `same-origin`/`none`):
  `forbidden_origin`. Isso inclui outra porta do `localhost` (`same-site`);
- requisições com cabeçalho `Origin` (todo `POST` de navegador, mesmo sem `Sec-Fetch-Site`) de outro host ou `null`:
  `forbidden_origin`. O host do `Origin` segue a mesma lista do `Host`;
- requisições cujo cabeçalho `Host` não é `localhost`, `127.0.0.1`, `[::1]` (com qualquer porta) nem um nome de
  `API_ALLOWED_HOSTS` (**DNS rebinding**: o site do atacante aponta o nome dele para `127.0.0.1`): `forbidden_host`.

`curl` e scripts (sem `Sec-Fetch-Site` nem `Origin`, `Host` local) continuam funcionando, assim como o healthcheck do Docker. Se você
abrir o app por outro nome (rede local, `meupc.local`) e a tela mostrar "Endereço não permitido", é o `API_ALLOWED_HOSTS`.
Uma limitação: navegador muito antigo, que não envia `Sec-Fetch-Site`, só é protegido pela checagem do `Host`.

### Usar um modelo rodando no seu computador (Ollama, LM Studio)

Dentro do container, `localhost` é o **próprio container**, não o seu computador. O endereço do host é
`host.docker.internal` (o `docker-compose.yml` já cria esse nome, também no Linux):

```bash
LLM_PROVIDER=openai_compat
LLM_MODEL=llama3.1
LLM_BASE_URL=http://host.docker.internal:11434/v1       # Ollama; no LM Studio: ...:1234/v1
```

Dois detalhes:

- O Ollama escuta só em `127.0.0.1` por padrão, e o container não alcança isso. Configure
  `OLLAMA_HOST=0.0.0.0` (ou o IP da ponte do Docker) no Ollama. Atenção: `0.0.0.0` também o abre para a sua rede.
- **Aviso de privacidade.** O app só trata como "esta máquina" o loopback **do próprio container**. `host.docker.internal`
  não é loopback, então a tela de Dicas o mostra como destino fora do app e **pede a confirmação do envio** a cada
  geração, exatamente como faria para a nuvem. É o comportamento seguro: o app não tem como provar que
  `host.docker.internal` é o seu computador e não outra máquina. Se o modelo é seu e local, a confirmação é só um clique.

## Rodar sem Docker, para desenvolver

Precisa de [uv](https://docs.astral.sh/uv/) (instala o Python 3.12 sozinho), Node 22.22 ou mais e do Stockfish.
O recomendado é o 19 oficial ([como instalar](#o-motor-stockfish)); o do sistema (`sudo apt install stockfish`, uma
versão mais antiga) também serve. Sem nenhum, tudo funciona, menos a análise e os puzzles.

```bash
cp .env.example .env                                   # preencha CHESSCOM_USERNAME

# terminal 1: back-end em http://127.0.0.1:8000 (documentação interativa em /docs)
cd backend
uv sync
uv run uvicorn app.main:create_app --factory --reload

# terminal 2: front-end em http://localhost:5173 (o Vite repassa /api para a porta 8000)
cd frontend
npm install
npm run dev
```

Sem `uv`, o back-end também instala com `pip` (Python 3.12 ou mais novo); as versões são as mesmas do `uv.lock`:

```bash
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt          # para rodar os testes: requirements-dev.txt
uvicorn app.main:create_app --factory --reload
```

Depois de mudar dependências, regenere os dois arquivos:

```bash
cd backend
uv export --frozen --no-dev --no-emit-project --no-hashes --no-annotate --no-header -o requirements.txt
uv export --frozen --no-emit-project --no-hashes --no-annotate --no-header -o requirements-dev.txt
```

O banco fica em `backend/data/treinador.db` (criado ao subir). Rode **um único processo** do servidor: o andamento da
sincronização e da análise fica em memória. Detalhes do back em [`backend/README.md`](backend/README.md); o
contrato entre front e back em [`docs/API.md`](docs/API.md).

## Configuração (`.env`)

Um único arquivo na raiz, o mesmo com ou sem Docker. O modelo é o [`.env.example`](.env.example), comentado.
Mudou algo? Reinicie o back (`docker compose up -d` no Docker).

| Variável | Padrão | O que muda |
|---|---|---|
| `CHESSCOM_USERNAME` | vazio | **Obrigatória.** Usuário público do Chess.com cujas partidas serão baixadas. Sem ele, o app sobe mas não sincroniza. |
| `DATABASE_URL` | `sqlite:///data/treinador.db` | Onde fica o banco (relativo a `backend/`). **No Docker é ignorada**: o banco fica no volume `data`. |
| `STOCKFISH_PATH` | vazio | Caminho do motor. Vazio procura `stockfish` no PATH e em `/usr/games/stockfish`. **No Docker é ignorada** (usa o da imagem). Veja [O motor](#o-motor-stockfish). |
| `STOCKFISH_FALLBACK_PATH` | vazio | Caminho de um segundo Stockfish, usado só quando o de `STOCKFISH_PATH` não abre (arquivo ausente, sem permissão ou CPU sem as instruções do binário). Vazio: sem reserva. **No Docker é ignorada** (a reserva é o do Debian). |
| `ANALYSIS_DEPTH` | `12` | Profundidade da análise (1 a 20). 12 leva cerca de 3 s por partida; 15, cerca de 16 s. Mais fundo = mais preciso e bem mais lento. |
| `ANALYSIS_WORKERS` | `2` | Partidas analisadas em paralelo (1 a 16), um Stockfish de 1 thread cada. Use no máximo o número de núcleos; acima de 2 ou 4 o ganho é pequeno. |
| `ANALYSIS_MODE` | `full` | `full` (nove classes de lance, cerca de 1,3 vez o custo da análise) ou `fast` (só imprecisão, erro e capivarada). Partidas já analisadas se completam em **Reanalisar com a classificação completa**, sem refazer a análise quando o Stockfish é o mesmo da análise; se a versão do motor mudou, a partida é analisada de novo por inteiro. |
| `CLASS_EXCELLENT_LOSS` | `2` | Perda máxima (pontos de chance de vitória) de `excellent` e `great`, de 0,1 a 4,9; `brilliant` e `is_sacrifice` usam `CLASS_BRILLIANT_MAX_LOSS`. |
| `CLASS_GREAT_MARGIN` | `10` | Quanto o 2º melhor lance precisa perder para o melhor ser `great` (excelente), de 1 a 100. |
| `CLASS_BRILLIANT_BAND` | `5` | `brilliant` só em posição não decidida: chance de vitória antes do lance entre este valor e 100 menos ele (0 a 49). |
| `CLASS_BRILLIANT_MAX_BEFORE` | `90` | Teto adicional de "já ganho": `brilliant` e `is_sacrifice` só com chance de vitória antes do lance até este valor (50 a 100); para o `brilliant` vale o menor entre este e `100 − CLASS_BRILLIANT_BAND`. Exceção: com mate forçado a favor, o lance jogado sendo o melhor e o segundo melhor sem mate ou com mate 2 lances mais longo, o teto e a faixa não valem (constante `FORCED_MATE_LEAD` = 2 no código). |
| `CLASS_BRILLIANT_MIN_LEGAL` | `2` | Lance com menos lances legais que isto antes dele (lance forçado) não é `brilliant` nem `is_sacrifice` (1 a 10). Lance de rei também não é, sem variável. |
| `CLASS_BRILLIANT_MIN_AFTER` | `50` | Chance de vitória mínima depois do sacrifício para ser `brilliant` (0 a 100). |
| `CLASS_BRILLIANT_MIN_SACRIFICE` | `2` | Material mínimo entregue na peça movida para `brilliant` (2 a 9). |
| `CLASS_BRILLIANT_MAX_LOSS` | `3` | `brilliant`: perda máxima, medida na busca dedicada ao sacrifício (0,1 a 10). |
| `SACRIFICE_DEPTH` | `18` | Profundidade da busca multipv 4 que mede o sacrifício (12 a 24); 18 e 3 são um par provado, mudar um sem o outro não foi provado. |
| `CLASS_MISSED_OPPONENT_LOSS` | `10` | `missed_opportunity` (chance perdida, que vale antes de capivarada): perda mínima do lance anterior do adversário (1 a 100). |
| `CLASS_MISSED_MIN_CHANCE` | `50` | `missed_opportunity`: chance de vitória mínima de quem joga antes do lance (0 a 100). Os `CLASS_*` valem na consulta: mudar não exige reanalisar. Mudar o código das classes (`CLASSES_CODE_VERSION`, hoje 6) refaz a contagem das partidas sozinho na subida, sem motor. |
| `RATING_PUBLICATION` | `label` | O que o rating da partida (`GET /api/game-ratings`) mostra: `off` (nada), `label` (precisão, a esperada para o rating e a diferença, sem número de rating) ou `full` (também o "≈ N" e a faixa típica; só com curva 1.1 ou maior). |
| `RATING_MEDIAN_ADJUST` | `0` | Pontos somados à estimativa do rating da partida antes de arredondar (−300 a 300). Fica em 0 até a decisão de ligar o `full`. |
| `RATING_ANCHOR` | `gravado` | Rating usado como âncora: `gravado` (o da partida, como na curva; no Chess.com é o de depois da partida) ou `antes_reconstruido` (o da partida anterior do mesmo ritmo). |
| `PUZZLE_MIN_CLASS` | `mistake` | Pior classe de erro que pode virar puzzle: `inaccuracy`, `mistake` ou `blunder`. |
| `PUZZLE_MAX_PER_GAME` | `3` | Máximo de puzzles por partida (os de maior perda), de 1 a 50. |
| `PUZZLE_MARGIN` | `10` | Quanto o melhor lance precisa superar o segundo, em pontos de chance de vitória. Maior = menos puzzles e mais claros. |
| `PUZZLE_DEPTH` | `14` | Profundidade da reanálise dos candidatos (máx. 24). |
| `PUZZLE_VERIFY_DEPTH` | `18` | Profundidade da confirmação do lance único (máx. 26; não pode ser menor que `PUZZLE_DEPTH`). |
| `LLM_PROVIDER` | `none` | `none` (desligado), `openai_compat` (Ollama, LM Studio, vLLM, OpenAI...) ou `anthropic`. |
| `LLM_MODEL` | vazio | Nome do modelo. Obrigatório em `openai_compat`; na Anthropic, vazio usa o padrão. |
| `LLM_BASE_URL` | vazio | Endereço da API, com `/v1` em `openai_compat`. Anthropic: vazio usa o oficial. |
| `LLM_API_KEY` | vazio | Chave do provedor (modelo local costuma dispensar). Nunca vai para log nem para resposta. |
| `LLM_TIMEOUT_SECONDS` | `120` | Quanto esperar pela resposta (1 a 600). |
| `LLM_MAX_OUTPUT_TOKENS` | `16000` | Limite da resposta (200 a 21000). Modelos que "pensam" gastam parte disso pensando. |
| `TIPS_MAX` | `5` | Máximo de dicas por geração (1 a 10). |
| `TIPS_KEY_POSITIONS` | `8` | Posições de partida (com FEN) que entram no resumo das dicas (0 a 20). **0 = nenhuma posição sai do computador.** |
| `ENGINE_INTERACTIVE_WORKERS` | `1` | Processos Stockfish **só para o que você está olhando** (barra de avaliação, análise profunda, bot), fora da fila de análise (1 a 4). Abrem sob demanda e fecham após 5 min parados. |
| `ENGINE_INTERACTIVE_THREADS` | `1` | `Threads` de cada um (1 a 4). Mais de 1 acelera buscas profundas, mas disputa núcleos com a análise. |
| `ENGINE_INTERACTIVE_HASH_MB` | `128` | Memória (Hash) de cada um, em MB (16 a 1024). |
| `ENGINE_INTERACTIVE_QUEUE` | `32` | Pedidos esperando um motor livre (1 a 256); passou disso, o mais antigo e menos urgente sai. |
| `ENGINE_INTERACTIVE_TIME_LIMIT` | `30` | Segundos por busca (1 a 300). Estourou: vale o que já foi calculado, na profundidade alcançada. |
| `ENGINE_BATCH_NICE` | `10` | Prioridade de CPU (`nice`, 0 a 19) dos motores da análise e dos puzzles: quanto maior, mais cedem CPU ao motor interativo. 0 desliga. |
| `ENGINE_CACHE_MAX_ROWS` | `200000` | Teto do cache de avaliações (1000 a 5000000; cerca de 330 bytes por linha, ~66 MB no padrão). Passou disso, apaga as mais antigas. |
| `ENGINE_DEEP_DEPTH` | `20` | Profundidade padrão da análise profunda (20 a 24). |
| `ENGINE_DEEP_MULTIPV` | `3` | Variantes padrão da análise profunda (3 a 5). |
| `ENGINE_DEEP_TIME_LIMIT` | `120` | Segundos por análise profunda (10 a 600). Estourou: vale a última profundidade completa. |
| `ENGINE_DEEP_HASH_MB` | `128` | Memória (Hash) do Stockfish da análise profunda, em MB (16 a 1024). |
| `ENGINE_DEEP_THREADS` | `1` | Threads desse Stockfish (1 a 4). |
| `ENGINE_DEEP_NICE` | `5` | Prioridade de CPU dele (`nice`, 0 a 19): cede ao interativo e vence a fila de análise. |
| `ENGINE_DEEP_QUEUE` | `2` | Análises profundas esperando a vez (1 a 8). |
| `OPENINGS_EVAL_DEPTH` | `14` | Profundidade da avaliação da posição na árvore de aberturas (8 a 22). Quem abre a posição espera cerca de 1 a 2 s no padrão. |
| `OPENINGS_EVAL_MULTIPV` | `3` | Quantas linhas do motor a posição traz (`best_moves`, 1 a 5). |
| `OPENINGS_EVAL_CHILD_DEPTH` | `12` | Profundidade da busca de cada lance filho que não está nessas linhas (8 a 22). Menor = mais rápido e menos preciso. |
| `OPENINGS_EVAL_BEST_LOSS` | `0.5` | Perda máxima (pontos de chance de vitória, 0 a 2) para o lance ser `best` na árvore. |
| `OPENINGS_EVAL_NOTABLE_LOSS` | `2` | Perda a partir da qual o front destaca o lance (0,5 a 10). Os `OPENINGS_EVAL_*` valem na consulta: mudar não exige reanalisar. |
| `API_ALLOWED_HOSTS` | vazio | Nomes ou IPs extras que a API aceita no cabeçalho `Host`, separados por vírgula (`192.168.0.10,meupc.local`). Só precisa se você abrir o app pela rede local; `localhost`, `127.0.0.1` e `[::1]` já valem. |
| `GOLDFISH_PORT` | `8080` | **Só Docker.** Porta no navegador. |
| `GOLDFISH_BIND` | `127.0.0.1` | **Só Docker.** Endereço em que a porta abre; `0.0.0.0` abre para a rede ([cuidado](#abrir-para-a-rede-local)). |

Mudar qualquer `PUZZLE_*` refaz os puzzles (sem baixar nada). Valores inválidos fazem o app recusar a subir com uma
mensagem dizendo qual variável corrigir.

### O motor (Stockfish)

O app usa o motor de `STOCKFISH_PATH`. Se ele **não abrir**, usa o de `STOCKFISH_FALLBACK_PATH` e deixa um aviso no log.
A troca só acontece ao abrir o motor, nunca no meio de uma análise. A versão em uso aparece em `GET /api/settings`
(`engine.version`) e fica gravada em cada análise. Avaliações de versões diferentes não se misturam, e as partidas já
analisadas não são refeitas sozinhas.

| Onde | Principal | Reserva |
|---|---|---|
| Docker em x86-64 | Stockfish 19 oficial (`/opt/stockfish/stockfish`) | o do Debian (`/usr/games/stockfish`, o 17 no trixie) |
| Docker em arm64 | o do Debian (17), **não o 19** | nenhuma |
| Sem Docker | o que você instalar | a que você indicar |

A imagem para arm64 ainda não foi construída nem testada.

**Instalar o 19 sem Docker (Linux x86-64).** O binário vem do
[release oficial `sf_19`](https://github.com/official-stockfish/Stockfish/releases/tag/sf_19) (cerca de 81 MB):

```bash
mkdir -p ~/.local/share/goldfish && cd ~/.local/share/goldfish
curl -fLO https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish-linux-x86-64-universal.tar.gz
echo "9defc0d4e55d49c65a6d042f3e571a39fcea499ade6dbe741b53b8c65e03611f  stockfish-linux-x86-64-universal.tar.gz" | sha256sum -c -
tar -xzf stockfish-linux-x86-64-universal.tar.gz
echo uci | ./stockfish/stockfish-linux-x86-64-universal | grep "id name"      # id name Stockfish 19
```

Só siga se o `sha256sum` responder `OK` (ou `SUCESSO`). No `.env`, use o caminho completo, sem `~`, e reinicie o back.
O do sistema fica de reserva:

```bash
STOCKFISH_PATH=/home/voce/.local/share/goldfish/stockfish/stockfish-linux-x86-64-universal
STOCKFISH_FALLBACK_PATH=/usr/games/stockfish
```

**Voltar ao motor do sistema** (o 16 no Ubuntu 24.04): `STOCKFISH_PATH=/usr/games/stockfish` no `.env`, e reinicie. No
Docker, o motor do Debian é o **17**, e não o 16. Para usá-lo, crie um `docker-compose.override.yml` ao lado do
`docker-compose.yml` e rode `docker compose up -d`:

```yaml
services:
  api:
    environment:
      STOCKFISH_PATH: /usr/games/stockfish
```

Se você usa as imagens publicadas (`COMPOSE_FILE` no `.env`), o Compose não lê esse arquivo sozinho: ponha
`COMPOSE_FILE=docker-compose.images.yml:docker-compose.override.yml` (no Windows, `;` no lugar de `:`). Para voltar ao
19, apague o arquivo e rode `docker compose up -d`.

**CPU sem as instruções do motor.** O binário oficial é universal: ele escolhe sozinho o código que serve para a sua CPU.
Se mesmo assim ele não rodar, a reserva assume. Sem reserva, a tela mostra o erro `engine_not_found` e o log diz
"O Stockfish não roda nesta CPU: use o binário universal.". Nesse caso, confira se baixou o arquivo `universal` da
arquitetura certa ou aponte `STOCKFISH_PATH` para o do sistema.

### CPU e memória (Docker)

Cada "worker" é um processo do Stockfish usando uma thread; ele ocupa a memória de hash mais cerca de 140 MB (na análise, ~200 MB por processo). O `docker-compose.yml` não limita a
CPU: a análise vai usar os núcleos que você der ao Docker (no Docker Desktop, em Settings → Resources). Se o computador
ficar lento durante a análise, baixe `ANALYSIS_WORKERS` para 1 ou 2; se tiver muitos núcleos livres, suba até o
número deles. Com tudo rodando ao mesmo tempo, a `api` chega a cerca de 1,1 a 1,2 GB de memória.

Há quatro consumidores do Stockfish: a **análise** (`ANALYSIS_WORKERS`, 2 processos), a **geração de puzzles** (1), o
**motor interativo** (`ENGINE_INTERACTIVE_WORKERS`, 1), que só roda quando você pede uma avaliação na tela, e a
**análise profunda** (1), só quando você clica no botão. No pior caso são 5 processos (mais que os 4 núcleos de um
computador comum) e `(ANALYSIS_WORKERS + 1) × 64 + ENGINE_INTERACTIVE_WORKERS × ENGINE_INTERACTIVE_HASH_MB +
ENGINE_DEEP_HASH_MB` MB de memória de hash (448 MB no padrão), mais os ~140 MB de cada processo. Para o interativo não esperar nem disputar CPU, os
motores da análise e dos puzzles rodam com prioridade menor (`ENGINE_BATCH_NICE`, `nice 10`); isso funciona também no
Docker, sem mudar o `docker-compose.yml`. Medido aqui (4 núcleos, análise e puzzles rodando, profundidade 14): uma avaliação leva cerca de 0,8 s na mediana e menos de 2,2 s em 95% das vezes (0,2 a 0,3 s com o computador parado); repetida, vem do cache em centésimos de segundo.
Se ainda assim ficar lento, baixe `ANALYSIS_WORKERS`.

## Fluxo de uso real

1. **Sincronizar.** Painel → *Sincronizar partidas*. O app baixa o seu histórico mês a mês (uma requisição por vez,
   respeitando o limite do Chess.com). Anos de partidas levam alguns minutos. Nas próximas vezes baixa só o mês
   atual. Os meses antigos já completos não são baixados de novo.
2. **Analisar.** Painel → *Analisar partidas*. **A análise é manual** e leva cerca de **3 a 5 s por partida** em
   profundidade 12. Para **1000 partidas**, conte de **50 a 85 minutos**. Ela começa pelas mais recentes, pode ser
   parada e retomada (*Parar análise*) e continua de onde parou. Abrir o computador de novo no dia seguinte e
   analisar mais um pouco é o uso normal. Dá para analisar uma partida só, na hora (*Analisar esta partida agora*).
3. **Ver o que aconteceu.** Painel, Partidas e Aberturas já mostram o resultado conforme as partidas são analisadas.
   Depois da análise, os **puzzles** dos seus erros são gerados em segundo plano (mais alguns minutos).
4. **Treinar.** Treino → *Hoje* mostra os puzzles a fazer; *Mapa* mostra as trilhas por fase e tema; *Estatísticas*
   mostra o progresso. O que você erra volta mais cedo (repetição espaçada).
5. **Dicas** (opcional). Configure um provedor de LLM, abra Dicas, confira o que seria enviado (aba *Auditoria*) e
   clique em *Gerar dicas*.

## Privacidade

O app foi desenhado para os seus dados ficarem na sua máquina.

| | O quê |
|---|---|
| **Fica só no seu computador** | O banco inteiro: partidas (PGN), lances, análises, puzzles, progresso, repertório, dicas. O `.env` com sua chave. As fontes e a base de aberturas (empacotadas, sem CDN). |
| **Sai sempre, para o Chess.com** | O seu nome de usuário e os pedidos das suas partidas públicas, com um User-Agent genérico do app (`GoldFish-ChessTrainer/0.1`, sem dados pessoais). É a API pública do Chess.com; sem senha. |
| **Só sai se você ligar o LLM e confirmar** | Um **resumo de estatísticas** (contagens, médias, nomes de abertura, até `TIPS_KEY_POSITIONS` posições de partida em FEN). Só é enviado quando você clica em *Gerar dicas*, e, para um provedor fora desta máquina, depois de confirmar. Você vê exatamente o texto antes (aba *Auditoria*, ou `GET /api/tips/summary`). |
| **Nunca sai** | PGN das partidas, o seu usuário, nomes dos adversários, ratings, links e identificadores de partidas, a data de cada partida, e a sua chave de API em logs ou respostas. Com `TIPS_KEY_POSITIONS=0`, nem as posições. |

O servidor valida o que o modelo devolve: dica com número, lance ou link que não está no resumo é descartada.
O app **não** usa analytics, telemetria nem serviços de terceiros.

## Dados e backup

- **Com Docker**: o banco é o arquivo `treinador.db` no volume `goldfish_data` (veja onde com
  `docker volume inspect goldfish_data`). Sobrevive a `docker compose down`, a `up --build` e a atualizações.
- **Sem Docker**: o arquivo `backend/data/treinador.db`. É um SQLite comum: abre em qualquer visualizador.

O script [`scripts/db-docker.sh`](scripts/db-docker.sh) cuida do banco do Docker, com o app ligado ou desligado
(o backup usa a cópia consistente do próprio SQLite):

```bash
scripts/db-docker.sh backup                        # salva em backups/goldfish-AAAAMMDD-HHMMSS.db
scripts/db-docker.sh backup meu-backup.db          # ou num nome à sua escolha
scripts/db-docker.sh restore backups/goldfish-20261209-210000.db   # restaura (para a api; guarda o banco atual antes)
docker compose up -d                               # depois de restaurar
scripts/db-docker.sh reset                         # APAGA tudo (pede para digitar "apagar")
```

**Levar o banco que você já tem (sem Docker) para o Docker:** pare o back de desenvolvimento (Ctrl+C) e rode
`scripts/db-docker.sh restore backend/data/treinador.db`. Na volta, o caminho inverso é `backup` e copiar o arquivo
para `backend/data/treinador.db`.

Sem Docker, o backup é copiar `backend/data/treinador.db` com o servidor parado; e **zerar** é apagar a pasta
`backend/data/` (o app recria o banco ao subir). O banco inclui as suas partidas: não o publique nem o envie a
ninguém sem querer (`*.db` já está no `.gitignore`).

O banco migra sozinho: ao subir, o app aplica as migrações pendentes. Restaurar um backup mais antigo funciona;
um banco de uma versão **mais nova** do app que a que está rodando, não.

## Testes

Nenhum teste chama o Chess.com nem um provedor de LLM: tudo usa servidores falsos.

```bash
cd backend && uv run pytest -q          # ~1450 testes; 25 a 30 minutos (os de uvicorn real e os do Stockfish são os lentos)
cd frontend && npm test                 # Vitest, ~920 testes, 1 a 2 minutos (precisa dos ícones)
cd frontend && npm run typecheck && npm run build
```

Os testes do back usam bancos temporários e **não** tocam em `backend/data/`. Os testes dos arquivos de Docker
(sem precisar do Docker ligado) estão em `backend/tests/test_docker_estatico.py`. Para conferir a imagem de verdade,
com o Docker ligado, siga o roteiro em [`docs/docker-verificacao.md`](docs/docker-verificacao.md).

## Estrutura de pastas

```text
backend/              API (Python, FastAPI, python-chess, SQLAlchemy) + Dockerfile
  app/                código: api/, services/, db/ (modelos e migrações), prompts/, aberturas_base/
  tests/              testes
  data/               banco local (fora do git; só sem Docker)
frontend/             telas (React, Vite, TypeScript) + Dockerfile e nginx.conf
docs/                 API.md (contrato front/back) e docker-verificacao.md
scripts/              db-docker.sh (backup, restauração e reset do banco no Docker)
docker-compose.yml    os dois serviços (web e api) e o volume do banco
.env.example          modelo de configuração
```

## Como contribuir

Nada é enviado direto para a `main`: cada mudança vai em uma branch própria e entra por pull request.

```bash
git switch -c tipo/assunto origin/main      # feat/, fix/, test/, docs/
git push -u origin tipo/assunto
gh pr create --base main                    # o modelo em .github/ pede o que foi feito e como foi verificado
```

O repositório é público: não ponha em commit, PR ou comentário nenhum usuário do Chess.com, e-mail, chave, partida real
ou captura de tela com dados de alguém.

## Solução de problemas

| Sintoma | O que fazer |
|---|---|
| **"Stockfish não encontrado"** (erro `engine_not_found`) | Sem Docker: instale o motor ([como](#o-motor-stockfish)) ou confira o caminho em `STOCKFISH_PATH`; o log diz o motivo. No Docker o motor já vem na imagem e o `STOCKFISH_PATH` do `.env` é ignorado: reconstrua com `docker compose build --pull` e veja `docker compose logs api`. |
| **Porta ocupada** (`address already in use`) | Docker: ponha `GOLDFISH_PORT=8081` no `.env` e rode `docker compose up -d`. Sem Docker: a 8000 (back) ou a 5173 (front) está em uso por outro programa. |
| **`docker compose` reclama que não acha `.env`** | Rode `cp .env.example .env` na raiz do projeto. |
| **"Defina CHESSCOM_USERNAME"** (`user_not_configured`) | Preencha `CHESSCOM_USERNAME` no `.env` e rode `docker compose up -d` (ou reinicie o back). |
| **"O usuário configurado não existe no Chess.com"** | Confira a grafia do nome. Use o nome do perfil público (a URL `chess.com/member/NOME`). |
| **Sincroniza mas não aparece nenhuma partida** | O Chess.com só entrega partidas de perfis públicos. Confira se o seu perfil não está privado e se você já jogou partidas de xadrez normal (variantes, como Chess960, são ignoradas). |
| **Chess.com limita as requisições (`429`) ou responde `403`** | O app espera e tenta de novo sozinho; se persistir, é o limite do Chess.com: tente de novo em alguns minutos. Uma rede com proxy ou VPN de uso compartilhado pode ser bloqueada: tente de outra rede. |
| **Dicas: "desligado" / provedor não configurado** | Normal: o recurso é opcional. Defina `LLM_PROVIDER`, `LLM_MODEL` e, se precisar, `LLM_API_KEY` no `.env`; a tela diz o que falta. |
| **Dicas: erro de chave (`provider_auth`) ou limite de uso** | Confira a `LLM_API_KEY` e o saldo/limite na conta do provedor. Se vier um erro de redirecionamento, confira `LLM_BASE_URL`. |
| **Dicas com Ollama no Docker não conectam** | Use `host.docker.internal`, não `localhost`, e deixe o Ollama escutar fora do loopback (veja [acima](#usar-um-modelo-rodando-no-seu-computador-ollama-lm-studio)). |
| **Permissão negada ao escrever o banco** | Com o volume nomeado isso não deveria ocorrer. Se mudou o `docker-compose.yml` para uma pasta `./data`, ela precisa ser gravável pelo usuário 10001 (`sudo chown -R 10001:10001 data`). Sem Docker, a pasta `backend/data/` precisa ser sua. |
| **A `api` fica "unhealthy"** | `docker compose logs api`. Um valor inválido no `.env` (por exemplo `PUZZLE_VERIFY_DEPTH` menor que `PUZZLE_DEPTH`) faz o app recusar subir, e a mensagem diz qual. |
| **Tela em branco ou "502 Bad Gateway"** | A `api` ainda está subindo (espere ~30 s) ou caiu: `docker compose ps` e `docker compose logs api`. |

## Créditos e licenças de dados

- **Base de aberturas:** [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings), domínio público
  (CC0 1.0). Cópia versionada em [`backend/app/aberturas_base/`](backend/app/aberturas_base/); origem, commit e como
  atualizar em [`ORIGEM.md`](backend/app/aberturas_base/ORIGEM.md); texto da licença em
  [`COPYING.txt`](backend/app/aberturas_base/COPYING.txt). O app a lê do disco, sem chamadas externas.
- **Stockfish:** motor de xadrez livre, licença **GPL v3** (<https://stockfishchess.org>). O GoldFish **não o inclui** no
  repositório: usa, como um processo separado, o programa instalado na máquina ou os que vão na imagem Docker (o 19
  oficial, código em <https://github.com/official-stockfish/Stockfish/tree/sf_19>, e o pacote do Debian). Quem distribui a imagem
  distribui também o Stockfish e precisa cumprir a GPL v3, inclusive a oferta do código-fonte.
- **API pública do Chess.com:** as partidas são do jogador e vêm da API de dados públicos do Chess.com
  (<https://www.chess.com/news/view/published-data-api>), usada com um User-Agent genérico e respeitando o limite de
  requisições. O GoldFish **não é afiliado nem endossado** pelo Chess.com.
- **Bibliotecas:** [python-chess](https://python-chess.readthedocs.io) (GPL v3 ou posterior), FastAPI, SQLAlchemy, Alembic
  (MIT), React, Vite, chess.js, react-chessboard e a fonte Inter (SIL OFL), entre outras; as versões exatas estão em
  `backend/uv.lock` e `frontend/package-lock.json`.

## Licença do projeto

O GoldFish é software livre, sob a **GNU Affero General Public License v3.0 ou posterior** (AGPL-3.0-or-later). O
texto completo da versão 3 está em [`LICENSE`](LICENSE).

Na prática: você pode usar, estudar, modificar e distribuir o código. Se distribuir uma versão modificada, ela
continua sob a AGPL-3.0 ou posterior, com o código-fonte. Pela seção 13 da AGPL, quem **oferecer uma versão modificada a outras
pessoas por uma rede** (por exemplo, hospedando o app para os outros usarem) precisa oferecer a elas o código-fonte
dessa versão. Usar o app só para você, na sua máquina, não cria nenhuma obrigação.

O **Stockfish** (um processo separado) e o **python-chess** (uma biblioteca usada pelo back-end) são GPL-3.0; a
GPL-3.0 e a AGPL-3.0 podem ser combinadas (seção 13 de ambas). Os ícones do app não estão neste repositório e não são cobertos
por esta licença. O catálogo de puzzles do Lichess é domínio público (CC0) e é baixado por você, fora do repositório.
Isto não é aconselhamento jurídico.
