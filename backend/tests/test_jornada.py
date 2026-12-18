from tests.test_treino import add, attempt, make_client

SOLUTION = "g7g6"


def journey(client):
    return client.get("/api/training/journey").json()


def test_jornada_sem_puzzle(tmp_path):
    client, *_ = make_client(tmp_path)
    with client:
        body = journey(client)

    assert (body["level"], body["total"], body["nodes"]) == (1, 0, [])
    assert body["daily"] == {"puzzle_id": None, "theme": None, "phase": None, "difficulty": None, "done": False}
    assert body["goal"] == {"done": 0, "target": 8} and body["week_challenge"] == {"done": 0, "target": 20}


def test_nos_feitos_mantem_o_numero_e_o_puzzle_do_dia_nao_muda(tmp_path):
    client, app, game_id, clock = make_client(tmp_path)
    add(app, game_id, count=8)
    with client:
        first = journey(client)
        current = first["nodes"][0]["puzzle_id"]
        attempt(client, current, move=SOLUTION)
        second = journey(client)
        attempt(client, second["daily"]["puzzle_id"], move=SOLUTION)
        add(app, game_id, count=2, start_ply=40, loss=99.0, generated_at=clock.now.replace(tzinfo=None))
        third = journey(client)
        trail = client.get("/api/training/map").json()["trails"][0]

    assert [node["state"] for node in first["nodes"]] == ["current"] + ["open"] * 4 + ["locked"] * 3
    assert (second["level"], second["nodes"][0]) == (2, {"position": 1, "puzzle_id": current, "state": "done", "theme": "mate"})
    assert second["daily"]["puzzle_id"] == first["daily"]["puzzle_id"]
    assert third["daily"]["done"] is True and third["daily"]["puzzle_id"] == first["daily"]["puzzle_id"]
    assert third["nodes"][0] == second["nodes"][0]
    assert third["goal"]["done"] >= 1
    assert (trail["status"], trail["order"]) == ("open", 1)
