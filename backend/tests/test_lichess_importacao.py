import hashlib
import io
import json

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db.database import create_db_engine
from app.db.models import LichessImport
from app.services import lichess_importacao
from app.services.lichess_temas import CATALOG_THEMES, GROUPS
from tests.lichess_support import (
    GAME_URL, QUIET_FEN, catalog, csv_text, database, mate_row, row, run, write_csv, zstd_frames,
)
from tests.migracao_ciclo_support import contar_linhas, descer, esquema_de, revisao_atual, subir
from tests.puzzle_support import MATE_FEN

PUZZLE = (
    "INSERT INTO puzzles (id, kind, status, fen, epd, color, phase, theme, solution_uci, line_uci, generation,"
    " generated_at, owner, lichess_id) VALUES (:id, :kind, 'ready', 'f', 'e', 'black', 'opening', 'mate', 'g7g6',"
    " 'g7g6', 'g', '2026-12-02 00:00:00', :owner, :lichess_id)"
)
ATTEMPT = (
    "INSERT INTO puzzle_attempts (puzzle_id, attempted_at, attempted_on, move_uci, result, counted)"
    " VALUES (:id, '2026-12-08 10:00:00', '2026-12-08', 'g7g6', 'correct', 1)"
)
PROGRESS = (
    "INSERT INTO training_progress (puzzle_id, box, due_on, attempts, hits, first_seen_on, last_counted_on,"
    " updated_at) VALUES (:id, 2, '2026-12-11', 1, 1, '2026-12-08', '2026-12-08', '2026-12-08 10:00:00')"
)
TRAINING = ("puzzles", "puzzle_attempts", "training_progress")


def add_puzzle(engine, puzzle_id, kind="own_mistake", owner=None, lichess_id=None):
    with engine.begin() as connection:
        connection.execute(text(PUZZLE), {"id": puzzle_id, "kind": kind, "owner": owner, "lichess_id": lichess_id})
        connection.execute(text(ATTEMPT), {"id": puzzle_id})
        connection.execute(text(PROGRESS), {"id": puzzle_id})


def test_sao_42_temas_sem_repeticao():
    assert len(CATALOG_THEMES) == 42 == sum(map(len, GROUPS.values()))
    assert set(GROUPS) == {"tactics", "mates", "middlegame", "endgames"}


def test_importa_grava_os_campos_e_nao_guarda_a_url_nem_o_caminho(tmp_path, monkeypatch, capsys):
    url = database(tmp_path, monkeypatch)
    path = write_csv(tmp_path, [
        mate_row("aaaa1", rating=916, opening="French_Defense French_Defense_Tarrasch_Variation"),
        row("aaaa2", "crushing fork middlegame", rating=1234, popularity=91, plays=1001),
    ], name="nome-secreto.csv")
    assert run(path) == 0
    engine = create_db_engine(url)
    stored = catalog(engine)
    assert set(stored) == {"aaaa1", "aaaa2"}
    mate = stored["aaaa1"]
    assert (mate["fen"], mate["moves"], mate["rating"], mate["catalog_theme"]) == (MATE_FEN, "g8f6 h5f7", 916, "mateIn1")
    assert mate["opening"] == "French_Defense French_Defense_Tarrasch_Variation"
    assert mate["tags"] == "mate mateIn1"
    fork = stored["aaaa2"]
    assert (fork["catalog_theme"], fork["popularity"], fork["nb_plays"], fork["opening"]) == ("fork", 91, 1001, None)
    with engine.connect() as connection:
        record = connection.execute(text("SELECT source_sha256, puzzles, params FROM lichess_imports")).one()
        dump = "\n".join(connection.connection.dbapi_connection.iterdump())
    assert record[0] == hashlib.sha256(path.read_bytes()).hexdigest() and record[1] == 2
    assert json.loads(record[2])["per_theme"] == 500
    assert GAME_URL not in dump and "segredoURL" not in dump and "nome-secreto" not in dump
    output = capsys.readouterr()
    assert "nome-secreto" not in output.out + output.err and MATE_FEN not in output.out + output.err


def test_linhas_ruins_e_puzzles_invalidos_sao_pulados_e_contados(tmp_path, monkeypatch, capsys):
    url = database(tmp_path, monkeypatch)
    path = write_csv(tmp_path, [
        row("good1"),
        "curta,demais",
        row("rat01", rating="alto"),
        row("fen01", fen="nao e fen"),
        row("fen02", fen="8/8/8/8/8/8/8/8 w - - 0 1"),
        row("ilg01", moves="e2e5 e7e5"),
        row("ilg02", moves="e2e4 e2e4"),
        row("odd01", moves="e2e4"),
        row("odd02", moves="e2e4 e7e5 g1f3"),
        row("uci01", moves="xx yy"),
        row("mat01", "mate mateIn1"),
        row("mat02", "fork backRankMate"),
        row("tag01", "fork <b>"),
        row("../etc"),
        row("x" * 9),
    ])
    assert run(path) == 0
    assert set(catalog(create_db_engine(url))) == {"good1"}
    assert "(4 linhas ruins, 10 puzzles inválidos)" in capsys.readouterr().out


def test_filtros_valem_nas_bordas(tmp_path, monkeypatch):
    url = database(tmp_path, monkeypatch)
    path = write_csv(tmp_path, [
        row("lo600", rating=600), row("hi259", rating=2599), row("pop90", popularity=90),
        row("ply1k", plays=1000), row("dev90", deviation=90),
        row("lo599", rating=599), row("hi260", rating=2600), row("pop89", popularity=89),
        row("ply99", plays=999), row("dev91", deviation=91),
        row("notem", "crushing middlegame"),
    ])
    assert run(path) == 0
    assert set(catalog(create_db_engine(url))) == {"lo600", "hi259", "pop90", "ply1k", "dev90"}


def test_cota_dividida_por_faixa_e_completada_pelas_vizinhas(tmp_path, monkeypatch):
    url = database(tmp_path, monkeypatch)
    rows = [row(f"a{n:03}", rating=650) for n in range(20)]
    rows += [row(f"b{n:03}", rating=850) for n in range(20)]
    rows += [row(f"c{n:03}", rating=1050) for n in range(2)]
    path = write_csv(tmp_path, rows)
    assert run(path, "--por-tema", 12, "--rating", "600-1199") == 0
    stored = catalog(create_db_engine(url))
    by_bucket = [sum(item["rating"] == rating for item in stored.values()) for rating in (650, 850, 1050)]
    assert len(stored) == 12 and by_bucket == [4, 6, 2]


def test_tema_raro_escolhe_primeiro_e_o_puzzle_entra_em_um_tema_so(tmp_path, monkeypatch, capsys):
    url = database(tmp_path, monkeypatch)
    rows = [row(f"both{n}", "fork pin") for n in range(2)] + [row("fork0", "fork")]
    assert run(write_csv(tmp_path, rows), "--por-tema", 3, "--rating", "1400-1599") == 0
    stored = catalog(create_db_engine(url))
    themes = [item["catalog_theme"] for item in stored.values()]
    assert themes.count("pin") == 2 and themes.count("fork") == 1 and len(stored) == 3
    assert all(stored[f"both{n}"]["catalog_theme"] == "pin" for n in range(2))
    assert "Temas abaixo da cota" in capsys.readouterr().out


def test_mesma_semente_mesmo_conjunto_em_qualquer_ordem(tmp_path, monkeypatch):
    rows = [row(f"p{n:03}") for n in range(60)]
    chosen = []
    for index, (order, seed) in enumerate([(rows, 7), (rows[::-1], 7), (rows, 8)]):
        url = database(tmp_path, monkeypatch, f"s{index}.db")
        path = write_csv(tmp_path, order, name=f"o{index}.csv")
        assert run(path, "--por-tema", 10, "--semente", seed, "--rating", "1400-1599") == 0
        chosen.append(set(catalog(create_db_engine(url))))
    assert len(chosen[0]) == 10 and chosen[0] == chosen[1] != chosen[2]


def test_zst_de_varios_frames_e_lido_inteiro(tmp_path, monkeypatch):
    url = database(tmp_path, monkeypatch)
    header = csv_text([])
    first = header + row("um001") + "\n" + row("um002")[:20]
    second = row("um002")[20:] + "\n" + row("um003") + "\n"
    path = tmp_path / "puzzles.csv.zst"
    path.write_bytes(zstd_frames(first, second))
    assert run(path) == 0
    assert set(catalog(create_db_engine(url))) == {"um001", "um002", "um003"}


def test_entrada_padrao(tmp_path, monkeypatch):
    url = database(tmp_path, monkeypatch)

    class Stdin:
        buffer = io.BytesIO(zstd_frames(csv_text([row("pad01")])))

    monkeypatch.setattr("sys.stdin", Stdin())
    assert run("-") == 0
    assert set(catalog(create_db_engine(url))) == {"pad01"}


@pytest.mark.parametrize("content", [
    csv_text([row("x0001")], header="a,b,c").encode(),
    b"",
    zstd_frames(csv_text([row("t0001")]), row("t0002") + "\n")[:-5],
    b"\x28\xb5\x2f\xfd" + b"lixo" * 10,
    csv_text([row("big01", url="u" * 5000)]).encode(),
    csv_text([row("pop01", popularity=1)]).encode(),
], ids=["cabecalho", "vazio", "truncado", "corrompido", "linha-enorme", "nada-passa"])
def test_arquivo_que_nao_serve_cancela_e_preserva_o_catalogo(tmp_path, monkeypatch, capsys, content):
    url = database(tmp_path, monkeypatch)
    assert run(write_csv(tmp_path, [row("antes")])) == 0
    bad = tmp_path / "ruim.csv"
    bad.write_bytes(content)
    assert run(bad) == 2
    engine = create_db_engine(url)
    assert set(catalog(engine)) == {"antes"}
    assert contar_linhas(engine, ["lichess_imports"]) == {"lichess_imports": 1}
    error = capsys.readouterr().err
    assert "Nada foi gravado" in error and "ruim.csv" not in error


def test_linha_de_4001_caracteres_sem_quebra_cancela_e_preserva_o_catalogo(tmp_path, monkeypatch, capsys):
    url = database(tmp_path, monkeypatch)
    assert run(write_csv(tmp_path, [row("antes")])) == 0
    limite = lichess_importacao.MAX_LINE_CHARS
    bad = tmp_path / "grande.csv"
    bad.write_text(csv_text([row("ok001"), row("ok002")]) + "x" * (limite + 1) + "\n", encoding="utf-8")
    assert run(bad) == 2
    assert set(catalog(create_db_engine(url))) == {"antes"}
    error = capsys.readouterr().err
    assert "linha grande demais" in error and "Nada foi gravado" in error


def test_teto_de_bytes_descomprimidos(tmp_path, monkeypatch):
    database(tmp_path, monkeypatch)
    monkeypatch.setattr(lichess_importacao, "MAX_BYTES", 200)
    path = tmp_path / "bomba.csv.zst"
    path.write_bytes(zstd_frames(csv_text([row(f"b{n:04}") for n in range(50)])))
    assert run(path) == 2


def test_arquivo_inexistente_e_sha256_errado(tmp_path, monkeypatch):
    database(tmp_path, monkeypatch)
    assert run(tmp_path / "nao-ha.csv") == 2
    path = write_csv(tmp_path, [row("sha01")])
    assert run(path, "--sha256", "0" * 64) == 2
    assert not (tmp_path / "lichess.db").exists()
    assert run(path, "--sha256", hashlib.sha256(path.read_bytes()).hexdigest().upper()) == 0


def test_ensaio_nao_abre_o_banco(tmp_path, monkeypatch, capsys):
    database(tmp_path, monkeypatch)
    assert run(write_csv(tmp_path, [row("ens01")]), "--ensaio") == 0
    assert not (tmp_path / "lichess.db").exists()
    assert "1 puzzles escolhidos" in capsys.readouterr().out


@pytest.mark.parametrize("args", [["--por-tema", "0"], ["--rating", "900-800"], ["--rating", "abc"]])
def test_parametro_invalido(tmp_path, args):
    with pytest.raises(SystemExit) as error:
        run(write_csv(tmp_path, [row("arg01")]), *args)
    assert error.value.code == 2


def test_reimportar_troca_o_catalogo_e_nao_toca_no_treino(tmp_path, monkeypatch):
    url = database(tmp_path, monkeypatch)
    assert run(write_csv(tmp_path, [row("velho")])) == 0
    engine = create_db_engine(url)
    add_puzzle(engine, 1)
    add_puzzle(engine, 2, kind="lichess", owner="alice", lichess_id="velho")
    before = contar_linhas(engine, TRAINING)
    assert run(write_csv(tmp_path, [row("novo1")], name="outro.csv")) == 0
    assert set(catalog(engine)) == {"novo1"}
    assert contar_linhas(engine, TRAINING) == before
    assert contar_linhas(engine, ["lichess_imports"]) == {"lichess_imports": 2}


def test_migracao_0012_preserva_o_que_existia_e_desce_apagando_so_o_lichess(tmp_path):
    engine = create_db_engine(f"sqlite:///{tmp_path / 'm.db'}")
    subir(engine, "0011")
    antigo = esquema_de(engine)
    with engine.begin() as connection:
        connection.execute(text(PUZZLE.replace(", owner, lichess_id", "").replace(", :owner, :lichess_id", "")),
                           {"id": 1, "kind": "own_mistake"})
        connection.execute(text(ATTEMPT), {"id": 1})
        connection.execute(text(PROGRESS), {"id": 1})
    subir(engine, "0012")
    assert revisao_atual(engine) == "0012"
    novo = esquema_de(engine)
    assert {"lichess_puzzles", "lichess_imports"} <= set(novo)
    assert all(novo["puzzles"]["colunas"][name][1] for name in ("lichess_id", "owner", "source_rating", "tags"))
    add_puzzle(engine, 2, kind="lichess", owner="alice", lichess_id="abc")
    descer(engine, "0011")
    assert esquema_de(engine) == antigo
    assert contar_linhas(engine, TRAINING) == {name: 1 for name in TRAINING}
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT puzzle_id FROM training_progress")) == 1
        assert connection.scalar(text("SELECT puzzle_id FROM puzzle_attempts")) == 1
    subir(engine, "0012")
    assert esquema_de(engine) == novo


def test_indice_unico_vale_por_dono_e_so_para_o_lichess(tmp_path):
    engine = create_db_engine(f"sqlite:///{tmp_path / 'i.db'}")
    subir(engine)
    add_puzzle(engine, 1, kind="lichess", owner="alice", lichess_id="abc")
    add_puzzle(engine, 2, kind="lichess", owner="bruno", lichess_id="abc")
    add_puzzle(engine, 3, owner="alice", lichess_id="abc")
    with pytest.raises(IntegrityError):
        add_puzzle(engine, 4, kind="lichess", owner="alice", lichess_id="abc")


def test_importacao_registra_a_data(tmp_path, monkeypatch):
    url = database(tmp_path, monkeypatch)
    assert run(write_csv(tmp_path, [row("dat01", fen=QUIET_FEN)])) == 0
    with create_db_engine(url).connect() as connection:
        assert connection.scalar(text(f"SELECT imported_at FROM {LichessImport.__tablename__}"))
