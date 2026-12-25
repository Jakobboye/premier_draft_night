from fastapi.testclient import TestClient

from app.main import create_app


def test_api_setup_and_draft_flow(settings, fake_fpl):
    with TestClient(create_app(settings)) as client:
        client.app.state.service.fpl_client = fake_fpl

        response = client.post("/api/fpl/sync")
        assert response.status_code == 200
        assert response.json()["players"] == 64

        response = client.post(
            "/api/games", json={"name": "Desk League", "gameweek": 17}
        )
        assert response.status_code == 201
        game = response.json()

        for name in ("Alex", "Sam"):
            response = client.post(
                f"/api/games/{game['id']}/participants", json={"name": name}
            )
            assert response.status_code == 201
        game = response.json()
        assert [item["name"] for item in game["participants"]] == ["Alex", "Sam"]

        response = client.post(f"/api/games/{game['id']}/start")
        assert response.status_code == 200
        game = response.json()
        assert game["status"] == "drafting"

        player_id = fake_fpl.snapshot.players[0]["id"]
        response = client.post(
            f"/api/games/{game['id']}/picks", json={"player_id": player_id}
        )
        assert response.status_code == 201
        assert response.json()["draft"]["completedPicks"] == 1

        response = client.post(
            f"/api/games/{game['id']}/picks", json={"player_id": player_id}
        )
        assert response.status_code == 409


def test_static_frontend_and_health_are_served(settings):
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/health").json() == {"status": "ok"}
        page = client.get("/")
        assert page.status_code == 200
        assert "Premier Draft" in page.text
