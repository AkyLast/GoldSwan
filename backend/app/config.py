"""Configuração lida do .env da raiz do projeto (variáveis de ambiente têm prioridade)."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

BACKEND_DIR = Path(__file__).resolve().parents[1]
ENV_FILE = BACKEND_DIR.parent / ".env"
DEFAULT_DATABASE_URL = "sqlite:///data/treinador.db"


@dataclass(frozen=True)
class Settings:
    username: str | None  # usuário do Chess.com; None se não configurado
    database_url: str


def load_settings(env_file: Path = ENV_FILE) -> Settings:
    values = {**dotenv_values(env_file), **os.environ}
    username = (values.get("CHESSCOM_USERNAME") or "").strip()
    database_url = (values.get("DATABASE_URL") or "").strip()
    return Settings(
        username=username or None,
        database_url=database_url or DEFAULT_DATABASE_URL,
    )
