"""Offline Qwen agent tests with real tw16-mm-2025@2 decisions."""

import json
import re
import sys
from collections import Counter
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

import pytest
from pydantic import ValidationError

from twmahjong import TW16MM2025, Game
from twmahjong.agents.public_view import RELATIVE_SEAT_LABELS, relative_seat_for
from twmahjong.agents.qwen import (
    ACTION_CHOICE_JSON_SCHEMA,
    DEFAULT_QWEN_ENDPOINT,
    DEFAULT_QWEN_MODEL,
    DEFAULT_SYSTEM_PROMPT,
    ActionParseError,
    LiteLLMClient,
    LLMError,
    LLMResponse,
    OpenAICompatibleClient,
    QwenAgent,
    QwenConfig,
    ThinkingLevel,
    build_tile_lookup,
    build_visible_info,
    effective_max_tokens,
    effective_thinking_level,
    format_observation_prompt,
    make_llm_client,
    normalize_chat_endpoint,
    number_legal_actions,
    parse_action_id,
)
from twmahjong.agents.reference import ReferenceAgent, canonical_action_sort_key
from twmahjong.core.action import (
    AddedKongAction,
    ConcealedKongAction,
    DiscardAction,
    ExposedKongAction,
    PassAction,
    SemanticAction,
    WinAction,
)
from twmahjong.core.phase import Phase
from twmahjong.core.result import WinSource
from twmahjong.core.seat import Seat
from twmahjong.observation.events import (
    ConcealedMeldObservation,
    VisibleAddedKongProposedPayload,
    VisibleEvent,
    VisibleEventKind,
)
from twmahjong.observation.semantic import Observation

FIRST = '{"action_id": 0}'
API_KEY = "mock-secret-credential"


class FakeClient:
    def __init__(self, *replies: str | LLMError) -> None:
        self.replies = iter(replies)
        self.calls: list[list[dict[str, str]]] = []

    def complete(self, messages: list[dict[str, str]], *, config: QwenConfig) -> LLMResponse:
        self.calls.append(messages)
        reply = next(self.replies)
        if isinstance(reply, LLMError):
            raise reply
        return LLMResponse(content=reply, model="provider-model")


@pytest.fixture
def game() -> Game:
    game = Game(ruleset=TW16MM2025(), seed=42)
    game.start()
    return game


@pytest.fixture
def opening(game: Game) -> Observation:
    return game.observe(game.current_player())


def test_discard_numbering_preserves_physical_actions_and_default_prompt(opening: Observation) -> None:
    shuffled = opening.model_copy(update={"legal_actions": opening.legal_actions[::-1]})
    options = number_legal_actions(shuffled)
    assert [opt.action_id for opt in options] == list(range(len(opening.legal_actions)))
    assert [opt.action for opt in options] == sorted(opening.legal_actions, key=canonical_action_sort_key)
    assert options[0].description == "DISCARD m4 (#12)"
    client = FakeClient('{"action_id": 3}')
    agent = QwenAgent(client, QwenConfig())
    assert agent.last_decision is None
    assert agent.choose_action(shuffled) is options[3].action
    record = agent.last_decision
    assert record is not None
    assert record.candidate_actions == options
    assert record.chosen_action_id == 3
    assert record.chosen_action is options[3].action
    assert record.seat == opening.player
    assert record.phase == opening.phase
    assert record.round_index == opening.round_index
    assert record.provider == "openai_compatible"
    assert record.thinking == "default"
    assert record.model == DEFAULT_QWEN_MODEL
    assert record.skill_version == "none"
    assert record.attempts == 1
    assert record.latency_ms >= 0
    assert record.raw_response == '{"action_id": 3}'
    system, user = client.calls[0]
    assert system == {"role": "system", "content": DEFAULT_SYSTEM_PROMPT}
    assert re.findall(r"^<([A-Za-z]+)>$", system["content"], re.MULTILINE) == [
        "Context",
        "Objective",
        "Style",
        "Tone",
        "Audience",
        "Response",
    ]
    assert user["role"] == "user"
    assert "Strategy" not in user["content"]
    assert "Available action types this turn: DISCARD (打牌)\n" in user["content"]
    assert user["content"].splitlines()[-len(options) :] == [f"{opt.action_id}: {opt.description}" for opt in options]


@pytest.mark.parametrize(
    ("discard", "seat", "index", "description"),
    [
        (86, Seat.SOUTH, 0, "CHI s3 s4 s5 (use #80,#90 claim #86)"),
        (86, Seat.SOUTH, 1, "CHI s3 s4 s5 (use #80,#91 claim #86)"),
        (86, Seat.SOUTH, 2, "PASS"),
        (115, Seat.NORTH, 0, "PON south (use #112,#113 claim #115)"),
    ],
)
def test_real_reaction_selection(game: Game, discard: int, seat: Seat, index: int, description: str) -> None:
    game.apply(DiscardAction(actor=Seat.EAST, tile_instance_id=discard))
    observation = game.observe(seat)
    client = FakeClient(json.dumps({"action_id": index}))
    agent = QwenAgent(client, QwenConfig())
    chosen = agent.choose_action(observation)
    assert chosen is sorted(observation.legal_actions, key=canonical_action_sort_key)[index]
    assert f"{index}: {description}" in client.calls[0][1]["content"]
    record = agent.last_decision
    assert record is not None and record.phase is Phase.REACTION
    kinds = "PON (碰)" if description.startswith("PON") else "CHI (吃)"
    assert f"Available action types this turn: {kinds}, PASS (過)\n" in client.calls[0][1]["content"]
    code = build_tile_lookup(game.ruleset.tile_catalog)[discard]
    assert record.visible_info["active_claim_tile"] == {"kind": "tile_discarded", "actor": "east", "tile_code": code}
    assert record.visible_info["public_players"][0]["discard_tiles"] == [code]
    assert record.visible_info["recent_events"][-1].endswith(f"east tile_discarded {code}")
    game.apply(chosen)


def test_win_and_kong_numbering(opening: Observation) -> None:
    win = WinAction(actor=Seat.EAST, source=WinSource.SELF_DRAW, winning_tile_instance_id=18)
    concealed = ConcealedKongAction(actor=Seat.EAST, tile_instance_ids=(4, 5, 6, 7))
    added = AddedKongAction(actor=Seat.EAST, tile_instance_id=8, meld_index=1)
    exposed = ExposedKongAction(actor=Seat.EAST, hand_tile_instance_ids=(12, 13, 14), claimed_tile_instance_id=15)
    observation = opening.model_copy(update={"legal_actions": (added, exposed, win, concealed)})
    options = number_legal_actions(observation, build_tile_lookup(TW16MM2025().tile_catalog))
    assert [opt.action for opt in options] == [win, concealed, added, exposed]
    assert [opt.description for opt in options] == [
        "WIN self_draw m5 (#18)",
        "CONCEALED_KONG m2 (use #4,#5,#6,#7)",
        "ADDED_KONG m3 (#8) to meld 1",
        "EXPOSED_KONG m4 (use #12,#13,#14 claim #15)",
    ]
    client = FakeClient(FIRST)
    QwenAgent(client, QwenConfig(), tile_catalog=TW16MM2025().tile_catalog).choose_action(observation)
    prompt = client.calls[0][1]["content"]
    assert (
        "Available action types this turn: WIN (胡牌), CONCEALED_KONG (暗槓), ADDED_KONG (加槓), EXPOSED_KONG (明槓)\n"
        in prompt
    )
    assert "Check for WIN first." in prompt
    assert "Three identical tiles in your concealed hand already form a triplet." in prompt
    assert prompt.splitlines()[-len(options) :] == [f"{opt.action_id}: {opt.description}" for opt in options]


def test_added_kong_context_and_public_concealed_kong_summary(opening: Observation) -> None:
    event = VisibleEvent(
        sequence=opening.visible_event_sequence + 1,
        actor=Seat.WEST,
        kind=VisibleEventKind.ADDED_KONG_PROPOSED,
        payload=VisibleAddedKongProposedPayload(meld_index=0, tile_instance_id=15),
    )
    summary = ConcealedMeldObservation(tile_code="p2", tile_count=4)
    players = list(opening.public_players)
    players[1] = players[1].model_copy(update={"melds": (summary,)})
    observation = opening.model_copy(
        update={
            "phase": Phase.REACTION,
            "public_players": tuple(players),
            "visible_events": (*opening.visible_events, event),
            "visible_event_sequence": event.sequence,
        }
    )
    info = build_visible_info(observation)
    assert info["active_claim_tile"] == {"kind": "added_kong_proposed", "actor": "west", "tile_code": "m4"}
    assert info["public_players"][1]["melds"] == ["concealed_kong p2 x4"]
    assert info["recent_events"][-1].endswith("west added_kong_proposed m4")


def test_valid_action_id_and_required_option_count() -> None:
    assert parse_action_id(f" \n{FIRST}\t", 1) == 0
    assert parse_action_id('{"action_id": 4}', 5) == 4
    for count in (0, -1):
        with pytest.raises(ValueError, match="At least one"):
            parse_action_id(FIRST, count)


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        ("  ", "empty_content"),
        ("not json", "invalid_json"),
        ('{"action_id": 1, "action_id": 0}', "invalid_json"),
        ('{"action_id": 0, "nested": {"x": 1, "x": 2}}', "invalid_json"),
        (f"```json\n{FIRST}\n```", "invalid_json"),
        (FIRST + " trailing", "invalid_json"),
        ("[]", "invalid_schema"),
        ("null", "invalid_schema"),
        ("{}", "invalid_schema"),
        ('{"action_id": 1, "more": 2}', "invalid_schema"),
        ('{"action_id": true}', "invalid_schema"),
        ('{"action_id": false}', "invalid_schema"),
        ('{"action_id": 1.0}', "invalid_schema"),
        ('{"action_id": "1"}', "invalid_schema"),
        ('{"action_id": -1}', "out_of_range"),
        ('{"action_id": 2}', "out_of_range"),
    ],
)
def test_reject_invalid_action_id(raw: str, reason: str) -> None:
    with pytest.raises(ActionParseError) as error:
        parse_action_id(raw, 2)
    assert error.value.reason == reason


def test_retry_success_uses_configured_model_and_strategy(opening: Observation) -> None:
    client = FakeClient("invalid", FIRST)
    config = QwenConfig(model="test-model", skill_version="v2", skill_text="Keep pairs.", system_prompt="Custom prompt")
    agent = QwenAgent(client, config)
    assert agent.choose_action(opening) is opening.legal_actions[0]
    assert len(client.calls) == 2 and client.calls[0] == client.calls[1]
    assert client.calls[0][0]["content"] == config.system_prompt
    assert "Strategy\nKeep pairs." in client.calls[0][1]["content"]
    record = agent.last_decision
    assert record is not None
    assert record.skill_version == "v2" and record.model == "test-model"
    assert record.attempts == 2 and record.fallback_used is False
    assert record.fallback_reason is None and record.error is None
    assert record.raw_response == FIRST


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        (LLMError("timeout", "late"), "timeout"),
        (LLMError("http_error", "HTTP 500"), "http_error"),
        (LLMError("connection_error", "offline"), "connection_error"),
        (LLMError("invalid_provider_response", "bad envelope"), "invalid_provider_response"),
        ("", "empty_content"),
        ("garbage", "invalid_json"),
        ('{"action_id": false}', "invalid_schema"),
        ('{"action_id": 1000}', "out_of_range"),
    ],
)
def test_exhausted_retries_match_reference_agent(opening: Observation, reply: str | LLMError, reason: str) -> None:
    client = FakeClient("{}", reply, reply)
    agent = QwenAgent(client, QwenConfig(max_retries=2), fallback_seed=123)
    chosen = agent.choose_action(opening)
    assert chosen == ReferenceAgent(seed=123).choose_action(opening)
    record = agent.last_decision
    assert record is not None and record.fallback_used
    assert record.fallback_reason == reason
    assert record.attempts == len(client.calls) == 3
    assert record.error
    assert record.raw_response == (reply if isinstance(reply, str) else None)
    assert record.chosen_action == record.candidate_actions[record.chosen_action_id].action == chosen


def test_empty_actions_and_illegal_custom_fallback(opening: Observation) -> None:
    class IllegalAgent:
        def choose_action(self, observation: Observation) -> SemanticAction:
            return PassAction(actor=observation.player)

    client = FakeClient(FIRST, "invalid")
    agent = QwenAgent(client, QwenConfig(max_retries=0), fallback_agent=IllegalAgent())
    agent.choose_action(opening)
    with pytest.raises(ValueError, match="at least one"):
        agent.choose_action(opening.model_copy(update={"legal_actions": ()}))
    assert agent.last_decision is None
    with pytest.raises(RuntimeError, match="illegal"):
        agent.choose_action(opening)
    assert agent.last_decision is None
    assert len(client.calls) == 2


def test_diagnostics_redact_before_truncating_and_reset_each_decision(opening: Observation) -> None:
    sensitive = "x" * 495 + API_KEY + "y" * 600
    client = FakeClient(sensitive, LLMError("timeout", sensitive), FIRST + " " * 600)
    agent = QwenAgent(client, QwenConfig(api_key=API_KEY, max_retries=0))
    agent.choose_action(opening)
    first = agent.last_decision
    assert first and first.raw_response == "x" * 495 + "[REDA"
    agent.choose_action(opening)
    second = agent.last_decision
    assert second and second.error == first.raw_response and second.raw_response is None
    agent.choose_action(opening)
    third = agent.last_decision
    assert third and third.error is None and not third.fallback_used
    assert third.raw_response and len(third.raw_response) == 500


def test_credential_echo_is_removed_from_prompt_and_record(opening: Observation) -> None:
    client = FakeClient(f"Unexpected credential {API_KEY}")
    config = QwenConfig(api_key=API_KEY, max_retries=0, skill_text=f"Private {API_KEY}")
    agent = QwenAgent(client, config)
    agent.choose_action(opening)
    assert API_KEY not in json.dumps(client.calls)
    assert agent.last_decision is not None
    assert API_KEY not in agent.last_decision.model_dump_json()


@pytest.mark.parametrize("seat", list(Seat))
def test_only_visible_information_reaches_prompt_and_record(seat: Seat) -> None:
    game = Game(ruleset=TW16MM2025(), seed=987654321)
    state = game.start()
    observation = game.observe(seat)
    lookup = build_tile_lookup(game.ruleset.tile_catalog, observation)
    info = build_visible_info(observation, lookup)
    options = number_legal_actions(observation, lookup)
    messages = format_observation_prompt(observation, options, tile_lookup=lookup)
    prompt = "\n".join(message["content"] for message in messages)
    hand = sorted(tile.tile.code for tile in observation.own_concealed_tiles)
    assert info["own_concealed_tiles"] == hand
    assert info["own_tile_counts"] == Counter(hand)
    assert list(info["own_tile_counts"]) == sorted(set(hand))
    assert info["own_passed_win"] is False
    assert info["active_claim_tile"] is None
    assert info["visible_event_sequence"] == observation.visible_event_sequence
    assert info["estimated_wall_remaining"] == len(state.round.wall.remaining_tile_ids)
    assert info["public_visible_counts"] == Counter(
        lookup[i] for player in state.players for i in player.hand.flower_tile_ids
    )
    for name in ("public_visible_counts", "estimated_wall_remaining"):
        assert f"{name}: {json.dumps(info[name])}" in prompt
    assert len(info["public_players"]) == 4
    table_lines = messages[1]["content"].split("\npublic_players:\n", 1)[1].splitlines()[:4]
    assert [json.loads(line)["relative_seat"] for line in table_lines] == ["self", "downstream", "across", "upstream"]
    assert f"own_concealed_tiles: {json.dumps(hand)}" in prompt
    for player, public in zip(state.players, info["public_players"], strict=True):
        relative = relative_seat_for(seat, player.seat)
        assert json.dumps(public, ensure_ascii=False) in prompt
        assert public == {
            "relative_seat": relative.value,
            "relative_label": RELATIVE_SEAT_LABELS[relative],
            "seat": player.seat.value,
            "score": player.score,
            "concealed_tile_count": len(player.hand.concealed_tile_ids),
            "melds": [],
            "discard_tiles": [],
            "flower_tiles": [lookup[i] for i in player.hand.flower_tile_ids],
        }
    hidden = set(state.round.wall.remaining_tile_ids)
    for player in state.players:
        if player.seat != seat:
            hidden.update(player.hand.concealed_tile_ids)
    for text in (prompt, json.dumps(info)):
        assert "wall" not in text.replace("estimated_wall_remaining", "")
        for forbidden in ("seed", str(state.seed), "game_id", state.game_id, "tile_instance_id", "tile_ids"):
            assert forbidden not in text
        assert hidden.isdisjoint(map(int, re.findall(r"#(\d+)", text)))
    assert "#" not in json.dumps(info)
    assert set(map(int, re.findall(r"#(\d+)", prompt))) == {
        action.tile_instance_id for action in observation.legal_actions if isinstance(action, DiscardAction)
    }


def test_shared_client_across_four_seats_real_game_loop(game: Game) -> None:
    client = FakeClient(*([FIRST] * 20))
    agents = {s: QwenAgent(client, QwenConfig(), tile_catalog=game.ruleset.tile_catalog) for s in Seat}
    decisions = 0
    for step in range(20):
        if step == 18:
            before_claim = build_visible_info(game.observe(Seat.NORTH))
            assert before_claim["public_players"][0]["discard_tiles"] == ["m4", "m9", "m5"]
        actors = game.current_actor().eligible_actors
        if not actors:
            game.advance()
            continue
        seat = actors[0]
        observation = game.observe(seat)
        agent = agents[seat]
        action = agent.choose_action(observation)
        assert action in observation.legal_actions
        record = agent.last_decision
        assert record is not None and record.seat == seat and record.chosen_action == action
        assert not record.fallback_used
        game.apply(action)
        decisions += 1
    assert len(client.calls) == decisions
    assert all(agent.last_decision is not None for agent in agents.values())
    info = build_visible_info(game.observe(Seat.NORTH))
    assert len(info["recent_events"]) == 12
    assert info["recent_events"][-1].startswith(f"{info['visible_event_sequence']} ")
    assert info["public_players"][0]["discard_tiles"] == ["m4", "m9"]
    assert info["public_players"][1]["melds"] == ["chi m4 m5 m6 from east"]
    assert info["public_players"][2]["melds"] == ["chi m1 m2 m3 from south"]


@pytest.mark.parametrize("suffix", ["", "/", "///", "/v1", "/v1/", "/v1/chat/completions", "/v1/chat/completions/"])
def test_normalize_chat_endpoint(suffix: str) -> None:
    assert normalize_chat_endpoint(f"  http://127.0.0.1:11434{suffix}  ") == DEFAULT_QWEN_ENDPOINT


@pytest.mark.parametrize("empty", ["", "   ", " /// "])
def test_empty_endpoint_rejected(empty: str) -> None:
    with pytest.raises(ValueError):
        normalize_chat_endpoint(empty)


@pytest.mark.parametrize(
    ("field", "value"),
    [("timeout_seconds", 0), ("max_retries", -1), ("temperature", -0.1), ("temperature", 2.1), ("max_tokens", 0)],
)
def test_config_bounds(field: str, value: float) -> None:
    with pytest.raises(ValidationError):
        QwenConfig.model_validate({field: value})


def test_http_request_schema_auth_and_decision_privacy(opening: Observation) -> None:
    config = QwenConfig(
        endpoint=" http://localhost:11434/v1/ ",
        timeout_seconds=1.5,
        temperature=0.3,
        max_tokens=123,
        disable_thinking=True,
        api_key=API_KEY,
    )
    agent = QwenAgent(OpenAICompatibleClient(), config)
    payload = {"model": "returned-model", "choices": [{"message": {"content": FIRST}}]}
    with patch("urllib.request.urlopen", return_value=BytesIO(json.dumps(payload).encode())) as urlopen:
        assert agent.choose_action(opening) is opening.legal_actions[0]
    request = urlopen.call_args.args[0]
    urlopen.assert_called_once_with(request, timeout=1.5)
    assert request.full_url == "http://localhost:11434/v1/chat/completions"
    assert request.get_method() == "POST"
    assert request.get_header("Content-type") == "application/json"
    assert request.get_header("Authorization") == f"Bearer {API_KEY}"
    assert json.loads(request.data) == {
        "model": "qwen3.5:9b",
        "messages": format_observation_prompt(opening, number_legal_actions(opening)),
        "temperature": 0.3,
        "max_tokens": 123,
        "chat_template_kwargs": {"enable_thinking": False},
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "action_choice", "strict": True, "schema": ACTION_CHOICE_JSON_SCHEMA},
        },
    }
    assert ACTION_CHOICE_JSON_SCHEMA == {
        "type": "object",
        "properties": {"action_id": {"type": "integer"}},
        "required": ["action_id"],
        "additionalProperties": False,
    }
    record = agent.last_decision
    assert record and record.model == config.model
    assert API_KEY not in request.data.decode()
    assert API_KEY not in record.model_dump_json()
    assert API_KEY not in repr(config) + config.model_dump_json()


def test_http_minimal_request_and_latency() -> None:
    payload = {"model": "returned-model", "choices": [{"message": {"content": FIRST}}]}
    with (
        patch("urllib.request.urlopen", return_value=BytesIO(json.dumps(payload).encode())) as urlopen,
        patch("twmahjong.agents.clients.time.perf_counter", side_effect=[1.0, 1.25]),
    ):
        result = OpenAICompatibleClient().complete([], config=QwenConfig(use_json_schema=False))
    assert result == LLMResponse(model="returned-model", content=FIRST, latency_ms=250)
    request = urlopen.call_args.args[0]
    assert request.full_url == DEFAULT_QWEN_ENDPOINT
    assert request.get_header("Authorization") is None
    assert json.loads(request.data) == {
        "model": DEFAULT_QWEN_MODEL,
        "messages": [],
        "temperature": 0.0,
        "max_tokens": 64,
    }


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        (TimeoutError(), "timeout"),
        (URLError(TimeoutError()), "timeout"),
        (URLError("unreachable"), "connection_error"),
        (OSError(API_KEY), "connection_error"),
        (ValueError(f"Invalid header value: Bearer {API_KEY}"), "connection_error"),
    ],
)
def test_http_transport_errors(failure: Exception, reason: str) -> None:
    with patch("urllib.request.urlopen", side_effect=failure), pytest.raises(LLMError) as error:
        OpenAICompatibleClient().complete([], config=QwenConfig(api_key=API_KEY))
    assert error.value.reason == reason
    assert API_KEY not in str(error.value)


def test_http_status_includes_truncated_redacted_body() -> None:
    body = BytesIO(f"failed {API_KEY} {'x' * 1000} end".encode())
    failure = HTTPError(DEFAULT_QWEN_ENDPOINT, 503, "unavailable", {}, body)
    with patch("urllib.request.urlopen", side_effect=failure), pytest.raises(LLMError) as error:
        OpenAICompatibleClient().complete([], config=QwenConfig(api_key=API_KEY))
    assert error.value.reason == "http_error"
    message = str(error.value)
    assert "503" in message and "failed" in message
    assert API_KEY not in message and "end" not in message
    assert len(message) <= 520


@pytest.mark.parametrize(
    ("payload", "reason"),
    [
        (b"bad json", "invalid_provider_response"),
        (b"\xff", "invalid_provider_response"),
        (b"null", "invalid_provider_response"),
        (b"{}", "invalid_provider_response"),
        (b'{"choices":[]}', "invalid_provider_response"),
        (b'{"choices":[{}]}', "invalid_provider_response"),
        (b'{"choices":[{"message":null}]}', "invalid_provider_response"),
        (b'{"choices":[{"message":{"content":123}}]}', "invalid_provider_response"),
        (b'{"choices":[{"message":{}}]}', "empty_content"),
        (b'{"choices":[{"message":{"content":null}}]}', "empty_content"),
        (b'{"choices":[{"message":{"content":"   "}}]}', "empty_content"),
    ],
)
def test_http_invalid_responses(payload: bytes, reason: str) -> None:
    with patch("urllib.request.urlopen", return_value=BytesIO(payload)), pytest.raises(LLMError) as error:
        OpenAICompatibleClient().complete([], config=QwenConfig())
    assert error.value.reason == reason


@pytest.mark.parametrize("suffix", ["", "/v1/", "/v1/chat/completions/"])
def test_normalize_endpoint_preserves_query_and_fragment(suffix: str) -> None:
    query = "?deployment=local&path=a/b/#part/"
    assert normalize_chat_endpoint(f"http://127.0.0.1:11434{suffix}{query}") == DEFAULT_QWEN_ENDPOINT + query


@pytest.mark.parametrize(
    ("level", "minimum"),
    [
        (ThinkingLevel.OFF, 64),
        (ThinkingLevel.LOW, 512),
        (ThinkingLevel.MEDIUM, 1024),
        (ThinkingLevel.HIGH, 2048),
        (ThinkingLevel.BUDGET, 828),
    ],
)
def test_explicit_thinking_overrides_legacy_flag_and_reserves_tokens(level: ThinkingLevel, minimum: int) -> None:
    budget = 700 if level is ThinkingLevel.BUDGET else None
    config = QwenConfig(thinking=level, thinking_budget_tokens=budget, disable_thinking=True)
    assert effective_thinking_level(config) is level
    assert effective_max_tokens(config) == minimum
    assert effective_max_tokens(config.model_copy(update={"max_tokens": 4096})) == 4096
    payload = {"choices": [{"finish_reason": "stop", "message": {"content": FIRST}}], "usage": None}
    with patch("urllib.request.urlopen", return_value=BytesIO(json.dumps(payload).encode())) as urlopen:
        response = OpenAICompatibleClient().complete([], config=config)
    assert response.finish_reason == "stop"
    assert response.reasoning_tokens is None
    body = json.loads(urlopen.call_args.args[0].data)
    assert body["max_tokens"] == minimum
    assert body["chat_template_kwargs"] == {"enable_thinking": level is not ThinkingLevel.OFF}
    if level in (ThinkingLevel.OFF, ThinkingLevel.BUDGET):
        assert "reasoning_effort" not in body
    else:
        assert body["reasoning_effort"] == level.value


@pytest.mark.parametrize(
    ("level", "budget"),
    [
        (ThinkingLevel.BUDGET, None),
        (ThinkingLevel.BUDGET, 0),
        (None, 2),
        (ThinkingLevel.OFF, 2),
        (ThinkingLevel.LOW, 2),
    ],
)
def test_invalid_thinking_budget(level: ThinkingLevel | None, budget: int | None) -> None:
    with pytest.raises(ValidationError, match="thinking_budget_tokens"):
        QwenConfig(thinking=level, thinking_budget_tokens=budget)


@pytest.mark.parametrize(("content", "tokens", "reasoning"), [(None, 64, None), ("  ", None, "still thinking")])
def test_truncated_reasoning_reaches_fallback_record(
    opening: Observation, content: str | None, tokens: int | None, reasoning: str | None
) -> None:
    payload = {
        "choices": [{"finish_reason": "length", "message": {"content": content, "reasoning": reasoning}}],
        "usage": {"completion_tokens_details": {"reasoning_tokens": tokens}},
    }
    agent = QwenAgent(OpenAICompatibleClient(), QwenConfig(max_retries=0))
    with patch("urllib.request.urlopen", return_value=BytesIO(json.dumps(payload).encode())):
        assert agent.choose_action(opening) in opening.legal_actions
    record = agent.last_decision
    assert record and record.fallback_used and record.fallback_reason == "truncated_reasoning"
    assert record.finish_reason == "length" and record.reasoning_tokens == tokens
    assert "still thinking" not in record.model_dump_json()


def test_last_completion_metadata_survives_parse_failure_and_timeout(opening: Observation) -> None:
    client = Mock()
    client.complete.side_effect = [
        LLMResponse(content="invalid", finish_reason="stop", reasoning_tokens=122),
        LLMError("timeout", "late"),
    ]
    config = QwenConfig(
        api_key=API_KEY,
        model=f"model-{API_KEY}",
        skill_version=f"v-{API_KEY}",
        provider="litellm",
        thinking=ThinkingLevel.HIGH,
        max_retries=1,
    )
    agent = QwenAgent(client, config)
    agent.choose_action(opening)
    record = agent.last_decision
    assert record and record.fallback_reason == "timeout"
    assert record.provider == "litellm" and record.thinking == "high"
    assert record.finish_reason == "stop" and record.reasoning_tokens == 122
    assert record.model == "model-[REDACTED]" and record.skill_version == "v-[REDACTED]"
    assert API_KEY not in record.model_dump_json()


def test_client_factory_and_missing_optional_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "litellm", None)
    assert isinstance(make_llm_client(), OpenAICompatibleClient)
    with pytest.raises(ValueError):
        make_llm_client("unknown")
    client = make_llm_client("litellm")
    assert isinstance(client, LiteLLMClient)
    with pytest.raises(LLMError, match="litellm is not installed") as exc:
        client.complete([], config=QwenConfig(provider="litellm"))
    assert exc.value.reason == "missing_dependency"


@pytest.mark.parametrize("level", [ThinkingLevel.LOW, ThinkingLevel.MEDIUM, ThinkingLevel.HIGH, ThinkingLevel.BUDGET])
def test_litellm_request_and_response(monkeypatch: pytest.MonkeyPatch, level: ThinkingLevel) -> None:
    completion = Mock(
        return_value=SimpleNamespace(
            model="served-model",
            choices=[SimpleNamespace(message=SimpleNamespace(content=FIRST), finish_reason="stop")],
            usage=SimpleNamespace(completion_tokens_details={"reasoning_tokens": 42}),
        )
    )
    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(completion=completion))
    config = QwenConfig(
        provider="litellm",
        model="openai/local",
        api_key=API_KEY,
        thinking=level,
        thinking_budget_tokens=1024 if level is ThinkingLevel.BUDGET else None,
    )
    messages = [{"role": "user", "content": "choose"}]
    response = LiteLLMClient().complete(messages, config=config)
    args = completion.call_args.kwargs
    assert args["api_base"] == "http://127.0.0.1:11434/v1"
    assert args["model"] == config.model and args["messages"] == messages
    assert args["timeout"] == config.timeout_seconds and args["api_key"] == API_KEY
    assert args["max_tokens"] == effective_max_tokens(config) and args["temperature"] == config.temperature
    if level is ThinkingLevel.BUDGET:
        assert args["thinking"] == {"type": "enabled", "budget_tokens": 1024}
        assert "reasoning_effort" not in args
    else:
        assert args["reasoning_effort"] == level.value
        assert "thinking" not in args
    assert response.content == FIRST and response.model == "served-model" and response.latency_ms >= 0
    assert response.finish_reason == "stop" and response.reasoning_tokens == 42


def test_invalid_optional_metadata_does_not_discard_valid_content() -> None:
    payload = {
        "choices": [{"finish_reason": {}, "message": {"content": FIRST}}],
        "usage": {"completion_tokens_details": {"reasoning_tokens": True}},
    }
    with patch("urllib.request.urlopen", return_value=BytesIO(json.dumps(payload).encode())):
        response = OpenAICompatibleClient().complete([], config=QwenConfig())
    assert response.content == FIRST
    assert response.finish_reason is None and response.reasoning_tokens is None


def test_litellm_provider_failure_keeps_credentials_out_of_fallback(
    opening: Observation, monkeypatch: pytest.MonkeyPatch
) -> None:
    completion = Mock(side_effect=RuntimeError(f"Authorization failed for {API_KEY}"))
    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(completion=completion))
    config = QwenConfig(provider="litellm", disable_thinking=True, api_key=API_KEY, max_retries=0)
    agent = QwenAgent(make_llm_client(config.provider), config)
    assert agent.choose_action(opening) in opening.legal_actions
    record = agent.last_decision
    assert record and record.thinking == "off" and record.fallback_reason == "provider_error"
    assert API_KEY not in record.model_dump_json()
    assert completion.call_args.kwargs["extra_body"] == {"chat_template_kwargs": {"enable_thinking": False}}
