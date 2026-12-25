"""Single-seat Gymnasium integration for tw16-mm-2025@2."""

from __future__ import annotations

from importlib.util import find_spec
from typing import Literal

import pytest

from twmahjong import TW16MM2025, Game
from twmahjong.agents.base import Agent
from twmahjong.core.decision import DecisionKind
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState
from twmahjong.validation import reference_agents_for_seed

HAS_GYMNASIUM = find_spec("gymnasium") is not None and find_spec("numpy") is not None
pytestmark = pytest.mark.skipif(not HAS_GYMNASIUM, reason="requires the gymnasium extra")

if HAS_GYMNASIUM:
    import numpy as np
    from gymnasium.utils import env_checker

    from twmahjong.adapters._encoding import NUM_ACTIONS, encode_action, encode_observation
    from twmahjong.adapters.gymnasium import TWMahjongGymEnv


def _assert_same_observation(actual: dict[str, np.ndarray], expected: dict[str, np.ndarray]) -> None:
    assert actual.keys() == expected.keys()
    for field in expected:
        np.testing.assert_array_equal(actual[field], expected[field], strict=True)


def test_gymnasium_environment_checker(monkeypatch: pytest.MonkeyPatch) -> None:
    env = TWMahjongGymEnv()
    sample = env.action_space.sample
    check_step_determinism = env_checker.check_step_determinism

    def check_masked_step_determinism(env: TWMahjongGymEnv, seed: int = 123) -> None:
        # The checker samples before its first seeded reset in this check.
        env.reset(seed=seed)
        check_step_determinism(env, seed=seed)

    # Gymnasium samples the full Discrete space by default, including illegal actions.
    monkeypatch.setattr(env.action_space, "sample", lambda: sample(mask=env.action_masks()))
    monkeypatch.setattr(env_checker, "check_step_determinism", check_masked_step_determinism)
    env_checker.check_env(env, skip_render_check=True)


@pytest.mark.parametrize("reward_mode", ["score_delta", "normalized_score_delta"])
def test_rewards_equal_controlled_score_changes(
    reward_mode: Literal["score_delta", "normalized_score_delta"],
) -> None:
    controlled_seat = Seat.WEST
    seat_index = tuple(Seat).index(controlled_seat)
    env = TWMahjongGymEnv(controlled_seat=controlled_seat, reward_mode=reward_mode)
    agent = reference_agents_for_seed(1)[seat_index]
    env.reset(seed=1)
    game = env._game
    assert game is not None
    rewards = []
    previous_score = 30_000
    terminated = False
    while not terminated:
        semantic_action = agent.choose_action(game.observe(controlled_seat))
        observation, reward, terminated, truncated, _ = env.step(encode_action(semantic_action))
        score = int(observation["scores"][seat_index])
        delta = score - previous_score
        previous_score = score
        assert reward == (delta / 1_000.0 if reward_mode == "normalized_score_delta" else delta)
        assert not truncated
        rewards.append(reward)

    final_score = dict(game.game_result().final_scores)[controlled_seat]
    expected = final_score - 30_000
    assert expected != 0
    assert sum(rewards) == (expected / 1_000.0 if reward_mode == "normalized_score_delta" else expected)


@pytest.mark.parametrize("out_of_range", [False, True])
def test_illegal_action_preserves_state_and_events(out_of_range: bool) -> None:
    env = TWMahjongGymEnv(max_transitions=1)
    observation, _ = env.reset(seed=42)
    game = env._game
    assert game is not None
    state, events = game.state, game.events
    mask = observation["action_mask"]
    illegal = NUM_ACTIONS if out_of_range else int(np.flatnonzero(mask == 0)[0])

    with pytest.raises(ValueError, match="out of range" if out_of_range else "not legal"):
        env.step(illegal)

    assert game.state is state
    assert game.events is events
    np.testing.assert_array_equal(env.action_masks(), mask, strict=True)
    _, _, terminated, truncated, _ = env.step(np.flatnonzero(mask)[0])
    assert not terminated
    assert truncated


def test_full_episode_matches_direct_game_and_reference_agents() -> None:
    seed = 0
    controlled_seat = Seat.WEST
    ruleset = TW16MM2025()
    assert (ruleset.descriptor.ruleset_id, ruleset.descriptor.ruleset_version) == ("tw16-mm-2025", 2)
    game = Game.create(ruleset, seed=seed)
    game.start()
    agents = dict(zip(Seat, reference_agents_for_seed(seed), strict=True))
    env = TWMahjongGymEnv(ruleset=ruleset, controlled_seat=controlled_seat)
    observation, info = env.reset(seed=seed)
    terminated = False
    saw_controlled_reaction_after_an_opponent = False
    while not game.is_game_terminal():
        decision = game.current_actor()
        if decision.kind is DecisionKind.AUTOMATIC:
            game.advance()
            continue

        seat = decision.eligible_actors[0]
        semantic_observation = game.observe(seat)
        action = agents[seat].choose_action(semantic_observation)
        if seat != controlled_seat:
            if controlled_seat in decision.eligible_actors:
                saw_controlled_reaction_after_an_opponent = True
            game.apply(action)
            continue

        assert env._game is not None
        assert env._game.state == game.state
        assert observation in env.observation_space
        _assert_same_observation(observation, encode_observation(semantic_observation))
        assert info.keys() == {"action_mask", "seed", "round_index", "controlled_seat"}
        assert info["seed"] == seed
        assert info["round_index"] == semantic_observation.round_index
        assert info["controlled_seat"] is controlled_seat
        assert info["action_mask"] is observation["action_mask"]
        np.testing.assert_array_equal(env.action_masks(), observation["action_mask"], strict=True)

        game.apply(action)
        observation, _, terminated, truncated, info = env.step(encode_action(action))
        assert not truncated

    assert saw_controlled_reaction_after_an_opponent
    assert terminated
    assert env._game is not None
    assert env._game.state == game.state
    assert env._game.events == game.events
    assert env._game.game_result() == game.game_result()
    _assert_same_observation(observation, encode_observation(game.observe(controlled_seat)))
    assert observation in env.observation_space
    assert not env.action_masks().any()
    with pytest.raises(RuntimeError, match="reset"):
        env.step(0)


def test_reset_without_a_seed_restarts_at_zero_and_recreates_opponents() -> None:
    seeds = []

    def opponent_factory(seed: int) -> tuple[Agent, Agent, Agent, Agent]:
        seeds.append(seed)
        return reference_agents_for_seed(seed)

    env = TWMahjongGymEnv(controlled_seat=Seat.SOUTH, opponent_factory=opponent_factory)
    with pytest.raises(RuntimeError, match="reset"):
        env.step(0)
    with pytest.raises(RuntimeError, match="reset"):
        env.action_masks()

    expected, _ = env.reset(seed=0)
    env.reset(seed=42)
    actual, info = env.reset()

    assert seeds == [0, 42, 0]
    assert info["seed"] == 0
    assert info["controlled_seat"] is Seat.SOUTH
    _assert_same_observation(actual, expected)


def test_step_stops_at_transition_budget_before_automatic_or_opponent_play() -> None:
    env = TWMahjongGymEnv(max_transitions=1)
    observation, _ = env.reset(seed=42)
    game = Game.create(TW16MM2025(), seed=42)
    game.start()
    action = game.legal_actions(Seat.EAST)[0]
    action_id = encode_action(action)
    assert observation["action_mask"][action_id]
    game.apply(action)

    observation, reward, terminated, truncated, _ = env.step(action_id)

    assert truncated and not terminated
    assert reward == 0
    assert env._game is not None
    assert env._game.state == game.state
    assert env._game.events == game.events
    _assert_same_observation(observation, encode_observation(game.observe(Seat.EAST)))
    with pytest.raises(RuntimeError, match="reset"):
        env.step(action_id)


def test_reset_stops_at_transition_budget_during_opponent_play() -> None:
    seed = 42
    env = TWMahjongGymEnv(controlled_seat=Seat.SOUTH, max_transitions=1)
    game = Game.create(TW16MM2025(), seed=seed)
    game.start()
    east = reference_agents_for_seed(seed)[0]
    game.apply(east.choose_action(game.observe(Seat.EAST)))

    observation, _ = env.reset(seed=seed)

    assert env._game is not None
    assert env._game.state == game.state
    assert env._game.events == game.events
    _assert_same_observation(observation, encode_observation(game.observe(Seat.SOUTH)))
    with pytest.raises(RuntimeError, match="reset"):
        env.step(0)


@pytest.mark.parametrize("change", ["opponent_hands", "wall_order"])
def test_controlled_observation_ignores_hidden_tiles(monkeypatch: pytest.MonkeyPatch, change: str) -> None:
    env = TWMahjongGymEnv()
    original, _ = env.reset(seed=26)
    start = Game.start

    def start_with_changed_tiles(game: Game) -> GameState:
        state = start(game)
        if change == "opponent_hands":
            east, south, west, north = state.players
            south_tiles, west_tiles = south.hand.concealed_tile_ids, west.hand.concealed_tile_ids
            south_hand = south.hand.model_copy(update={"concealed_tile_ids": (west_tiles[0], *south_tiles[1:])})
            west_hand = west.hand.model_copy(update={"concealed_tile_ids": (south_tiles[0], *west_tiles[1:])})
            players = (
                east,
                south.model_copy(update={"hand": south_hand}),
                west.model_copy(update={"hand": west_hand}),
                north,
            )
            changed = state.model_copy(update={"players": players})
        else:
            wall = state.round.wall
            changed_wall = wall.model_copy(update={"remaining_tile_ids": wall.remaining_tile_ids[::-1]})
            changed = state.model_copy(update={"round": state.round.model_copy(update={"wall": changed_wall})})
        assert changed != state
        game._state = changed
        return changed

    monkeypatch.setattr(Game, "start", start_with_changed_tiles)
    observation, info = env.reset(seed=26)

    _assert_same_observation(observation, original)
    np.testing.assert_array_equal(info["action_mask"], original["action_mask"], strict=True)
    np.testing.assert_array_equal(env.action_masks(), original["action_mask"], strict=True)
