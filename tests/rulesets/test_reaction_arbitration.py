"""Priority matrix, clockwise ties and candidate permutations."""

from itertools import permutations

import pytest

from twmahjong.core.action import ChiAction, ExposedKongAction, PassAction, PonAction, WinAction
from twmahjong.core.result import WinSource
from twmahjong.core.seat import Seat
from twmahjong.core.state import PendingAddedKong, PendingDiscard
from twmahjong.rulesets.tw16_mm_2025.reactions import resolve_reactions


def trigger(source: Seat = Seat.EAST, rob: bool = False) -> PendingDiscard | PendingAddedKong:
    if rob:
        return PendingAddedKong(player=source, meld_index=0, tile_instance_id=3, event_sequence=0)
    return PendingDiscard(player=source, tile_instance_id=3, event_sequence=0)


def choices(seat: Seat) -> tuple:
    return (
        WinAction(actor=seat, source=WinSource.DISCARD, winning_tile_instance_id=3),
        ExposedKongAction(actor=seat, hand_tile_instance_ids=(0, 1, 2), claimed_tile_instance_id=3),
        PonAction(actor=seat, hand_tile_instance_ids=(0, 1), claimed_tile_instance_id=3),
        ChiAction(actor=seat, hand_tile_instance_ids=(4, 8), claimed_tile_instance_id=3),
    )


@pytest.mark.parametrize("left", range(4))
@pytest.mark.parametrize("right", range(4))
@pytest.mark.parametrize("source", tuple(Seat))
def test_priority_and_tie_matrix(left: int, right: int, source: Seat) -> None:
    seats = tuple(Seat)
    near, far = (seats[(seats.index(source) + distance) % 4] for distance in (1, 3))
    a, b = choices(near)[left], choices(far)[right]
    for candidates in permutations((a, b, PassAction(actor=seats[(seats.index(source) + 2) % 4]))):
        assert resolve_reactions(trigger(source), candidates) == (a if left <= right else b)


@pytest.mark.parametrize("rob", [False, True])
def test_no_claim_and_single_winner_policy(rob: bool) -> None:
    event = trigger(rob=rob)
    assert resolve_reactions(event, ()) is None
    assert resolve_reactions(event, (PassAction(actor=Seat.SOUTH),)) is None
    source = WinSource.ROB_KONG if rob else WinSource.DISCARD
    wins = tuple(WinAction(actor=seat, source=source, winning_tile_instance_id=3) for seat in (Seat.NORTH, Seat.SOUTH))
    for candidates in permutations(wins):
        assert resolve_reactions(event, candidates).actor is Seat.SOUTH
