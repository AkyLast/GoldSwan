import sqlite3
from pathlib import Path

def localizar_pasta_de_medida():
    for pasta in Path(__file__).resolve().parents:
        candidata = pasta / ".agentes" / "Alicerce" / "medida"
        if candidata.is_dir():
            return candidata
    return Path(__file__).resolve().parent / "sem-medida"


PASTA_MEDIDA = localizar_pasta_de_medida()


def banco_de_medida(nome):
    caminho = PASTA_MEDIDA / f"{nome}.db"
    return caminho if caminho.exists() else None


def copiar_pela_api_de_backup(origem, destino):
    leitura = sqlite3.connect(f"file:{origem}?mode=ro", uri=True)
    escrita = sqlite3.connect(destino)
    try:
        leitura.backup(escrita)
    finally:
        escrita.close()
        leitura.close()
    return destino
