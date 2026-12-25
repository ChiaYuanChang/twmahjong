"""OpenSpiel conformance, privacy, and parity with tw16-mm-2025@2."""

import json
from importlib.util import find_spec

import pytest

from twmahjong import TW16MM2025, Game
from twmahjong.core.decision import DecisionKind
from twmahjong.core.seat import Seat
from twmahjong.validation import reference_agents_for_seed

HAS_OPENSPIEL = find_spec("pyspiel") is not None and find_spec("numpy") is not None
pytestmark = pytest.mark.skipif(not HAS_OPENSPIEL, reason="OpenSpiel adapter requires the optional extra")

if HAS_OPENSPIEL:
    import numpy as np
    import pyspiel

    from twmahjong.adapters._encoding import (
        NUM_ACTIONS,
        OBSERVATION_FLAT_SIZE,
        decode_action,
        encode_action,
        encode_observation_flat,
    )
    from twmahjong.adapters.openspiel import (
        TWMahjongOpenSpielGame,
        TWMahjongOpenSpielObserver,
        TWMahjongOpenSpielState,
        load_game,
    )


@pytest.mark.parametrize("factory", ["registry", "constructor", "helper"])
def test_registered_game_metadata_and_root_chance(factory: str) -> None:
    if factory == "registry":
        game = pyspiel.load_game("python_twmahjong")
        outcomes = [(seed, 1.0 / 16) for seed in range(16)]
    elif factory == "constructor":
        game = TWMahjongOpenSpielGame({"num_seeds": 3})
        outcomes = [(seed, 1.0 / 3) for seed in range(3)]
    else:
        game = load_game(seed=42, num_seeds=0)
        outcomes = [(42, 1.0)]

    assert isinstance(game, TWMahjongOpenSpielGame)
    game_type = game.get_type()
    assert game_type.short_name == "python_twmahjong"
    assert game_type.long_name == "Taiwanese 16-Tile Mahjong"
    assert game_type.dynamics == pyspiel.GameType.Dynamics.SEQUENTIAL
    assert game_type.chance_mode == pyspiel.GameType.ChanceMode.EXPLICIT_STOCHASTIC
    assert game_type.information == pyspiel.GameType.Information.IMPERFECT_INFORMATION
    assert game_type.utility == pyspiel.GameType.Utility.ZERO_SUM
    assert game_type.reward_model == pyspiel.GameType.RewardModel.TERMINAL
    assert game_type.min_num_players == game_type.max_num_players == game.num_players() == 4
    assert game_type.parameter_specification == {"seed": -1, "num_seeds": 16}
    assert game.num_distinct_actions() == NUM_ACTIONS == 1452
    assert game.max_chance_outcomes() == len(outcomes)
    assert game.min_utility() == -120000.0
    assert game.max_utility() == 120000.0
    assert game.utility_sum() == 0.0
    assert game.max_game_length() == 10000

    state = game.new_initial_state()
    assert isinstance(state, TWMahjongOpenSpielState)
    assert state.is_chance_node()
    assert state.current_player() == pyspiel.PlayerId.CHANCE
    assert state.chance_outcomes() == outcomes
    assert state.legal_actions() == [seed for seed, _ in outcomes]
    assert state.returns() == [0.0] * 4
    assert state.observation_string(0) == state.information_state_string(0) == "Pre-deal"
    assert state.observation_tensor(0) == [0.0] * OBSERVATION_FLAT_SIZE
    assert state.information_state_tensor(0) == [0.0] * (OBSERVATION_FLAT_SIZE + 1)


def test_openspiel_clone_preserves_history_and_branches_independently() -> None:
    root = load_game(seed=42).new_initial_state()
    parent = root.clone()
    parent.apply_action(42)
    assert root.is_chance_node() and root.game is None and root.history() == []

    original_observation = parent.information_state_string(0)
    clone = parent.clone()
    assert isinstance(clone, TWMahjongOpenSpielState)
    assert clone.game is not parent.game
    assert clone.game._rng is not parent.game._rng
    assert clone.history() == parent.history() == [42]
    assert clone.game.state == parent.game.state
    assert clone.game.events == parent.game.events

    original_state, original_events = parent.game.state, parent.game.events
    action = clone.legal_actions()[0]
    clone.apply_action(action)
    assert clone.history() == [42, action]
    assert clone.game.state != original_state
    assert clone.game.events != original_events
    assert parent.history() == [42]
    assert parent.game.state is original_state
    assert parent.game.events is original_events
    assert parent.information_state_string(0) == original_observation

    parent.apply_action(action)
    assert parent.game.state == clone.game.state
    assert parent.game.events == clone.game.events


def test_illegal_actions_leave_chance_and_player_states_unchanged() -> None:
    state = load_game(seed=42).new_initial_state()
    with pytest.raises(ValueError, match="legal chance outcome"):
        state.apply_action(0)
    assert state.game is None
    assert state.history() == []

    state.apply_action(42)
    before_state, before_events = state.game.state, state.game.events
    illegal_action = next(action for action in range(NUM_ACTIONS) if action not in state.legal_actions())
    with pytest.raises(ValueError, match="Action ID is not legal"):
        state.apply_action(illegal_action)
    assert state.game.state is before_state
    assert state.game.events is before_events
    assert state.history() == [42]


@pytest.mark.parametrize("seed", [0, 42])
def test_full_game_matches_core_decisions_state_events_and_returns(seed: int) -> None:
    ruleset = TW16MM2025()
    assert (ruleset.descriptor.ruleset_id, ruleset.descriptor.ruleset_version) == ("tw16-mm-2025", 2)
    core = Game.create(ruleset, seed=seed)
    core.start()
    seats = tuple(Seat)
    agents = reference_agents_for_seed(seed)

    game = load_game(seed=seed)
    state = game.new_initial_state()
    state.apply_action(seed)
    decision_kinds = set()
    for _ in range(game.max_game_length()):
        while core.current_actor().kind is DecisionKind.AUTOMATIC:
            core.advance()
        assert state.game.state == core.state
        assert state.game.events == core.events
        expected_returns = [float(player.score - 30_000) for player in core.state.players]
        assert state.returns() == expected_returns
        assert sum(state.returns()) == 0.0

        decision = core.current_actor()
        decision_kinds.add(decision.kind)
        assert state.is_terminal() == core.is_game_terminal()
        if core.is_game_terminal():
            break
        seat = decision.eligible_actors[0]
        player = seats.index(seat)
        assert state.current_player() == player
        observation = core.observe(seat)
        legal_ids = sorted(map(encode_action, observation.legal_actions))
        assert state.legal_actions() == state.legal_actions(player) == legal_ids
        assert state.legal_actions((player + 1) % len(seats)) == []

        action = encode_action(agents[player].choose_action(observation))
        state.apply_action(action)
        core.apply(decode_action(action, observation.legal_actions))
    else:
        pytest.fail("Game did not reach a terminal node within its declared maximum length")

    assert decision_kinds == {DecisionKind.PLAYER, DecisionKind.REACTION, DecisionKind.TERMINAL}
    assert state.current_player() == pyspiel.PlayerId.TERMINAL
    assert state.legal_actions() == []
    assert any(state.returns())


def test_observers_match_semantic_encoding_and_include_visible_history_for_perfect_recall() -> None:
    game = load_game(seed=42)
    state = game.new_initial_state()
    state.apply_action(42)

    observer = game.make_py_observer()
    assert isinstance(observer, TWMahjongOpenSpielObserver)
    assert observer.tensor.shape == (OBSERVATION_FLAT_SIZE,)
    assert observer.tensor.dtype == np.float32
    assert game.observation_tensor_shape() == [OBSERVATION_FLAT_SIZE]
    assert game.information_state_tensor_shape() == [OBSERVATION_FLAT_SIZE + 1]
    for player, seat in enumerate(Seat):
        observation = state.game.observe(seat)
        expected = encode_observation_flat(observation, include_action_mask=False)
        observer.set_from(state, player)
        np.testing.assert_array_equal(observer.tensor, expected, strict=True)
        np.testing.assert_array_equal(state.observation_tensor(player), expected)
        information_tensor = state.information_state_tensor(player)
        np.testing.assert_array_equal(information_tensor[:-1], expected)
        assert information_tensor[-1] == observation.visible_event_sequence

        ordinary = json.loads(state.observation_string(player))
        recalled = json.loads(state.information_state_string(player))
        assert "visible_events" not in ordinary
        assert recalled.pop("visible_events") == [
            event.model_dump(mode="json", exclude_none=True) for event in observation.visible_events
        ]
        assert recalled.pop("visible_event_sequence") == observation.visible_event_sequence
        assert ordinary == recalled

    observer.set_from(game.new_initial_state(), 0)
    assert not observer.tensor.any()


@pytest.mark.parametrize("hidden_change", ["opponent_hands", "wall_order"])
def test_observation_and_information_state_hide_other_hands_and_wall_order(
    hidden_change: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = load_game(seed=26).new_initial_state()
    state.apply_action(26)
    player = 0
    before = (
        state.observation_tensor(player),
        state.information_state_tensor(player),
        state.observation_string(player),
        state.information_state_string(player),
    )

    original = state.game.state
    if hidden_change == "opponent_hands":
        east, south, west, north = original.players
        south_tiles, west_tiles = south.hand.concealed_tile_ids, west.hand.concealed_tile_ids
        south_hand = south.hand.model_copy(update={"concealed_tile_ids": (west_tiles[0], *south_tiles[1:])})
        west_hand = west.hand.model_copy(update={"concealed_tile_ids": (south_tiles[0], *west_tiles[1:])})
        players = (
            east,
            south.model_copy(update={"hand": south_hand}),
            west.model_copy(update={"hand": west_hand}),
            north,
        )
        changed = original.model_copy(update={"players": players})
    else:
        wall = original.round.wall
        changed_wall = wall.model_copy(update={"remaining_tile_ids": wall.remaining_tile_ids[::-1]})
        changed = original.model_copy(update={"round": original.round.model_copy(update={"wall": changed_wall})})

    assert changed != original
    monkeypatch.setattr(state.game, "_state", changed)
    assert state.observation_tensor(player) == before[0]
    assert state.information_state_tensor(player) == before[1]
    assert state.observation_string(player) == before[2]
    assert state.information_state_string(player) == before[3]
