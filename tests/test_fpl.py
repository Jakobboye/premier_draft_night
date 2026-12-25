import httpx
import pytest

from app.errors import UpstreamUnavailableError
from app.fpl import FPLClient


@pytest.mark.asyncio
async def test_fpl_live_points_are_read_from_official_total_points():
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/event/17/live/"
        return httpx.Response(
            200,
            json={
                "elements": [
                    {"id": 12, "stats": {"total_points": 8}},
                    {"id": 13, "stats": {"total_points": -1}},
                ]
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://example.test"
    ) as client:
        assert await FPLClient(client).fetch_live_points(17) == {12: 8, 13: -1}


@pytest.mark.asyncio
async def test_fpl_request_failure_is_explicit():
    async def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(502)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://example.test"
    ) as client:
        with pytest.raises(UpstreamUnavailableError):
            await FPLClient(client).fetch_live_points(17)

