"""Actor-only and public views of the authoritative event stream."""

import pytest

from twmahjong import TW16MM2025, Game
from twmahjong.core.action import ConcealedKongAction, DiscardAction, PassAction, PonAction, WinAction
from twmahjong.core.event import DrawSource, Event, EventKind
from twmahjong.core.meld import Meld, MeldKind
from twmahjong.core.seat import Seat
from twmahjong.core.state import WallState
from twmahjong.observation import ConcealedMeldObservation, VisibleEvent, VisibleEventKind, project_events

VIEWERS = (*Seat, None)


@pytest.mark.parametrize("viewer", VIEWERS)
@pytest.mark.parametrize(
    "kind, payload, source",
    [
        (EventKind.TILE_DRAWN, {"tile_instance_id": 18, "source": "live_wall"}, DrawSource.LIVE_WALL),
        (
            EventKind.FLOWER_REPLACEMENT_DRAWN,
            {"tile_instance_id": 18, "replaced_flower_tile_instance_id": 136},
            DrawSource.FLOWER_REPLACEMENT,
        ),
    ],
)
def test_concealed_draws_project_source_and_keep_drawn_tile_private(
    kind: EventKind, payload: dict[str, int | str], source: DrawSource, viewer: Seat | None
) -> None:
    event = Event(protocol_version="0.1", sequence=3, kind=kind, actor=Seat.EAST, payload=payload)
    (visible,) = project_events((event,), tiles=TW16MM2025().tile_catalog.physical_tiles, viewer=viewer)

    assert visible.sequence == 0
    assert visible.actor is Seat.EAST
    assert visible.kind == kind.value
    projected_payload = visible.payload.model_dump(mode="json", exclude_none=True)
    if viewer is Seat.EAST:
        assert projected_payload["source"] == source.value
        assert projected_payload["tile_instance_id"] == 18
        assert projected_payload["tile_code"] == "m5"
    else:
        assert projected_payload == {"source": source.value}


@pytest.mark.parametrize("viewer", VIEWERS)
def test_concealed_kong_is_full_for_owner_and_code_count_for_everyone_else(viewer: Seat | None) -> None:
    tiles = TW16MM2025().tile_catalog.physical_tiles
    kong = Meld(kind=MeldKind.CONCEALED_KONG, tile_instance_ids=(28, 29, 30, 31))
    event = Event(
        protocol_version="0.1",
        sequence=0,
        kind=EventKind.KONG_DECLARED,
        actor=Seat.SOUTH,
        payload={"meld": kong},
    )

    (visible,) = project_events((event,), tiles=tiles, viewer=viewer)
    assert visible.kind is VisibleEventKind.KONG_DECLARED
    assert visible.actor is Seat.SOUTH
    if viewer is Seat.SOUTH:
        assert isinstance(visible.payload.meld, Meld)
        assert visible.payload.meld == kong
    else:
        assert visible.payload.meld == ConcealedMeldObservation(tile_code="m8", tile_count=4)
        assert visible.payload.model_dump(mode="json") == {
            "meld": {"kind": "concealed_kong", "tile_code": "m8", "tile_count": 4}
        }


@pytest.fixture
def discard_reaction_game(monkeypatch: pytest.MonkeyPatch) -> Game:
    # East's opening m1 gives South a win and West a pon. West's p7 gives North a win later.
    hands = (
        (3, 35, 36, 37, 38, 39, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52),
        (4, 8, 12, 13, 14, 40, 41, 42, 80, 81, 82, 108, 109, 110, 120, 121),
        (1, 2, *range(53, 67)),
        (*range(67, 80), 83, 84, 85),
    )
    deal_order = tuple(tile for offset in range(0, 16, 4) for hand in hands for tile in hand[offset : offset + 4])
    deal_order += (0,)  # Dealer's extra tile.
    wall = WallState(remaining_tile_ids=deal_order + tuple(tile for tile in range(144) if tile not in deal_order))
    monkeypatch.setattr("twmahjong.core.game.build_wall", lambda catalog, rng: wall)
    game = Game(TW16MM2025(), seed=42)
    game.start()
    game.apply(DiscardAction(actor=Seat.EAST, tile_instance_id=3))
    return game


def _visible_history(game: Game, viewer: Seat | None) -> tuple[VisibleEvent, ...]:
    events = project_events(game.events, tiles=game.state.tiles, viewer=viewer)
    assert [event.sequence for event in events] == list(range(len(events)))
    if viewer is not None:
        observation = game.observe(viewer)
        assert observation.visible_events == events
        assert observation.visible_event_sequence == len(events) - 1
    return events


def test_observation_applies_concealed_kong_policy_to_table_and_events(discard_reaction_game: Game) -> None:
    game = discard_reaction_game
    owner = Seat.WEST
    game.apply(PassAction(actor=Seat.SOUTH))
    game.apply(next(action for action in game.legal_actions(owner) if isinstance(action, PonAction)))
    game.advance()
    kong = next(action for action in game.legal_actions(owner) if isinstance(action, ConcealedKongAction))
    game.apply(kong)

    for viewer in Seat:
        observation = game.observe(viewer)
        player = next(player for player in observation.public_players if player.seat is owner)
        event = next(event for event in observation.visible_events if event.kind is VisibleEventKind.KONG_DECLARED)
        expected = (
            Meld(kind=MeldKind.CONCEALED_KONG, tile_instance_ids=kong.tile_instance_ids)
            if viewer is owner
            else ConcealedMeldObservation(tile_code="p6", tile_count=4)
        )
        assert player.melds[-1] == event.payload.meld == expected


def test_reactions_are_private_and_resolutions_use_contiguous_local_sequences(discard_reaction_game: Game) -> None:
    game = discard_reaction_game
    first_trigger = game.events[-1].sequence
    first_open = {viewer: _visible_history(game, viewer) for viewer in VIEWERS}
    assert any(isinstance(action, WinAction) for action in game.legal_actions(Seat.SOUTH))
    game.apply(PassAction(actor=Seat.SOUTH))
    pon = next(action for action in game.legal_actions(Seat.WEST) if isinstance(action, PonAction))
    game.apply(pon)

    for viewer in VIEWERS:
        pending = _visible_history(game, viewer)
        assert pending[: len(first_open[viewer])] == first_open[viewer]
        private = pending[len(first_open[viewer]) :]
        if viewer is Seat.SOUTH:
            changed, passed = private
            assert (changed.kind, changed.actor, changed.payload.passed_win) == (
                VisibleEventKind.PASSED_WIN_CHANGED,
                Seat.SOUTH,
                True,
            )
            assert (passed.kind, passed.actor, passed.payload.trigger_event_sequence) == (
                VisibleEventKind.REACTION_PASSED,
                Seat.SOUTH,
                first_trigger,
            )
        elif viewer is Seat.WEST:
            changed, claimed = private
            assert (changed.kind, changed.actor, changed.payload.passed_win) == (
                VisibleEventKind.PASSED_WIN_CHANGED,
                Seat.WEST,
                True,
            )
            assert (claimed.kind, claimed.actor) == (VisibleEventKind.REACTION_CLAIMED, Seat.WEST)
            assert claimed.payload.trigger_event_sequence == first_trigger
            assert claimed.payload.response == pon
        else:
            assert private == ()
        if viewer is not None:
            assert game.observe(viewer).own_passed_win == (viewer in {Seat.SOUTH, Seat.WEST})

    game.advance()
    for viewer in VIEWERS:
        closed, called = _visible_history(game, viewer)[-2:]
        assert closed.kind is VisibleEventKind.REACTION_WINDOW_CLOSED
        assert closed.actor is None
        assert closed.payload.model_dump() == {"trigger_event_sequence": first_trigger}
        assert called.kind is VisibleEventKind.PON_CALLED

    game.apply(DiscardAction(actor=Seat.WEST, tile_instance_id=60))
    assert game.current_actor().eligible_actors == (Seat.NORTH,)
    second_trigger = game.state.round.pending_discard.event_sequence
    second_open = {viewer: _visible_history(game, viewer) for viewer in VIEWERS}
    assert second_open[None][-1].sequence != second_trigger
    assert any(isinstance(action, WinAction) for action in game.legal_actions(Seat.NORTH))
    game.apply(PassAction(actor=Seat.NORTH))
    game.advance()

    for viewer in VIEWERS:
        events = _visible_history(game, viewer)
        before = second_open[viewer]
        assert events[: len(before)] == before
        trigger = next(event for event in reversed(before) if event.kind is VisibleEventKind.TILE_DISCARDED)
        private = events[len(before) : -2]
        if viewer is Seat.NORTH:
            changed, passed = private
            assert (changed.kind, changed.actor, changed.payload.passed_win) == (
                VisibleEventKind.PASSED_WIN_CHANGED,
                Seat.NORTH,
                True,
            )
            assert (passed.kind, passed.actor, passed.payload.trigger_event_sequence) == (
                VisibleEventKind.REACTION_PASSED,
                Seat.NORTH,
                trigger.sequence,
            )
        else:
            assert private == ()
        closed, drawn = events[-2:]
        assert closed.kind is VisibleEventKind.REACTION_WINDOW_CLOSED
        assert closed.payload.model_dump() == {"trigger_event_sequence": trigger.sequence}
        assert drawn.kind is VisibleEventKind.TILE_DRAWN


def test_terminal_win_reveals_winner_and_scoring_to_every_viewer(discard_reaction_game: Game) -> None:
    game = discard_reaction_game
    winner = Seat.SOUTH
    game.apply(next(action for action in game.legal_actions(winner) if isinstance(action, WinAction)))
    game.apply(PassAction(actor=Seat.WEST))
    game.advance()

    assert game.is_round_terminal()
    result = game.round_result()
    winner_tiles = set(game.state.player(winner).hand.concealed_tile_ids)
    assert len(winner_tiles) == 17
    for viewer in VIEWERS:
        events = _visible_history(game, viewer)
        dealt = next(event for event in events if event.kind is VisibleEventKind.TILES_DEALT)
        allocations = {allocation.seat: allocation.tile_instance_ids for allocation in dealt.payload.allocations}
        for loser in (Seat.EAST, Seat.WEST, Seat.NORTH):
            hidden = set(game.state.player(loser).hand.concealed_tile_ids)
            assert hidden
            if loser is viewer:
                assert hidden <= set(allocations[loser])
            else:
                assert allocations[loser] is None

        closed, declared, scored, settled, ended = events[-5:]
        assert closed.kind is VisibleEventKind.REACTION_WINDOW_CLOSED
        assert (declared.kind, declared.actor, declared.payload.winning) == (
            VisibleEventKind.WIN_DECLARED,
            winner,
            result.winning,
        )
        decomposition = declared.payload.winning.decomposition
        revealed = set(decomposition.pair_tile_instance_ids)
        revealed.update(tile for group in decomposition.groups for tile in group.tile_instance_ids)
        assert revealed == winner_tiles
        assert scored.kind is VisibleEventKind.HAND_SCORED
        assert scored.payload.scoring == result.scoring
        assert any(pattern.evidence for pattern in scored.payload.scoring.patterns)
        assert settled.kind is VisibleEventKind.SCORE_SETTLED
        assert settled.payload.settlement == result.settlement
        assert ended.kind is VisibleEventKind.ROUND_ENDED
        assert ended.payload.result == result
