"""Tabelas do banco. Mudou algo aqui? Crie uma migração (ver README).

Datas são gravadas em UTC sem fuso (o SQLite não guarda fuso).
"""

from datetime import date, datetime

from sqlalchemy import CheckConstraint, Float, ForeignKey, Index, MetaData, String, Text, UniqueConstraint, text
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
    # Versão de geração de puzzles aplicada à partida (services/puzzles.py). Vazio: pendente.
    # Reanalisar a partida zera (fila_analise._save), e os puzzles dela são refeitos.
    puzzle_version: Mapped[str] = mapped_column(String(40), server_default="")
    # 1: análise rápida (só as classes de erro); 2: completa (colunas eval_second_* e sacrifice_value preenchidas).
    analysis_version: Mapped[int] = mapped_column(server_default="1")
    # As nove classes dos dois lados (JSON), guardadas para a lista de partidas não recalculá-las (etapa 10).
    # `class_counts_key` resume as regras com que foram contadas (services/contagem_classes.py): outra chave = recontar.
    # Quem grava a análise grava SEMPRE as duas (NULL explícito em v1 e `failed`).
    class_counts: Mapped[str | None] = mapped_column(Text)
    class_counts_key: Mapped[str | None] = mapped_column(String(40))
    accuracy_user: Mapped[float | None]
    accuracy_opponent: Mapped[float | None]
    accuracy_key: Mapped[str | None] = mapped_column(String(40))


class Move(Base):
    """Um lance de uma partida analisada (dos dois jogadores).

    Avaliações sempre do ponto de vista das brancas; ver services/classificador.py.
    """

    __tablename__ = "moves"
    __table_args__ = (
        UniqueConstraint("game_id", "ply"),
        Index("ix_moves_win_chance_loss", "win_chance_loss"),
        Index("ix_moves_game_id_color_phase_win_chance_loss", "game_id", "color", "phase", "win_chance_loss"),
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

    # Análise completa (versão 2). Nulo: não calculado. Ver docs/API.md, "Etapa 9".
    eval_second_cp: Mapped[int | None]  # 2º melhor lance, só onde o jogador jogou o melhor (brancas)
    eval_second_mate: Mapped[int | None]  # nunca junto com eval_second_cp (garantido por quem grava)
    sacrifice_value: Mapped[int | None]  # material entregue; 0: não foi sacrifício
    sacrifice_loss: Mapped[float | None]
    sacrifice_depth: Mapped[int | None]


class Puzzle(Base):
    """Um puzzle de treino. Hoje só do tipo "own_mistake": o erro do próprio usuário.

    Colunas que só fazem sentido para esse tipo são opcionais, para outros tipos (ex.: base
    do Lichess) entrarem depois sem migração destrutiva. Avaliações: sempre das brancas.
    """

    __tablename__ = "puzzles"
    __table_args__ = (
        UniqueConstraint("kind", "game_id", "ply"),
        Index("ix_puzzles_status_phase_theme", "status", "phase", "theme"),
        Index("ix_puzzles_epd", "epd"),
        Index("ix_puzzles_game_id", "game_id"),
        Index("ix_puzzles_owner_lichess_id", "owner", "lichess_id", unique=True, sqlite_where=text("kind = 'lichess'")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), server_default="own_mistake")
    game_id: Mapped[int | None] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"))
    ply: Mapped[int | None]  # meio-lance do erro na partida
    status: Mapped[str] = mapped_column(String(10))  # ready | discarded
    discard_reason: Mapped[str | None] = mapped_column(String(30))

    fen: Mapped[str] = mapped_column(String(100))  # posição antes do erro
    epd: Mapped[str] = mapped_column(String(100))
    color: Mapped[str] = mapped_column(String(5))  # quem joga (o usuário)
    phase: Mapped[str] = mapped_column(String(10))
    theme: Mapped[str] = mapped_column(String(10))
    loss: Mapped[float | None] = mapped_column(Float)  # cópia de moves.win_chance_loss

    mistake_uci: Mapped[str | None] = mapped_column(String(5))
    mistake_san: Mapped[str | None] = mapped_column(String(10))
    last_move_uci: Mapped[str | None] = mapped_column(String(5))
    last_move_san: Mapped[str | None] = mapped_column(String(10))
    solution_uci: Mapped[str] = mapped_column(String(5))
    line_uci: Mapped[str] = mapped_column(Text)  # lances UCI separados por espaço

    eval_best_cp: Mapped[int | None]
    eval_best_mate: Mapped[int | None]
    eval_second_cp: Mapped[int | None]
    eval_second_mate: Mapped[int | None]
    opening_line: Mapped[str | None] = mapped_column(Text)  # UCI com vírgulas; None se ply > 40

    engine_version: Mapped[str | None] = mapped_column(String(100))
    depth: Mapped[int | None]
    generation: Mapped[str] = mapped_column(String(40))
    generated_at: Mapped[datetime]

    lichess_id: Mapped[str | None] = mapped_column(String(8))
    owner: Mapped[str | None] = mapped_column(String(50))
    source_rating: Mapped[int | None]
    tags: Mapped[str | None] = mapped_column(Text)


class LichessPuzzle(Base):
    __tablename__ = "lichess_puzzles"
    __table_args__ = (
        UniqueConstraint("lichess_id"),
        Index("ix_lichess_puzzles_catalog_theme_rating", "catalog_theme", "rating"),
        Index("ix_lichess_puzzles_rating", "rating"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    lichess_id: Mapped[str] = mapped_column(String(8))
    fen: Mapped[str] = mapped_column(String(100))
    moves: Mapped[str] = mapped_column(Text)
    rating: Mapped[int]
    popularity: Mapped[int]
    nb_plays: Mapped[int]
    tags: Mapped[str] = mapped_column(Text)
    opening: Mapped[str | None] = mapped_column(String(200))
    catalog_theme: Mapped[str] = mapped_column(String(24))


class LichessImport(Base):
    __tablename__ = "lichess_imports"

    id: Mapped[int] = mapped_column(primary_key=True)
    imported_at: Mapped[datetime]
    source_sha256: Mapped[str] = mapped_column(String(64))
    puzzles: Mapped[int]
    params: Mapped[str] = mapped_column(Text)


class TrainingProgress(Base):
    """Caixa de Leitner de um puzzle. Sem linha: puzzle novo."""

    __tablename__ = "training_progress"
    __table_args__ = (Index("ix_training_progress_due_on", "due_on"),)

    puzzle_id: Mapped[int] = mapped_column(ForeignKey("puzzles.id", ondelete="CASCADE"), primary_key=True)
    box: Mapped[int]  # 1 a 5
    due_on: Mapped[date]
    attempts: Mapped[int]  # só tentativas contadas
    hits: Mapped[int]  # acertos entre as contadas
    first_seen_on: Mapped[date]
    last_counted_on: Mapped[date]
    updated_at: Mapped[datetime]


class PuzzleAttempt(Base):
    """Toda tentativa, contada ou não (a contada é a primeira do dia do puzzle)."""

    __tablename__ = "puzzle_attempts"
    __table_args__ = (
        Index("ix_puzzle_attempts_puzzle_id", "puzzle_id"),
        Index("ix_puzzle_attempts_attempted_on", "attempted_on"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    puzzle_id: Mapped[int] = mapped_column(ForeignKey("puzzles.id", ondelete="CASCADE"))
    attempted_at: Mapped[datetime]  # UTC
    attempted_on: Mapped[date]  # o "hoje" usado (local, se o front mandou)
    move_uci: Mapped[str | None] = mapped_column(String(5))  # None: "ver solução"
    result: Mapped[str] = mapped_column(String(8))  # correct | wrong | gave_up
    counted: Mapped[bool]
    duration_ms: Mapped[int | None]
    threat_ignored: Mapped[bool | None]


class TrainingRun(Base):
    __tablename__ = "training_runs"
    __table_args__ = (Index("ix_training_runs_username_mode", "username", "mode"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50))
    mode: Mapped[str] = mapped_column(String(8))
    score: Mapped[int]
    finished_on: Mapped[date]
    created_at: Mapped[datetime]


class Tip(Base):
    """Uma dica gerada pelo LLM. Dicas da mesma geração dividem o `batch`.

    O resumo enviado NÃO é gravado (seria uma cópia por lote): ficam o hash e o retrato
    dos itens que a dica cita (`source_json`). Ver docs/API.md, "Etapa 6".
    """

    __tablename__ = "tips"
    __table_args__ = (
        UniqueConstraint("batch", "position"),
        Index("ix_tips_username_batch", "username", "batch"),
        Index("ix_tips_created_at", "created_at"),
        Index(
            "ix_tips_username_summary_hash_prompt_version_provider_model",
            "username", "summary_hash", "prompt_version", "provider", "model",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # De quem são as dicas (CHESSCOM_USERNAME na hora da geração): trocar de conta não mostra as dicas da outra.
    username: Mapped[str] = mapped_column(String(50))
    batch: Mapped[int]  # lote da geração: máximo + 1 (só roda uma geração por vez)
    position: Mapped[int]  # ordem dentro do lote
    created_at: Mapped[datetime]  # UTC
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[int]
    summary_hash: Mapped[str] = mapped_column(String(64))
    time_class: Mapped[str | None] = mapped_column(String(10))  # filtro do resumo; None: todos

    title: Mapped[str] = mapped_column(String(80))
    explanation: Mapped[str] = mapped_column(String(600))
    priority: Mapped[str] = mapped_column(String(6))  # high | medium | low
    source_keys: Mapped[str] = mapped_column(Text)  # JSON: lista de ids do resumo
    source_json: Mapped[str] = mapped_column(Text)  # JSON: retrato dos itens citados
    action_json: Mapped[str | None] = mapped_column(Text)  # JSON: {type, label, target}

    feedback: Mapped[str | None] = mapped_column(String(9))  # useful | dismissed
    feedback_at: Mapped[datetime | None]


class PositionEval(Base):
    """Cache de avaliações do motor interativo: uma linha por linha do MultiPV (`rank`).

    Avaliação sempre do ponto de vista das brancas. O conjunto de linhas de um `(epd, depth)`
    vem sempre de UMA busca. Ver docs/API.md, "Etapa 8", e services/avaliacoes.py.
    """

    __tablename__ = "position_evals"
    __table_args__ = (
        UniqueConstraint("epd", "depth", "rank", "engine_version"),
        CheckConstraint("(cp IS NULL) <> (mate IS NULL)", name="cp_xor_mate"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)  # cresce com o tempo: a poda apaga os menores
    epd: Mapped[str] = mapped_column(String(100))
    depth: Mapped[int]  # profundidade que a busca realmente alcançou
    rank: Mapped[int]  # 1 a N: posição da linha no MultiPV
    cp: Mapped[int | None]
    mate: Mapped[int | None]  # com sinal; mate em 0 nunca é guardado (posição terminal)
    pv_uci: Mapped[str] = mapped_column(String(200))  # lances UCI separados por espaço
    engine_version: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime]  # UTC
