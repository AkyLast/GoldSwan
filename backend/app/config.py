"""Configuração lida do .env da raiz do projeto (variáveis de ambiente têm prioridade)."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

BACKEND_DIR = Path(__file__).resolve().parents[1]
ENV_FILE = BACKEND_DIR.parent / ".env"
DEFAULT_DATABASE_URL = "sqlite:///data/treinador.db"
PUZZLE_CLASSES = ("inaccuracy", "mistake", "blunder")
LLM_PROVIDERS = ("none", "openai_compat", "anthropic")


@dataclass(frozen=True)
class Settings:
    username: str | None  # usuário do Chess.com; None se não configurado
    database_url: str
    stockfish_path: str | None = None  # None: procura no PATH e em /usr/games
    analysis_depth: int = 12
    analysis_workers: int = 2
    # Geração de puzzles (etapa 5). Mudar qualquer um conta como nova versão de geração:
    # os puzzles são refeitos (ver services/puzzles.py, generation_version).
    puzzle_min_class: str = "mistake"  # inaccuracy | mistake | blunder: pior ou igual a esta vira candidato
    puzzle_max_per_game: int = 3
    puzzle_margin: float = 10.0  # pontos de chance de vitória entre o 1º e o 2º melhor lance
    puzzle_depth: int = 14
    puzzle_verify_depth: int = 18  # confirmação do lance único (MultiPV 2 subavalia a 2ª linha)
    # Dicas com LLM (etapa 6). Padrão: desligado. Ver services/llm.py.
    llm_provider: str = "none"  # none | openai_compat | anthropic
    llm_model: str = ""
    llm_base_url: str = ""
    # repr=False: se alguém imprimir as Settings (log, erro, depurador), a chave não aparece.
    llm_api_key: str = field(default="", repr=False)
    llm_timeout_seconds: int = 120
    llm_max_output_tokens: int = 16000
    tips_max: int = 5
    tips_key_positions: int = 8


def load_settings(env_file: Path = ENV_FILE) -> Settings:
    settings = _load_settings(env_file)
    if settings.puzzle_verify_depth < settings.puzzle_depth:
        raise ValueError(
            f"PUZZLE_VERIFY_DEPTH ({settings.puzzle_verify_depth}) no .env não pode ser menor que "
            f"PUZZLE_DEPTH ({settings.puzzle_depth})"
        )
    return settings


def _load_settings(env_file: Path) -> Settings:
    values = {**dotenv_values(env_file), **os.environ}
    username = (values.get("CHESSCOM_USERNAME") or "").strip()
    database_url = (values.get("DATABASE_URL") or "").strip()
    return Settings(
        username=username or None,
        database_url=database_url or DEFAULT_DATABASE_URL,
        stockfish_path=(values.get("STOCKFISH_PATH") or "").strip() or None,
        analysis_depth=read_int(values, "ANALYSIS_DEPTH", default=12, maximum=20),
        analysis_workers=read_int(values, "ANALYSIS_WORKERS", default=2, maximum=16),
        puzzle_min_class=read_choice(values, "PUZZLE_MIN_CLASS", "mistake", PUZZLE_CLASSES),
        puzzle_max_per_game=read_int(values, "PUZZLE_MAX_PER_GAME", default=3, maximum=50),
        puzzle_margin=read_float(values, "PUZZLE_MARGIN", default=10.0, maximum=100, minimum=0.1),
        puzzle_depth=read_int(values, "PUZZLE_DEPTH", default=14, maximum=24),
        puzzle_verify_depth=read_int(values, "PUZZLE_VERIFY_DEPTH", default=18, maximum=26),
        llm_provider=read_choice(values, "LLM_PROVIDER", "none", LLM_PROVIDERS),
        llm_model=(values.get("LLM_MODEL") or "").strip(),
        llm_base_url=(values.get("LLM_BASE_URL") or "").strip().rstrip("/"),
        llm_api_key=(values.get("LLM_API_KEY") or "").strip(),
        llm_timeout_seconds=read_int(values, "LLM_TIMEOUT_SECONDS", default=120, maximum=600),
        llm_max_output_tokens=read_int(values, "LLM_MAX_OUTPUT_TOKENS", default=16000, maximum=21000, minimum=200),
        tips_max=read_int(values, "TIPS_MAX", default=5, maximum=10),
        tips_key_positions=read_int(values, "TIPS_KEY_POSITIONS", default=8, maximum=20, minimum=0),
    )


def read_int(values: dict, name: str, default: int, maximum: int, minimum: int = 1) -> int:
    text = (values.get(name) or "").strip()
    if not text:
        return default
    if not text.isdigit() or not minimum <= int(text) <= maximum:
        raise ValueError(f"{name} no .env deve ser um inteiro de {minimum} a {maximum}, não {text!r}")
    return int(text)


def read_float(values: dict, name: str, default: float, maximum: float, minimum: float = 0) -> float:
    text = (values.get(name) or "").strip()
    if not text:
        return default
    try:
        number = float(text.replace(",", "."))
    except ValueError:
        number = -1.0
    if not minimum <= number <= maximum:  # também recusa "nan" e "inf"
        raise ValueError(f"{name} no .env deve ser um número de {minimum:g} a {maximum:g}, não {text!r}")
    return number


def read_choice(values: dict, name: str, default: str, choices: tuple[str, ...]) -> str:
    text = (values.get(name) or "").strip().lower()
    if not text:
        return default
    if text not in choices:
        raise ValueError(f"{name} no .env deve ser um destes: {', '.join(choices)}; não {text!r}")
    return text
