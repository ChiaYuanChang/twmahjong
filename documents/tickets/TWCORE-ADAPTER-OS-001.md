# TWCORE-ADAPTER-OS-001: Optional OpenSpiel Adapter

## Goal
Map the stable imperfect-information game into OpenSpiel Game/State contracts without rule duplication.

## Source Contracts
- `../specs/project-scope.md`: SCOPE-001, SCOPE-002.
- `../specs/observation.md`: OBS-007.
- `../specs/acceptance-strategy.md`: TEST-007.

## Prerequisite State
Core current-actor/chance semantics, observations, legal actions, and returns are stable and M6 passes.

## Scope
Included:
- Game/State wrapper, player/chance nodes, action encoding, information/observation state, returns,
  optional dependency, parity tests.

Excluded:
- Search algorithms, bots, or reimplemented Mahjong rules.

## Boundaries
Owns:
- `adapters/openspiel/` and optional packaging metadata.

Does Not Own:
- Core game state or winning/scoring semantics.

## Implementation Notes
Encode deterministic seeded chance behavior and reaction decision structure according to the
targeted OpenSpiel API. Observation/information state must derive only from semantic observations.

## Definition of Done
- OpenSpiel conformance checks pass.
- Legal actions, state transitions, terminal status, and returns match direct core execution.
- Hidden information does not leak through information state.

## How to Eval
- Run API/conformance checks plus fixed-seed action-sequence parity and privacy tests.

## Acceptance Checklist
- [x] Optional import boundary works.
- [x] Chance/player nodes match core decisions.
- [x] Actions/results/privacy match core semantics.
- [x] Conformance and parity tests pass.
- [x] Specs/features remain synchronized; user docs remain deferred until post-development work.

## Forbidden Side Effects
- Do not add OpenSpiel to core dependencies.
- Do not duplicate transition or scoring logic.
- Do not expose GameState as information state.

## Test Plan
- Unit tests: node/action/observation mapping.
- Integration/workflow tests: OpenSpiel API and full-game parity.
- Manual smoke checks: traverse one fixed game tree path.

## Persistent Doc Updates
None in this phase; adapter docs are post-development.

## Handoff Notes
OpenSpiel research tools can consume the canonical environment through a parity-tested wrapper.

## Implementation verification (2026-12-21)

- Implemented `TWMahjongOpenSpielGame`, `TWMahjongOpenSpielState`, `TWMahjongOpenSpielObserver`, and `load_game` in `src/twmahjong/adapters/openspiel/game.py`, registered as `python_twmahjong`.
- Verified root chance/player node semantics, clone isolation, illegal-action atomicity, observation/information-state privacy, and full-game core parity (seeds 0 and 42) in `tests/adapters/test_openspiel.py`.
