from dataclasses import replace

import pytest

from app.fpl import BootstrapSnapshot
from app.services import PremierDraftService
from app.config import Settings
from app.db import Database


class FakeFPLClient:
    def __init__(self):
        self.snapshot = BootstrapSnapshot(
            teams=[
                {"id": team, "name": f"Club {team}", "short_name": f"C{team}"}
                for team in range(1, 5)
            ],
            gameweeks=[
                {
                    "id": 17,
                    "name": "Gameweek 17",
                    "deadline_time": "2026-12-20T11:00:00Z",
                    "finished": 0,
                    "is_current": 1,
                    "is_previous": 0,
                    "is_next": 0,
                }
            ],
            players=[
                self._player(player_id, position, team)
                for player_id, (position, team) in enumerate(
                    (
                        (position, team)
                        for position in range(1, 5)
                        for team in range(1, 5)
                        for _ in range(4)
                    ),
                    start=1,
                )
            ],
        )
        self.points = {player["id"]: player["id"] % 10 for player in self.snapshot.players}

    @staticmethod
    def _player(player_id: int, position: int, team: int) -> dict:
        return {
            "id": player_id,
            "first_name": f"Player",
            "second_name": str(player_id),
            "web_name": f"Player {player_id}",
            "team_id": team,
            "element_type": position,
            "now_cost": 500,
            "status": "a",
            "chance_of_playing_next_round": 100,
            "selected_by_percent": "10.0",
            "news": "",
            "photo": "",
        }

    async def fetch_bootstrap(self) -> BootstrapSnapshot:
        return self.snapshot

    async def fetch_live_points(self, gameweek: int) -> dict[int, int]:
        assert gameweek == 17
        return self.points


@pytest.fixture
def fake_fpl() -> FakeFPLClient:
    return FakeFPLClient()


@pytest.fixture
def service(tmp_path, fake_fpl) -> PremierDraftService:
    database = Database(tmp_path / "premier_draft.db")
    database.initialize()
    return PremierDraftService(database, fake_fpl)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return replace(
        Settings.from_environment(),
        database_path=tmp_path / "api.db",
        fpl_base_url="https://example.invalid",
    )

