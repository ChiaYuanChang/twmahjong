# TWCORE-SPEC-001: Ratify Canonical Rule Matrix

## Goal
Turn every unresolved `tw16-mm-2025@1` rule into an approved, example-backed implementation contract.

## Source Contracts
- `../../twmahjong-background.md`, especially sections 7, 10, 13..20, and 26.
- `../specs/rulesets/tw16-mm-2025.md`: RULESET-001..012.
- `../specs/open-decisions.md`: DEC-001..015.

## Prerequisite State
The background, normalized specs, open-decision register, and feature scenarios are reviewable.

## Scope
Included:
- Resolve wall, deal, flowers, actions, reactions, kongs, temporary rules, wins, scoring,
  settlement, progression, draw behavior, event privacy, and simulation gate.
- Record sources or explicit project interpretations and concrete examples.

Excluded:
- Python implementation or tests beyond validating fixture/spec consistency.
- Supporting a second ruleset variant.

## Boundaries
Owns:
- `../specs/rulesets/tw16-mm-2025.md`, `../specs/open-decisions.md`, and relevant `../features/*.feature`.

Does Not Own:
- Runtime modules under `../../src/twmahjong`.

## Implementation Notes
For each DEC item, record chosen behavior, rejected alternatives, source or approved
interpretation, at least one normal example, at least one edge example, affected requirement IDs,
and approval date. Do not use “common Taiwanese rules” as a source without selecting the exact rule.

## Definition of Done
- DEC-001..015 are ratified or explicitly removed with rationale.
- The rule matrix contains no “TBD” that blocks M1-M6.
- Scoring and settlement tables are decision-complete.
- Feature scenarios use concrete canonical expectations.

## How to Eval
- Review every DEC row against the resolved matrix and confirm one-to-one coverage.
- Walk one full round from deal through settlement using only the ratified spec.
- Reviewers can answer each RULESET-002..012 requirement without external assumptions.

## Acceptance Checklist
- [x] Every open decision has an approved outcome.
- [x] Hard contracts include examples and edge cases.
- [x] No alternate ruleset behavior is mixed into version 1.
- [x] Features reflect the ratified behavior.
- [x] End-user docs are not created in this phase.

## Forbidden Side Effects
- Do not implement runtime logic.
- Do not silently select a household convention.
- Do not expand scope to all Taiwanese Mahjong variants.

## Test Plan
- Unit tests: None; this is a specification gate.
- Integration/workflow tests: Dry-run one complete round and one draw scenario from the matrix.
- Manual smoke checks: Rule review sign-off for every DEC item.

## Persistent Doc Updates
None outside development specs. User/maintainer docs remain deferred.

## Handoff Notes
Implementation tickets can rely on a complete `tw16-mm-2025@1` decision matrix and fixtures.
