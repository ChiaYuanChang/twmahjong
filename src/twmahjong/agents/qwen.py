"""Compatibility imports for the original Qwen-specific API."""

from twmahjong.agents.clients import (
    ACTION_CHOICE_JSON_SCHEMA as ACTION_CHOICE_JSON_SCHEMA,
    DEFAULT_QWEN_ENDPOINT as DEFAULT_QWEN_ENDPOINT,
    DEFAULT_QWEN_MODEL as DEFAULT_QWEN_MODEL,
    LiteLLMClient as LiteLLMClient,
    LLMClient as LLMClient,
    LLMConfig,
    LLMError as LLMError,
    LLMResponse as LLMResponse,
    OpenAICompatibleClient as OpenAICompatibleClient,
    ThinkingLevel as ThinkingLevel,
    effective_max_tokens as effective_max_tokens,
    effective_thinking_level as effective_thinking_level,
    make_llm_client as make_llm_client,
    normalize_chat_endpoint as normalize_chat_endpoint,
)
from twmahjong.agents.harness import (
    DEFAULT_SYSTEM_PROMPT as DEFAULT_SYSTEM_PROMPT,
    ActionParseError as ActionParseError,
    DirectHarness as DirectHarness,
    NumberedAction as NumberedAction,
    PromptHarness as PromptHarness,
    build_visible_info as build_visible_info,
    format_action_description as format_action_description,
    format_observation_prompt as format_observation_prompt,
    number_legal_actions as number_legal_actions,
    parse_action_id as parse_action_id,
)
from twmahjong.agents.llm import LLMAgent, LLMDecisionRecord
from twmahjong.agents.public_view import build_tile_lookup as build_tile_lookup

QwenAgent = LLMAgent
QwenConfig = LLMConfig
QwenDecisionRecord = LLMDecisionRecord
