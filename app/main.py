from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
import httpx

from app.config import Settings
from app.db import Database
from app.errors import PremierDraftError
from app.fpl import FPLClient
from app.models import (
    GameCreate,
    ParticipantCreate,
    ParticipantOrderUpdate,
    PickCreate,
)
from app.services import PremierDraftService


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_environment()
    database = Database(settings.database_path)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        database.initialize()
        async with httpx.AsyncClient(
            base_url=settings.fpl_base_url,
            timeout=settings.fpl_timeout_seconds,
            headers={"User-Agent": "PremierDraft/0.1"},
            follow_redirects=True,
        ) as http_client:
            application.state.service = PremierDraftService(
                database, FPLClient(http_client)
            )
            yield

    application = FastAPI(
        title="Premier Draft",
        version="0.1.0",
        lifespan=lifespan,
    )

    @application.exception_handler(PremierDraftError)
    async def handle_premier_draft_error(
        _: Request, error: PremierDraftError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=error.status_code,
            content={"detail": str(error)},
        )

    @application.get("/api/health")
    def health() -> dict[str, str]:
        with database.connection() as connection:
            connection.execute("SELECT 1").fetchone()
        return {"status": "ok"}

    @application.post("/api/fpl/sync")
    async def sync_fpl(request: Request) -> dict[str, Any]:
        return await request.app.state.service.sync_bootstrap()

    @application.get("/api/fpl/gameweeks")
    def list_gameweeks(request: Request) -> list[dict[str, Any]]:
        return request.app.state.service.list_gameweeks()

    @application.get("/api/fpl/teams")
    def list_teams(request: Request) -> list[dict[str, Any]]:
        return request.app.state.service.list_teams()

    @application.get("/api/games")
    def list_games(request: Request) -> list[dict[str, Any]]:
        return request.app.state.service.list_games()

    @application.post("/api/games", status_code=201)
    def create_game(data: GameCreate, request: Request) -> dict[str, Any]:
        return request.app.state.service.create_game(data)

    @application.get("/api/games/{game_id}")
    def get_game(game_id: str, request: Request) -> dict[str, Any]:
        return request.app.state.service.get_game_state(game_id)

    @application.post("/api/games/{game_id}/participants", status_code=201)
    def add_participant(
        game_id: str, data: ParticipantCreate, request: Request
    ) -> dict[str, Any]:
        return request.app.state.service.add_participant(game_id, data)

    @application.delete("/api/games/{game_id}/participants/{participant_id}")
    def delete_participant(
        game_id: str, participant_id: str, request: Request
    ) -> dict[str, Any]:
        return request.app.state.service.delete_participant(game_id, participant_id)

    @application.put("/api/games/{game_id}/participants/order")
    def reorder_participants(
        game_id: str, data: ParticipantOrderUpdate, request: Request
    ) -> dict[str, Any]:
        return request.app.state.service.reorder_participants(
            game_id, data.participant_ids
        )

    @application.post("/api/games/{game_id}/start")
    def start_draft(game_id: str, request: Request) -> dict[str, Any]:
        return request.app.state.service.start_draft(game_id)

    @application.get("/api/games/{game_id}/players")
    def search_players(
        game_id: str,
        request: Request,
        query: str = Query(default="", max_length=100),
        position: int | None = Query(default=None, ge=1, le=4),
        team_id: int | None = Query(default=None, gt=0),
    ) -> list[dict[str, Any]]:
        return request.app.state.service.search_players(
            game_id, query=query, position=position, team_id=team_id
        )

    @application.post("/api/games/{game_id}/picks", status_code=201)
    def make_pick(
        game_id: str, data: PickCreate, request: Request
    ) -> dict[str, Any]:
        return request.app.state.service.make_pick(game_id, data.player_id)

    @application.post("/api/games/{game_id}/scores/refresh")
    async def refresh_scores(
        game_id: str, request: Request
    ) -> dict[str, Any]:
        return await request.app.state.service.refresh_scores(game_id)

    @application.get("/api/games/{game_id}/standings")
    def get_standings(
        game_id: str, request: Request
    ) -> list[dict[str, Any]]:
        return request.app.state.service.get_standings(game_id)

    static_dir = Path(__file__).resolve().parent.parent / "static"
    application.mount(
        "/",
        StaticFiles(directory=static_dir, html=True),
        name="static",
    )
    return application


app = create_app()

