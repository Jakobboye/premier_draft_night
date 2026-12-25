from concurrent.futures import ThreadPoolExecutor

import pytest

from app.errors import ConflictError
from app.models import GameCreate, ParticipantCreate


async def prepare_game(service):
    await service.sync_bootstrap()
    state = service.create_game(GameCreate(name="Friends", gameweek=17))
    state = service.add_participant(state["id"], ParticipantCreate(name="Alex"))
    state = service.add_participant(state["id"], ParticipantCreate(name="Sam"))
    return service.start_draft(state["id"])


@pytest.mark.asyncio
async def test_complete_draft_and_scoring_flow(service):
    state = await prepare_game(service)
    assert state["draft"]["currentParticipantId"] == state["participants"][0]["id"]

    player_ids_by_position = {position: [] for position in range(1, 5)}
    for player in service.fpl_client.snapshot.players:
        player_ids_by_position[player["element_type"]].append(player["id"])

    wanted_positions = {
        state["participants"][0]["id"]: [1, 2, 2, 3, 3, 4, 4, 2, 3, 4, 4],
        state["participants"][1]["id"]: [1, 2, 2, 3, 3, 4, 4, 2, 3, 4, 4],
    }
    indexes = {position: 0 for position in range(1, 5)}
    participant_pick_counts = {participant["id"]: 0 for participant in state["participants"]}

    for _ in range(22):
        participant_id = state["draft"]["currentParticipantId"]
        position = wanted_positions[participant_id][participant_pick_counts[participant_id]]
        index = indexes[position]
        candidate_id = player_ids_by_position[position][index]
        while True:
            candidate = next(
                player
                for player in service.fpl_client.snapshot.players
                if player["id"] == candidate_id
            )
            if len(
                [
                    pick
                    for pick in next(
                        participant
                        for participant in state["participants"]
                        if participant["id"] == participant_id
                    )["picks"]
                    if pick["player"]["teamId"] == candidate["team_id"]
                ]
            ) < 3:
                break
            index += 1
            indexes[position] = index
            candidate_id = player_ids_by_position[position][index]
        indexes[position] += 1
        state = service.make_pick(state["id"], candidate_id)
        participant_pick_counts[participant_id] += 1

    assert state["status"] == "complete"
    assert all(len(participant["picks"]) == 11 for participant in state["participants"])

    refreshed = await service.refresh_scores(state["id"])
    assert refreshed["players"] == 64
    standings = service.get_standings(state["id"])
    assert len(standings) == 2
    assert standings[0]["rank"] == 1
    assert sum(len(item["picks"]) for item in standings) == 22


@pytest.mark.asyncio
async def test_duplicate_participant_name_is_rejected(service):
    await service.sync_bootstrap()
    state = service.create_game(GameCreate(name="Friends", gameweek=17))
    service.add_participant(state["id"], ParticipantCreate(name="Alex"))
    with pytest.raises(ConflictError, match="unique"):
        service.add_participant(state["id"], ParticipantCreate(name="alex"))


@pytest.mark.asyncio
async def test_setup_is_locked_after_start(service):
    state = await prepare_game(service)
    with pytest.raises(ConflictError, match="locked"):
        service.add_participant(state["id"], ParticipantCreate(name="Taylor"))


@pytest.mark.asyncio
async def test_simultaneous_claims_cannot_duplicate_a_player(service):
    state = await prepare_game(service)
    player_id = service.fpl_client.snapshot.players[0]["id"]

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                lambda _: _attempt_pick(service, state["id"], player_id),
                range(2),
            )
        )

    assert results.count("picked") == 1
    assert results.count("conflict") == 1
    assert service.get_game_state(state["id"])["draft"]["completedPicks"] == 1


def _attempt_pick(service, game_id: str, player_id: int) -> str:
    try:
        service.make_pick(game_id, player_id)
        return "picked"
    except ConflictError:
        return "conflict"

