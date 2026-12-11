"""Número da migração da etapa 9 num só lugar: renumerar na integração é trocar estas constantes (e o nome do arquivo)."""

from pathlib import Path

REVISION = "0007"
PREVIOUS = "0006"
FILE_NAME = "0007_classificacao_completa.py"
VERSIONS_DIR = Path(__file__).resolve().parents[1] / "app/db/migrations/versions"
