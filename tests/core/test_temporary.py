"""Passed-win trigger/effect/reset lifecycle and replay-visible state changes."""

import pytest

from twmahjong import TW16MM2025, Game
from twmahjong.core.action import DiscardAction, PassAction, WinAction
from twmahjong.core.event import DrawSource, EventKind
from twmahjong.core.hand import Hand
from twmahjong.core.lifecycle import draw, replace_player, start_round
from twmahjong.core.phase import Phase
from twmahjong.core.reactions import open_reaction_window
from twmahjong.core.seat import Seat
from twmahjong.core.state import LastDraw, PendingDiscard, WallState
from twmahjong.core.temporary import decline_win

WIN = (0, 1, 2, 12, 13, 14, 40, 41, 42, 80, 81, 82, 108, 109, 110, 120, 121)


def winning_game(reaction: bool = False) -> Game:
    game = Game(TW16MM2025(), seed=42)
    state = game.start()
    for seat in Seat:
        ids = WIN[:-1] if reaction and seat is Seat.SOUTH else WIN if not reaction and seat is Seat.EAST else ()
        state = replace_player(state, state.player(seat).model_copy(update={"hand": Hand(concealed_tile_ids=ids)}))
    state = state.model_copy(
        update={
            "round": state.round.model_copy(
                update={
                    "phase": Phase.REACTION if reaction else Phase.SELF_ACTION,
                    "last_draw": LastDraw(player=Seat.EAST, tile_instance_id=121, source=DrawSource.LIVE_WALL),
                    "initial_dealer_tile_instance_id": None,
                    "pending_discard": PendingDiscard(player=Seat.EAST, tile_instance_id=121, event_sequence=10)
                    if reaction
                    else None,
                }
            )
        }
    )
    if reaction:
        state = open_reaction_window(state, game.ruleset)
    game._state = state
    return game


def test_reaction_pass_blocks_all_wins_until_own_discard() -> None:
    game = winning_game(True)
    transition = game.apply(PassAction(actor=Seat.SOUTH))
    assert game.state.player(Seat.SOUTH).rule_state.passed_win
    assert [e.kind for e in transition.events] == [EventKind.PASSED_WIN_CHANGED, EventKind.REACTION_PASSED]
    assert transition.events[0].payload.passed_win
    # Other players' draws/discards do not clear South's restriction.
    state = game.state.model_copy(
        update={
            "round": game.state.round.model_copy(
                update={
                    "phase": Phase.DRAW,
                    "turn": Seat.WEST,
                    "pending_discard": None,
                    "reaction_window": None,
                    "wall": WallState(remaining_tile_ids=(132, 133)),
                }
            )
        }
    )
    state = draw(state).state
    assert state.player(Seat.SOUTH).rule_state.passed_win
    state = state.model_copy(
        update={
            "round": state.round.model_copy(
                update={
                    "phase": Phase.DRAW,
                    "turn": Seat.SOUTH,
                    "wall": WallState(remaining_tile_ids=(121,)),
                }
            )
        }
    )
    game._state = draw(state).state
    assert game.state.player(Seat.SOUTH).rule_state.passed_win
    assert not any(isinstance(a, WinAction) for a in game.legal_actions(Seat.SOUTH))
    transition = game.apply(DiscardAction(actor=Seat.SOUTH, tile_instance_id=121))
    assert not game.state.player(Seat.SOUTH).rule_state.passed_win
    assert [e.kind for e in transition.events] == [EventKind.TILE_DISCARDED, EventKind.PASSED_WIN_CHANGED]
    assert not transition.events[-1].payload.passed_win


def test_declined_self_win_sets_then_resets_after_accepted_discard() -> None:
    game = winning_game()
    transition = game.apply(DiscardAction(actor=Seat.EAST, tile_instance_id=121))
    assert [e.kind for e in transition.events] == [
        EventKind.PASSED_WIN_CHANGED,
        EventKind.TILE_DISCARDED,
        EventKind.PASSED_WIN_CHANGED,
    ]
    assert not game.state.player(Seat.EAST).rule_state.passed_win


def test_submitted_win_is_not_a_voluntary_pass() -> None:
    game = winning_game(True)
    win = next(a for a in game.legal_actions(Seat.SOUTH) if isinstance(a, WinAction))
    transition = game.apply(win)
    assert not transition.state.player(Seat.SOUTH).rule_state.passed_win
    assert [e.kind for e in transition.events] == [EventKind.REACTION_CLAIMED]


@pytest.mark.parametrize("reaction", [False, True])
def test_decline_is_explicit_and_does_not_duplicate_events(reaction: bool) -> None:
    game = winning_game(reaction)
    seat = Seat.SOUTH if reaction else Seat.EAST
    offered = game.legal_actions(seat)
    choice = next(a for a in offered if not isinstance(a, WinAction))
    declined = decline_win(game.state, choice, offered)
    assert declined.state.player(seat).rule_state.passed_win
    assert decline_win(declined.state, choice, offered).events == ()
    # A new hand starts unrestricted; this is independent of an ordinary turn/draw.
    state = declined.state.model_copy(
        update={"round": declined.state.round.model_copy(update={"phase": Phase.GAME_START})}
    )
    fresh = start_round(state, game.state.round.wall).state
    assert not any(player.rule_state.passed_win for player in fresh.players)
