# TWCORE-ENGINE-001: Owned RNG and Deterministic Wall

## Goal
Create a canonical wall whose order is fully reproducible from ruleset, engine version, and seed.

## Source Contracts
- `../specs/determinism-and-invariants.md`: DET-001..004.
- `../specs/rulesets/tw16-mm-2025.md`: RULESET-002.
- `../features/game_lifecycle.feature`: same-seed scenario.

## Prerequisite State
Canonical inventory and DEC-003 shuffle contract are complete.

## Scope
Included:
- Engine-owned RNG abstraction, deterministic shuffle, wall partitions required by the ruleset.

Excluded:
- Dealing, draws, global game state, or optional framework seeding APIs.

## Boundaries
Owns:
- Core wall/RNG modules and deterministic-wall tests.

Does Not Own:
- Python global random state or external RNG libraries.

## Implementation Notes
Instantiate RNG per game/reset. Define whether shuffle output compatibility is guaranteed across
engine versions and test the exact approved seed vectors.

## Definition of Done
- Same versions/seed produce identical ordered physical IDs.
- Different approved seeds exercise different wall orders.
- No global random state is read or changed.

## How to Eval
- Run deterministic vectors in separate fresh game objects and processes where practical.

## Acceptance Checklist
- [x] RNG ownership is explicit.
- [x] Wall order matches approved vectors.
- [x] Global randomness remains untouched.
- [x] Tests compare full physical ordering.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not deal tiles or advance phases.
- Do not use time/process/thread identifiers as entropy.
- Do not promise cross-engine-version order unless ratified.

## Test Plan
- Unit tests: seed vectors, wall partitions, global RNG isolation.
- Integration/workflow tests: Fresh-instance reproducibility.
- Manual smoke checks: compare a printed approved seed fingerprint.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
Deal and replay tickets can rely on deterministic wall construction from explicit inputs.

## Implementation and Verification

Implemented on 2026-10-08. Acceptance tests: `../../tests/core/test_engine.py`.
The full suite, Ruff checks/format verification, and `git diff --check` pass.
