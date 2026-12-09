"""Tabelas do banco. Mudou algo aqui? Crie uma migração (ver README).

Datas são gravadas em UTC sem fuso (o SQLite não guarda fuso).
"""

from datetime import datetime

from sqlalchemy import ForeignKey, Index, MetaData, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


# Todo índice e constraint ganha um nome previsível. Sem nome, uma migração futura
# não consegue alterá-los (principalmente no SQLite).
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Game(Base):
    __tablename__ = "games"
    __table_args__ = (
        UniqueConstraint("username", "uuid"),  # impede salvar a mesma partida duas vezes
        Index("ix_games_username_end_time", "username", "end_time"),
        Index("ix_games_username_index_version", "username", "index_version"),  # conta as pendentes
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50))  # dono da partida, em minúsculas
    uuid: Mapped[str] = mapped_column(String(200))  # identificador do Chess.com
    url: Mapped[str] = mapped_column(String(200))
    end_time: Mapped[datetime]

    color: Mapped[str] = mapped_column(String(5))  # white | black (cor do usuário)
    opponent: Mapped[str] = mapped_column(String(50))
    user_rating: Mapped[int | None]
    opponent_rating: Mapped[int | None]
    result: Mapped[str] = mapped_column(String(4))  # win | draw | loss
    result_detail: Mapped[str] = mapped_column(String(30))  # código original: checkmated, resigned...
    rated: Mapped[bool]
    time_class: Mapped[str] = mapped_column(String(10))  # bullet | blitz | rapid | daily
    time_control: Mapped[str] = mapped_column(String(20))  # ex.: 600, 180+2, 1/86400

    eco: Mapped[str | None] = mapped_column(String(3))
    eco_url: Mapped[str | None] = mapped_column(Text)
    opening_name: Mapped[str] = mapped_column(String(200))
    opening_family: Mapped[str] = mapped_column(String(100))

    pgn: Mapped[str] = mapped_column(Text)  # lances e relógios: base da análise da etapa 2
    # JSON original do Chess.com (sem o PGN), para extrair outros campos sem baixar de novo.
    raw_json: Mapped[str] = mapped_column(Text)

    # Índice da árvore (services/indice.py). Sem default no Python: quem não preenche
    # deixa o banco pôr o server_default.
    index_version: Mapped[int] = mapped_column(server_default="0")  # 0: ainda não indexada
    family_line: Mapped[str] = mapped_column(Text, server_default="")  # UCIs até entrar na família
    theory_plies: Mapped[int] = mapped_column(server_default="0")  # até a última posição na base
    # Posição de onde saiu e o lance. Os dois None: não saiu. Posição sem lance: saída
    # desconhecida (a leitura parou ainda na base).
    theory_exit_epd: Mapped[str | None] = mapped_column(String(100))
    theory_exit_uci: Mapped[str | None] = mapped_column(String(5))
    theory_exit_san: Mapped[str | None] = mapped_column(String(10))

    positions: Mapped[list["GamePosition"]] = relationship(cascade="all, delete-orphan")


class GamePosition(Base):
    """Uma posição por onde a partida passou (até 40 meios-lances) e o lance feito nela."""

    __tablename__ = "game_positions"
    __table_args__ = (Index("ix_game_positions_epd_game_id_uci", "epd", "game_id", "uci"),)

    game_id: Mapped[int] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"), primary_key=True)
    ply: Mapped[int] = mapped_column(primary_key=True)  # o do lance feito a partir da posição
    epd: Mapped[str] = mapped_column(String(100))
    uci: Mapped[str | None] = mapped_column(String(5))  # None: a partida terminou aqui
    san: Mapped[str | None] = mapped_column(String(10))


class RepertoireMove(Base):
    """O lance que o usuário escolheu para uma posição, jogando de uma cor."""

    __tablename__ = "repertoire_moves"

    username: Mapped[str] = mapped_column(String(50), primary_key=True)
    color: Mapped[str] = mapped_column(String(5), primary_key=True)
    epd: Mapped[str] = mapped_column(String(100), primary_key=True)
    uci: Mapped[str] = mapped_column(String(5))
    line: Mapped[str] = mapped_column(Text)  # caminho usado ao marcar, em UCI com vírgulas
    updated_at: Mapped[datetime]


class ArchiveMonth(Base):
    """Controle dos arquivos mensais já baixados."""

    __tablename__ = "archive_months"

    username: Mapped[str] = mapped_column(String(50), primary_key=True)
    month: Mapped[str] = mapped_column(String(7), primary_key=True)  # AAAA-MM
    complete: Mapped[bool]  # True: mês fechado, não baixar mais
    fetched_at: Mapped[datetime]


class SyncInfo(Base):
    __tablename__ = "sync_info"

    username: Mapped[str] = mapped_column(String(50), primary_key=True)
    last_success_at: Mapped[datetime]


class GameAnalysis(Base):
    """Uma linha por partida processada pelo motor. Sem linha: ainda está na fila."""

    __tablename__ = "game_analyses"

    game_id: Mapped[int] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"), primary_key=True)
    status: Mapped[str] = mapped_column(String(6))  # done | failed
    error: Mapped[str | None] = mapped_column(Text)
    engine_version: Mapped[str] = mapped_column(String(100))
    depth: Mapped[int]
    analyzed_at: Mapped[datetime]


class Move(Base):
    """Um lance de uma partida analisada (dos dois jogadores).

    Avaliações sempre do ponto de vista das brancas; ver services/classificador.py.
    """

    __tablename__ = "moves"
    __table_args__ = (
        UniqueConstraint("game_id", "ply"),
        Index("ix_moves_win_chance_loss", "win_chance_loss"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"))
    ply: Mapped[int]  # meio-lance, a partir de 1
    move_number: Mapped[int]  # número do lance na notação
    color: Mapped[str] = mapped_column(String(5))  # quem jogou
    san: Mapped[str] = mapped_column(String(10))
    uci: Mapped[str] = mapped_column(String(5))
    fen_before: Mapped[str] = mapped_column(String(100))

    eval_before_cp: Mapped[int | None]
    eval_before_mate: Mapped[int | None]
    eval_after_cp: Mapped[int | None]
    eval_after_mate: Mapped[int | None]
    best_uci: Mapped[str | None] = mapped_column(String(5))
    best_san: Mapped[str | None] = mapped_column(String(10))

    # Derivadas das colunas acima (podem ser recalculadas sem o motor).
    phase: Mapped[str] = mapped_column(String(10))
    win_chance_loss: Mapped[float]  # pontos percentuais perdidos por quem jogou
