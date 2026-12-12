"""Regras da avaliação do motor na árvore de aberturas (variáveis OPENINGS_EVAL_* do .env).

Só os números; quem os usa é services/arvore_avaliacao.py. Contrato: docs/API.md, "Etapa 10".
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class TreeEvalRules:
    depth: int = 14  # a posição mostrada (a barra e best_moves)
    child_depth: int = 12  # os filhos e a referência do loss: mais rasa, para a tabela encher depressa
    multipv: int = 3  # linhas da posição mostrada
    best_loss: float = 0.5  # perda máxima, em pontos, para um lance contar como "melhor do motor"
    notable_loss: float = 2.0  # a partir daqui a tela escreve "perde X pontos" (só viaja em `rules`)
