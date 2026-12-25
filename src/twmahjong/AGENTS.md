# Repository Guidelines

`twmahjong` is a deterministic Python library for Taiwanese 16-tile Mahjong. All paths and commands below are relative to the repository root. From this directory, run `cd ../..` first.

## Project Structure

- `src/twmahjong/core/` contains domain models, the `Game` facade, and state transitions. Keep transitions pure. Only `Game` commits state and events.
- `src/twmahjong/rulesets/tw16_mm_2025/` defines legal actions, reaction priority, scoring, and settlement. Access these policies through the `Ruleset` protocol in core code.
- `tests/core/` and `tests/rulesets/` cover engine and rule behavior. `tests/test_public_api.py` checks package exports.
- Start with `documents/specs/README.md` and the relevant `documents/tickets/TWCORE-*.md` ticket. Update affected specifications and Gherkin scenarios in `documents/features/` alongside behavior changes.

## Development Commands

Use Python 3.13 and `uv`.

- `uv sync` installs runtime and development dependencies.
- `uv run pytest` runs the full suite. Use `uv run pytest tests/rulesets/test_scoring.py` for scoring changes.
- `uv run ruff check .` checks lint rules and import ordering.
- `uv run ruff format --check .` checks formatting. Omit `--check` to apply fixes.
- `uv build` creates a wheel and source distribution in `dist/`.

To start a reproducible game, open `uv run python` and enter the following code.

```python
from twmahjong import TW16MM2025, Game

game = Game.create(TW16MM2025(), seed=42)
game.start()
print(game.current_actor())
```

## Coding Style

Follow `ruff.toml` with four-space indentation, double quotes, and a 120-character line limit. Use `snake_case` for modules and functions, `PascalCase` for classes, and type annotations for function signatures. Derive immutable Pydantic contracts from `DomainModel`. Use the game's seeded `WallRNG` for randomness.

## Testing Guidelines

Use unique `test_*.py` filenames and descriptive `test_*` functions. Give each requirement a named automated check. Document manual evaluation when automation is impossible.

Identify the ruleset and version in rule tests. For illegal actions, assert that both state and events remain unchanged. For determinism, compare state and events across fresh games with identical seeds and actions.

## Commits and Pull Requests

Follow the common imperative style, such as `fix(scoring): handle flower replacements`. Other prefixes include `feat:`, `refactor:`, and `docs:`. In pull requests, link the relevant ticket, describe the behavior change, and list verification commands and results.
