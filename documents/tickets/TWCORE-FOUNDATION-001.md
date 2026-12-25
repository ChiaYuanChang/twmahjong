# TWCORE-FOUNDATION-001: Installable Library Skeleton

## Goal
Provide an honest, typed Python package that can be imported as `twmahjong` before game logic exists.

## Source Contracts
- `../specs/project-scope.md`: SCOPE-001..005.
- `../specs/architecture.md`: ARCH-001..008.
- `../specs/public-api.md`: API-001, API-002, API-010.

## Prerequisite State
The initialized repository contains `../../pyproject.toml` and the project background.

## Scope
Included:
- `../../src` package layout, public exports, typed module boundaries, placeholder canonical ruleset.
- Explicit `FeatureNotImplementedError` for declared but unimplemented behavior.
- Import smoke tests and development tooling configuration.

Excluded:
- Any Mahjong transition, legality, scoring, replay, or adapter behavior.

## Boundaries
Owns:
- `../../pyproject.toml`, `../../src/twmahjong`, and package smoke tests.

Does Not Own:
- Canonical rule decisions or executable game logic.

## Implementation Notes
Use immutable dataclass contracts and Protocol boundaries. Keep optional frameworks out of core
dependencies and expose only `Game`, `TW16MM2025`, and `__version__` at package top level.

## Definition of Done
- `import twmahjong` succeeds.
- Public facade and ruleset identity can be instantiated.
- Unimplemented game methods fail with a ticket-linked typed error.
- Lint, tests, and package build pass.

## How to Eval
- `uv run pytest tests/test_public_api.py`
- `uv run python -c 'import twmahjong; print(twmahjong.__version__)'`
- `uv build`

## Acceptance Checklist
- [x] Observable package/import behavior is implemented.
- [x] No fake game state or transition behavior is returned.
- [x] Public interfaces are typed and exported.
- [x] Smoke tests cover import and explicit unimplemented failure.
- [x] Specs/features/tickets are linked; user docs remain deferred.

## Forbidden Side Effects
- Do not implement Mahjong rules.
- Do not add RL or optional adapter dependencies.
- Do not claim the canonical ruleset content is complete.

## Test Plan
- Unit tests: package exports and ruleset identity.
- Integration/workflow tests: build/install smoke.
- Manual smoke checks: import from a clean environment.

## Persistent Doc Updates
None. End-user and maintainer docs are deferred; implementation specs are maintained separately.

## Handoff Notes
Later tickets can rely on the package boundaries and explicit placeholder methods already existing.
