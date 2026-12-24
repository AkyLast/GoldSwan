"""Configuração lida do .env da raiz do projeto (variáveis de ambiente têm prioridade)."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

from app.security import parse_allowed_hosts
from app.services.classes import ClassRules
from app.services.regras_avaliacao import TreeEvalRules

BACKEND_DIR = Path(__file__).resolve().parents[1]
ENV_FILE = BACKEND_DIR.parent / ".env"
DEFAULT_DATABASE_URL = "sqlite:///data/treinador.db"
PUZZLE_CLASSES = ("inaccuracy", "mistake", "blunder")
LLM_PROVIDERS = ("none", "openai_compat", "anthropic")
ANALYSIS_MODES = ("full", "fast")
RATING_PUBLICATIONS = ("off", "label", "full")
RATING_ANCHORS = ("gravado", "antes_reconstruido")
RATING_MEDIAN_ADJUST_LIMIT = 300


@dataclass(frozen=True)
class Settings:
    username: str | None  # usuário do Chess.com; None se não configurado
    database_url: str
    stockfish_path: str | None = None  # None: procura no PATH e em /usr/games
    stockfish_fallback_path: str | None = None
    analysis_depth: int = 12
    analysis_workers: int = 2
    analysis_mode: str = "full"  # full | fast: padrão da análise (docs/API.md, "Etapa 9")
    # Cortes das classes novas: valem na consulta, sem reanalisar (services/classes.py).
    class_rules: ClassRules = ClassRules()
    # Avaliação do motor na árvore de aberturas (etapa 10): services/arvore_avaliacao.py.
    tree_eval: TreeEvalRules = TreeEvalRules()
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
    # Motor interativo e cache de avaliações (etapa 8). Ver services/motor_interativo.py.
    engine_interactive_workers: int = 1  # processos Stockfish do interativo
    engine_interactive_threads: int = 1  # `Threads` de cada um
    engine_interactive_hash_mb: int = 128  # `Hash` de cada um
    engine_interactive_queue: int = 32  # trabalhos esperando
    engine_interactive_time_limit: int = 30  # segundos por busca
    engine_batch_nice: int = 10  # `nice` dos motores da fila de análise e dos puzzles (0: não mexe)
    engine_cache_max_rows: int = 200000  # teto de position_evals
    engine_deep_depth: int = 20
    engine_deep_multipv: int = 3
    engine_deep_time_limit: int = 120
    engine_deep_hash_mb: int = 128
    engine_deep_threads: int = 1
    engine_deep_nice: int = 5
    engine_deep_queue: int = 2
    # Nomes de host extras aceitos pela API (app.security): para abrir o app na rede local. Já valem localhost, 127.0.0.1 e [::1].
    api_allowed_hosts: tuple[str, ...] = ()
    rating_publication: str = "label"
    rating_median_adjust: float = 0.0
    rating_anchor: str = "gravado"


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
        stockfish_fallback_path=(values.get("STOCKFISH_FALLBACK_PATH") or "").strip() or None,
        analysis_depth=read_int(values, "ANALYSIS_DEPTH", default=12, maximum=20),
        analysis_workers=read_int(values, "ANALYSIS_WORKERS", default=2, maximum=16),
        analysis_mode=read_analysis_mode(values),
        class_rules=read_class_rules(values),
        tree_eval=read_tree_eval(values),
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
        engine_interactive_workers=read_int(values, "ENGINE_INTERACTIVE_WORKERS", default=1, maximum=4),
        engine_interactive_threads=read_int(values, "ENGINE_INTERACTIVE_THREADS", default=1, maximum=4),
        engine_interactive_hash_mb=read_int(values, "ENGINE_INTERACTIVE_HASH_MB", default=128, maximum=1024, minimum=16),
        engine_interactive_queue=read_int(values, "ENGINE_INTERACTIVE_QUEUE", default=32, maximum=256),
        engine_interactive_time_limit=read_int(values, "ENGINE_INTERACTIVE_TIME_LIMIT", default=30, maximum=300),
        engine_batch_nice=read_int(values, "ENGINE_BATCH_NICE", default=10, maximum=19, minimum=0),
        engine_cache_max_rows=read_int(
            values, "ENGINE_CACHE_MAX_ROWS", default=200000, maximum=5000000, minimum=1000
        ),
        engine_deep_depth=read_int(values, "ENGINE_DEEP_DEPTH", default=20, maximum=24, minimum=20),
        engine_deep_multipv=read_int(values, "ENGINE_DEEP_MULTIPV", default=3, maximum=5, minimum=3),
        engine_deep_time_limit=read_int(values, "ENGINE_DEEP_TIME_LIMIT", default=120, maximum=600, minimum=10),
        engine_deep_hash_mb=read_int(values, "ENGINE_DEEP_HASH_MB", default=128, maximum=1024, minimum=16),
        engine_deep_threads=read_int(values, "ENGINE_DEEP_THREADS", default=1, maximum=4),
        engine_deep_nice=read_int(values, "ENGINE_DEEP_NICE", default=5, maximum=19, minimum=0),
        engine_deep_queue=read_int(values, "ENGINE_DEEP_QUEUE", default=2, maximum=8),
        api_allowed_hosts=parse_allowed_hosts(values.get("API_ALLOWED_HOSTS") or ""),
        rating_publication=read_choice(values, "RATING_PUBLICATION", "label", RATING_PUBLICATIONS),
        rating_median_adjust=read_float(
            values, "RATING_MEDIAN_ADJUST", default=0.0,
            maximum=RATING_MEDIAN_ADJUST_LIMIT, minimum=-RATING_MEDIAN_ADJUST_LIMIT,
        ),
        rating_anchor=read_choice(values, "RATING_ANCHOR", "gravado", RATING_ANCHORS),
    )


def read_tree_eval(values: dict) -> TreeEvalRules:
    default = TreeEvalRules()
    return TreeEvalRules(
        depth=read_int(values, "OPENINGS_EVAL_DEPTH", default.depth, maximum=22, minimum=8),
        child_depth=read_int(values, "OPENINGS_EVAL_CHILD_DEPTH", default.child_depth, maximum=22, minimum=8),
        multipv=read_int(values, "OPENINGS_EVAL_MULTIPV", default.multipv, maximum=5),
        best_loss=read_float(values, "OPENINGS_EVAL_BEST_LOSS", default.best_loss, maximum=2, minimum=0),
        notable_loss=read_float(values, "OPENINGS_EVAL_NOTABLE_LOSS", default.notable_loss, maximum=10, minimum=0.5),
    )


def read_class_rules(values: dict) -> ClassRules:
    default = ClassRules()
    return ClassRules(
        excellent_loss=read_float(values, "CLASS_EXCELLENT_LOSS", default.excellent_loss, maximum=4.9, minimum=0.1),
        great_margin=read_float(values, "CLASS_GREAT_MARGIN", default.great_margin, maximum=100, minimum=1),
        brilliant_band=read_float(values, "CLASS_BRILLIANT_BAND", default.brilliant_band, maximum=49, minimum=0),
        brilliant_min_after=read_float(values, "CLASS_BRILLIANT_MIN_AFTER", default.brilliant_min_after, maximum=100, minimum=0),
        brilliant_min_sacrifice=read_int(values, "CLASS_BRILLIANT_MIN_SACRIFICE", default.brilliant_min_sacrifice, maximum=9, minimum=2),
        missed_opponent_loss=read_float(values, "CLASS_MISSED_OPPONENT_LOSS", default.missed_opponent_loss, maximum=100, minimum=1),
        missed_min_chance=read_float(values, "CLASS_MISSED_MIN_CHANCE", default.missed_min_chance, maximum=100, minimum=0),
        brilliant_min_legal=read_int(values, "CLASS_BRILLIANT_MIN_LEGAL", default.brilliant_min_legal, maximum=10, minimum=1),
        brilliant_max_before=read_float(values, "CLASS_BRILLIANT_MAX_BEFORE", default.brilliant_max_before, maximum=100, minimum=50),
        brilliant_max_loss=read_float(values, "CLASS_BRILLIANT_MAX_LOSS", default.brilliant_max_loss, maximum=10, minimum=0.1),
        sacrifice_depth=read_int(values, "SACRIFICE_DEPTH", default.sacrifice_depth, maximum=24, minimum=12),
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
        number = float("nan")
    if not minimum <= number <= maximum:  # também recusa "nan" e "inf"
        raise ValueError(f"{name} no .env deve ser um número de {minimum:g} a {maximum:g}, não {text!r}")
    return number


def read_analysis_mode(values: dict) -> str:
    """Só "full" ou "fast", em minúsculas, como na API (`?mode=`): o mesmo valor vale nos dois lugares."""
    text = (values.get("ANALYSIS_MODE") or "").strip()
    if not text:
        return "full"
    if text not in ANALYSIS_MODES:
        raise ValueError(f"ANALYSIS_MODE no .env deve ser {' ou '.join(repr(m) for m in ANALYSIS_MODES)} (minúsculas); não {text!r}")
    return text


def read_choice(values: dict, name: str, default: str, choices: tuple[str, ...]) -> str:
    text = (values.get(name) or "").strip().lower()
    if not text:
        return default
    if text not in choices:
        raise ValueError(f"{name} no .env deve ser um destes: {', '.join(choices)}; não {text!r}")
    return text
