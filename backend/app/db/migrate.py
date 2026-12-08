"""Aplica as migrações do Alembic no banco configurado."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def upgrade_to_head(engine: Engine) -> None:
    """Leva o banco até a versão mais nova do esquema (não faz nada se já estiver nela)."""
    config = Config()
    # "%" é caractere especial no arquivo de configuração do Alembic, por isso é duplicado.
    config.set_main_option("script_location", str(MIGRATIONS_DIR).replace("%", "%%"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection  # env.py usa esta conexão
        command.upgrade(config, "head")
