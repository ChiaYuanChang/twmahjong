"""Numbered-action LLM agent. Existing Qwen names remain importable."""

import time
from typing import Any

from pydantic import field_validator

from twmahjong.agents.base import Agent
from twmahjong.agents.clients import LLMClient, LLMConfig, LLMError, effective_thinking_level, redact_secret
from twmahjong.agents.goal import resolve_agent_goal
from twmahjong.agents.harness import (
    ActionParseError,
    DirectHarness,
    NumberedAction,
    PromptHarness,
    number_legal_actions,
    parse_action_id,
)
from twmahjong.agents.public_view import build_public_view, build_tile_lookup, public_view_to_dict
from twmahjong.agents.reference import ReferenceAgent
from twmahjong.arena import DecisionDiagnostics
from twmahjong.core.action import (
    SemanticAction,
)
from twmahjong.core.model import DomainModel
from twmahjong.core.phase import Phase
from twmahjong.core.seat import Seat
from twmahjong.core.tile import TileCatalog
from twmahjong.observation.semantic import Observation


class LLMDecisionRecord(DomainModel):
    seat: Seat
    round_index: int
    phase: Phase
    model: str
    skill_version: str
    visible_info: dict[str, Any]
    candidate_actions: tuple[NumberedAction, ...]
    chosen_action_id: int
    chosen_action: SemanticAction
    latency_ms: float
    attempts: int
    fallback_used: bool
    fallback_reason: str | None = None
    raw_response: str | None = None
    error: str | None = None
    provider: str = "openai_compatible"
    thinking: str = "default"
    goal_mode: str = "balanced"
    goal_posture: str | None = None
    finish_reason: str | None = None
    reasoning_tokens: int | None = None

    @field_validator("raw_response", "error")
    @classmethod
    def truncate_diagnostic(cls, value: str | None) -> str | None:
        return value[:500] if value is not None else None


class LLMAgent:
    """Select a numbered legal action, falling back to a local agent after bounded retries."""

    def __init__(
        self,
        client: LLMClient,
        config: LLMConfig,
        fallback_agent: Agent | None = None,
        fallback_seed: int = 0,
        tile_catalog: TileCatalog | None = None,
        *,
        harness: PromptHarness | None = None,
    ) -> None:
        self._client = client
        self._harness = harness if harness is not None else DirectHarness(config.system_prompt, config.skill_text)
        self._config = config
        self._fallback = fallback_agent if fallback_agent is not None else ReferenceAgent(fallback_seed)
        self._tile_catalog = tile_catalog
        self._last_decision: LLMDecisionRecord | None = None

    @property
    def last_decision(self) -> LLMDecisionRecord | None:
        return self._last_decision

    @property
    def decision_diagnostics(self) -> DecisionDiagnostics | None:
        if self._last_decision is None:
            return None
        return DecisionDiagnostics(**self._last_decision.model_dump(include=set(DecisionDiagnostics.model_fields)))

    def choose_action(self, observation: Observation) -> SemanticAction:
        self._last_decision = None
        lookup = build_tile_lookup(self._tile_catalog, observation)
        options = number_legal_actions(observation, lookup)
        if not options:
            raise ValueError("LLM agent requires at least one legal action")
        config = self._config
        view = build_public_view(observation, lookup)
        goal = resolve_agent_goal(view, config.goal_mode)
        info = public_view_to_dict(view)
        messages = self._harness.messages(view, options, goal)
        if config.api_key:
            for message in messages:
                message["content"] = redact_secret(message["content"], config.api_key)

        start = time.perf_counter()
        max_attempts = 1 + config.max_retries
        finish_reason = reasoning_tokens = None
        for attempt in range(1, max_attempts + 1):
            raw = None
            try:
                response = self._client.complete(messages, config=config)
                finish_reason, reasoning_tokens = response.finish_reason, response.reasoning_tokens
                raw = response.content
                action_id = parse_action_id(raw, len(options))
            except (LLMError, ActionParseError) as exc:
                if isinstance(exc, LLMError) and (exc.finish_reason is not None or exc.reasoning_tokens is not None):
                    finish_reason, reasoning_tokens = exc.finish_reason, exc.reasoning_tokens
                if attempt < max_attempts:
                    continue
                reason = redact_secret(exc.reason, config.api_key)
                error = redact_secret(str(exc), config.api_key)
                action = self._fallback.choose_action(observation)
                action_id = next((option.action_id for option in options if option.action == action), None)
                if action_id is None:
                    raise RuntimeError("Fallback agent returned an illegal action") from None
            else:
                action = options[action_id].action
                reason = error = None
            break

        elapsed_ms = (time.perf_counter() - start) * 1000
        self._last_decision = LLMDecisionRecord(
            seat=observation.player,
            round_index=observation.round_index,
            phase=observation.phase,
            model=redact_secret(config.model, config.api_key),
            skill_version=redact_secret(config.skill_version, config.api_key),
            provider=config.provider,
            thinking=effective_thinking_level(config) or "default",
            goal_mode=goal.mode.value,
            goal_posture=goal.posture.value,
            finish_reason=redact_secret(finish_reason, config.api_key) if finish_reason is not None else None,
            reasoning_tokens=reasoning_tokens,
            visible_info=info,
            candidate_actions=options,
            chosen_action_id=action_id,
            chosen_action=action,
            latency_ms=elapsed_ms,
            attempts=attempt,
            fallback_used=reason is not None,
            fallback_reason=reason,
            raw_response=redact_secret(raw, config.api_key) if raw is not None else None,
            error=error,
        )
        return action
