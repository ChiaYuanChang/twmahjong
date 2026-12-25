# TWCORE-DOMAIN-001: Canonical Tile Catalog and Physical Wall

## Goal
Represent the complete canonical tile inventory with unique deterministic physical instances.

## Source Contracts
- `../specs/domain-model.md`: DOMAIN-001..004.
- `../specs/rulesets/tw16-mm-2025.md`: RULESET-002.
- `../specs/determinism-and-invariants.md`: INV-001, INV-002.

## Prerequisite State
DEC-001 is ratified with exact tile counts, semantic codes, and instance-order policy.

## Scope
Included:
- Semantic tile constructors/catalog, canonical physical inventory, unique IDs, validation.

Excluded:
- Shuffle, deal, hand legality, or game transitions.

## Boundaries
Owns:
- `core/tile.py` and the canonical ruleset tile/wall catalog module.

Does Not Own:
- RNG or mutable wall state.

## Implementation Notes
Keep semantic equality separate from physical identity. Generate the catalog in a deterministic
order defined by the rule matrix and return immutable values.

## Definition of Done
- Every canonical semantic tile has the exact physical copy count.
- Every instance ID is unique and reproducible.
- Invalid catalogs fail validation with typed errors.

## How to Eval
- Unit-test semantic counts, total count, unique IDs, deterministic order, and flower identities.

## Acceptance Checklist
- [x] Canonical inventory matches DEC-001 exactly.
- [x] No impossible extra copy can be created through catalog APIs.
- [x] Public contracts stay typed and immutable.
- [x] Tests cover every tile family and count.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not shuffle or consume tiles.
- Do not encode scoring meaning into base tile identity.
- Do not add another ruleset catalog.

## Test Plan
- Unit tests: catalog totals, family counts, code uniqueness, instance uniqueness/order.
- Integration/workflow tests: None.
- Manual smoke checks: print a grouped inventory for rule-matrix comparison.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
Wall and invariant tickets can rely on a canonical immutable inventory factory.
