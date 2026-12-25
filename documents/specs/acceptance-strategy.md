# Acceptance Strategy

## Test layers

1. **Contract/import tests** — package installation, public exports, and version identities.
2. **Unit tests** — tiles, hands, melds, validators, patterns, scoring, serialization.
3. **Rule scenarios** — executable Given/When/Then behavior under the canonical ruleset.
4. **Property/invariant tests** — generated states and action trajectories.
5. **Replay tests** — original transition stream versus reconstruction.
6. **Simulation tests** — complete deterministic games with reference agents.

## Requirements

- **TEST-001:** Each implemented requirement MUST have a named automated check or explicit manual
  evaluation where automation is impossible.
- **TEST-002:** Rule behavior tests MUST identify the ruleset ID/version.
- **TEST-003:** Illegal-action tests MUST compare pre/post state and event streams.
- **TEST-004:** Determinism tests MUST run fresh engine instances with identical seeds/actions.
- **TEST-005:** Scenario fixtures MUST use physical tile IDs where tile conservation matters.
- **TEST-006:** Large simulation gates MUST record seed range, engine/ruleset versions, completed
  count, invariant failures, and deadlocks.
- **TEST-007:** Optional adapter tests MUST verify parity with core legal actions and transitions.

## Standard commands

```bash
uv sync
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv build
```

Tickets may add narrower commands. Passing scaffold smoke tests does not imply any game logic is
implemented.
