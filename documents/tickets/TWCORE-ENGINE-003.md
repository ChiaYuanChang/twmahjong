# TWCORE-ENGINE-003: Start, Reset, Draw, Discard, and Apply

## Goal
Make the `Game` facade execute the minimal deterministic turn loop through one atomic apply boundary.

## Source Contracts
- `../specs/public-api.md`: API-003, API-004, API-006.
- `../specs/state-machine.md`: STATE-001..005.
- `../features/game_lifecycle.feature`: draw/discard scenario.

## Prerequisite State
Domain contracts, deterministic initialization, and canonical minimal-turn decisions are complete.

## Scope
Included:
- Game-owned current state, start/reset, automatic normal draw, discard, phase changes, turn order,
  current actor/player, atomic transition/events.

Excluded:
- Reactions beyond opening a window, calls, win, scoring, and match progression.

## Boundaries
Owns:
- `core/game.py` minimal lifecycle and transition executor.

Does Not Own:
- Ruleset-specific complete legal-action generation.

## Implementation Notes
Validate against the authoritative generator boundary even if its initial implementation only
covers minimal-turn actions. On failure preserve object state and event sequence exactly.

## Definition of Done
- Public start/reset/current actor/apply methods no longer raise scaffold errors for minimal flow.
- Same seed/actions produce equivalent states/events.
- Invalid/out-of-window discards are atomic failures.

## How to Eval
- Drive an approved initial state through repeated draw/discard turns and compare expected phases,
  actors, physical locations, and event order.

## Acceptance Checklist
- [x] Start/reset are reproducible.
- [x] Draw/discard phases and actor ownership are explicit.
- [x] Apply is validate-then-atomic.
- [x] Workflow and invalid-action tests pass.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not skip the reaction phase even when no advanced reactions are implemented.
- Do not accept raw RL IDs.
- Do not mutate state on failed actions.

## Test Plan
- Unit tests: transition functions and actor calculation.
- Integration/workflow tests: Game facade minimal loop and same-seed replay.
- Manual smoke checks: log one seat rotation.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
Terminal and full legal-action tickets can rely on a working facade and atomic executor.

## Implementation and Verification

Implemented on 2026-10-08. Acceptance tests: `../../tests/core/test_engine.py`.
The full suite, Ruff checks/format verification, and `git diff --check` pass.
Development contracts describe explicit `advance()` boundaries; user docs remain deferred.
