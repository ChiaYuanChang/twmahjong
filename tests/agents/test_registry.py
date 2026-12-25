"""Offline seat registry checks with tw16-mm-2025@2 observations."""

import json
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from pydantic import ValidationError

from twmahjong import TW16MM2025, Game
from twmahjong.agents import (
    AlgorithmSeatConfig,
    HeuristicAgent,
    HumanSeatConfig,
    LiteLLMClient,
    LLMClient,
    LLMResponse,
    LLMSeatConfig,
    OpenAICompatibleClient,
    PersonalityKind,
    QwenAgent,
    ReferenceAgent,
    RLSeatConfig,
    SeatActorKind,
    SeatConfig,
    TableSeatsConfig,
    ThinkingLevel,
    build_seat_agent,
    build_table_agents,
    describe_seat,
    parse_seat_spec,
)
from twmahjong.core.exceptions import FeatureNotImplementedError
from twmahjong.core.seat import Seat

KEY_ENV = "TWMAHJONG_REGISTRY_TEST_KEY"
SECRET = "offline-api-key-239"


def test_four_seat_json_round_trip_preserves_discriminator_and_order() -> None:
    seats = (
        HumanSeatConfig(label="guest"),
        AlgorithmSeatConfig(algorithm="heuristic", personality=PersonalityKind.SPEED, defense=0.25),
        LLMSeatConfig(provider="litellm", thinking=ThinkingLevel.BUDGET, thinking_budget_tokens=800),
        RLSeatConfig(model_id="future"),
    )
    table = TableSeatsConfig.from_tuple(seats)
    restored = TableSeatsConfig.model_validate_json(table.model_dump_json())
    assert restored == table
    assert restored.as_tuple() == seats
    assert restored.as_dict() == dict(zip(Seat, seats, strict=True))
    assert {seat.kind for seat in seats} == set(SeatActorKind)
    assert [describe_seat(seat)["kind"] for seat in seats] == ["human", "algorithm", "llm", "rl"]
    with pytest.raises(ValidationError, match="frozen"):
        table.east = HumanSeatConfig()


@pytest.mark.parametrize("count", [0, 3, 5])
def test_table_requires_four_seats(count: int) -> None:
    with pytest.raises(ValueError, match="four"):
        build_table_agents([HumanSeatConfig()] * count, seed=0)


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ("human", HumanSeatConfig()),
        ("reference", AlgorithmSeatConfig()),
        ("ref", AlgorithmSeatConfig()),
        ("heuristic", AlgorithmSeatConfig(algorithm="heuristic")),
        ("heuristic:random", AlgorithmSeatConfig(algorithm="heuristic", personality="random")),
        *(
            (f"heuristic:{kind}", AlgorithmSeatConfig(algorithm="heuristic", personality=kind))
            for kind in PersonalityKind
        ),
        ("llm", LLMSeatConfig()),
        ("qwen", LLMSeatConfig()),
        ("rl", RLSeatConfig()),
    ],
)
def test_parse_seat_spec(spec: str, expected: SeatConfig) -> None:
    assert parse_seat_spec(spec) == expected


@pytest.mark.parametrize("spec", ["", "hero", "heuristic:", "heuristic:unknown", "qwen:random"])
def test_reject_unknown_seat_spec(spec: str) -> None:
    with pytest.raises(ValueError):
        parse_seat_spec(spec)


def test_invalid_seat_settings_rejected_before_build() -> None:
    with pytest.raises(ValidationError):
        AlgorithmSeatConfig(defense=1.1)
    with pytest.raises(ValidationError):
        LLMSeatConfig(thinking=ThinkingLevel.BUDGET)
    with pytest.raises(ValidationError):
        LLMSeatConfig.model_validate({"api_key": SECRET})


def test_build_mixed_table_and_reserved_rl_slot() -> None:
    table = TableSeatsConfig.from_tuple([parse_seat_spec(name) for name in ("human", "ref", "heuristic:random", "llm")])
    agents = build_table_agents(table, seed=42, tile_catalog=TW16MM2025().tile_catalog)
    assert agents[Seat.EAST] is None
    assert isinstance(agents[Seat.SOUTH], ReferenceAgent)
    west = agents[Seat.WEST]
    assert isinstance(west, HeuristicAgent)
    expected = HeuristicAgent(4 * 42 + 2, personality="random")
    assert (west.personality, west.defense) == (expected.personality, expected.defense)
    assert isinstance(agents[Seat.NORTH], QwenAgent)
    with pytest.raises(FeatureNotImplementedError) as exc:
        build_seat_agent(RLSeatConfig(), seed=42)
    assert exc.value.capability == "RL agent slot"
    assert exc.value.ticket_id == "TWCORE-AGENT-RL-001"


def test_shared_clients_scoped_to_provider_and_endpoint() -> None:
    first = LLMSeatConfig()
    second = LLMSeatConfig(model="another-model")
    third = LLMSeatConfig(provider="litellm")
    fourth = LLMSeatConfig(endpoint="http://localhost:8080/v1")
    clients: dict[tuple[str, str], LLMClient] = {}
    agents = build_table_agents([first, second, third, fourth], seed=9, llm_clients=clients)
    assert len(clients) == 3
    assert isinstance(clients[(first.provider, first.endpoint)], OpenAICompatibleClient)
    assert isinstance(clients[(third.provider, third.endpoint)], LiteLLMClient)
    assert agents[Seat.EAST] is not agents[Seat.SOUTH]
    for seat, config in zip(Seat, (first, second, third, fourth), strict=True):
        agent = agents[seat]
        assert isinstance(agent, QwenAgent)
        assert agent._client is clients[(config.provider, config.endpoint)]
    with patch("twmahjong.agents.registry.make_llm_client") as factory:
        build_table_agents([first] * 4, seed=9)
        factory.assert_called_once_with(first.provider)


def test_seat_resolves_runtime_settings_without_persisting_credentials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(KEY_ENV, SECRET)
    skill = tmp_path / "pairs.md"
    skill.write_text("保留對子", encoding="utf-8")
    defaults = LLMSeatConfig(
        api_key_env=KEY_ENV, skill_file=str(skill), provider="litellm", thinking=ThinkingLevel.MEDIUM, max_retries=0
    )
    assert parse_seat_spec("llm", llm_defaults=defaults) is parse_seat_spec("qwen", llm_defaults=defaults) is defaults
    client = Mock()
    client.complete.return_value = LLMResponse(content='{"action_id":0}', finish_reason="stop", reasoning_tokens=11)
    agent = build_seat_agent(defaults, seed=99, llm_clients={(defaults.provider, defaults.endpoint): client})
    assert isinstance(agent, QwenAgent)
    game = Game(TW16MM2025(), seed=42)
    game.start()
    observation = game.observe(Seat.EAST)
    assert agent.choose_action(observation) in observation.legal_actions
    config = client.complete.call_args.kwargs["config"]
    assert config.api_key == SECRET and config.skill_text == "保留對子"
    assert config.skill_version == "pairs" and config.max_retries == 0
    record = agent.last_decision
    assert record and record.provider == "litellm" and record.thinking == "medium"
    assert record.finish_reason == "stop" and record.reasoning_tokens == 11
    assert SECRET not in defaults.model_dump_json() + config.model_dump_json() + record.model_dump_json()


def test_explicit_key_and_strategy_override_missing_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(KEY_ENV, raising=False)
    seat = LLMSeatConfig(api_key_env=KEY_ENV, skill_file="unused.md", skill_version="v2")
    with pytest.raises(ValueError, match="is not set"):
        build_seat_agent(seat, seed=1)
    agent = build_seat_agent(seat, seed=1, api_key=SECRET, skill_text="discard")
    assert isinstance(agent, QwenAgent)
    assert agent._config.api_key == SECRET
    assert agent._config.skill_text == "discard" and agent._config.skill_version == "v2"


def test_credential_bearing_paths_and_public_summary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(KEY_ENV, SECRET)
    seat = LLMSeatConfig(
        api_key_env=KEY_ENV,
        endpoint=f"https://example.test/?key={SECRET}",
        skill_file=f"{SECRET}/private.md",
        model=f"model-{SECRET}",
        skill_version=f"v-{SECRET}",
    )
    with pytest.raises(ValueError, match="API key") as exc:
        build_seat_agent(seat, seed=1)
    assert SECRET not in str(exc.value)
    summary = describe_seat(seat)
    assert SECRET not in json.dumps(summary)
    assert {"api_key", "api_key_env", "endpoint", "skill_file"}.isdisjoint(summary)
