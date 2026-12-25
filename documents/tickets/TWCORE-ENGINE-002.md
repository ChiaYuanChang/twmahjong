# TWCORE-ENGINE-002: Deal and Flower Replacement

## Goal
Produce canonical initial hands and flower replacements from a deterministic wall.

## Source Contracts
- `../specs/rulesets/tw16-mm-2025.md`: RULESET-003, RULESET-004, RULESET-012.
- `../features/game_lifecycle.feature`: flower replacement scenario.
- `../specs/determinism-and-invariants.md`: INV-001, INV-002.

## Prerequisite State
Deterministic wall exists and DEC-003/004 define deal and flower replacement completely.

## Scope
Included:
- Seat deal order, hand counts, flower exposure, repeated replacement, replacement exhaustion.

Excluded:
- Player decisions, normal turn draws, kongs, and scoring.

## Boundaries
Owns:
- Initial dealing/flower transition functions and their emitted internal semantic events.

Does Not Own:
- Protocol JSON schemas or later flower scoring.

## Implementation Notes
Apply dealing as deterministic automatic transitions. Track every physical tile move and preserve
the exact ratified replacement order.

## Definition of Done
- Approved wall fixtures produce exact hands/flowers/remainder.
- Repeated flower replacements terminate or fail according to policy.
- Conservation holds after every automatic transition.

## How to Eval
- Execute no-flower, one-flower, chained-flower, and exhaustion fixtures.

## Acceptance Checklist
- [x] Deal order/counts match the matrix.
- [x] Flower ownership and replacement order are exact.
- [x] Every tile remains in one location.
- [x] Edge fixtures and emitted event order are tested.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not generate player legal actions.
- Do not score flowers.
- Do not draw from an unspecified fallback location.

## Test Plan
- Unit tests: packet deal and replacement mechanics.
- Integration/workflow tests: seed-to-initial-state fixtures.
- Manual smoke checks: inventory reconciliation table.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
Minimal engine start/reset can rely on a complete deterministic initialization pipeline.

## Implementation and Verification

Implemented on 2026-10-08. Acceptance tests: `../../tests/core/test_engine.py`.
The full suite, Ruff checks/format verification, and `git diff --check` pass.
Development contracts describe explicit `advance()` boundaries; user docs remain deferred.
