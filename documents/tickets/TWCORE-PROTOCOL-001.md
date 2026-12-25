# TWCORE-PROTOCOL-001: Typed Events and Canonical JSON

## Goal
Define validated event-specific payloads and canonical JSON replay serialization for protocol 0.1.

## Source Contracts
- `../specs/event-protocol-and-replay.md`: EVENT-001..007, REPLAY-001.
- `../specs/open-decisions.md`: DEC-014.
- `../features/protocol_replay_and_validation.feature`: serialization scenario.

## Prerequisite State
Semantic transition event vocabulary and event privacy policy are ratified.

## Scope
Included:
- Typed payload per event kind, validation, canonical JSON field/order/number rules, compatibility errors.

Excluded:
- State reconstruction and network transport.

## Boundaries
Owns:
- `core/event.py` typed payloads, `protocol/schema.py`, `protocol/serializer.py`.

Does Not Own:
- Internal transition algorithms or player observation schema.

## Implementation Notes
Use a discriminated typed schema without arbitrary dictionaries. Specify canonical key ordering and
normalization so equivalent replay values produce identical UTF-8 bytes.

## Definition of Done
- Every emitted event kind has one validated payload schema.
- Valid replay values round-trip and serialize canonically.
- Unknown versions/kinds and malformed/private-disallowed payloads fail explicitly.

## How to Eval
- Golden JSON fixtures, round-trip property tests, key-order stability, malformed input matrix.

## Acceptance Checklist
- [x] Event vocabulary/payloads are complete and typed.
- [x] Canonical bytes are stable.
- [x] Version/private-policy validation is explicit.
- [x] Golden and negative tests pass.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not apply events to state.
- Do not make network or file-system calls.
- Do not expose private data disallowed by DEC-014.

## Test Plan
- Unit tests: every payload and malformed input.
- Integration/workflow tests: game event log to replay JSON and back.
- Manual smoke checks: inspect golden replay fixture.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
Replay reconstruction can consume validated versioned semantic events.

- Parse authoritative event payloads by envelope `kind`, never by union field-shape guessing.
- Translate Pydantic `ValidationError` at the protocol boundary into typed protocol failures.
- Define public `reaction_window_closed` projections with OBS-001; authoritative responses
  remain private. Validate scoring/settlement/progression ordering with ENGINE-004.

## Implementation verification (2026-12-19)

- Added `ProtocolError`, `UnsupportedProtocolVersionError`, and `InvalidReplayPayloadError` in `core/exceptions.py`.
- Converted `ReplayHeader` and `Replay` to validated `DomainModel` contracts in `protocol/schema.py` and added `ProjectionKind` and `PublicEventExport` aligned with `OBS-001` and `DEC-014`.
- Implemented canonical UTF-8 JSON `dumps`, `loads`, `export_public_events`, `dumps_public_events`, and `loads_public_events` in `protocol/serializer.py` with duplicate-key rejection, envelope `kind` payload dispatch, strict non-coercive validation, and explicit version/privacy checks.
- Added golden, round-trip, fresh-process reproducibility, malformed input, and DEC-014 privacy tests in `tests/protocol/test_serializer.py`.
- Verified with `.venv/bin/python -m pytest` (866 passed), `.venv/bin/ruff check .`, and `.venv/bin/ruff format --check .`.
