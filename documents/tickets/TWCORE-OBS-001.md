# TWCORE-OBS-001: Hidden-Information-Safe Observation

## Goal
Build deterministic semantic observations through an explicit visibility allowlist.

## Source Contracts
- `../specs/observation.md`: OBS-001..007.
- `../features/observation_privacy.feature`.

## Prerequisite State
Full-state fields, public event policy, and authoritative legal actions are stable.

## Scope
Included:
- Own concealed tiles, public table state, visible events, legal actions, schema version, privacy tests.

Excluded:
- Tensor encoding, action masks, and adapter-specific objects.

## Boundaries
Owns:
- `observation/semantic.py`, `observation/builder.py`, and `Game.observe()` delegation.

Does Not Own:
- GameState serialization or protocol export policy.

## Implementation Notes
Construct each field from a positive allowlist. Make hidden sentinel tests and generated-state
property tests first-class gates.
A draft projection (concealed-kong code/count summary, builder taking `Game.legal_actions`)
was withdrawn from LEGAL-001 and is recoverable from commit `70a61b0`.

## Definition of Done
- Each seat sees exact allowed information and matching legal actions.
- Opponent concealed/wall/replacement/RNG/private-rule state never appears.
- Building observations is pure and deterministic.

## How to Eval
- Run sentinel privacy scenarios for every seat and property tests across legal trajectories.

## Acceptance Checklist
- [x] Allowlist contains every OBS-001..003 field.
- [x] Hidden values never leak.
- [x] Legal actions equal Game.legal_actions.
- [x] Privacy, property, and purity tests pass.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not serialize full state then delete fields.
- Do not expose future wall order or opponent temporary state.
- Do not add tensor dependencies.

## Test Plan
- Unit tests: field mapping and version.
- Integration/workflow tests: four-seat sentinel observations.
- Manual smoke checks: inspect redacted semantic payloads.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
Agents and adapters can consume a stable privacy-safe semantic interface.

## Implementation verification (2026-12-19)

- Implemented `ConcealedMeldObservation`, allowlisted `PublicPlayerObservation` and `Observation` (`semantic-v1`), `VisibleEvent`/`project_events`, `ObservationBuilder.build`, and `Game.observe`.
- Added four-seat sentinel, concealed-kong, concealed-draw, private reaction/passed-win, `reaction_window_closed`, terminal-win, and legal-trajectory purity tests in `tests/observation/test_builder.py` and `tests/observation/test_projection.py`.
- Verified with `.venv/bin/python -m pytest` (783 passed), `.venv/bin/ruff check .`, and `.venv/bin/ruff format --check .`.
