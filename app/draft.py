from dataclasses import dataclass
from typing import Iterable, Mapping

from app.errors import ConflictError
from app.models import Position


ROSTER_SIZE = 11
MINIMUM_BY_POSITION = {
    Position.GOALKEEPER: 1,
    Position.DEFENDER: 3,
    Position.MIDFIELDER: 2,
    Position.FORWARD: 1,
}
MAX_PLAYERS_PER_CLUB = 3


@dataclass(frozen=True)
class DraftTurn:
    round_number: int
    pick_number: int
    participant_index: int


def draft_turn(completed_picks: int, participant_count: int) -> DraftTurn:
    if participant_count < 1:
        raise ValueError("At least one participant is required.")
    round_number = completed_picks // participant_count + 1
    index_in_round = completed_picks % participant_count
    participant_index = (
        index_in_round
        if round_number % 2 == 1
        else participant_count - index_in_round - 1
    )
    return DraftTurn(
        round_number=round_number,
        pick_number=completed_picks + 1,
        participant_index=participant_index,
    )


def validate_partial_roster(
    roster: Iterable[Mapping[str, object]], candidate: Mapping[str, object]
) -> None:
    players = list(roster)
    if any(int(player["id"]) == int(candidate["id"]) for player in players):
        raise ConflictError("That player is already in this roster.")

    prospective = [*players, candidate]
    if len(prospective) > ROSTER_SIZE:
        raise ConflictError("The roster already has 11 players.")

    position_counts = {position: 0 for position in Position}
    club_counts: dict[int, int] = {}
    for player in prospective:
        position = Position(int(player["element_type"]))
        position_counts[position] += 1
        team_id = int(player["team_id"])
        club_counts[team_id] = club_counts.get(team_id, 0) + 1

    if position_counts[Position.GOALKEEPER] > 1:
        raise ConflictError("A roster can contain only one goalkeeper.")

    excessive_club_id = next(
        (team_id for team_id, count in club_counts.items() if count > MAX_PLAYERS_PER_CLUB),
        None,
    )
    if excessive_club_id is not None:
        raise ConflictError("A roster can contain at most three players from one club.")

    positions_still_required = sum(
        max(0, minimum - position_counts[position])
        for position, minimum in MINIMUM_BY_POSITION.items()
    )
    remaining_slots = ROSTER_SIZE - len(prospective)
    if positions_still_required > remaining_slots:
        raise ConflictError(
            "That pick would make it impossible to complete a legal 11-player roster."
        )


def is_valid_complete_roster(roster: Iterable[Mapping[str, object]]) -> bool:
    players = list(roster)
    if len(players) != ROSTER_SIZE or len({int(player["id"]) for player in players}) != ROSTER_SIZE:
        return False

    position_counts = {position: 0 for position in Position}
    club_counts: dict[int, int] = {}
    for player in players:
        try:
            position = Position(int(player["element_type"]))
        except (KeyError, ValueError):
            return False
        position_counts[position] += 1
        team_id = int(player["team_id"])
        club_counts[team_id] = club_counts.get(team_id, 0) + 1

    return (
        position_counts[Position.GOALKEEPER] == 1
        and all(
            position_counts[position] >= minimum
            for position, minimum in MINIMUM_BY_POSITION.items()
            if position != Position.GOALKEEPER
        )
        and all(count <= MAX_PLAYERS_PER_CLUB for count in club_counts.values())
    )

