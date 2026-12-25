import json
import math
from bisect import bisect_right
from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from pathlib import Path

PASTA_CURVA = Path(__file__).resolve().parents[1] / "curva_precisao"
ARQUIVOS_CURVA = {
    "1.0": PASTA_CURVA / "accuracy_curve_v1.json",
    "1.1": PASTA_CURVA / "accuracy_curve_v1_1.json",
}
VERSOES_ACEITAS = tuple(ARQUIVOS_CURVA)
MATE_ZERO_COMPAT_POR_VERSAO = {"1.0": True, "1.1": False}
PLATAFORMAS = ("lichess", "chesscom")
PASSO_GRADE = 50
PISO_INCLINACAO = 0.006
LIMITE_DESVIO = 1000
MULTIPLO_ESTIMATIVA = 50
PISO_ESTIMATIVA = 100
PRECISAO_MINIMA = 0.0
PRECISAO_MAXIMA = 100.0
CASAS_PRECISAO = 1


class CurvaInvalida(ValueError):
    pass


@dataclass(frozen=True)
class CurvaPlataforma:
    plataforma: str
    profundidade: int
    encolhimento: float
    ratings: tuple[int, ...]
    precisao_esperada: tuple[float, ...]
    inclinacao: tuple[float, ...]

    def cobre(self, rating: float) -> bool:
        return self.ratings[0] <= rating <= self.ratings[-1]

    def interpolar(self, valores: tuple[float, ...], rating: float) -> float:
        i = min(bisect_right(self.ratings, rating) - 1, len(self.ratings) - 2)
        inicio, fim = self.ratings[i], self.ratings[i + 1]
        fracao = (rating - inicio) / (fim - inicio)
        return valores[i] + fracao * (valores[i + 1] - valores[i])


@dataclass(frozen=True)
class Curva:
    versao: str
    plataformas: dict[str, CurvaPlataforma]


@dataclass(frozen=True)
class EstimativaRating:
    plataforma: str
    rating_referencia: int | None
    status: str
    motivo: str | None = None
    precisao_esperada: float | None = None
    diferenca_pp: float | None = None
    estimativa: int | None = None
    limite: str | None = None
    piso_aplicado: bool = False


def eh_numero(valor) -> bool:
    return isinstance(valor, (int, float)) and not isinstance(valor, bool) and math.isfinite(valor)


def lista_de_numeros(plataforma: str, dados: dict, chave: str) -> tuple:
    valores = dados.get(chave)
    if not isinstance(valores, list) or not all(eh_numero(valor) for valor in valores):
        raise CurvaInvalida(f"{plataforma}: '{chave}' precisa ser uma lista de números")
    return tuple(valores)


def validar_plataforma(plataforma: str, dados) -> CurvaPlataforma:
    if not isinstance(dados, dict):
        raise CurvaInvalida(f"{plataforma}: plataforma ausente na curva")
    if dados.get("platform") != plataforma:
        raise CurvaInvalida(f"{plataforma}: campo 'platform' diz {dados.get('platform')!r}")

    ratings = lista_de_numeros(plataforma, dados, "grid_ratings")
    esperada = lista_de_numeros(plataforma, dados, "grid_expected_acc")
    inclinacao = lista_de_numeros(plataforma, dados, "grid_slope_per_point")
    if not len(ratings) == len(esperada) == len(inclinacao):
        raise CurvaInvalida(
            f"{plataforma}: listas de tamanhos diferentes "
            f"(ratings {len(ratings)}, esperada {len(esperada)}, inclinação {len(inclinacao)})"
        )
    if len(ratings) < 2:
        raise CurvaInvalida(f"{plataforma}: a grade precisa de pelo menos 2 pontos")
    if not all(isinstance(rating, int) for rating in ratings):
        raise CurvaInvalida(f"{plataforma}: os ratings da grade precisam ser inteiros")

    for anterior, atual in pairwise(ratings):
        if atual - anterior != PASSO_GRADE:
            raise CurvaInvalida(f"{plataforma}: a grade vai de {anterior} a {atual}; o passo precisa ser {PASSO_GRADE}")
    for rating, (anterior, atual) in zip(ratings[1:], pairwise(esperada), strict=True):
        if atual < anterior:
            raise CurvaInvalida(f"{plataforma}: a precisão esperada cai em {rating} ({anterior} -> {atual})")
    for rating, valor in zip(ratings, inclinacao, strict=True):
        if valor < PISO_INCLINACAO:
            raise CurvaInvalida(f"{plataforma}: inclinação {valor} em {rating} abaixo do piso {PISO_INCLINACAO}")

    encolhimento = dados.get("lambda")
    if not eh_numero(encolhimento) or not 0 < encolhimento < 1:
        raise CurvaInvalida(f"{plataforma}: lambda {encolhimento!r} precisa estar entre 0 e 1")
    profundidade = dados.get("depth")
    if not isinstance(profundidade, int) or isinstance(profundidade, bool) or profundidade < 1:
        raise CurvaInvalida(f"{plataforma}: profundidade {profundidade!r} precisa ser um inteiro positivo")

    return CurvaPlataforma(
        plataforma=plataforma,
        profundidade=profundidade,
        encolhimento=float(encolhimento),
        ratings=ratings,
        precisao_esperada=tuple(float(valor) for valor in esperada),
        inclinacao=tuple(float(valor) for valor in inclinacao),
    )


def validar_curva(dados) -> Curva:
    if not isinstance(dados, dict):
        raise CurvaInvalida("a curva precisa ser um objeto JSON")
    versao = dados.get("version")
    if versao not in VERSOES_ACEITAS:
        raise CurvaInvalida(f"versão da curva {versao!r} não suportada (aceitas: {', '.join(VERSOES_ACEITAS)})")
    return Curva(versao=versao, plataformas={nome: validar_plataforma(nome, dados.get(nome)) for nome in PLATAFORMAS})


def ler_curva(caminho: Path) -> Curva:
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as erro:
        raise CurvaInvalida(f"{caminho.name}: JSON ilegível ({erro})") from erro
    return validar_curva(dados)


def versao_em_numeros(versao: str) -> tuple[int, ...]:
    return tuple(int(parte) for parte in versao.split("."))


def arquivo_da_maior_versao() -> tuple[str, Path]:
    disponiveis = [versao for versao, arquivo in ARQUIVOS_CURVA.items() if arquivo.is_file()]
    if not disponiveis:
        raise CurvaInvalida("nenhum arquivo de curva encontrado")
    versao = max(disponiveis, key=versao_em_numeros)
    return versao, ARQUIVOS_CURVA[versao]


@cache
def carregar_curva() -> Curva:
    versao, arquivo = arquivo_da_maior_versao()
    curva = ler_curva(arquivo)
    if curva.versao != versao:
        raise CurvaInvalida(f"{arquivo.name}: diz versão {curva.versao!r}, esperada {versao!r}")
    return curva


def arredondar_estimativa(valor: float) -> int:
    return math.floor(valor / MULTIPLO_ESTIMATIVA + 0.5) * MULTIPLO_ESTIMATIVA


def lado_do_limite(desvio: float) -> str | None:
    if desvio >= LIMITE_DESVIO:
        return "lower"
    if desvio <= -LIMITE_DESVIO:
        return "upper"
    return None


def estimar(
    plataforma: str,
    rating: int | None,
    precisao: float,
    curva: Curva | None = None,
    ajuste_mediana: float = 0.0,
) -> EstimativaRating:
    curvas = (curva if curva is not None else carregar_curva()).plataformas
    if plataforma not in curvas:
        raise ValueError(f"plataforma {plataforma!r} sem curva (há: {', '.join(curvas)})")
    curva_plataforma = curvas[plataforma]

    if rating is None:
        return EstimativaRating(plataforma, None, "unavailable", "no_rating")
    if not curva_plataforma.cobre(rating):
        return EstimativaRating(plataforma, rating, "unavailable", "rating_out_of_grid")
    if not eh_numero(precisao) or not PRECISAO_MINIMA <= precisao <= PRECISAO_MAXIMA:
        return EstimativaRating(plataforma, rating, "unavailable", "invalid_accuracy")

    esperada = curva_plataforma.interpolar(curva_plataforma.precisao_esperada, rating)
    inclinacao = curva_plataforma.interpolar(curva_plataforma.inclinacao, rating)
    desvio = (precisao - esperada) / inclinacao
    desvio_limitado = max(-LIMITE_DESVIO, min(LIMITE_DESVIO, desvio))
    valor = rating + curva_plataforma.encolhimento * desvio_limitado + ajuste_mediana
    estimativa = arredondar_estimativa(valor)
    piso_aplicado = estimativa < PISO_ESTIMATIVA

    return EstimativaRating(
        plataforma=plataforma,
        rating_referencia=rating,
        status="ok",
        precisao_esperada=round(esperada, CASAS_PRECISAO),
        diferenca_pp=round(precisao - esperada, CASAS_PRECISAO),
        estimativa=max(estimativa, PISO_ESTIMATIVA),
        limite="upper" if piso_aplicado else lado_do_limite(desvio),
        piso_aplicado=piso_aplicado,
    )
