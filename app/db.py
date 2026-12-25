from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Iterator


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
                connection.commit()
            except Exception:
                connection.rollback()
                raise

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS teams (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    short_name TEXT NOT NULL,
                    synced_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS gameweeks (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    deadline_time TEXT,
                    finished INTEGER NOT NULL CHECK (finished IN (0, 1)),
                    is_current INTEGER NOT NULL CHECK (is_current IN (0, 1)),
                    is_previous INTEGER NOT NULL CHECK (is_previous IN (0, 1)),
                    is_next INTEGER NOT NULL CHECK (is_next IN (0, 1)),
                    synced_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS players (
                    id INTEGER PRIMARY KEY,
                    first_name TEXT NOT NULL,
                    second_name TEXT NOT NULL,
                    web_name TEXT NOT NULL,
                    team_id INTEGER NOT NULL REFERENCES teams(id),
                    element_type INTEGER NOT NULL CHECK (element_type BETWEEN 1 AND 4),
                    now_cost INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    chance_of_playing_next_round INTEGER,
                    selected_by_percent TEXT NOT NULL,
                    news TEXT NOT NULL,
                    photo TEXT NOT NULL,
                    synced_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS games (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    gameweek INTEGER NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('setup', 'drafting', 'complete')),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    completed_at TEXT
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS participants (
                    id TEXT PRIMARY KEY,
                    game_id TEXT NOT NULL REFERENCES games(id) ON DELETE CASCADE,
                    name TEXT NOT NULL COLLATE NOCASE,
                    draft_order INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE (game_id, name),
                    UNIQUE (game_id, draft_order)
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS draft_picks (
                    id TEXT PRIMARY KEY,
                    game_id TEXT NOT NULL REFERENCES games(id) ON DELETE CASCADE,
                    participant_id TEXT NOT NULL REFERENCES participants(id) ON DELETE CASCADE,
                    player_id INTEGER NOT NULL REFERENCES players(id),
                    round_number INTEGER NOT NULL CHECK (round_number BETWEEN 1 AND 11),
                    pick_number INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE (game_id, player_id),
                    UNIQUE (game_id, pick_number)
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS score_snapshots (
                    gameweek INTEGER NOT NULL,
                    player_id INTEGER NOT NULL REFERENCES players(id),
                    total_points INTEGER NOT NULL,
                    synced_at TEXT NOT NULL,
                    PRIMARY KEY (gameweek, player_id)
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS sync_state (
                    key TEXT PRIMARY KEY,
                    synced_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS participants_game_order_idx "
                "ON participants(game_id, draft_order)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS picks_game_idx "
                "ON draft_picks(game_id, pick_number)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS players_search_idx "
                "ON players(web_name, second_name, first_name)"
            )
            version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            if version < 1:
                connection.execute("PRAGMA user_version=1")
            connection.commit()

