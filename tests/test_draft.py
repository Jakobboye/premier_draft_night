import pytest

from app.draft import draft_turn, is_valid_complete_roster, validate_partial_roster
from app.errors import ConflictError


def player(player_id: int, position: int, team: int) -> dict:
    return {"id": player_id, "element_type": position, "team_id": team}


def test_snake_draft_reverses_every_even_round():
    turns = [draft_turn(pick, 3).participant_index for pick in range(9)]
    assert turns == [0, 1, 2, 2, 1, 0, 0, 1, 2]


def test_pick_rejected_if_it_makes_roster_impossible():
    roster = [
        player(1, 1, 1),
        player(2, 2, 2),
        player(3, 2, 3),
        player(4, 3, 4),
        player(5, 3, 1),
        player(6, 4, 2),
        player(7, 4, 3),
        player(8, 2, 4),
        player(9, 3, 1),
        player(10, 4, 2),
    ]
    with pytest.raises(ConflictError):
        validate_partial_roster(roster, player(11, 1, 3))


def test_pick_rejected_for_fourth_club_player():
    roster = [
        player(1, 1, 1),
        player(2, 2, 1),
        player(3, 3, 1),
    ]
    with pytest.raises(ConflictError, match="three players"):
        validate_partial_roster(roster, player(4, 4, 1))


def test_complete_roster_rules():
    roster = [
        player(1, 1, 1),
        player(2, 2, 1),
        player(3, 2, 2),
        player(4, 2, 3),
        player(5, 3, 1),
        player(6, 3, 2),
        player(7, 4, 3),
        player(8, 2, 4),
        player(9, 3, 4),
        player(10, 4, 2),
        player(11, 3, 3),
    ]
    assert is_valid_complete_roster(roster)

