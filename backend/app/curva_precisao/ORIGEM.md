# Curva de precisão do rating da partida (cópia versionada)

| | |
|---|---|
| Arquivo | `accuracy_curve_v1.json` (sem alterações) |
| Versão | `1.0` |
| Origem | estudo próprio do projeto: partidas do Lichess e do Chess.com analisadas fora do app, num notebook |
| Motor | Stockfish 19, profundidade 14 (conferida contra a 16 numa amostra: diferença média de 0,36 pp) |
| Observações | 7.610 lados de partidas do Lichess e 12.286 do Chess.com |
| Conteúdo | só agregados: por plataforma, a grade de rating (passo 50), a precisão esperada e a inclinação em cada ponto, o λ e metadados |

## Como a curva foi feita

1. Precisão de cada lado da partida no método do Lichess (chance de vitória, precisão por lance, média entre a harmônica e a ponderada por volatilidade).
2. Divisão treino/teste 80/20 agrupada por jogador.
3. Curva monótona (regressão isotônica) de rating para precisão esperada, uma por plataforma.
4. Inclinação em cada ponto: diferença central entre os vizinhos, com piso de 0,006 pp por ponto de rating.
5. λ escolhido para que o desvio padrão de `estimativa − rating` fique em 220 pontos: 0,272 (Lichess) e 0,273 (Chess.com).

O app lê este arquivo do disco uma vez (`app/services/rating_partida.py`) e recusa uma curva que não passe na validação.

## Atualizar a curva

1. Gere o JSON novo com o mesmo formato e aumente `version`.
2. A versão precisa estar em `VERSOES_ACEITAS` (`app/services/rating_partida.py`); a 1.1 já está. Outra versão vira `curve_invalid` na rota.
3. Ponha o arquivo nesta pasta e aponte `ARQUIVO_CURVA` para ele.
4. Na 1.1 (a curva com o mate corrigido), desligue `MATE_ZERO_COMPAT_COLAB` em `app/services/precisao_partida.py` no mesmo commit: o JSON e o interruptor andam juntos.
5. Só com curva 1.1 ou maior `RATING_PUBLICATION=full` mostra o número; o ajuste da mediana (`RATING_MEDIAN_ADJUST`) é recalibrado com ela.
6. Atualize esta página e rode `uv run pytest tests/test_rating_partida_curva.py tests/test_rating_partida_rotas.py`.
