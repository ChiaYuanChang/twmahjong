"""Chat provider transports and configuration. No game state or decision loop."""

import json
import time
import urllib.request
from collections.abc import Mapping
from enum import StrEnum
from http.client import HTTPException
from typing import Any, Literal, Protocol, Self
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit

from pydantic import Field, model_validator

from twmahjong.agents.goal import GoalMode
from twmahjong.agents.harness import DEFAULT_SYSTEM_PROMPT
from twmahjong.core.model import DomainModel

DEFAULT_QWEN_MODEL = "qwen3.5:9b"
DEFAULT_QWEN_ENDPOINT = "http://127.0.0.1:11434/v1/chat/completions"

ACTION_CHOICE_JSON_SCHEMA = {
    "type": "object",
    "properties": {"action_id": {"type": "integer"}},
    "required": ["action_id"],
    "additionalProperties": False,
}


class LLMError(Exception):
    """A transport or provider failure with a stable retry reason."""

    def __init__(
        self, reason: str, message: str, *, finish_reason: str | None = None, reasoning_tokens: int | None = None
    ) -> None:
        self.finish_reason = finish_reason
        self.reasoning_tokens = reasoning_tokens
        super().__init__(message)
        self.reason = reason


class ThinkingLevel(StrEnum):
    OFF = "off"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    BUDGET = "budget"


class LLMSettings(DomainModel):
    """Non-secret settings shared by a seat specification and its runtime configuration."""

    provider: Literal["openai_compatible", "litellm"] = "openai_compatible"
    model: str = DEFAULT_QWEN_MODEL
    endpoint: str = DEFAULT_QWEN_ENDPOINT
    timeout_seconds: float = Field(default=30.0, gt=0.0)
    max_retries: int = Field(default=2, ge=0)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    max_tokens: int = Field(default=64, gt=0)
    disable_thinking: bool = False
    thinking: ThinkingLevel | None = None
    thinking_budget_tokens: int | None = Field(default=None, gt=0)
    use_json_schema: bool = True
    skill_version: str = "none"
    goal_mode: GoalMode = GoalMode.BALANCED

    @property
    def resolved_thinking(self) -> ThinkingLevel | None:
        if self.thinking is not None:
            return self.thinking
        return ThinkingLevel.OFF if self.disable_thinking else None

    @model_validator(mode="after")
    def validate_budget(self) -> Self:
        if self.thinking is ThinkingLevel.BUDGET:
            if self.thinking_budget_tokens is None:
                raise ValueError("thinking_budget_tokens is required for budget thinking")
        elif self.thinking_budget_tokens is not None:
            raise ValueError("thinking_budget_tokens is only supported for budget thinking")
        return self


class LLMConfig(LLMSettings):
    api_key: str | None = Field(default=None, repr=False, exclude=True)
    skill_text: str | None = None
    system_prompt: str = DEFAULT_SYSTEM_PROMPT


def effective_thinking_level(config: LLMConfig) -> ThinkingLevel | None:
    return config.resolved_thinking


_EFFORT_MIN_TOKENS = {ThinkingLevel.LOW: 512, ThinkingLevel.MEDIUM: 1024, ThinkingLevel.HIGH: 2048}


def effective_max_tokens(config: LLMConfig) -> int:
    level = effective_thinking_level(config)
    if level is None or level is ThinkingLevel.OFF:
        return config.max_tokens
    if level is ThinkingLevel.BUDGET:
        assert config.thinking_budget_tokens is not None
        return max(config.max_tokens, config.thinking_budget_tokens + 128)
    return max(config.max_tokens, _EFFORT_MIN_TOKENS[level])


class LLMResponse(DomainModel):
    content: str
    model: str | None = None
    latency_ms: float = 0.0
    finish_reason: str | None = None
    reasoning_tokens: int | None = None


class LLMClient(Protocol):
    def complete(self, messages: list[dict[str, str]], *, config: LLMConfig) -> LLMResponse: ...


def normalize_chat_endpoint(endpoint: str) -> str:
    parts = urlsplit(endpoint.strip())
    path = parts.path.rstrip("/")
    if not parts.netloc and not path:
        raise ValueError("A nonempty chat endpoint is required")
    if not path.endswith("/v1/chat/completions"):
        path += "/chat/completions" if path.endswith("/v1") else "/v1/chat/completions"
    return urlunsplit(parts._replace(path=path))


def redact_secret(text: str, api_key: str | None) -> str:
    return text.replace(api_key, "[REDACTED]") if api_key else text


def _http_error(exc: HTTPError, api_key: str | None) -> LLMError:
    # Read enough past the diagnostic limit to redact a key spanning the cutoff.
    try:
        with exc:
            body = exc.read(500 + len((api_key or "").encode())).decode(errors="replace")
    except (OSError, HTTPException, ValueError):
        body = ""
    return LLMError("http_error", f"HTTP {exc.code}: {redact_secret(body, api_key)[:500]}")


def _completion_options(messages: list[dict[str, str]], config: LLMConfig) -> dict[str, Any]:
    options: dict[str, Any] = {
        "model": config.model,
        "messages": messages,
        "temperature": config.temperature,
        "max_tokens": effective_max_tokens(config),
    }
    level = effective_thinking_level(config)
    if level is not None and level in _EFFORT_MIN_TOKENS:
        options["reasoning_effort"] = level.value
    if config.use_json_schema:
        options["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "action_choice", "strict": True, "schema": ACTION_CHOICE_JSON_SCHEMA},
        }
    return options


def _field(obj: Any, name: str) -> Any:
    # LiteLLM may expose completion fields as attributes instead of mapping keys.
    return obj.get(name) if isinstance(obj, Mapping) else getattr(obj, name, None)


def _parse_completion(data: Any, start: float) -> LLMResponse:
    choices = _field(data, "choices")
    if not isinstance(choices, (list, tuple)) or not choices:
        raise LLMError("invalid_provider_response", "Invalid chat completion choices")
    choice = choices[0]
    message = _field(choice, "message")
    if not isinstance(message, Mapping) and not hasattr(message, "content"):
        raise LLMError("invalid_provider_response", "Invalid chat completion message")
    model = _field(data, "model")
    content = _field(message, "content")
    if any(value is not None and not isinstance(value, str) for value in (model, content)):
        raise LLMError("invalid_provider_response", "Invalid chat completion response")

    finish_reason = _field(choice, "finish_reason")
    if not isinstance(finish_reason, str):
        finish_reason = None
    details = _field(_field(data, "usage"), "completion_tokens_details")
    reasoning_tokens = _field(details, "reasoning_tokens")
    if type(reasoning_tokens) is not int or reasoning_tokens < 0:
        reasoning_tokens = None
    if not content or not content.strip():
        if finish_reason == "length" and (reasoning_tokens or _field(message, "reasoning")):
            raise LLMError(
                "truncated_reasoning",
                "Token limit reached before reasoning produced an answer",
                finish_reason=finish_reason,
                reasoning_tokens=reasoning_tokens,
            )
        raise LLMError(
            "empty_content",
            "Chat completion has no content",
            finish_reason=finish_reason,
            reasoning_tokens=reasoning_tokens,
        )
    return LLMResponse(
        content=content,
        model=model,
        latency_ms=(time.perf_counter() - start) * 1000,
        finish_reason=finish_reason,
        reasoning_tokens=reasoning_tokens,
    )


class OpenAICompatibleClient:
    """Send one chat request. The agent owns the retry budget."""

    def complete(self, messages: list[dict[str, str]], *, config: LLMConfig) -> LLMResponse:
        body = _completion_options(messages, config)
        level = effective_thinking_level(config)
        if level is not None:
            body["chat_template_kwargs"] = {"enable_thinking": level is not ThinkingLevel.OFF}
        headers = {"Content-Type": "application/json"}
        if config.api_key:
            headers["Authorization"] = f"Bearer {config.api_key}"
        request = urllib.request.Request(
            normalize_chat_endpoint(config.endpoint), data=json.dumps(body).encode(), headers=headers, method="POST"
        )
        start = time.perf_counter()
        try:
            with urllib.request.urlopen(request, timeout=config.timeout_seconds) as response:
                raw = response.read()
        except HTTPError as exc:
            raise _http_error(exc, config.api_key) from None
        except TimeoutError:
            # socket.timeout is an alias for TimeoutError in Python 3.13.
            raise LLMError("timeout", "Chat request timed out") from None
        except URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise LLMError("timeout", "Chat request timed out") from None
            raise LLMError("connection_error", "Could not reach chat endpoint") from None
        except (OSError, HTTPException, ValueError):
            # urllib can include the entire Authorization header in a validation error.
            raise LLMError("connection_error", "Chat connection failed") from None

        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            raise LLMError("invalid_provider_response", "Invalid chat completion response") from None
        return _parse_completion(data, start)


class LiteLLMClient:
    """Load the optional SDK only for requests using this provider."""

    def complete(self, messages: list[dict[str, str]], *, config: LLMConfig) -> LLMResponse:
        try:
            import litellm
        except ImportError:
            raise LLMError(
                "missing_dependency", "litellm is not installed; install litellm or use provider='openai_compatible'"
            ) from None

        options = _completion_options(messages, config)
        level = effective_thinking_level(config)
        if level is ThinkingLevel.BUDGET:
            options["thinking"] = {"type": "enabled", "budget_tokens": config.thinking_budget_tokens}
        elif level is ThinkingLevel.OFF:
            options["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}

        parts = urlsplit(config.endpoint.strip())
        base = urlunsplit(parts._replace(path=parts.path.rstrip("/").removesuffix("/chat/completions")))
        start = time.perf_counter()
        try:
            data = litellm.completion(
                **options, timeout=config.timeout_seconds, api_base=base, api_key=config.api_key, num_retries=0
            )
        except TimeoutError:
            raise LLMError("timeout", "Chat request timed out") from None
        except Exception as exc:
            # Provider exceptions may contain credentials or the original request.
            raise LLMError("provider_error", f"LiteLLM request failed ({type(exc).__name__})") from None
        return _parse_completion(data, start)


def make_llm_client(provider: str = "openai_compatible") -> LLMClient:
    if provider == "openai_compatible":
        return OpenAICompatibleClient()
    if provider == "litellm":
        return LiteLLMClient()
    raise ValueError(f"Unknown LLM provider: {provider}")
