from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.models import LichessPuzzle, Puzzle
from app.services.lichess_importacao import ImportParams, Selection, save_catalog
from app.services.puzzles import PuzzleParams
from tests.lichess_support import QUIET_FEN, QUIET_MOVES
from tests.puzzle_support import MutableClock, build_app, make_puzzle, seed_game

TRES_LANCES = QUIET_MOVES + " g1f3"


def catalogo(app, ratings):
    with app.state.session_factory.begin() as session:
        for numero, rating in enumerate(ratings):
            session.add(
                LichessPuzzle(
                    lichess_id=f"dia{numero:03d}", fen=QUIET_FEN, moves=TRES_LANCES, rating=rating, popularity=90,
                    nb_plays=1000, tags="fork middlegame", catalog_theme="fork",
                )
            )


def montar(tmp_path, **options):
    relogio = MutableClock()
    return build_app(tmp_path, clock=relogio, **options), relogio


def diario(client, relogio):
    resposta = client.get("/api/training/journey", params={"today": relogio().date().isoformat()})
    assert resposta.status_code == 200
    return resposta.json()["daily"]


def copias(app):
    with app.state.session_factory() as session:
        return session.scalar(select(func.count()).select_from(Puzzle).where(Puzzle.kind == "lichess"))


def test_sem_erro_proprio_o_puzzle_do_dia_vem_do_catalogo_e_abre_para_resolver(tmp_path):
    app, relogio = montar(tmp_path)
    catalogo(app, [1500, 1600])
    with TestClient(app) as client:
        daily = diario(client, relogio)
        assert daily["theme"] == "fork" and daily["difficulty"] == "medium" and daily["done"] is False
        detalhe = client.get(f"/api/puzzles/{daily['puzzle_id']}").json()
        assert detalhe["puzzle"]["kind"] == "lichess" and detalhe["game"] is None
        assert diario(client, relogio) == daily
    assert copias(app) == 1


def test_depois_de_resolvido_segue_o_mesmo_e_fica_feito_e_amanha_troca(tmp_path):
    app, relogio = montar(tmp_path)
    catalogo(app, [1300, 1400, 1500, 1600, 1700])
    with TestClient(app) as client:
        hoje = diario(client, relogio)
        tentativa = client.post(f"/api/puzzles/{hoje['puzzle_id']}/attempts", json={"moves": ["e7e5"]})
        assert tentativa.status_code == 200 and tentativa.json()["correct"] is True
        depois = diario(client, relogio)
        assert depois == {**hoje, "done": True}
        relogio.now += timedelta(days=1)
        amanha = diario(client, relogio)
    assert amanha["puzzle_id"] != hoje["puzzle_id"] and amanha["done"] is False


def test_prefere_a_faixa_media_e_usa_qualquer_um_se_ela_estiver_vazia(tmp_path):
    app, relogio = montar(tmp_path)
    catalogo(app, [700, 800, 1500, 2500])
    with TestClient(app) as client:
        for _ in range(4):
            assert diario(client, relogio)["difficulty"] == "medium"
            relogio.now += timedelta(days=1)
    (tmp_path / "outro").mkdir()
    app, relogio = montar(tmp_path / "outro")
    catalogo(app, [700])
    with TestClient(app) as client:
        assert diario(client, relogio)["difficulty"] == "easy"


def test_com_erro_proprio_anterior_a_hoje_o_catalogo_nao_entra(tmp_path):
    app, relogio = montar(tmp_path)
    catalogo(app, [1500])
    game_id = seed_game(app, ["e2e4", "e7e5", "g1f3"], puzzle_version=PuzzleParams().version)
    with app.state.session_factory.begin() as session:
        proprio = make_puzzle(session, game_id, ply=3, generated_at=relogio().replace(tzinfo=None) - timedelta(days=2)).id
    with TestClient(app) as client:
        assert diario(client, relogio)["puzzle_id"] == proprio
    assert copias(app) == 0


def test_sem_catalogo_e_sem_erro_proprio_continua_nulo(tmp_path):
    app, relogio = montar(tmp_path)
    with TestClient(app) as client:
        assert diario(client, relogio) == {
            "puzzle_id": None, "theme": None, "phase": None, "difficulty": None, "done": False,
        }


def test_reimportar_o_catalogo_no_mesmo_dia_mantem_o_puzzle_do_dia_e_o_feito(tmp_path):
    app, relogio = montar(tmp_path)
    catalogo(app, [1300, 1400, 1500, 1600, 1700])
    with TestClient(app) as client:
        hoje = diario(client, relogio)
        client.post(f"/api/puzzles/{hoje['puzzle_id']}/attempts", json={"moves": ["e7e5"]})
        assert diario(client, relogio) == {**hoje, "done": True}
        outro = [
            {
                "lichess_id": f"nov{numero:03d}", "fen": QUIET_FEN, "moves": TRES_LANCES, "rating": 1450 + numero,
                "popularity": 90, "nb_plays": 1000, "tags": "pin middlegame", "catalog_theme": "pin", "opening": None,
            }
            for numero in range(7)
        ]
        save_catalog(app.state.session_factory, Selection(ImportParams(), chosen=outro), relogio().replace(tzinfo=None))
        assert diario(client, relogio) == {**hoje, "done": True}
    assert copias(app) == 1


def test_dois_usuarios_no_mesmo_banco_cada_um_tem_a_propria_copia_do_puzzle_do_dia(tmp_path):
    primeiro, relogio = montar(tmp_path, username="alice")
    catalogo(primeiro, [1500, 1600])
    with TestClient(primeiro) as client:
        da_alice = diario(client, relogio)
        client.post(f"/api/puzzles/{da_alice['puzzle_id']}/attempts", json={"moves": ["e7e5"]})
        assert diario(client, relogio)["done"] is True
    segundo = build_app(tmp_path, clock=relogio, username="bruna")
    with TestClient(segundo) as client:
        da_bruna = diario(client, relogio)
        assert da_bruna["puzzle_id"] != da_alice["puzzle_id"] and da_bruna["done"] is False
        assert diario(client, relogio) == da_bruna
    with segundo.state.session_factory() as session:
        donos = dict(session.execute(select(Puzzle.id, Puzzle.owner).where(Puzzle.kind == "lichess")).all())
    assert donos == {da_alice["puzzle_id"]: "alice", da_bruna["puzzle_id"]: "bruna"}
