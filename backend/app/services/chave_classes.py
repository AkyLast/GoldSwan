"""A contagem de classes guardada por partida: a chave das regras e a leitura (sem banco, sem motor).

Separado de contagem_classes.py porque a lista de partidas (consulta_partidas.py) lê a contagem e a contagem
usa `build_moves` de lá: sem este módulo, um importaria o outro.
"""

import hashlib
import json
from dataclasses import asdict

from app.schemas import ClassCounts
from app.services.classes import ClassRules
from app.services.classificador import THRESHOLDS

CLASSES_CODE_VERSION = 1  # subir quando a lógica das classes (services/classes.py) mudar sem mudar as regras


def rules_key(rules: ClassRules) -> str:
    """Resumo curto das regras: cortes de classe, cortes de erro e a versão do código das classes."""
    text = json.dumps([CLASSES_CODE_VERSION, sorted(THRESHOLDS.items()), sorted(asdict(rules).items())])
    return hashlib.sha1(text.encode()).hexdigest()[:16]


def no_counts() -> dict:
    """NULL EXPLÍCITO (análise rápida, `failed`): `session.merge` mantém a coluna que não é informada."""
    return {"class_counts": None, "class_counts_key": None}


def read_counts(stored: str | None, stored_key: str | None, current_key: str) -> ClassCounts | None:
    """A contagem guardada, só se foi feita com as regras de agora (`current_key`: `rules_key`, calculada UMA vez
    por consulta, não por partida)."""
    if stored is None or stored_key != current_key:
        return None
    try:
        return ClassCounts.model_validate_json(stored)
    except ValueError:  # banco editado à mão: vale como "ainda não contada" (a recontagem corrige)
        return None
