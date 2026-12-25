# TWCORE-DOMAIN-002: Hand, Meld, Player, and Temporary-State Contracts

## Goal
Represent player-owned tile locations and temporary restrictions without ad-hoc state.

## Source Contracts
- `../specs/domain-model.md`: DOMAIN-005..007, DOMAIN-013.
- `../specs/state-machine.md`: STATE-009.

## Prerequisite State
Canonical meld/kong/flower and temporary-rule sections are ratified; tile identities are stable.

## Scope
Included:
- Hand, meld source/provenance, player public/private state, explicit temporary-rule value types.

Excluded:
- Legal-action generation and state transitions.

## Boundaries
Owns:
- `core/hand.py`, `core/meld.py`, and player-rule portions of `core/state.py`.

Does Not Own:
- Reaction priority or when restrictions trigger/reset.

## Implementation Notes
Use physical tile IDs for locations and typed variants for rule state. Replace generic restriction
tokens once the rule matrix defines exact restrictions.

## Definition of Done
- Ordinary and edge player states are representable without loose dictionaries.
- Meld provenance and flower location are explicit.
- Temporary rules have typed fields needed by their trigger/effect/reset contracts.

## How to Eval
- Construct fixtures for concealed hand, each meld type, flowers, discards, and every temporary state.

## Acceptance Checklist
- [x] All player-owned locations are explicit.
- [x] Meld variants preserve physical tile provenance.
- [x] Temporary restrictions are typed.
- [x] Construction/equality tests cover named fixtures.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not decide action legality.
- Do not mutate state inside value objects.
- Do not keep opaque generic restriction strings after canonical fields are known.

## Test Plan
- Unit tests: equality, immutability, each meld/rule-state fixture.
- Integration/workflow tests: None.
- Manual smoke checks: model one canonical mid-round hand.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
Engine and action tickets can rely on complete immutable player-location contracts.
