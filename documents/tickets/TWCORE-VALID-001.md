# TWCORE-VALID-001: Global Invariant Validator

## Goal
Report every required state invariant violation without mutating or repairing state.

## Source Contracts
- `../specs/determinism-and-invariants.md`: INV-001..012.
- `../features/protocol_replay_and_validation.feature`: duplication scenario.

## Prerequisite State
Canonical wall inventory, all tile locations, phases, events, observations, and replay equivalence are defined.

## Scope
Included:
- Tile conservation/copy counts, actor/terminal legality, event order, purity checks, privacy hooks,
  replay equivalence hook, deadlock detection.
- Phase-scoped round state and terminal results (INV-011, INV-012), which domain models
  intentionally do not validate.

Excluded:
- State repair and random simulation orchestration.

## Boundaries
Owns:
- `validation/invariants.py` and injected-invalid-state fixtures.

Does Not Own:
- Transition application or exception translation.

## Implementation Notes
Return all machine-readable violations with stable invariant IDs. Provide focused validators so
transition tests can run cheap checks while full validation can aggregate everything.

## Definition of Done
- Every INV-001..012 has a deliberately failing fixture detected by exact ID.
- Valid canonical fixtures return no violations.
- Validation does not mutate state or hide secondary violations.

## How to Eval
- Inject one and multiple violations into controlled fixtures and compare complete reports.

## Acceptance Checklist
- [x] All invariant IDs have positive and injected-failure coverage.
- [x] Multiple failures are reported deterministically.
- [x] Validator is read-only.
- [x] Scenario and fixture tests pass.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not repair invalid state.
- Do not call external systems or consume game RNG.
- Do not stop after the first violation unless using an explicitly named fast validator.

## Test Plan
- Unit tests: one/multiple failure fixtures per invariant.
- Integration/workflow tests: validate state after every transition in representative games.
- Manual smoke checks: inspect stable violation report.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
The simulation gate can validate every transition and classify failures by stable ID.

## Implementation verification (2026-12-19)

- Implemented `validate_invariants`, `validate_game_invariants`, and focused contextual validators for `INV-001`..`INV-012` in `validation/invariants.py` without mutating or repairing state.
- Updated `tests/test_public_api.py` and added `tests/validation/test_invariants.py` covering positive game trajectories, injected faults for all 12 invariant IDs, multi-violation deterministic aggregation, read-only snapshot preservation, and RNG isolation.
- Verified with `.venv/bin/python -m pytest` (922 passed), `.venv/bin/ruff check .`, and `.venv/bin/ruff format --check .`.
