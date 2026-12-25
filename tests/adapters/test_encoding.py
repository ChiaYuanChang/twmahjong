"""Shared action and observation encodings for tw16-mm-2025@2."""

import subprocess
import sys
from collections import Counter
from importlib.util import find_spec
from itertools import combinations, product

import pytest

from twmahjong import TW16MM2025, Game
from twmahjong.core.action import (
    ActionKind,
    AddedKongAction,
    ChiAction,
    ConcealedKongAction,
    DiscardAction,
    ExposedKongAction,
    PassAction,
    PonAction,
    SemanticAction,
    WinAction,
)
from twmahjong.core.meld import Meld, MeldKind
from twmahjong.core.phase import Phase
from twmahjong.core.result import WinSource
from twmahjong.core.seat import Seat
from twmahjong.core.tile import TileCatalog, Wind
from twmahjong.observation import ConcealedMeldObservation, Observation, ObservationBuilder, PublicPlayerObservation
from twmahjong.rulesets.tw16_mm_2025.catalog import CANONICAL_TILE_CATALOG
from twmahjong.validation import reference_agents_for_seed

HAS_NUMPY = find_spec("numpy") is not None
requires_numpy = pytest.mark.skipif(not HAS_NUMPY, reason="adapter encoding requires NumPy")

if HAS_NUMPY:
    import numpy as np

    from twmahjong.adapters._encoding import (
        NUM_ACTIONS,
        OBSERVATION_FLAT_SIZE,
        action_description,
        build_action_mask,
        decode_action,
        encode_action,
        encode_observation,
        encode_observation_flat,
    )


@requires_numpy
def test_action_ids_cover_every_slot_in_canonical_order() -> None:
    actor = Seat.EAST
    actions: list[SemanticAction] = [DiscardAction(actor=actor, tile_instance_id=tile_id) for tile_id in range(136)]
    actions.extend(
        ConcealedKongAction(actor=actor, tile_instance_ids=(tile_id, tile_id + 1, tile_id + 2, tile_id + 3))
        for tile_id in range(0, 136, 4)
    )
    actions.extend(AddedKongAction(actor=actor, meld_index=2, tile_instance_id=tile_id) for tile_id in range(3, 136, 4))
    actions.extend(
        ExposedKongAction(
            actor=actor,
            hand_tile_instance_ids=(tile_id, tile_id + 2, tile_id + 3),
            claimed_tile_instance_id=tile_id + 1,
        )
        for tile_id in range(0, 136, 4)
    )
    for base in range(0, 136, 4):
        for first, second in combinations(range(base, base + 4), 2):
            claimed = next(tile_id for tile_id in range(base, base + 4) if tile_id not in (first, second))
            actions.append(
                PonAction(actor=actor, hand_tile_instance_ids=(second, first), claimed_tile_instance_id=claimed)
            )
    for suit, start, claimed_pos, low_copy, high_copy in product(range(3), range(7), range(3), range(4), range(4)):
        sequence = tuple(4 * (9 * suit + start + pos) for pos in range(3))
        low, high = (base for pos, base in enumerate(sequence) if pos != claimed_pos)
        actions.append(
            ChiAction(
                actor=actor,
                hand_tile_instance_ids=(high + high_copy, low + low_copy),
                claimed_tile_instance_id=sequence[claimed_pos] + 3,
            )
        )
    actions.extend(
        (WinAction(actor=actor, source=WinSource.SELF_DRAW, winning_tile_instance_id=30), PassAction(actor=actor))
    )

    assert len(actions) == NUM_ACTIONS == 1452
    assert [encode_action(action) for action in actions] == list(range(1452))
    for action_id, action in enumerate(actions):
        assert decode_action(action_id, (action,)) is action


@requires_numpy
def test_action_descriptions_identify_kind_tiles_and_copies() -> None:
    descriptions = [action_description(action_id) for action_id in range(NUM_ACTIONS)]
    assert len(set(descriptions)) == NUM_ACTIONS
    assert descriptions[135] == "Discard white (copy 3)"
    assert descriptions[136] == "Concealed kong m1"
    assert descriptions[170] == "Added kong m1"
    assert descriptions[204] == "Exposed kong m1"
    assert descriptions[243] == "Pon m1 (hand copies 2 and 3)"
    assert descriptions[464] == "Chi m1 (copy 1) and m3 (copy 2), claiming m2"
    assert descriptions[1450:] == ["Win", "Pass"]


@requires_numpy
@pytest.mark.parametrize("action_id", [-1, 1452])
def test_out_of_range_action_ids_are_rejected(action_id: int) -> None:
    with pytest.raises(ValueError, match="out of range"):
        decode_action(action_id, (PassAction(actor=Seat.EAST),))
    with pytest.raises(ValueError, match="out of range"):
        action_description(action_id)


@requires_numpy
def test_decode_rejects_in_range_ids_absent_from_the_current_legal_actions() -> None:
    with pytest.raises(ValueError, match="not legal"):
        decode_action(1450, (PassAction(actor=Seat.EAST),))
    with pytest.raises(ValueError, match="not legal"):
        decode_action(1451, ())


@requires_numpy
def test_masks_and_actions_round_trip_in_reference_agent_games() -> None:
    ruleset = TW16MM2025()
    assert (ruleset.descriptor.ruleset_id, ruleset.descriptor.ruleset_version) == ("tw16-mm-2025", 2)
    kinds_seen: set[ActionKind] = set()
    kinds_with_copy_choices: set[ActionKind] = set()
    decisions = 0
    for seed in (0, 1):
        game = Game.create(ruleset, seed=seed)
        replay = Game.create(ruleset, seed=seed)
        game.start()
        replay.start()
        agents = dict(zip(Seat, reference_agents_for_seed(seed), strict=True))
        while not game.is_game_terminal():
            decision = game.current_actor()
            if not decision.eligible_actors:
                game.advance()
                replay.advance()
                continue

            actor = decision.eligible_actors[0]
            observation = game.observe(actor)
            actions = observation.legal_actions
            assert actions == game.legal_actions(actor)
            replay_observation = replay.observe(actor)
            assert observation == replay_observation
            mask = build_action_mask(observation)
            assert mask.shape == (1452,)
            assert mask.dtype == np.int8
            assert mask.sum() == len(actions)
            np.testing.assert_array_equal(np.flatnonzero(mask), sorted(encode_action(action) for action in actions))

            alternatives: Counter[tuple[ActionKind, tuple[int, ...]]] = Counter()
            for action in actions:
                assert decode_action(encode_action(action), actions) is action
                kinds_seen.add(action.kind)
                match action:
                    case DiscardAction(tile_instance_id=tile_id):
                        alternatives[action.kind, (tile_id // 4,)] += 1
                    case PonAction() | ChiAction():
                        ranks = tuple(sorted(tile_id // 4 for tile_id in action.hand_tile_instance_ids))
                        alternatives[action.kind, (action.claimed_tile_instance_id, *ranks)] += 1
            kinds_with_copy_choices.update(kind for (kind, _), count in alternatives.items() if count > 1)

            chosen = agents[actor].choose_action(observation)
            game.apply(chosen)
            replay.apply(decode_action(encode_action(chosen), replay_observation.legal_actions))
            decisions += 1

        assert replay.state == game.state
        assert replay.events == game.events
        terminal_mask = build_action_mask(game.observe(Seat.EAST))
        np.testing.assert_array_equal(terminal_mask, np.zeros(1452, dtype=np.int8))

    assert decisions >= 500
    assert kinds_seen == set(ActionKind)
    assert kinds_with_copy_choices == {ActionKind.DISCARD, ActionKind.PON, ActionKind.CHI}


@pytest.fixture
def table_observation() -> Observation:
    catalog = CANONICAL_TILE_CATALOG
    melds = (
        Meld(kind=MeldKind.CHI, tile_instance_ids=(4, 8, 12), claimed_from=Seat.NORTH, claimed_tile_instance_id=4),
        Meld(kind=MeldKind.PON, tile_instance_ids=(16, 17, 18), claimed_from=Seat.NORTH, claimed_tile_instance_id=18),
        Meld(
            kind=MeldKind.EXPOSED_KONG,
            tile_instance_ids=(20, 21, 22, 23),
            claimed_from=Seat.WEST,
            claimed_tile_instance_id=21,
        ),
        Meld(
            kind=MeldKind.ADDED_KONG,
            tile_instance_ids=(24, 25, 26, 27),
            claimed_from=Seat.SOUTH,
            claimed_tile_instance_id=26,
        ),
        Meld(kind=MeldKind.CONCEALED_KONG, tile_instance_ids=(28, 29, 30, 31)),
    )
    players = (
        PublicPlayerObservation(
            seat=Seat.EAST,
            melds=melds,
            discard_tile_ids=(36, 37),
            flower_tile_ids=(136,),
            concealed_tile_count=2,
            score=31_500,
        ),
        PublicPlayerObservation(
            seat=Seat.SOUTH,
            melds=(ConcealedMeldObservation(tile_code="white", tile_count=4),),
            discard_tile_ids=(108,),
            flower_tile_ids=(),
            concealed_tile_count=13,
            score=-400,
        ),
        PublicPlayerObservation(
            seat=Seat.WEST,
            melds=(),
            discard_tile_ids=(),
            flower_tile_ids=(140, 143),
            concealed_tile_count=16,
            score=58_900,
        ),
        PublicPlayerObservation(
            seat=Seat.NORTH, melds=(), discard_tile_ids=(79,), flower_tile_ids=(), concealed_tile_count=15, score=30_000
        ),
    )
    return Observation(
        player=Seat.EAST,
        phase=Phase.REACTION,
        turn=Seat.NORTH,
        round_index=3,
        dealer=Seat.WEST,
        dealer_repeat_count=2,
        round_wind=Wind.SOUTH,
        own_concealed_tiles=tuple(catalog.physical_tiles[tile_id] for tile_id in (0, 1)),
        own_passed_win=True,
        public_players=players,
        legal_actions=(PassAction(actor=Seat.EAST),),
        visible_events=(),
        visible_event_sequence=-1,
    )


@requires_numpy
def test_observation_fields_have_fixed_shapes_dtypes_and_values(table_observation: Observation) -> None:
    encoded = encode_observation(table_observation)
    own_counts = np.zeros(34, dtype=np.int32)
    own_counts[0] = 2
    own_mask = np.zeros(136, dtype=np.int8)
    own_mask[[0, 1]] = 1
    melds = np.zeros((4, 5, 34), dtype=np.int8)
    melds[0, 0, [1, 2, 3]] = 1
    melds[0, [1, 2, 3, 4], [4, 5, 6, 7]] = 1
    melds[1, 4, 33] = 1
    discards = np.zeros((4, 34), dtype=np.int32)
    discards[[0, 1, 3], [9, 27, 19]] = [2, 1, 1]
    flowers = np.zeros((4, 8), dtype=np.int8)
    flowers[[0, 2, 2], [0, 4, 7]] = 1
    action_mask = np.zeros(1452, dtype=np.int8)
    action_mask[1451] = 1
    expected = {
        "own_concealed_counts": own_counts,
        "own_concealed_mask": own_mask,
        "public_melds": melds,
        "discards": discards,
        "flowers": flowers,
        "concealed_counts": np.array([2, 13, 16, 15], dtype=np.int32),
        "scores": np.array([31_500, -400, 58_900, 30_000], dtype=np.float32),
        "round_meta": np.array([1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 7, 3, 2, 1], dtype=np.int32),
        "action_mask": action_mask,
    }
    assert tuple(encoded) == tuple(expected)
    for field, array in expected.items():
        np.testing.assert_array_equal(encoded[field], array, strict=True)


@requires_numpy
def test_flat_observation_is_float32_in_field_order_with_optional_mask(table_observation: Observation) -> None:
    encoded = encode_observation(table_observation)
    unmasked = encode_observation(table_observation, include_action_mask=False)
    assert tuple(unmasked) == tuple(encoded)[:-1]

    flat = encode_observation_flat(table_observation)
    flat_masked = encode_observation_flat(table_observation, include_action_mask=True)
    assert flat.shape == (OBSERVATION_FLAT_SIZE,) == (1042,)
    assert flat_masked.shape == (OBSERVATION_FLAT_SIZE + NUM_ACTIONS,)
    assert flat.dtype == flat_masked.dtype == np.float32
    for field, array in unmasked.items():
        np.testing.assert_array_equal(array, encoded[field], strict=True)
    np.testing.assert_array_equal(flat, np.concatenate([array.ravel() for array in unmasked.values()]))
    np.testing.assert_array_equal(flat_masked[:OBSERVATION_FLAT_SIZE], flat)
    np.testing.assert_array_equal(flat_masked[OBSERVATION_FLAT_SIZE:], encoded["action_mask"])


@requires_numpy
def test_observation_encodings_are_pure_deterministic_and_return_fresh_arrays(table_observation: Observation) -> None:
    snapshot = table_observation.model_copy(deep=True)
    expected = encode_observation(table_observation)
    expected_flat = encode_observation_flat(table_observation, include_action_mask=True)
    first = encode_observation(table_observation)
    for field, array in first.items():
        np.testing.assert_array_equal(array, expected[field], strict=True)
        array.fill(0)
    first_flat = encode_observation_flat(table_observation, include_action_mask=True)
    np.testing.assert_array_equal(first_flat, expected_flat, strict=True)
    first_flat.fill(0)

    assert table_observation == snapshot
    for field, array in encode_observation(table_observation).items():
        np.testing.assert_array_equal(array, expected[field], strict=True)
    np.testing.assert_array_equal(encode_observation_flat(table_observation, include_action_mask=True), expected_flat)


def _assert_same_encoding(original: Observation, changed: Observation) -> None:
    changed_tensors = encode_observation(changed)
    for field, array in encode_observation(original).items():
        np.testing.assert_array_equal(array, changed_tensors[field], strict=True)
    np.testing.assert_array_equal(
        encode_observation_flat(original, include_action_mask=True),
        encode_observation_flat(changed, include_action_mask=True),
        strict=True,
    )


@requires_numpy
def test_observation_encoding_ignores_hidden_opponent_hands_and_wall_order() -> None:
    game = Game.create(TW16MM2025(), seed=26)
    state = game.start()
    viewer = Seat.EAST
    original = game.observe(viewer)
    south, west = state.player(Seat.SOUTH), state.player(Seat.WEST)
    south_tiles, west_tiles = south.hand.concealed_tile_ids, west.hand.concealed_tile_ids
    south = south.model_copy(
        update={"hand": south.hand.model_copy(update={"concealed_tile_ids": (west_tiles[0], *south_tiles[1:])})}
    )
    west = west.model_copy(
        update={"hand": west.hand.model_copy(update={"concealed_tile_ids": (south_tiles[0], *west_tiles[1:])})}
    )
    changed_hands = state.model_copy(
        update={"players": (state.player(Seat.EAST), south, west, state.player(Seat.NORTH))}
    )
    wall = state.round.wall
    changed_wall = wall.model_copy(update={"remaining_tile_ids": wall.remaining_tile_ids[::-1]})
    changed_order = state.model_copy(update={"round": state.round.model_copy(update={"wall": changed_wall})})

    for changed_state in (changed_hands, changed_order):
        assert changed_state != state
        changed = ObservationBuilder.build(
            changed_state, viewer, game.ruleset.legal_actions(changed_state, viewer), original.visible_events
        )
        assert changed == original
        _assert_same_encoding(original, changed)


@requires_numpy
def test_opponent_concealed_kong_encoding_uses_only_public_tile_code() -> None:
    class RenumberedKongRuleset(TW16MM2025):
        @property
        def tile_catalog(self) -> TileCatalog:
            catalog = super().tile_catalog
            tiles = tuple(
                tile.model_copy(update={"instance_id": tile.instance_id + 1000}) if tile.tile.code == "white" else tile
                for tile in catalog.physical_tiles
            )
            return catalog.model_copy(update={"physical_tiles": tiles})

    observations = []
    kong_tile_ids = []
    for ruleset in (TW16MM2025(), RenumberedKongRuleset()):
        game = Game.create(ruleset, seed=26)
        game.start()
        kong = next(action for action in game.legal_actions(Seat.EAST) if isinstance(action, ConcealedKongAction))
        game.apply(kong)
        kong_tile_ids.append(kong.tile_instance_ids)
        observation = game.observe(Seat.SOUTH)
        assert observation.public_players[0].melds == (ConcealedMeldObservation(tile_code="white", tile_count=4),)
        observations.append(observation)

    assert kong_tile_ids == [(132, 133, 134, 135), (1132, 1133, 1134, 1135)]
    assert observations[0] == observations[1]
    assert encode_observation(observations[0])["public_melds"][0, 4, 33] == 1
    _assert_same_encoding(*observations)


def test_importing_core_and_adapters_package_loads_no_frameworks() -> None:
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys

def assert_isolated():
    forbidden = {"numpy", "pettingzoo", "gymnasium", "pyspiel"}
    loaded = {name for name in sys.modules if name.split(".", 1)[0] in forbidden}
    assert not loaded, loaded

import twmahjong
assert_isolated()
import twmahjong.adapters
assert_isolated()
""",
        ],
        check=True,
    )
