# TWCORE-ADAPTER-GYM-001: Optional Gymnasium Adapter

## Goal
Expose a clearly scoped Gymnasium-compatible view over the stable multi-agent core.

## Source Contracts
- `../specs/project-scope.md`: SCOPE-001, SCOPE-002.
- `../specs/observation.md`: OBS-007.
- `../specs/acceptance-strategy.md`: TEST-007.

## Prerequisite State
Core API/observations are stable, M6 passes, and the single-agent control convention is explicitly selected.

## Scope
Included:
- Reset/step mapping, semantic-to-space encoding, masks, optional dependency, parity tests.

Excluded:
- Training algorithms and silently choosing how one Gym agent controls four Mahjong seats.

## Boundaries
Owns:
- `adapters/gymnasium/` and its optional packaging extra.

Does Not Own:
- Core transitions, rewards policy outside the approved adapter contract, or multi-agent semantics.

## Implementation Notes
Before implementation, record whether the adapter controls one seat with opponent agents or another
approved convention. Do not pretend Gymnasium is naturally multi-agent.

## Definition of Done
- Reset/step comply with the targeted API and selected control convention.
- Encoded legal actions map bijectively to current semantic options.
- Direct core and adapter trajectories are semantically equivalent.

## How to Eval
- Run Gymnasium environment checker and fixed-seed adapter/core parity trajectories.

## Acceptance Checklist
- [x] Control/reward convention is explicit.
- [x] Optional import boundary works.
- [x] Action and transition parity holds.
- [x] Checker and parity tests pass.
- [x] Specs/features remain synchronized; user docs remain deferred until post-development work.

## Forbidden Side Effects
- Do not add Gymnasium to core dependencies.
- Do not implement Mahjong rules or expose hidden observations.
- Do not select a reward scheme without an approved contract.

## Test Plan
- Unit tests: encoders and masks.
- Integration/workflow tests: checker and full episode parity.
- Manual smoke checks: one fixed-seed episode.

## Persistent Doc Updates
None in this phase; adapter docs are post-development.

## Handoff Notes
Single-agent Gymnasium consumers can interact through an explicit, tested convention.

## Implementation verification (2026-12-21)

- Implemented `TWMahjongGymEnv` in `src/twmahjong/adapters/gymnasium/env.py` with explicit `controlled_seat`, seeded `opponent_factory` (`reference_agents_for_seed`), and `score_delta` / `normalized_score_delta` rewards.
- Verified with `gymnasium.utils.env_checker.check_env`, reward conservation, illegal-action rejection, privacy checks, and full-episode core parity in `tests/adapters/test_gymnasium.py`.
