"""Observation-only goals and offline agent integration for tw16-mm-2025@2."""

from unittest.mock import Mock

import pytest

from twmahjong import TW16MM2025, Game
from twmahjong.agents import (
    AgentGoal,
    AlgorithmSeatConfig,
    EffectivePosture,
    GoalMode,
    HeuristicAgent,
    LLMResponse,
    LLMSeatConfig,
    PersonalityKind,
    QwenAgent,
    QwenConfig,
    ScoreContext,
    build_public_view,
    build_seat_agent,
    derive_score_context,
    describe_seat,
    format_observation_prompt,
    goal_guidance_text,
    number_legal_actions,
    resolve_agent_goal,
)
from twmahjong.core.action import AddedKongAction, DiscardAction, PonAction
from twmahjong.core.seat import Seat
from twmahjong.observation.semantic import Observation


@pytest.fixture
def opening() -> Observation:
    game = Game.create(TW16MM2025(), seed=42)
    game.start()
    return game.observe(Seat.EAST)


def _standings(observation: Observation, own: int, dealer: Seat, repeat: int = 0) -> Observation:
    players = tuple(
        player.model_copy(update={"score": own if player.seat == observation.player else 30_000})
        for player in observation.public_players
    )
    return observation.model_copy(update={"public_players": players, "dealer": dealer, "dealer_repeat_count": repeat})


def test_tied_opening_shares_first_place(opening: Observation) -> None:
    context = derive_score_context(build_public_view(opening))
    assert context == ScoreContext(
        own_score=30_000,
        leader_score=30_000,
        second_score=30_000,
        rank=1,
        score_gap_to_leader=0,
        score_lead_over_second=0,
        is_dealer=True,
        dealer_repeat_count=0,
        dealer_seat=Seat.EAST,
        dealer_index=0,
        rounds_remaining_min=3,
        late_cycle=False,
        recommended_posture=EffectivePosture.BALANCED,
    )


@pytest.mark.parametrize(
    ("own", "dealer", "repeat", "expected"),
    [
        (33_000, Seat.EAST, 1, EffectivePosture.DEFENSE),
        (32_999, Seat.SOUTH, 0, EffectivePosture.BALANCED),
        (32_000, Seat.WEST, 0, EffectivePosture.DEFENSE),
        (31_999, Seat.NORTH, 0, EffectivePosture.BALANCED),
        (25_000, Seat.WEST, 0, EffectivePosture.HIGH_TAI),
        (26_000, Seat.NORTH, 0, EffectivePosture.HIGH_TAI),
        (26_001, Seat.WEST, 1, EffectivePosture.BALANCED),
        (24_000, Seat.EAST, 1, EffectivePosture.HIGH_TAI),
        (24_001, Seat.EAST, 1, EffectivePosture.FAST_WIN),
        (30_000, Seat.EAST, 2, EffectivePosture.FAST_WIN),
    ],
)
def test_score_thresholds_and_dealer_priority(
    opening: Observation, own: int, dealer: Seat, repeat: int, expected: EffectivePosture
) -> None:
    view = build_public_view(_standings(opening, own, dealer, repeat))
    context = derive_score_context(view)
    assert context.recommended_posture is expected
    assert context.rank == (4 if own < 30_000 else 1)
    assert context.score_gap_to_leader == max(0, 30_000 - own)
    assert context.score_lead_over_second == own - 30_000
    assert context.dealer_index == list(Seat).index(dealer)
    assert context.rounds_remaining_min == 3 - context.dealer_index
    assert context.late_cycle == (dealer in (Seat.WEST, Seat.NORTH))
    assert resolve_agent_goal(view, GoalMode.AUTO_SCORE).posture is expected


def test_goal_needs_only_public_scores_and_dealer_fields(opening: Observation) -> None:
    # Any read of state, seed, tiles or history would fail on this restricted view.
    view = Mock(spec_set=["player", "public_players", "dealer", "dealer_repeat_count"])
    view.player = Seat.WEST
    view.dealer = Seat.NORTH
    view.dealer_repeat_count = 0
    scores = (32_000, 30_000, 30_000, 28_000)
    view.public_players = tuple(
        player.model_copy(update={"score": score})
        for player, score in zip(build_public_view(opening).public_players, scores, strict=True)
    )
    goal = resolve_agent_goal(view, GoalMode.AUTO_SCORE)
    assert goal.score_context.rank == 2
    assert goal.score_context.score_lead_over_second == 0
    assert "gap=2000" in goal.summary
    assert "seed" not in goal.model_dump_json()


@pytest.mark.parametrize("mode", [GoalMode.BALANCED, GoalMode.FAST_WIN, GoalMode.DEFENSE, GoalMode.HIGH_TAI])
def test_explicit_mode_overrides_recommendation(opening: Observation, mode: GoalMode) -> None:
    view = build_public_view(_standings(opening, 25_000 if mode is GoalMode.DEFENSE else 33_400, Seat.WEST))
    goal = resolve_agent_goal(view, mode)
    assert goal.posture is EffectivePosture(mode.value)
    assert goal.posture is not goal.score_context.recommended_posture
    assert AgentGoal.model_validate_json(goal.model_dump_json()) == goal
    assert 1 <= len(goal_guidance_text(goal).splitlines()) <= 2


def test_qwen_goal_prompt_and_default_shape(opening: Observation) -> None:
    observation = _standings(opening, 33_400, Seat.WEST)
    options = number_legal_actions(observation)
    client = Mock()
    client.complete.return_value = LLMResponse(content='{"action_id":0}')
    default = QwenAgent(client, QwenConfig())
    default.choose_action(observation)
    messages = client.complete.call_args.args[0]
    assert messages == format_observation_prompt(observation, options)
    assert "Goal" not in messages[1]["content"]
    assert default.last_decision is not None
    assert (default.last_decision.goal_mode, default.last_decision.goal_posture) == ("balanced", "balanced")

    agent = QwenAgent(client, QwenConfig(goal_mode=GoalMode.AUTO_SCORE))
    agent.choose_action(observation)
    goal = resolve_agent_goal(build_public_view(observation), GoalMode.AUTO_SCORE)
    messages = client.complete.call_args.args[0]
    assert messages == format_observation_prompt(observation, options, goal=goal)
    assert goal.summary == "mode=auto_score posture=defense rank=1 lead=+3400 dealer=west repeat=0"
    assert f"Goal:\n{goal.summary}\n{goal_guidance_text(goal)}" in messages[1]["content"]
    assert agent.last_decision is not None
    assert (agent.last_decision.goal_mode, agent.last_decision.goal_posture) == ("auto_score", "defense")


def _discards(opening: Observation, *ids: int) -> Observation:
    tiles = TW16MM2025().tile_catalog.physical_tiles
    return opening.model_copy(
        update={
            "own_concealed_tiles": tuple(tiles[i] for i in ids),
            "legal_actions": tuple(DiscardAction(actor=opening.player, tile_instance_id=i) for i in ids),
        }
    )


def test_defense_prefers_safe_discard_and_fast_win_relaxes_defense(opening: Observation) -> None:
    observation = _discards(opening, 4, 40)
    east, south, west, north = observation.public_players
    south = south.model_copy(update={"discard_tile_ids": (41, 42, 43)})
    observation = observation.model_copy(update={"public_players": (east, south, west, north)})
    risky, safe = observation.legal_actions
    assert HeuristicAgent(defense=0).choose_action(observation) == risky
    assert HeuristicAgent(defense=0, goal_mode=GoalMode.DEFENSE).choose_action(observation) == safe
    assert HeuristicAgent(defense=1, goal_mode=GoalMode.FAST_WIN).choose_action(observation) == risky

    agent = HeuristicAgent(defense=0, goal_mode=GoalMode.AUTO_SCORE)
    assert agent.last_goal is None
    assert agent.choose_action(_standings(observation, 32_000, Seat.WEST)) == safe
    assert agent.last_goal.posture is EffectivePosture.DEFENSE
    assert agent.choose_action(observation) == risky
    assert agent.last_goal.posture is EffectivePosture.BALANCED
    forced = _standings(_discards(opening, 4), 25_000, Seat.NORTH)
    assert agent.choose_action(forced) == risky
    assert agent.last_goal.posture is EffectivePosture.HIGH_TAI


def test_discard_bonuses_follow_posture(opening: Observation) -> None:
    # Two dragon pairs and a lone white dragon make a small three dragons target.
    dragons = (124, 125, 128, 129, 132)
    sequence = _discards(opening, *dragons, 48, 52, 56)
    white, p4 = sequence.legal_actions[4:6]
    assert HeuristicAgent().choose_action(sequence) == white
    assert HeuristicAgent(goal_mode=GoalMode.HIGH_TAI).choose_action(sequence) == p4
    isolated = _discards(opening, *dragons, 48)
    assert HeuristicAgent().choose_action(isolated) == p4
    assert HeuristicAgent(goal_mode=GoalMode.DEFENSE).choose_action(isolated) == white
    terminal = _discards(opening, 0, 40)
    assert HeuristicAgent().choose_action(terminal) == terminal.legal_actions[1]
    assert HeuristicAgent(goal_mode=GoalMode.FAST_WIN).choose_action(terminal) == terminal.legal_actions[0]


def test_claim_thresholds_with_added_kong_worth_two_points() -> None:
    game = Game.create(TW16MM2025(), seed=41)
    game.start()
    game.apply(DiscardAction(actor=Seat.EAST, tile_instance_id=3))
    game.apply(next(action for action in game.legal_actions(Seat.SOUTH) if isinstance(action, PonAction)))
    game.advance()
    observation = game.observe(Seat.SOUTH)
    kong = next(action for action in observation.legal_actions if isinstance(action, AddedKongAction))
    assert (
        HeuristicAgent().choose_action(observation)
        == HeuristicAgent(goal_mode=GoalMode.BALANCED).choose_action(observation)
        == kong
    )
    for mode in (GoalMode.DEFENSE, GoalMode.HIGH_TAI):
        assert isinstance(HeuristicAgent(goal_mode=mode).choose_action(observation), DiscardAction)
    assert isinstance(HeuristicAgent(personality=PersonalityKind.BIG_HAND).choose_action(observation), DiscardAction)
    fast = HeuristicAgent(personality=PersonalityKind.BIG_HAND, goal_mode=GoalMode.FAST_WIN)
    assert fast.choose_action(observation) == kong


def test_registry_forwards_and_describes_goals(opening: Observation) -> None:
    heuristic = AlgorithmSeatConfig(algorithm="heuristic", goal_mode=GoalMode.FAST_WIN)
    assert describe_seat(heuristic)["goal_mode"] == "fast_win"
    local = build_seat_agent(heuristic, seed=1)
    assert isinstance(local, HeuristicAgent)
    local.choose_action(opening)
    assert local.last_goal.posture is EffectivePosture.FAST_WIN

    llm = LLMSeatConfig(goal_mode=GoalMode.HIGH_TAI)
    assert describe_seat(llm)["goal_mode"] == "high_tai"
    client = Mock()
    client.complete.return_value = LLMResponse(content='{"action_id":0}')
    agent = build_seat_agent(llm, seed=1, llm_clients={(llm.provider, llm.endpoint): client})
    assert isinstance(agent, QwenAgent)
    agent.choose_action(opening)
    assert agent.last_decision.goal_posture == "high_tai"
