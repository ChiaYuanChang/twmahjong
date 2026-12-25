# TWCORE-REPLAY-001: Lossless Replay Reconstruction

## Goal
Reconstruct state/result exactly from validated deterministic configuration and ordered events.

## Source Contracts
- `../specs/event-protocol-and-replay.md`: REPLAY-001..005.
- `../specs/determinism-and-invariants.md`: INV-008.
- `../features/protocol_replay_and_validation.feature`: replay/tamper scenarios.

## Prerequisite State
Canonical serialization and deterministic transition behavior are stable.

## Scope
Included:
- Header/version validation, sequence validation, event application/revalidation, equivalence checks,
  typed tamper failures.

Excluded:
- Replay viewer, converters, persistence store, or remote bot protocol.

## Boundaries
Owns:
- `protocol/replay.py` and replay equivalence/tamper fixtures.

Does Not Own:
- JSON parsing details or alternate protocol versions.

## Implementation Notes
Reuse authoritative transition/event validation rather than creating a second rules engine. Define
semantic state equivalence explicitly, including any intentionally nonserialized runtime objects.

## Definition of Done
- Complete approved games reconstruct to equivalent state/result/events.
- Missing/duplicate/reordered/illegal events and incompatible versions fail without partial output.
- Reconstruction uses no uncontrolled randomness or external calls.

## How to Eval
- Record deterministic games, reconstruct in fresh instances, deep-compare semantic values, then
  run tamper mutations one at a time.

## Acceptance Checklist
- [x] Header and sequence validation are complete.
- [x] Reconstruction reuses authoritative semantics.
- [x] Original and reconstructed states/results are equivalent.
- [x] Tamper and determinism tests pass.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not trust recorded terminal result without validation.
- Do not return partial state on failure.
- Do not access network, wall clock, or global RNG.

## Test Plan
- Unit tests: header/sequence/tamper validators.
- Integration/workflow tests: full game record-to-reconstruction.
- Manual smoke checks: compare semantic state fingerprints.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
Simulation/dataset tooling can rely on lossless validated replay semantics.

## Implementation verification (2026-12-19)

- Added `ReplayValidationError` in `core/exceptions.py` and implemented `reconstruct(replay, ruleset)` in `protocol/replay.py` driving a fresh seeded `Game` through authoritative `start()`, `apply()`, and `advance()` transitions without partial output on error.
- Updated `documents/features/protocol_replay_and_validation.feature` tampered-version example from `2` to `1` since `tw16-mm-2025@2` is canonical.
- Added 31 replay equivalence, multi-round/rob-kong/passed-win lifecycle, determinism, and tamper tests in `tests/protocol/test_replay.py`.
- Verified with `.venv/bin/python -m pytest` (897 passed), `.venv/bin/ruff check .`, and `.venv/bin/ruff format --check .`.
