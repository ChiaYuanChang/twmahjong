# TWCORE-MELD-001: Chi and Pon Transitions

## Goal
Apply resolved chi and pon calls as exact physical-tile transitions into the caller's discard window.

## Source Contracts
- `../specs/domain-model.md`: DOMAIN-003, DOMAIN-006.
- `../specs/rulesets/tw16-mm-2025.md`: RULESET-005.
- `../features/melds_kongs_and_temporary_rules.feature`: pon scenario.

## Prerequisite State
DEC-006 is ratified; legal actions and reaction arbitration provide selected chi/pon actions.

## Scope
Included:
- Consume claimed discard and concealed tiles, create meld/provenance, emit events, transfer control.

Excluded:
- Kong variants, scoring, and candidate arbitration.

## Boundaries
Owns:
- Canonical chi/pon transition handlers.

Does Not Own:
- Reaction eligibility or generic engine validation.

## Implementation Notes
Action payloads name exact physical tile IDs. Revalidate the selected action against current state
at the atomic apply boundary to prevent stale-window transitions.

## Definition of Done
- Every approved chi/pon fixture creates exact meld/provenance and next phase.
- Claimed discard is consumed exactly once.
- Stale or malformed calls fail without mutation.

## How to Eval
- Run positive/negative chi and pon fixtures, then reconcile all physical tile locations.

## Acceptance Checklist
- [x] Chi eligibility/shape follows DEC-006.
- [x] Pon consumes exact physical IDs.
- [x] Caller receives the canonical next decision window.
- [x] Conservation and stale-action tests pass.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not apply a call absent from the resolved reaction result.
- Do not duplicate or erase the claimed tile.
- Do not score the meld.

## Test Plan
- Unit tests: chi/pon transition functions and malformed payloads.
- Integration/workflow tests: discard-reaction-resolution-call-discard.
- Manual smoke checks: location ledger before/after.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
The engine can rely on complete non-kong exposed meld transitions.
