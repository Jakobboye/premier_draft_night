from dataclasses import dataclass
import json
from typing import Any

import httpx

from app.errors import UpstreamUnavailableError


@dataclass(frozen=True)
class BootstrapSnapshot:
    teams: list[dict[str, Any]]
    gameweeks: list[dict[str, Any]]
    players: list[dict[str, Any]]


class FPLClient:
    def __init__(self, http_client: httpx.AsyncClient):
        self.http_client = http_client

    async def _get_json(self, path: str) -> dict[str, Any]:
        try:
            response = await self.http_client.get(path)
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, json.JSONDecodeError) as error:
            raise UpstreamUnavailableError(
                "Premier League fantasy data is currently unavailable."
            ) from error
        if not isinstance(payload, dict):
            raise UpstreamUnavailableError(
                "Premier League fantasy data returned an unexpected response."
            )
        return payload

    async def fetch_bootstrap(self) -> BootstrapSnapshot:
        payload = await self._get_json("/api/bootstrap-static/")
        try:
            raw_teams = self._require_list(payload, "teams")
            raw_events = self._require_list(payload, "events")
            raw_players = self._require_list(payload, "elements")

            teams = [
                {
                    "id": self._required_int(team, "id"),
                    "name": self._required_text(team, "name"),
                    "short_name": self._required_text(team, "short_name"),
                }
                for team in raw_teams
            ]
            gameweeks = [
                {
                    "id": self._required_int(event, "id"),
                    "name": self._required_text(event, "name"),
                    "deadline_time": self._optional_text(event, "deadline_time"),
                    "finished": self._required_bool(event, "finished"),
                    "is_current": self._required_bool(event, "is_current"),
                    "is_previous": self._required_bool(event, "is_previous"),
                    "is_next": self._required_bool(event, "is_next"),
                }
                for event in raw_events
            ]
            players = [
                {
                    "id": self._required_int(player, "id"),
                    "first_name": self._required_text(player, "first_name"),
                    "second_name": self._required_text(player, "second_name"),
                    "web_name": self._required_text(player, "web_name"),
                    "team_id": self._required_int(player, "team"),
                    "element_type": self._required_int(player, "element_type"),
                    "now_cost": self._required_int(player, "now_cost"),
                    "status": self._required_text(player, "status"),
                    "chance_of_playing_next_round": self._optional_int(
                        player, "chance_of_playing_next_round"
                    ),
                    "selected_by_percent": self._required_text(
                        player, "selected_by_percent"
                    ),
                    "news": self._optional_text(player, "news") or "",
                    "photo": self._optional_text(player, "photo") or "",
                }
                for player in raw_players
            ]
        except (KeyError, TypeError, ValueError) as error:
            raise UpstreamUnavailableError(
                "Premier League fantasy data returned incomplete player data."
            ) from error

        if not teams or not gameweeks or not players:
            raise UpstreamUnavailableError(
                "Premier League fantasy data did not contain a complete season snapshot."
            )
        return BootstrapSnapshot(teams=teams, gameweeks=gameweeks, players=players)

    async def fetch_live_points(self, gameweek: int) -> dict[int, int]:
        payload = await self._get_json(f"/api/event/{gameweek}/live/")
        try:
            elements = self._require_list(payload, "elements")
            points: dict[int, int] = {}
            for element in elements:
                player_id = self._required_int(element, "id")
                stats = element["stats"]
                if not isinstance(stats, dict):
                    raise TypeError("Player stats must be an object.")
                points[player_id] = self._required_int(stats, "total_points")
        except (KeyError, TypeError, ValueError) as error:
            raise UpstreamUnavailableError(
                "Premier League fantasy live scores were incomplete."
            ) from error
        if not points:
            raise UpstreamUnavailableError(
                "Premier League fantasy live scores were empty."
            )
        return points

    @staticmethod
    def _require_list(payload: dict[str, Any], key: str) -> list[dict[str, Any]]:
        value = payload.get(key)
        if not isinstance(value, list) or not all(
            isinstance(item, dict) for item in value
        ):
            raise TypeError(f"{key} must be an array of objects.")
        return value

    @staticmethod
    def _required_int(payload: dict[str, Any], key: str) -> int:
        value = payload[key]
        if isinstance(value, bool):
            raise TypeError(f"{key} must be an integer.")
        return int(value)

    @staticmethod
    def _optional_int(payload: dict[str, Any], key: str) -> int | None:
        value = payload.get(key)
        if value is None or value == "":
            return None
        return int(value)

    @staticmethod
    def _required_text(payload: dict[str, Any], key: str) -> str:
        value = payload[key]
        if not isinstance(value, str):
            raise TypeError(f"{key} must be a string.")
        return value

    @staticmethod
    def _optional_text(payload: dict[str, Any], key: str) -> str | None:
        value = payload.get(key)
        if value is None:
            return None
        if not isinstance(value, str):
            raise TypeError(f"{key} must be a string.")
        return value

    @staticmethod
    def _required_bool(payload: dict[str, Any], key: str) -> int:
        value = payload[key]
        if not isinstance(value, bool):
            raise TypeError(f"{key} must be a boolean.")
        return int(value)

