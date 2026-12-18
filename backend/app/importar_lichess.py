import argparse
import re
import sys

from sqlalchemy.orm import sessionmaker

from app.clock import utcnow
from app.config import load_settings
from app.db.database import create_db_engine
from app.db.migrate import upgrade_to_head
from app.services.lichess_importacao import ImportParams, ImportProblem, Selection, save_catalog, select_puzzles
from app.services.lichess_temas import CATALOG_THEMES

USAGE_ERROR = 2
DESCRIPTION = "Importa parte do arquivo de puzzles do Lichess (CC0) para o catálogo de treino. Não usa a rede."
EPILOG = (
    "Baixe lichess_db_puzzle.csv.zst em database.lichess.org para qualquer pasta. Rodar de novo troca o catálogo; "
    "puzzles já resolvidos, tentativas e revisões ficam."
)


def positive(text: str) -> int:
    number = int(text)
    if number < 1:
        raise argparse.ArgumentTypeError("deve ser 1 ou mais")
    return number


def not_negative(text: str) -> int:
    number = int(text)
    if number < 0:
        raise argparse.ArgumentTypeError("deve ser 0 ou mais")
    return number


def rating_range(text: str) -> tuple[int, int]:
    match = re.fullmatch(r"(\d{1,4})-(\d{1,4})", text)
    if not match or int(match[1]) > int(match[2]):
        raise argparse.ArgumentTypeError("use MÍNIMO-MÁXIMO, como 600-2599")
    return int(match[1]), int(match[2])


def read_arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m app.importar_lichess", description=DESCRIPTION, epilog=EPILOG)
    default = ImportParams()
    parser.add_argument("arquivo", help=".csv.zst, .csv ou - (entrada padrão)")
    parser.add_argument("--sha256", help="recusa o arquivo se o SHA-256 dele for outro")
    parser.add_argument("--por-tema", type=positive, default=default.per_theme)
    parser.add_argument("--por-abertura", type=not_negative, default=default.per_opening)
    parser.add_argument("--rating", type=rating_range, default=(default.rating_min, default.rating_max))
    parser.add_argument("--popularidade-min", type=int, default=default.min_popularity)
    parser.add_argument("--partidas-min", type=int, default=default.min_plays)
    parser.add_argument("--desvio-max", type=int, default=default.max_deviation)
    parser.add_argument("--semente", type=int, default=default.seed)
    parser.add_argument("--ensaio", action="store_true", help="só conta; não abre o banco")
    return parser.parse_args(argv)


def read_selection(path: str, params: ImportParams) -> Selection:
    if path == "-":
        return select_puzzles(sys.stdin.buffer, params)
    try:
        with open(path, "rb") as stream:
            return select_puzzles(stream, params)
    except OSError:
        raise ImportProblem("não foi possível ler o arquivo") from None


def summary(selection: Selection) -> str:
    counts = selection.per_theme
    short = [f"{theme} {counts[theme]}" for theme in CATALOG_THEMES if counts[theme] < selection.params.per_theme]
    lines = [
        f"{selection.rows} linhas lidas, {selection.eligible} passaram nos filtros.",
        f"{counts.total()} puzzles escolhidos em {len(counts)} temas"
        f" ({selection.bad_rows} linhas ruins, {selection.invalid} puzzles inválidos).",
    ]
    if selection.params.per_opening:
        lines.append(f"Mais {selection.opening_extras} puzzles para a cota de {selection.params.per_opening} por abertura.")
    if short:
        lines.append(f"Temas abaixo da cota: {', '.join(short)}.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = read_arguments(argv)
    params = ImportParams(
        per_theme=args.por_tema, per_opening=args.por_abertura, rating_min=args.rating[0], rating_max=args.rating[1],
        min_popularity=args.popularidade_min, min_plays=args.partidas_min, max_deviation=args.desvio_max,
        seed=args.semente,
    )
    try:
        selection = read_selection(args.arquivo, params)
        if args.sha256 and args.sha256.lower() != selection.sha256:
            raise ImportProblem("o SHA-256 do arquivo não confere")
        print(summary(selection))
        if not selection.chosen:
            raise ImportProblem("nenhum puzzle passou nos filtros")
    except ImportProblem as problem:
        print(f"Importação cancelada: {problem}. Nada foi gravado.", file=sys.stderr)
        return USAGE_ERROR
    if args.ensaio:
        print("Ensaio: nada foi gravado.")
        return 0
    engine = create_db_engine(load_settings().database_url)
    upgrade_to_head(engine)
    save_catalog(sessionmaker(engine), selection, utcnow().replace(tzinfo=None))
    print("Catálogo gravado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
