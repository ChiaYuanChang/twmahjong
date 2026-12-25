"""Resolved chi/pon integration, conservation and stale-call atomicity."""

import pytest
from test_reactions import fixture_game

from twmahjong.core.action import ChiAction, DiscardAction, PassAction, PonAction
from twmahjong.core.exceptions import InvalidActionError
from twmahjong.core.phase import Phase
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState


def ledger(state: GameState) -> tuple[int, ...]:
    return tuple(
        sorted(
            (
                *state.round.wall.remaining_tile_ids,
                *(
                    i
                    for p in state.players
                    for i in (
                        *p.hand.concealed_tile_ids,
                        *p.hand.flower_tile_ids,
                        *p.discards,
                        *(i for m in p.hand.melds for i in m.tile_instance_ids),
                    )
                ),
            )
        )
    )


@pytest.mark.parametrize("kind,seat", [(ChiAction, Seat.SOUTH), (PonAction, Seat.WEST)])
def test_call_consumes_exact_tiles_and_caller_discards(kind: type, seat: Seat) -> None:
    game = fixture_game()
    game.apply(DiscardAction(actor=Seat.EAST, tile_instance_id=55))
    before = game.state
    action = next(a for a in game.legal_actions(seat) if isinstance(a, kind))
    for actor in before.round.reaction_window.eligible_actors:
        game.apply(action if actor is seat else PassAction(actor=actor))
    transition = game.advance()
    after = transition.state
    assert after.round.phase is Phase.SELF_ACTION
    assert game.current_player() is seat
    assert after.round.wall == before.round.wall
    assert after.round.last_draw is None
    assert after.player(Seat.EAST).discards == ()
    meld = after.player(seat).hand.melds[-1]
    assert meld.claimed_from is Seat.EAST and meld.claimed_tile_instance_id == 55
    assert meld.tile_instance_ids == tuple(sorted((*action.hand_tile_instance_ids, 55)))
    assert ledger(after) == ledger(before) == tuple(range(144))
    assert transition.events[0].payload.meld == meld
    with pytest.raises(InvalidActionError):
        game.apply(action)
    choices = game.legal_actions(seat)
    assert all(isinstance(a, DiscardAction) for a in choices)
    assert choices
    game.apply(choices[0])
    assert game.state.round.phase is Phase.REACTION
    assert ledger(game.state) == tuple(range(144))


def test_unselected_stale_and_malformed_calls_fail_without_mutation() -> None:
    game = fixture_game()
    game.apply(DiscardAction(actor=Seat.EAST, tile_instance_id=55))
    chi = game.legal_actions(Seat.SOUTH)[0]
    pon = game.legal_actions(Seat.WEST)[0]
    before = game.state, game.events
    with pytest.raises(InvalidActionError):
        game.apply(pon.model_copy(update={"hand_tile_instance_ids": (52, 128)}))
    assert (game.state, game.events) == before
    game.apply(chi)
    game.apply(pon)
    game.advance()
    assert game.state.player(Seat.SOUTH).hand.melds == ()
    before = game.state, game.events
    for stale in (chi, pon):
        with pytest.raises(InvalidActionError):
            game.apply(stale)
    assert (game.state, game.events) == before
