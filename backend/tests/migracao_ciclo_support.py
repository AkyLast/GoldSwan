from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text

from app.db.database import create_db_engine
from app.db.migrate import MIGRATIONS_DIR

BACKEND_DIR = Path(__file__).resolve().parents[1]


def configuracao(connection) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["connection"] = connection
    return config


def diretorio_de_scripts() -> ScriptDirectory:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_DIR).replace("%", "%%"))
    return ScriptDirectory.from_config(config)


def cadeia_de_revisoes() -> list[str]:
    return [script.revision for script in reversed(list(diretorio_de_scripts().walk_revisions()))]


def cabecas() -> list[str]:
    return list(diretorio_de_scripts().get_heads())


def banco_em_arquivo(tmp_path, nome="ciclo.db"):
    url = f"sqlite:///{tmp_path / nome}"
    return url, create_db_engine(url)


def subir(engine, revisao="head"):
    with engine.begin() as connection:
        command.upgrade(configuracao(connection), revisao)


def descer(engine, revisao):
    with engine.begin() as connection:
        command.downgrade(configuracao(connection), revisao)


def conferir_modelos(engine):
    with engine.connect() as connection:
        command.check(configuracao(connection))


def revisao_atual(engine) -> str | None:
    with engine.connect() as connection:
        existe = "alembic_version" in inspect(connection).get_table_names()
        return connection.scalar(text("SELECT version_num FROM alembic_version")) if existe else None


def esquema_de(engine) -> dict:
    inspetor = inspect(engine)
    tabelas = {}
    for nome in sorted(inspetor.get_table_names()):
        if nome == "alembic_version":
            continue
        tabelas[nome] = {
            "colunas": {
                coluna["name"]: (str(coluna["type"]), coluna["nullable"], str(coluna["default"]))
                for coluna in inspetor.get_columns(nome)
            },
            "pk": tuple(inspetor.get_pk_constraint(nome)["constrained_columns"]),
            "indices": sorted(
                (indice["name"], tuple(indice["column_names"]), bool(indice["unique"]))
                for indice in inspetor.get_indexes(nome)
            ),
            "fks": sorted(
                (tuple(fk["constrained_columns"]), fk["referred_table"], tuple(fk["referred_columns"]))
                for fk in inspetor.get_foreign_keys(nome)
            ),
            "unicas": sorted(
                (tuple(item["column_names"])) for item in inspetor.get_unique_constraints(nome)
            ),
        }
    return tabelas


def gatilhos_de(engine) -> set[str]:
    with engine.connect() as connection:
        return {linha[0] for linha in connection.execute(text("SELECT name FROM sqlite_master WHERE type = 'trigger'"))}


def contar_linhas(engine, tabelas) -> dict[str, int]:
    with engine.connect() as connection:
        return {tabela: connection.scalar(text(f"SELECT count(*) FROM {tabela}")) for tabela in tabelas}


def reaplicar(engine, revisao_anterior, revisao="head"):
    antes = esquema_de(engine)
    descer(engine, revisao_anterior)
    meio = esquema_de(engine)
    subir(engine, revisao)
    return antes, meio, esquema_de(engine)
