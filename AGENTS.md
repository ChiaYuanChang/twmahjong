# Repository Guidelines

`twmahjong` is a deterministic Python library for Taiwanese 16-tile Mahjong. Start with [the specification index](documents/specs/README.md) and the relevant `documents/tickets/TWCORE-*.md` ticket. Check its scope, acceptance criteria, and forbidden side effects before editing.

## Project Structure

- `src/twmahjong/core/` contains domain models, the `Game` facade, and state transitions. Keep transitions pure. Only `Game` commits state and events.
- `src/twmahjong/rulesets/tw16_mm_2025/` defines legal actions, reaction priority, scoring, and settlement. Core code accesses these policies through the `Ruleset` protocol.
- `tests/core/` and `tests/rulesets/` cover engine and rule behavior. `tests/test_public_api.py` checks package exports.

## Development Commands

Use Python 3.13 and run these commands from the repository root.

| Command | Purpose |
| --- | --- |
| `uv sync` | Install runtime and development dependencies. |
| `uv run pytest` | Run the full test suite. |
| `uv run pytest tests/rulesets/test_scoring.py` | Run scoring tests only. |
| `uv run ruff check .` | Check lint rules and import order. |
| `uv run ruff format --check .` | Verify formatting. Omit `--check` to apply it. |
| `uv build` | Build the wheel and source distribution in `dist/`. |

To inspect the first decision locally, start `uv run python` and enter the following.

```python
from twmahjong import Taiwanese16, Game

game = Game.create(Taiwanese16(), seed=42)
game.start()
print(game.current_actor())
```

## Coding Style & Naming

Follow `ruff.toml` with four-space indentation, double quotes, and a 120-character line limit. Use `snake_case` for modules and functions, `PascalCase` for classes, and type annotations on function signatures. Derive immutable Pydantic contracts from `DomainModel`. Use the game's seeded `WallRNG` for randomness.

## Testing Guidelines

Give pytest modules unique `test_*.py` filenames and functions descriptive `test_*` names. Cover each requirement with a named automated check. Document manual evaluation when automation is impossible.

Identify the ruleset ID and version in rule tests. For illegal actions, verify that state and events remain unchanged. For determinism, compare both across fresh games with identical seeds and actions.

## Commits & Pull Requests

Use short imperative subjects with a prefix such as `feat:`, `fix:`, `refactor:`, or `docs:`. For example, `fix: report nested event payload errors under payload`.

Link the relevant ticket, summarize the behavior change, and list verification commands and results. Update affected specifications and Gherkin scenarios in `documents/features/` alongside the implementation.
