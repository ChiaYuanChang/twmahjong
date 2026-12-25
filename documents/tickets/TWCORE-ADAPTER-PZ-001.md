# TWCORE-ADAPTER-PZ-001: Optional PettingZoo AEC Adapter

## Goal
Expose the stable core through a PettingZoo AEC-compatible optional adapter without duplicating rules.

## Source Contracts
- `../specs/project-scope.md`: SCOPE-001, SCOPE-002.
- `../specs/observation.md`: OBS-007.
- `../specs/acceptance-strategy.md`: TEST-007.

## Prerequisite State
Core decision windows, observations, legal actions, and terminal results are stable and M6 passes.

## Scope
Included:
- AEC turn/reaction mapping, optional dependency extra, action masks derived from core actions, parity tests.

Excluded:
- RL algorithms or altered Mahjong semantics.

## Boundaries
Owns:
- `adapters/pettingzoo/` and optional packaging metadata.

Does Not Own:
- Core transitions or semantic observation fields.

## Implementation Notes
Translate framework calls to semantic actions and surface framework-required spaces separately. Any
adapter limitation is explicit and tested.

## Definition of Done
- Adapter lifecycle conforms to targeted AEC API version.
- Every adapter action maps to one current core legal action.
- Core-only installation/import remains unchanged.

## How to Eval
- Run PettingZoo API tests plus parity trajectories comparing adapter and direct core state/results.

## Acceptance Checklist
- [x] Optional import boundary works.
- [x] AEC actor cycle matches core decision context.
- [x] Legal-action parity holds.
- [x] API and parity tests pass.
- [x] Specs/features remain synchronized; user docs remain deferred until post-development work.

## Forbidden Side Effects
- Do not add PettingZoo to core dependencies.
- Do not duplicate legality/scoring.
- Do not inspect hidden full state for agent observations.

## Test Plan
- Unit tests: action/observation conversion.
- Integration/workflow tests: AEC API suite and full-game parity.
- Manual smoke checks: one four-agent episode.

## Persistent Doc Updates
None in this phase; adapter docs are post-development.

## Handoff Notes
RL consumers can use PettingZoo while the core remains authoritative.

## Implementation verification (2026-12-21)

- Implemented `TWMahjongAECEnv`, `env`, and `raw_env` in `src/twmahjong/adapters/pettingzoo/env.py` using shared bijective `_encoding.py` without importing optional dependencies into core.
- Verified with `pettingzoo.test.api_test`, illegal-action rejection, privacy checks, and full-game state/event/reward parity in `tests/adapters/test_pettingzoo.py`.
