"""Observation field allowlists and facade behavior along legal trajectories."""

from collections.abc import Iterator
from json import loads
from random import Random

import pytest

from twmahjong import TW16MM2025, Game
from twmahjong.core.action import ChiAction, DiscardAction, PassAction, PonAction
from twmahjong.core.event import EventKind
from twmahjong.core.phase import Phase
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState, PlayerRuleState
from twmahjong.core.tile import TileCatalog, Wind
from twmahjong.observation import Observation, ObservationBuilder, VisibleEventKind

TILE_ID_OFFSET = 100_000
SENTINEL_SEED = 9_876_543_210


class SentinelRuleset(TW16MM2025):
    @property
    def tile_catalog(self) -> TileCatalog:
        catalog = super().tile_catalog
        # Keep real tile semantics while separating physical IDs from counts and event sequences.
        return TileCatalog(
            semantic_tiles=catalog.semantic_tiles,
            physical_tiles=tuple(
                tile.model_copy(update={"instance_id": TILE_ID_OFFSET + tile.instance_id})
                for tile in catalog.physical_tiles
            ),
        )


@pytest.fixture
def game_with_public_tiles() -> Game:
    game = Game(SentinelRuleset(), seed=SENTINEL_SEED)
    game.start()
    game.apply(DiscardAction(actor=Seat.EAST, tile_instance_id=TILE_ID_OFFSET + 76))
    game.apply(next(action for action in game.legal_actions(Seat.SOUTH) if isinstance(action, PonAction)))
    game.advance()
    game.apply(next(action for action in game.legal_actions(Seat.SOUTH) if isinstance(action, DiscardAction)))
    return game


def _json_tokens(value: object) -> Iterator[str]:
    """Collect JSON keys and scalar values for exact sentinel comparisons."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _json_tokens(item)
    elif isinstance(value, list):
        for item in value:
            yield from _json_tokens(item)
    else:
        yield str(value)


def _assert_hidden_values_absent(observation: Observation, state: GameState) -> None:
    tokens = set(_json_tokens(loads(observation.model_dump_json())))
    hidden_ids = set(state.round.wall.remaining_tile_ids)
    for opponent in state.players:
        if opponent.seat is not observation.player:
            hidden_ids.update(opponent.hand.concealed_tile_ids)
    assert tokens.isdisjoint(map(str, hidden_ids))
    assert tokens.isdisjoint(
        {"seed", str(state.seed), "game_id", state.game_id, "wall", "wall_tile_ids", "remaining_tile_ids", "rng"}
    )


@pytest.mark.parametrize("viewer", tuple(Seat))
def test_observation_allows_own_tiles_and_public_table_only(game_with_public_tiles: Game, viewer: Seat) -> None:
    game = game_with_public_tiles
    state = game.state
    observation = game.observe(viewer)

    assert observation.schema_version == "semantic-v1"
    assert observation.player is viewer
    assert (observation.phase, observation.turn) == (Phase.REACTION, Seat.SOUTH)
    assert (observation.round_index, observation.dealer, observation.dealer_repeat_count, observation.round_wind) == (
        0,
        Seat.EAST,
        0,
        Wind.EAST,
    )
    assert observation.own_concealed_tiles == tuple(
        state.tile(tile_id) for tile_id in state.player(viewer).hand.concealed_tile_ids
    )
    assert tuple(player.seat for player in observation.public_players) == tuple(Seat)
    for player in observation.public_players:
        authoritative = state.player(player.seat)
        assert player.concealed_tile_count == len(authoritative.hand.concealed_tile_ids)
        assert player.melds == authoritative.hand.melds
        assert player.discard_tile_ids == authoritative.discards
        assert player.flower_tile_ids == authoritative.hand.flower_tile_ids
        assert player.score == authoritative.score

    events = observation.visible_events
    assert events[0].kind is VisibleEventKind.GAME_STARTED
    assert events[0].payload.ruleset == state.ruleset
    assert events[1].kind is VisibleEventKind.ROUND_STARTED
    assert events[1].payload.model_dump() == {"round_index": 0, "dealer": Seat.EAST, "dealer_repeat_count": 0}
    dealt = next(event for event in events if event.kind is VisibleEventKind.TILES_DEALT)
    authoritative_deal = next(event.payload for event in game.events if event.kind is EventKind.TILES_DEALT)
    for allocation, authoritative in zip(dealt.payload.allocations, authoritative_deal.allocations, strict=True):
        assert allocation.seat is authoritative.seat
        assert allocation.tile_count == len(authoritative.tile_instance_ids)
        assert allocation.tile_instance_ids == (authoritative.tile_instance_ids if allocation.seat is viewer else None)
    assert {
        (event.actor, event.payload.tile_instance_id)
        for event in events
        if event.kind is VisibleEventKind.FLOWER_REVEALED
    } == {(player.seat, tile_id) for player in state.players for tile_id in player.hand.flower_tile_ids}
    pon, discard = events[-2:]
    assert pon.kind is VisibleEventKind.PON_CALLED
    assert pon.payload.meld == state.player(Seat.SOUTH).hand.melds[0]
    assert discard.kind is VisibleEventKind.TILE_DISCARDED
    assert (discard.payload.tile_instance_id,) == state.player(Seat.SOUTH).discards
    assert observation.visible_event_sequence == discard.sequence
    _assert_hidden_values_absent(observation, state)


def test_builder_maps_allowlisted_fields_without_serializing_or_mutating_state(
    game_with_public_tiles: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    game = game_with_public_tiles
    viewer = Seat.NORTH
    state = game.state.model_copy(
        update={
            "round": game.state.round.model_copy(
                update={"round_index": 7, "dealer": Seat.WEST, "dealer_repeat_count": 2, "round_wind": Wind.SOUTH}
            ),
            "players": tuple(
                player.model_copy(update={"rule_state": PlayerRuleState(passed_win=True), "score": 31_500})
                if player.seat is viewer
                else player
                for player in game.state.players
            ),
        }
    )
    snapshot = state.model_copy(deep=True)

    def reject_state_serialization(*args: object, **kwargs: object) -> None:
        pytest.fail("the builder must read allowlisted fields directly from GameState")

    monkeypatch.setattr(GameState, "model_dump", reject_state_serialization)
    monkeypatch.setattr(GameState, "model_dump_json", reject_state_serialization)

    observation = ObservationBuilder.build(state, viewer)
    assert observation == ObservationBuilder.build(state, viewer)
    assert state == snapshot
    assert (observation.round_index, observation.dealer, observation.dealer_repeat_count, observation.round_wind) == (
        7,
        Seat.WEST,
        2,
        Wind.SOUTH,
    )
    assert observation.own_passed_win
    assert not ObservationBuilder.build(state, Seat.SOUTH).own_passed_win
    assert {player.seat: player.score for player in observation.public_players}[viewer] == 31_500
    assert observation.own_concealed_tiles == tuple(
        state.tile(tile_id) for tile_id in state.player(viewer).hand.concealed_tile_ids
    )
    assert observation.legal_actions == observation.visible_events == ()
    assert observation.visible_event_sequence == -1
    _assert_hidden_values_absent(observation, state)


@pytest.mark.parametrize("seed", [SENTINEL_SEED, SENTINEL_SEED + 1, SENTINEL_SEED + 2])
def test_observe_matches_legal_actions_without_mutation_across_trajectory(seed: int) -> None:
    game = Game(SentinelRuleset(), seed=seed)
    game.start()
    decisions = Random(seed)
    for _ in range(30):
        state_before = game.state.model_copy(deep=True)
        events_before = tuple(event.model_copy(deep=True) for event in game.events)
        for viewer in Seat:
            expected = game.legal_actions(viewer)
            observation = game.observe(viewer)
            assert observation.legal_actions == expected
            assert observation == game.observe(viewer)
            assert game.state == state_before
            assert game.events == events_before
            _assert_hidden_values_absent(observation, state_before)

        decision = game.current_actor()
        if decision.eligible_actors:
            actor = decision.eligible_actors[0]
            choices = [
                action
                for action in game.legal_actions(actor)
                if isinstance(action, (DiscardAction, PassAction, ChiAction, PonAction))
            ]
            game.apply(decisions.choice(choices))
        else:
            game.advance()
