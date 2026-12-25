"""PettingZoo AEC conformance and parity with tw16-mm-2025@2."""

from importlib.util import find_spec

import pytest

from twmahjong import TW16MM2025, Game
from twmahjong.core.decision import DecisionKind
from twmahjong.core.seat import Seat
from twmahjong.validation import reference_agents_for_seed

HAS_PETTINGZOO = find_spec("pettingzoo") is not None
pytestmark = pytest.mark.skipif(not HAS_PETTINGZOO, reason="PettingZoo adapter requires the optional extra")

if HAS_PETTINGZOO:
    import numpy as np
    from pettingzoo.test import api_test

    from twmahjong.adapters._encoding import NUM_ACTIONS, decode_action, encode_action
    from twmahjong.adapters.pettingzoo import TWMahjongAECEnv, env, raw_env


def test_pettingzoo_aec_api() -> None:
    api_test(env(), num_cycles=300)


def test_pettingzoo_reset_defaults_to_seed_zero_and_clears_episode() -> None:
    aec = raw_env()
    assert isinstance(aec, TWMahjongAECEnv)
    aec.reset(seed=0)
    state, events = aec._game.state, aec._game.events
    agent = aec.agent_selection
    aec.step(aec.action_space(agent).sample(aec.observe(agent)["action_mask"]))

    aec.reset()

    assert aec._game.state == state
    assert aec._game.events == events
    assert aec.agent_selection == agent
    assert aec.agents == ["east", "south", "west", "north"]
    assert aec.rewards == aec._cumulative_rewards == dict.fromkeys(aec.agents, 0)
    assert aec.terminations == aec.truncations == dict.fromkeys(aec.agents, False)
    assert aec.infos == {agent: {} for agent in aec.agents}


@pytest.mark.parametrize("seed", [-1, 1.0, True, "0", 2**64])
def test_pettingzoo_reset_rejects_invalid_core_seed(seed: object) -> None:
    with pytest.raises(ValueError, match="seed must be an integer"):
        env().reset(seed=seed)


def test_pettingzoo_rejects_illegal_action_ids_without_mutating_episode() -> None:
    aec = env()
    aec.reset(seed=42)
    agent = aec.agent_selection
    state, events = aec._game.state, aec._game.events
    rewards, cumulative_rewards = aec.rewards.copy(), aec._cumulative_rewards.copy()
    unavailable_action = int(np.flatnonzero(aec.observe(agent)["action_mask"] == 0)[0])

    for action in (unavailable_action, -1, NUM_ACTIONS):
        with pytest.raises(ValueError, match="Action ID"):
            aec.step(action)
        assert aec.agent_selection == agent
        assert aec._game.state is state
        assert aec._game.events is events
        assert aec.rewards == rewards
        assert aec._cumulative_rewards == cumulative_rewards


def test_pettingzoo_full_episode_matches_core_actions_events_and_score_deltas() -> None:
    seed = 0
    ruleset = TW16MM2025()
    assert (ruleset.descriptor.ruleset_id, ruleset.descriptor.ruleset_version) == ("tw16-mm-2025", 2)
    game = Game.create(ruleset, seed=seed)
    game.start()
    while game.current_actor().kind is DecisionKind.AUTOMATIC:
        game.advance()
    aec = env()
    aec.reset(seed=seed)
    policies = dict(zip(Seat, reference_agents_for_seed(seed), strict=True))
    cumulative_rewards = dict.fromkeys(aec.possible_agents, 0)
    dead_agents = []

    for agent in aec.agent_iter(max_iter=2_000):
        observation, reward, terminated, truncated, _ = aec.last()
        cumulative_rewards[agent] += reward
        assert not truncated
        decision = game.current_actor()
        assert terminated == (decision.kind is DecisionKind.TERMINAL)
        if terminated:
            dead_agents.append(agent)
            assert not observation["action_mask"].any()
            aec.step(None)
            continue

        seat = Seat(agent)
        assert seat is decision.eligible_actors[0]
        core_observation = game.observe(seat)
        np.testing.assert_array_equal(
            np.flatnonzero(observation["action_mask"]), sorted(map(encode_action, core_observation.legal_actions))
        )
        previous_scores = {player.seat: player.score for player in game.state.players}
        action_id = encode_action(policies[seat].choose_action(core_observation))
        aec.step(action_id)
        game.apply(decode_action(action_id, core_observation.legal_actions))
        while game.current_actor().kind is DecisionKind.AUTOMATIC:
            game.advance()

        assert aec.rewards == {
            player.seat.value: player.score - previous_scores[player.seat] for player in game.state.players
        }
        assert sum(aec.rewards.values()) == 0

    assert game.is_game_terminal()
    assert len(dead_agents) == len(aec.possible_agents)
    assert set(dead_agents) == set(aec.possible_agents)
    assert aec.agents == []
    assert aec._game.state == game.state
    assert aec._game.events == game.events
    final_score_deltas = {player.seat.value: player.score - 30_000 for player in game.state.players}
    assert any(final_score_deltas.values())
    assert cumulative_rewards == final_score_deltas
    assert sum(cumulative_rewards.values()) == sum(final_score_deltas.values()) == 0


def test_pettingzoo_observation_ignores_opponent_hands_and_wall_order(monkeypatch: pytest.MonkeyPatch) -> None:
    aec = env()
    aec.reset(seed=26)
    before = aec.observe("east")
    game = aec._game
    state = game.state
    east, south, west, north = state.players
    south_tiles, west_tiles = south.hand.concealed_tile_ids, west.hand.concealed_tile_ids
    south_hand = south.hand.model_copy(update={"concealed_tile_ids": (west_tiles[0], *south_tiles[1:])})
    west_hand = west.hand.model_copy(update={"concealed_tile_ids": (south_tiles[0], *west_tiles[1:])})
    changed_players = (
        east,
        south.model_copy(update={"hand": south_hand}),
        west.model_copy(update={"hand": west_hand}),
        north,
    )
    wall = state.round.wall
    changed_wall = wall.model_copy(update={"remaining_tile_ids": wall.remaining_tile_ids[::-1]})

    for changed_state in (
        state.model_copy(update={"players": changed_players}),
        state.model_copy(update={"round": state.round.model_copy(update={"wall": changed_wall})}),
    ):
        assert changed_state != state
        monkeypatch.setattr(game, "_state", changed_state)
        after = aec.observe("east")
        np.testing.assert_array_equal(after["action_mask"], before["action_mask"], strict=True)
        assert after["observation"].keys() == before["observation"].keys()
        for name, tensor in before["observation"].items():
            np.testing.assert_array_equal(after["observation"][name], tensor, strict=True)
