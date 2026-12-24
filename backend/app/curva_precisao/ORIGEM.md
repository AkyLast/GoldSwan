# Curva de precisão do rating da partida (cópia versionada)

| | |
|---|---|
| Arquivos | `accuracy_curve_v1_1.json` (versão `1.1`, a usada pelo app) e `accuracy_curve_v1.json` (versão `1.0`), os dois sem alterações |
| Origem | estudo próprio do projeto: partidas do Lichess e do Chess.com analisadas fora do app, num notebook |
| Motor | Stockfish 19, profundidade 14 (conferida contra a 16 numa amostra: diferença média de 0,36 pp) |
| Observações | 7.610 lados de partidas do Lichess e 12.286 do Chess.com |
| Conteúdo | só agregados: por plataforma, a grade de rating (passo 50), a precisão esperada e a inclinação em cada ponto, o λ e metadados |

## Como a curva foi feita

1. Precisão de cada lado da partida no método do Lichess (chance de vitória, precisão por lance, média entre a harmônica e a ponderada por volatilidade).
2. Divisão treino/teste 80/20 agrupada por jogador.
3. Curva monótona (regressão isotônica) de rating para precisão esperada, uma por plataforma.
4. Inclinação em cada ponto: diferença central entre os vizinhos, com piso de 0,006 pp por ponto de rating.
5. λ escolhido para que o desvio padrão de `estimativa − rating` fique em 220 pontos: 0,272 (Lichess) e 0,273 (Chess.com) na 1.0; 0,284 e 0,285 na 1.1.

## Versões

| Versão | O que muda |
|---|---|
| `1.0` | primeira curva. No passo 1, a posição final em xeque-mate contava como perdida para as brancas mesmo quando foram elas que deram o mate, o que tirava dezenas de pontos de quem vencia dando mate de brancas |
| `1.1` | a mesma amostra, as mesmas grades e o mesmo método, com o mate no tabuleiro valendo para quem deu o mate. Mudaram o λ, o erro médio e a faixa da curva (Chess.com de 52–81 para 58–83 pp) |

O app carrega a **maior versão** cujo arquivo existe (`ARQUIVOS_CURVA` em `app/services/rating_partida.py`) e confere que o `version` do arquivo é o esperado. O jeito de contar o mate no tabuleiro acompanha a versão carregada (`MATE_ZERO_COMPAT_POR_VERSAO`): a 1.0 reproduz o defeito, para ficar coerente com a curva, e a 1.1 usa o mate certo.

O app lê este arquivo do disco uma vez (`app/services/rating_partida.py`) e recusa uma curva que não passe na validação.

## Atualizar a curva

1. Gere o JSON novo com o mesmo formato e aumente `version`.
2. Ponha o arquivo nesta pasta e acrescente a versão e o arquivo a `ARQUIVOS_CURVA`, e o modo do mate a `MATE_ZERO_COMPAT_POR_VERSAO`. Uma versão fora dessa lista vira `curve_invalid` na rota.
3. Só com curva 1.1 ou maior `RATING_PUBLICATION=full` mostra o número. O ajuste da mediana (`RATING_MEDIAN_ADJUST`) é recalibrado a cada curva.
4. Atualize esta página e rode `uv run pytest tests/test_rating_partida_curva.py tests/test_precisao_partida.py tests/test_rating_partida_rotas.py`.
