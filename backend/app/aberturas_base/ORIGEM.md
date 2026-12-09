# Base de aberturas (cópia versionada)

| | |
|---|---|
| Origem | <https://github.com/lichess-org/chess-openings> |
| Commit | `48a8c0e733facfdc9a3723fe882e51ec28014074` (20/11/2026) |
| Arquivos | `a.tsv`, `b.tsv`, `c.tsv`, `d.tsv`, `e.tsv` (sem alterações) e `COPYING.txt` |
| Licença | CC0 1.0 (domínio público), texto completo em `COPYING.txt` |

Declaração de licença no README do repositório, naquele commit:

> As a collection of facts, this data set is in the public domain.
> Considerable effort was spent curating and cleaning the data. Insofar as that
> qualifies for copyright, the work is released under the
> CC0 Public Domain Dedication.

O app lê estes arquivos do disco; não há chamada externa em execução.

## Atualizar a base

1. Baixe os cinco `.tsv` e o `COPYING.txt` de um commit específico
   (`https://raw.githubusercontent.com/lichess-org/chess-openings/<commit>/a.tsv`).
2. Anote o commit e a data acima.
3. Aumente `INDEX_VERSION` em `app/services/indice.py`: as partidas salvas são reindexadas quando o app subir.
4. Rode `uv run pytest`.
