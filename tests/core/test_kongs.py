"""Kong variants, robbery, back/flower replacement and atomic invalid-declaration rejection."""

import pytest
from test_calls import ledger

from twmahjong import TW16MM2025, Game
from twmahjong.core.action import (
    AddedKongAction,
    ConcealedKongAction,
    DiscardAction,
    ExposedKongAction,
    PassAction,
    WinAction,
)
from twmahjong.core.event import DrawSource, EventKind
from twmahjong.core.exceptions import InvalidActionError
from twmahjong.core.hand import Hand
from twmahjong.core.lifecycle import replace_player
from twmahjong.core.meld import Meld, MeldKind
from twmahjong.core.reactions import selected_reaction
from twmahjong.core.seat import Seat
from twmahjong.core.state import WallState

ROB_HAND = (4, 8, 12, 13, 14, 40, 41, 42, 80, 81, 82, 108, 109, 110, 120, 121)


def kong_game(kind: str, *, rob: bool = False, wall: tuple[int, ...] | None = None) -> Game:
    game = Game(TW16MM2025(), seed=42)
    state = game.start()
    pon = Meld(kind=MeldKind.PON, tile_instance_ids=(0, 1, 2), claimed_from=Seat.NORTH, claimed_tile_instance_id=2)
    for seat in Seat:
        ids, melds = (), ()
        if seat is Seat.EAST:
            ids = (0, 1, 2, 3, 132) if kind == "concealed" else (3, 132)
            melds = (pon,) if kind == "added" else ()
        elif seat is Seat.SOUTH:
            ids = (0, 1, 2, 128) if kind == "exposed" else ROB_HAND if rob else ()
        state = replace_player(
            state, state.player(seat).model_copy(update={"hand": Hand(concealed_tile_ids=ids, melds=melds)})
        )
    used = {
        i
        for p in state.players
        for i in (*p.hand.concealed_tile_ids, *(i for m in p.hand.melds for i in m.tile_instance_ids))
    }
    ids = tuple(i for i in range(144) if i not in used and i not in {133, 134}) + (133, 134) if wall is None else wall
    state = state.model_copy(
        update={
            "round": state.round.model_copy(
                update={
                    "wall": WallState(remaining_tile_ids=ids),
                    "last_draw": None,
                    "initial_dealer_tile_instance_id": None,
                }
            )
        }
    )
    game._state = state
    return game


def commit_variant(game: Game, kind: str):
    if kind == "concealed":
        return game.apply(next(a for a in game.legal_actions(Seat.EAST) if isinstance(a, ConcealedKongAction)))
    if kind == "exposed":
        game.apply(DiscardAction(actor=Seat.EAST, tile_instance_id=3))
        claim = next(a for a in game.legal_actions(Seat.SOUTH) if isinstance(a, ExposedKongAction))
        game.apply(claim)
        return game.advance()
    proposed = game.apply(AddedKongAction(actor=Seat.EAST, meld_index=0, tile_instance_id=3))
    assert [e.kind for e in proposed.events] == [EventKind.ADDED_KONG_PROPOSED]
    assert game.state.player(Seat.EAST).hand.melds[0].kind is MeldKind.PON
    assert 3 in game.state.player(Seat.EAST).hand.concealed_tile_ids
    return game.advance()


@pytest.mark.parametrize(
    "kind,expected",
    [("concealed", MeldKind.CONCEALED_KONG), ("exposed", MeldKind.EXPOSED_KONG), ("added", MeldKind.ADDED_KONG)],
)
def test_all_kong_variants_draw_exactly_one_back_tile(kind: str, expected: MeldKind) -> None:
    game = kong_game(kind)
    before = game.state
    result = commit_variant(game, kind)
    actor = Seat.SOUTH if kind == "exposed" else Seat.EAST
    meld = game.state.player(actor).hand.melds[-1]
    assert meld.kind is expected and meld.tile_instance_ids == (0, 1, 2, 3)
    assert meld.claimed_from is (None if kind == "concealed" else Seat.EAST if kind == "exposed" else Seat.NORTH)
    assert game.state.round.wall.remaining_tile_ids == before.round.wall.remaining_tile_ids[:-1]
    assert game.state.round.last_draw.source is DrawSource.KONG_REPLACEMENT
    assert game.state.round.last_draw.tile_instance_id == 134
    assert game.current_player() is actor
    assert [e.kind for e in result.events] == [EventKind.KONG_DECLARED, EventKind.TILE_DRAWN]
    assert ledger(game.state) == ledger(before) == tuple(range(144))
    assert game.state.round.pending_added_kong is None
    assert game.state.round.reaction_window is None


@pytest.mark.parametrize("kind", ["concealed", "exposed", "added"])
@pytest.mark.parametrize("wall,terminal", [((), True), ((136,), True), ((132, 137, 136), False)])
def test_exhaustion_and_back_flower_chain(kind: str, wall: tuple[int, ...], terminal: bool) -> None:
    # Use a spare tile outside these fixtures for the flower replacement.
    wall = tuple(135 if i == 132 else i for i in wall)
    game = kong_game(kind, wall=wall)
    before = ledger(game.state)
    result = commit_variant(game, kind)
    assert game.is_round_terminal() is terminal
    assert ledger(game.state) == before
    assert result.events[0].kind is EventKind.KONG_DECLARED
    if not wall:
        assert [e.kind for e in result.events] == [
            EventKind.KONG_DECLARED,
            EventKind.ROUND_DRAWN,
            EventKind.ROUND_ENDED,
        ]
    elif terminal:
        assert [e.kind for e in result.events] == [
            EventKind.KONG_DECLARED,
            EventKind.TILE_DRAWN,
            EventKind.FLOWER_REVEALED,
            EventKind.ROUND_DRAWN,
            EventKind.ROUND_ENDED,
        ]
    else:
        assert game.state.round.last_draw.source is DrawSource.FLOWER_REPLACEMENT
        assert game.state.round.last_draw.tile_instance_id == 135
        assert len(game.state.player(game.current_player()).hand.flower_tile_ids) == 2
    assert all(e.kind not in {EventKind.HAND_SCORED, EventKind.SCORE_SETTLED} for e in result.events)


def test_added_kong_robbery_preserves_pon_and_fourth_tile_without_replacement() -> None:
    game = kong_game("added", rob=True)
    before = game.state
    game.apply(AddedKongAction(actor=Seat.EAST, meld_index=0, tile_instance_id=3))
    assert game.state.players == before.players and game.state.round.wall == before.round.wall
    assert game.state.round.reaction_window.eligible_actors == (Seat.SOUTH,)
    assert {type(a) for a in game.legal_actions(Seat.SOUTH)} == {WinAction, PassAction}
    with pytest.raises(InvalidActionError):
        game.advance()
    win = next(a for a in game.legal_actions(Seat.SOUTH) if isinstance(a, WinAction))
    game.apply(win)
    assert selected_reaction(game.state, game.ruleset) == win
    game.advance()
    assert game.is_round_terminal()
    assert game.round_result().winning.source.value == "rob_kong"
    assert game.state.player(Seat.EAST).hand.melds == before.player(Seat.EAST).hand.melds
    assert 3 not in game.state.player(Seat.EAST).hand.concealed_tile_ids
    assert 3 in game.state.player(Seat.SOUTH).hand.concealed_tile_ids
    assert game.state.round.wall == before.round.wall
    assert sum(p.score for p in game.state.players) == 120000
    assert ledger(game.state) == tuple(range(144))


def test_added_kong_finalizes_after_explicit_robber_pass() -> None:
    game = kong_game("added", rob=True)
    game.apply(AddedKongAction(actor=Seat.EAST, meld_index=0, tile_instance_id=3))
    game.apply(PassAction(actor=Seat.SOUTH))
    assert game.state.player(Seat.SOUTH).rule_state.passed_win
    game.advance()
    assert game.state.player(Seat.EAST).hand.melds[0].kind is MeldKind.ADDED_KONG
    assert game.state.player(Seat.SOUTH).rule_state.passed_win
    assert ledger(game.state) == tuple(range(144))


def test_invalid_and_repeated_kong_declarations_are_atomic() -> None:
    game = kong_game("added")
    snapshot = game.state, game.events
    with pytest.raises(InvalidActionError):
        game.apply(AddedKongAction(actor=Seat.EAST, meld_index=1, tile_instance_id=3))
    assert (game.state, game.events) == snapshot
    proposal = AddedKongAction(actor=Seat.EAST, meld_index=0, tile_instance_id=3)
    game.apply(proposal)
    snapshot = game.state, game.events
    with pytest.raises(InvalidActionError):
        game.apply(proposal)
    assert (game.state, game.events) == snapshot


def test_replacement_can_offer_win_and_another_kong() -> None:
    game = kong_game("concealed")
    player = game.state.player(Seat.EAST)
    ids = (0, 1, 2, 3, 12, 13, 14, 40, 41, 42, 80, 81, 82, 108, 109, 110, 120)
    state = replace_player(game.state, player.model_copy(update={"hand": Hand(concealed_tile_ids=ids)}))
    game._state = state.model_copy(
        update={"round": state.round.model_copy(update={"wall": WallState(remaining_tile_ids=(135, 121))})}
    )
    commit_variant(game, "concealed")
    win = next(a for a in game.legal_actions(Seat.EAST) if isinstance(a, WinAction))
    assert win.winning_tile_instance_id == 121
    assert game.state.round.wall.remaining_tile_ids == (135,)
    # A separate fixture checks consecutive declarations without an intervening discard/front draw.
    game = kong_game("concealed")
    state = replace_player(
        game.state,
        game.state.player(Seat.EAST).model_copy(update={"hand": Hand(concealed_tile_ids=(0, 1, 2, 3, 12, 13, 14, 15))}),
    )
    game._state = state.model_copy(
        update={"round": state.round.model_copy(update={"wall": WallState(remaining_tile_ids=(135, 133, 134))})}
    )
    commit_variant(game, "concealed")
    second = next(a for a in game.legal_actions(Seat.EAST) if isinstance(a, ConcealedKongAction))
    game.apply(second)
    assert len(game.state.player(Seat.EAST).hand.melds) == 2
    assert game.state.round.wall.remaining_tile_ids == (135,)
    assert game.state.round.last_draw.tile_instance_id == 133


def test_declining_self_win_by_kong_preserves_passed_win_until_discard() -> None:
    from twmahjong.core.state import LastDraw

    game = kong_game("concealed")
    ids = (0, 1, 2, 3, 4, 8, 12, 13, 14, 40, 41, 42, 80, 81, 82, 120, 121)
    state = replace_player(
        game.state, game.state.player(Seat.EAST).model_copy(update={"hand": Hand(concealed_tile_ids=ids)})
    )
    game._state = state.model_copy(
        update={
            "round": state.round.model_copy(
                update={
                    "last_draw": LastDraw(player=Seat.EAST, tile_instance_id=121, source=DrawSource.LIVE_WALL),
                    "wall": WallState(remaining_tile_ids=(135, 5)),
                }
            )
        }
    )
    assert any(isinstance(a, WinAction) for a in game.legal_actions(Seat.EAST))
    transition = commit_variant(game, "concealed")
    assert transition.events[0].kind is EventKind.PASSED_WIN_CHANGED
    assert game.state.player(Seat.EAST).rule_state.passed_win
    assert not any(isinstance(a, WinAction) for a in game.legal_actions(Seat.EAST))
    game.apply(DiscardAction(actor=Seat.EAST, tile_instance_id=5))
    assert not game.state.player(Seat.EAST).rule_state.passed_win


def test_exposed_kong_applies_only_after_selection() -> None:
    game = kong_game("exposed")
    game.apply(DiscardAction(actor=Seat.EAST, tile_instance_id=3))
    action = next(a for a in game.legal_actions(Seat.SOUTH) if isinstance(a, ExposedKongAction))
    snapshot = game.state, game.events
    with pytest.raises(InvalidActionError):
        game.advance()
    assert (game.state, game.events) == snapshot
    game.apply(action)
    game.advance()
    snapshot = game.state, game.events
    with pytest.raises(InvalidActionError):
        game.apply(action)
    assert (game.state, game.events) == snapshot
