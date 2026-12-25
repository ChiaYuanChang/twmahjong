"""Collection is explicit, immutable and independent of response arrival order."""

from itertools import permutations

import pytest

from twmahjong import TW16MM2025, Game
from twmahjong.core.action import DiscardAction, PassAction
from twmahjong.core.event import EventKind
from twmahjong.core.exceptions import InvalidActionError
from twmahjong.core.hand import Hand
from twmahjong.core.lifecycle import replace_player
from twmahjong.core.phase import Phase
from twmahjong.core.reactions import collect_reaction, open_reaction_window
from twmahjong.core.seat import Seat
from twmahjong.core.state import PendingAddedKong, PendingDiscard, ReactionWindow


def fixture_game() -> Game:
    game = Game(TW16MM2025(), seed=42)
    state = game.start()
    # All fixture tiles occupy exactly one location.
    allocations = {Seat.EAST: (55, 120), Seat.SOUTH: (44, 48, 124), Seat.WEST: (52, 53, 128), Seat.NORTH: (54,)}
    used = {tile for ids in allocations.values() for tile in ids}
    for seat, ids in allocations.items():
        state = replace_player(state, state.player(seat).model_copy(update={"hand": Hand(concealed_tile_ids=ids)}))
    state = state.model_copy(
        update={
            "round": state.round.model_copy(
                update={
                    "wall": state.round.wall.model_copy(
                        update={"remaining_tile_ids": tuple(i for i in range(144) if i not in used)}
                    ),
                    "initial_dealer_tile_instance_id": None,
                    "last_draw": None,
                }
            )
        }
    )
    game._state = state
    return game


def test_discard_offers_exact_seats_and_collects_without_applying() -> None:
    results = []
    for order in permutations((Seat.SOUTH, Seat.WEST)):
        game = fixture_game()
        game.apply(DiscardAction(actor=Seat.EAST, tile_instance_id=55))
        window = game.state.round.reaction_window
        assert window.eligible_actors == (Seat.SOUTH, Seat.WEST)
        assert game.legal_actions(Seat.NORTH) == ()
        before = game.state.players
        with pytest.raises(InvalidActionError):
            game.advance()
        for seat in order:
            game.apply(PassAction(actor=seat))
            assert game.legal_actions(seat) == ()
            with pytest.raises(InvalidActionError):
                game.apply(PassAction(actor=seat))
        assert game.state.players == before
        assert game.state.round.reaction_window.complete
        results.append(game.state.round.reaction_window)
    assert results[0] == results[1]


@pytest.mark.parametrize("rob", [False, True])
def test_trigger_types_and_unavailable_seats(rob: bool) -> None:
    game = fixture_game()
    state = game.state
    trigger = (
        PendingAddedKong(player=Seat.EAST, meld_index=0, tile_instance_id=55, event_sequence=10)
        if rob
        else PendingDiscard(player=Seat.EAST, tile_instance_id=55, event_sequence=10)
    )
    state = state.model_copy(
        update={
            "round": state.round.model_copy(
                update={
                    "phase": Phase.REACTION,
                    "pending_discard": None if rob else trigger,
                    "pending_added_kong": trigger if rob else None,
                }
            )
        }
    )
    state = open_reaction_window(state, game.ruleset)
    assert state.round.reaction_window.eligible_actors == (() if rob else (Seat.SOUTH, Seat.WEST))
    assert state.round.reaction_window.complete is rob
    if not rob:
        action = game.ruleset.legal_actions(state, Seat.WEST)[0]
        after = collect_reaction(state, action)
        assert after.state.players == state.players
        assert [e.kind for e in after.events] == [EventKind.REACTION_CLAIMED]
        assert after.events[0].payload.response == action


def test_empty_window_and_single_seat_completion() -> None:
    assert ReactionWindow(trigger_event_sequence=0, eligible_actors=()).complete
    window = ReactionWindow(trigger_event_sequence=0, eligible_actors=(Seat.SOUTH,))
    assert window.pending_actors == (Seat.SOUTH,)
    assert not window.complete
    assert window.model_copy(update={"responses": (PassAction(actor=Seat.SOUTH),)}).complete


def test_completed_window_selects_without_applying_claim() -> None:
    from twmahjong.core.reactions import selected_reaction

    for order in permutations((Seat.SOUTH, Seat.WEST)):
        game = fixture_game()
        game.apply(DiscardAction(actor=Seat.EAST, tile_instance_id=55))
        west = game.legal_actions(Seat.WEST)[0]
        south = game.legal_actions(Seat.SOUTH)[0]
        for seat in order:
            game.apply(west if seat is Seat.WEST else south)
        before = game.state, game.events
        assert selected_reaction(game.state, game.ruleset) == west
        assert (game.state, game.events) == before
