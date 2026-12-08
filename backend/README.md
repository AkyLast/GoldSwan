# Back-end do GoldFish

API FastAPI que baixa as partidas do Chess.com para um SQLite e calcula estatísticas de abertura.
O contrato com o front está em [`../docs/API.md`](../docs/API.md).

## Instalar e rodar

Precisa do [uv](https://docs.astral.sh/uv/) (ele instala o Python 3.12 se faltar).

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
```

## Onde cada coisa fica

| Caminho | Conteúdo |
|---|---|
| `app/main.py` | `create_app`: liga configuração, banco, serviços e rotas |
| `app/config.py` | leitura do `.env` da raiz |
| `app/schemas.py` | formatos das respostas |
| `app/api/` | rotas (`health`, `sync`, `stats`), dependências e erros |
| `app/services/chesscom.py` | cliente HTTP do Chess.com (User-Agent, espera em 429) |
| `app/services/partidas.py` | JSON do Chess.com → linha de `games`; o que é ignorado |
| `app/services/aberturas.py` | nome e família da abertura a partir do `ECOUrl` |
| `app/services/sincronizacao.py` | download em background e controle de meses |
| `app/services/estatisticas.py` | resumo e aberturas |
| `app/db/` | conexão e tabelas (`games`, `archive_months`, `sync_info`) |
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
