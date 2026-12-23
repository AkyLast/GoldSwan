import json
import os
from pathlib import Path


def localizar_pasta_de_rotulos():
    pasta = os.environ.get("GOLDFISH_ROTULOS_DIR")
    if pasta and Path(pasta).is_dir():
        return Path(pasta)
    return Path(__file__).resolve().parent / "sem-rotulos"


PASTA_ROTULOS = localizar_pasta_de_rotulos()


def casos_de_rotulo(nome):
    caminho = PASTA_ROTULOS / nome
    return json.loads(caminho.read_text()) if caminho.exists() else None
