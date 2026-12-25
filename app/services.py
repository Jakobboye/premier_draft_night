from datetime import datetime, timezone
import sqlite3
from typing import Any
from uuid import uuid4

from app.db import Database
from app.draft import (
    ROSTER_SIZE,
    draft_turn,
    is_valid_complete_roster,
    validate_partial_roster,
)
from app.errors import ConflictError, NotFoundError
from app.fpl import FPLClient
from app.models import GameCreate, ParticipantCreate


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class PremierDraftService:
    def __init__(self, database: Database, fpl_client: FPLClient):
        self.database = database
        self.fpl_client = fpl_client

    async def sync_bootstrap(self) -> dict[str, Any]:
        snapshot = await self.fpl_client.fetch_bootstrap()
        synced_at = utc_now()
        with self.database.transaction() as connection:
            for team in snapshot.teams:
                connection.execute(
                    """
                    INSERT INTO teams (id, name, short_name, synced_at)
                    VALUES (:id, :name, :short_name, :synced_at)
                    ON CONFLICT(id) DO UPDATE SET
                        name=excluded.name,
                        short_name=excluded.short_name,
                        synced_at=excluded.synced_at
                    """,
                    {**team, "synced_at": synced_at},
                )
            for gameweek in snapshot.gameweeks:
                connection.execute(
                    """
                    INSERT INTO gameweeks (
                        id, name, deadline_time, finished, is_current, is_previous,
                        is_next, synced_at
                    ) VALUES (
                        :id, :name, :deadline_time, :finished, :is_current,
                        :is_previous, :is_next, :synced_at
                    )
                    ON CONFLICT(id) DO UPDATE SET
                        name=excluded.name,
                        deadline_time=excluded.deadline_time,
                        finished=excluded.finished,
                        is_current=excluded.is_current,
                        is_previous=excluded.is_previous,
                        is_next=excluded.is_next,
                        synced_at=excluded.synced_at
                    """,
                    {**gameweek, "synced_at": synced_at},
                )
            for player in snapshot.players:
                connection.execute(
                    """
                    INSERT INTO players (
                        id, first_name, second_name, web_name, team_id, element_type,
                        now_cost, status, chance_of_playing_next_round,
                        selected_by_percent, news, photo, synced_at
                    ) VALUES (
                        :id, :first_name, :second_name, :web_name, :team_id,
                        :element_type, :now_cost, :status,
                        :chance_of_playing_next_round, :selected_by_percent,
                        :news, :photo, :synced_at
                    )
                    ON CONFLICT(id) DO UPDATE SET
                        first_name=excluded.first_name,
                        second_name=excluded.second_name,
                        web_name=excluded.web_name,
                        team_id=excluded.team_id,
                        element_type=excluded.element_type,
                        now_cost=excluded.now_cost,
                        status=excluded.status,
                        chance_of_playing_next_round=excluded.chance_of_playing_next_round,
                        selected_by_percent=excluded.selected_by_percent,
                        news=excluded.news,
                        photo=excluded.photo,
                        synced_at=excluded.synced_at
                    """,
                    {**player, "synced_at": synced_at},
                )
            self._set_sync_time(connection, "bootstrap", synced_at)
        return {
            "syncedAt": synced_at,
            "teams": len(snapshot.teams),
            "gameweeks": len(snapshot.gameweeks),
            "players": len(snapshot.players),
        }

    def list_gameweeks(self) -> list[dict[str, Any]]:
        with self.database.connection() as connection:
            rows = connection.execute(
                "SELECT * FROM gameweeks ORDER BY id"
            ).fetchall()
        return [
            {
                "id": row["id"],
                "name": row["name"],
                "deadlineTime": row["deadline_time"],
                "finished": bool(row["finished"]),
                "isCurrent": bool(row["is_current"]),
                "isPrevious": bool(row["is_previous"]),
                "isNext": bool(row["is_next"]),
            }
            for row in rows
        ]

    def list_teams(self) -> list[dict[str, Any]]:
        with self.database.connection() as connection:
            rows = connection.execute(
                "SELECT id, name, short_name FROM teams ORDER BY name"
            ).fetchall()
        return [dict(row) for row in rows]

    def list_games(self) -> list[dict[str, Any]]:
        with self.database.connection() as connection:
            rows = connection.execute(
                """
                SELECT g.*,
                       COUNT(DISTINCT p.id) AS participant_count,
                       COUNT(DISTINCT dp.id) AS pick_count
                FROM games g
                LEFT JOIN participants p ON p.game_id=g.id
                LEFT JOIN draft_picks dp ON dp.game_id=g.id
                GROUP BY g.id
                ORDER BY g.created_at DESC
                """
            ).fetchall()
        return [
            {
                "id": row["id"],
                "name": row["name"],
                "gameweek": row["gameweek"],
                "status": row["status"],
                "participantCount": row["participant_count"],
                "pickCount": row["pick_count"],
                "createdAt": row["created_at"],
                "updatedAt": row["updated_at"],
            }
            for row in rows
        ]

    def create_game(self, data: GameCreate) -> dict[str, Any]:
        now = utc_now()
        with self.database.transaction() as connection:
            if connection.execute(
                "SELECT 1 FROM gameweeks WHERE id=?", (data.gameweek,)
            ).fetchone() is None:
                raise ConflictError(
                    "Synchronize FPL data before selecting that gameweek."
                )
            game_id = uuid4().hex
            connection.execute(
                """
                INSERT INTO games (id, name, gameweek, status, created_at, updated_at)
                VALUES (?, ?, ?, 'setup', ?, ?)
                """,
                (game_id, data.name, data.gameweek, now, now),
            )
        return self.get_game_state(game_id)

    def add_participant(
        self, game_id: str, data: ParticipantCreate
    ) -> dict[str, Any]:
        now = utc_now()
        try:
            with self.database.transaction() as connection:
                self._require_setup_game(connection, game_id)
                draft_order_row = connection.execute(
                    "SELECT COALESCE(MAX(draft_order), -1) + 1 FROM participants WHERE game_id=?",
                    (game_id,),
                ).fetchone()
                participant_id = uuid4().hex
                connection.execute(
                    """
                    INSERT INTO participants (id, game_id, name, draft_order, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        participant_id,
                        game_id,
                        data.name,
                        int(draft_order_row[0]),
                        now,
                    ),
                )
                self._touch_game(connection, game_id, now)
        except sqlite3.IntegrityError as error:
            raise ConflictError("Participant names must be unique in a game.") from error
        return self.get_game_state(game_id)

    def delete_participant(self, game_id: str, participant_id: str) -> dict[str, Any]:
        now = utc_now()
        with self.database.transaction() as connection:
            self._require_setup_game(connection, game_id)
            cursor = connection.execute(
                "DELETE FROM participants WHERE game_id=? AND id=?",
                (game_id, participant_id),
            )
            if cursor.rowcount == 0:
                raise NotFoundError("Participant not found.")
            rows = connection.execute(
                "SELECT id FROM participants WHERE game_id=? ORDER BY draft_order",
                (game_id,),
            ).fetchall()
            self._set_participant_order(connection, rows)
            self._touch_game(connection, game_id, now)
        return self.get_game_state(game_id)

    def reorder_participants(
        self, game_id: str, participant_ids: list[str]
    ) -> dict[str, Any]:
        now = utc_now()
        with self.database.transaction() as connection:
            self._require_setup_game(connection, game_id)
            existing = connection.execute(
                "SELECT id FROM participants WHERE game_id=? ORDER BY draft_order",
                (game_id,),
            ).fetchall()
            existing_ids = [row["id"] for row in existing]
            if len(participant_ids) != len(existing_ids) or set(participant_ids) != set(
                existing_ids
            ):
                raise ConflictError(
                    "The participant order must contain every participant exactly once."
                )
            self._set_participant_order(
                connection, [{"id": participant_id} for participant_id in participant_ids]
            )
            self._touch_game(connection, game_id, now)
        return self.get_game_state(game_id)

    def start_draft(self, game_id: str) -> dict[str, Any]:
        now = utc_now()
        with self.database.transaction() as connection:
            game = self._require_setup_game(connection, game_id)
            count = int(
                connection.execute(
                    "SELECT COUNT(*) FROM participants WHERE game_id=?", (game_id,)
                ).fetchone()[0]
            )
            if count < 2:
                raise ConflictError("Add at least two participants before starting.")
            player_count = int(
                connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM players
                    WHERE status != 'u'
                      AND synced_at=(
                          SELECT synced_at FROM sync_state WHERE key='bootstrap'
                      )
                    """
                ).fetchone()[0]
            )
            if player_count < count * ROSTER_SIZE:
                raise ConflictError("There are not enough synced players to fill the draft.")
            connection.execute(
                "UPDATE games SET status='drafting', updated_at=? WHERE id=?",
                (now, game["id"]),
            )
        return self.get_game_state(game_id)

    def get_game_state(self, game_id: str) -> dict[str, Any]:
        with self.database.connection() as connection:
            game = self._require_game(connection, game_id)
            participants = connection.execute(
                "SELECT * FROM participants WHERE game_id=? ORDER BY draft_order",
                (game_id,),
            ).fetchall()
            pick_rows = connection.execute(
                """
                SELECT dp.id AS pick_id, dp.game_id, dp.participant_id,
                       dp.player_id, dp.round_number, dp.pick_number, dp.created_at,
                       p.web_name, p.first_name, p.second_name, p.team_id,
                       p.element_type, p.now_cost, p.status,
                       p.chance_of_playing_next_round, p.selected_by_percent,
                       p.news, p.photo,
                       t.name AS team_name, t.short_name AS team_short_name,
                       COALESCE(s.total_points, 0) AS points
                FROM draft_picks dp
                JOIN players p ON p.id=dp.player_id
                JOIN teams t ON t.id=p.team_id
                LEFT JOIN score_snapshots s
                  ON s.gameweek=? AND s.player_id=dp.player_id
                WHERE dp.game_id=?
                ORDER BY dp.pick_number
                """,
                (game["gameweek"], game_id),
            ).fetchall()
            sync_row = connection.execute(
                "SELECT synced_at FROM sync_state WHERE key=?",
                (f"scores:{game['gameweek']}",),
            ).fetchone()

        serialized_picks = [self._serialize_pick(row) for row in pick_rows]
        participant_payloads = []
        for participant in participants:
            participant_picks = [
                pick for pick in serialized_picks if pick["participantId"] == participant["id"]
            ]
            participant_payloads.append(
                {
                    "id": participant["id"],
                    "name": participant["name"],
                    "draftOrder": participant["draft_order"],
                    "picks": participant_picks,
                    "points": sum(pick["points"] for pick in participant_picks),
                }
            )

        completed_picks = len(serialized_picks)
        total_picks = len(participants) * ROSTER_SIZE
        current_participant_id = None
        turn_payload = None
        if game["status"] == "drafting" and participants:
            turn = draft_turn(completed_picks, len(participants))
            current_participant_id = participants[turn.participant_index]["id"]
            turn_payload = {
                "round": turn.round_number,
                "pickNumber": turn.pick_number,
                "participantId": current_participant_id,
            }

        return {
            "id": game["id"],
            "name": game["name"],
            "gameweek": game["gameweek"],
            "status": game["status"],
            "createdAt": game["created_at"],
            "completedAt": game["completed_at"],
            "participants": participant_payloads,
            "draft": {
                "completedPicks": completed_picks,
                "totalPicks": total_picks,
                "currentParticipantId": current_participant_id,
                "turn": turn_payload,
            },
            "scoresSyncedAt": sync_row["synced_at"] if sync_row else None,
        }

    def search_players(
        self,
        game_id: str,
        query: str = "",
        position: int | None = None,
        team_id: int | None = None,
    ) -> list[dict[str, Any]]:
        with self.database.connection() as connection:
            self._require_game(connection, game_id)
            clauses = [
                "p.status != 'u'",
                "p.synced_at=(SELECT synced_at FROM sync_state WHERE key='bootstrap')",
            ]
            parameters: list[Any] = [game_id]
            if query.strip():
                clauses.append(
                    "(p.web_name LIKE ? OR p.first_name LIKE ? OR p.second_name LIKE ? OR t.name LIKE ?)"
                )
                search = f"%{query.strip()}%"
                parameters.extend([search, search, search, search])
            if position is not None:
                clauses.append("p.element_type=?")
                parameters.append(position)
            if team_id is not None:
                clauses.append("p.team_id=?")
                parameters.append(team_id)
            rows = connection.execute(
                f"""
                SELECT p.*, t.name AS team_name, t.short_name AS team_short_name,
                       CASE WHEN dp.id IS NULL THEN 0 ELSE 1 END AS is_drafted
                FROM players p
                JOIN teams t ON t.id=p.team_id
                LEFT JOIN draft_picks dp ON dp.game_id=? AND dp.player_id=p.id
                WHERE {" AND ".join(clauses)}
                ORDER BY t.name, p.web_name
                LIMIT 500
                """,
                parameters,
            ).fetchall()
        return [self._serialize_player(row) for row in rows]

    def make_pick(self, game_id: str, player_id: int) -> dict[str, Any]:
        now = utc_now()
        with self.database.transaction() as connection:
            game = self._require_game(connection, game_id)
            if game["status"] != "drafting":
                raise ConflictError("The game is not currently drafting.")
            participants = connection.execute(
                "SELECT * FROM participants WHERE game_id=? ORDER BY draft_order",
                (game_id,),
            ).fetchall()
            if len(participants) < 2:
                raise ConflictError("The game does not have enough participants.")
            completed_picks = int(
                connection.execute(
                    "SELECT COUNT(*) FROM draft_picks WHERE game_id=?", (game_id,)
                ).fetchone()[0]
            )
            turn = draft_turn(completed_picks, len(participants))
            participant = participants[turn.participant_index]

            if connection.execute(
                "SELECT 1 FROM draft_picks WHERE game_id=? AND player_id=?",
                (game_id, player_id),
            ).fetchone():
                raise ConflictError("That player has already been drafted in this game.")
            player = connection.execute(
                """
                SELECT p.*, t.name AS team_name, t.short_name AS team_short_name
                FROM players p
                JOIN teams t ON t.id=p.team_id
                WHERE p.id=?
                  AND p.status != 'u'
                  AND p.synced_at=(
                      SELECT synced_at FROM sync_state WHERE key='bootstrap'
                  )
                """,
                (player_id,),
            ).fetchone()
            if player is None or player["status"] == "u":
                raise NotFoundError("Player not found in the current FPL player list.")
            roster = connection.execute(
                """
                SELECT p.*
                FROM draft_picks dp
                JOIN players p ON p.id=dp.player_id
                WHERE dp.game_id=? AND dp.participant_id=?
                """,
                (game_id, participant["id"]),
            ).fetchall()
            validate_partial_roster([dict(row) for row in roster], dict(player))
            connection.execute(
                """
                INSERT INTO draft_picks (
                    id, game_id, participant_id, player_id, round_number,
                    pick_number, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    uuid4().hex,
                    game_id,
                    participant["id"],
                    player_id,
                    turn.round_number,
                    turn.pick_number,
                    now,
                ),
            )
            new_completed_picks = completed_picks + 1
            if new_completed_picks == len(participants) * ROSTER_SIZE:
                for game_participant in participants:
                    completed_roster = connection.execute(
                        """
                        SELECT p.id, p.element_type, p.team_id
                        FROM draft_picks dp
                        JOIN players p ON p.id=dp.player_id
                        WHERE dp.game_id=? AND dp.participant_id=?
                        """,
                        (game_id, game_participant["id"]),
                    ).fetchall()
                    if not is_valid_complete_roster(
                        [dict(row) for row in completed_roster]
                    ):
                        raise ConflictError(
                            "The final pick did not produce a legal 11-player roster."
                        )
                connection.execute(
                    """
                    UPDATE games
                    SET status='complete', updated_at=?, completed_at=?
                    WHERE id=?
                    """,
                    (now, now, game_id),
                )
            else:
                self._touch_game(connection, game_id, now)
        return self.get_game_state(game_id)

    async def refresh_scores(self, game_id: str) -> dict[str, Any]:
        with self.database.connection() as connection:
            game = self._require_game(connection, game_id)
            gameweek = int(game["gameweek"])
        points = await self.fpl_client.fetch_live_points(gameweek)
        synced_at = utc_now()
        with self.database.transaction() as connection:
            for player_id, total_points in points.items():
                if connection.execute(
                    "SELECT 1 FROM players WHERE id=?", (player_id,)
                ).fetchone() is None:
                    continue
                connection.execute(
                    """
                    INSERT INTO score_snapshots (
                        gameweek, player_id, total_points, synced_at
                    ) VALUES (?, ?, ?, ?)
                    ON CONFLICT(gameweek, player_id) DO UPDATE SET
                        total_points=excluded.total_points,
                        synced_at=excluded.synced_at
                    """,
                    (gameweek, player_id, total_points, synced_at),
                )
            self._set_sync_time(connection, f"scores:{gameweek}", synced_at)
        return {
            "gameweek": gameweek,
            "syncedAt": synced_at,
            "players": len(points),
            "state": self.get_game_state(game_id),
        }

    def get_standings(self, game_id: str) -> list[dict[str, Any]]:
        state = self.get_game_state(game_id)
        standings = [
            {
                "participantId": participant["id"],
                "participantName": participant["name"],
                "points": participant["points"],
                "draftOrder": participant["draftOrder"],
                "picks": participant["picks"],
            }
            for participant in state["participants"]
        ]
        standings.sort(
            key=lambda item: (-int(item["points"]), int(item["draftOrder"]))
        )
        previous_points: int | None = None
        previous_rank = 0
        for index, item in enumerate(standings, start=1):
            if item["points"] != previous_points:
                previous_rank = index
                previous_points = int(item["points"])
            item["rank"] = previous_rank
        return standings

    @staticmethod
    def _require_game(
        connection: sqlite3.Connection, game_id: str
    ) -> sqlite3.Row:
        row = connection.execute(
            "SELECT * FROM games WHERE id=?", (game_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError("Game not found.")
        return row

    @classmethod
    def _require_setup_game(
        cls, connection: sqlite3.Connection, game_id: str
    ) -> sqlite3.Row:
        game = cls._require_game(connection, game_id)
        if game["status"] != "setup":
            raise ConflictError("Participant setup is locked after the draft starts.")
        return game

    @staticmethod
    def _set_participant_order(
        connection: sqlite3.Connection, rows: list[Any]
    ) -> None:
        ids = [str(row["id"] if not isinstance(row, dict) else row["id"]) for row in rows]
        if not ids:
            return
        connection.executemany(
            "UPDATE participants SET draft_order=? WHERE id=?",
            [(-(index + 1000), participant_id) for index, participant_id in enumerate(ids)],
        )
        connection.executemany(
            "UPDATE participants SET draft_order=? WHERE id=?",
            [(index, participant_id) for index, participant_id in enumerate(ids)],
        )

    @staticmethod
    def _touch_game(
        connection: sqlite3.Connection, game_id: str, timestamp: str
    ) -> None:
        connection.execute(
            "UPDATE games SET updated_at=? WHERE id=?", (timestamp, game_id)
        )

    @staticmethod
    def _set_sync_time(
        connection: sqlite3.Connection, key: str, timestamp: str
    ) -> None:
        connection.execute(
            """
            INSERT INTO sync_state (key, synced_at) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET synced_at=excluded.synced_at
            """,
            (key, timestamp),
        )

    @staticmethod
    def _serialize_player(
        row: sqlite3.Row, player_id_key: str = "id"
    ) -> dict[str, Any]:
        return {
            "id": row[player_id_key],
            "firstName": row["first_name"],
            "secondName": row["second_name"],
            "webName": row["web_name"],
            "teamId": row["team_id"],
            "teamName": row["team_name"],
            "teamShortName": row["team_short_name"],
            "position": int(row["element_type"]),
            "cost": row["now_cost"],
            "status": row["status"],
            "chanceOfPlayingNextRound": row["chance_of_playing_next_round"],
            "selectedByPercent": row["selected_by_percent"],
            "news": row["news"],
            "photo": row["photo"],
            "isDrafted": bool(row["is_drafted"]) if "is_drafted" in row.keys() else False,
        }

    @classmethod
    def _serialize_pick(cls, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["pick_id"],
            "participantId": row["participant_id"],
            "round": row["round_number"],
            "pickNumber": row["pick_number"],
            "createdAt": row["created_at"],
            "points": int(row["points"]),
            "player": cls._serialize_player(row, "player_id"),
        }

