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
    stockfish_path: str | None = None  # None: procura no PATH e em /usr/games
    analysis_depth: int = 12
    analysis_workers: int = 2


def load_settings(env_file: Path = ENV_FILE) -> Settings:
    values = {**dotenv_values(env_file), **os.environ}
    username = (values.get("CHESSCOM_USERNAME") or "").strip()
    database_url = (values.get("DATABASE_URL") or "").strip()
    return Settings(
        username=username or None,
        database_url=database_url or DEFAULT_DATABASE_URL,
        stockfish_path=(values.get("STOCKFISH_PATH") or "").strip() or None,
        analysis_depth=read_int(values, "ANALYSIS_DEPTH", default=12, maximum=20),
        analysis_workers=read_int(values, "ANALYSIS_WORKERS", default=2, maximum=16),
    )


def read_int(values: dict, name: str, default: int, maximum: int) -> int:
    text = (values.get(name) or "").strip()
    if not text:
        return default
    if not text.isdigit() or not 1 <= int(text) <= maximum:
        raise ValueError(f"{name} no .env deve ser um inteiro de 1 a {maximum}, não {text!r}")
    return int(text)
