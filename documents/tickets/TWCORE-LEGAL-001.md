# TWCORE-LEGAL-001: Authoritative Legal-Action Generation

## Goal
Make one ruleset-owned function the complete source of truth for every semantic action's legality.

## Source Contracts
- `../specs/project-scope.md`: SCOPE-002.
- `../specs/public-api.md`: API-005.
- `../specs/state-machine.md`: STATE-003.
- `../features/legal_actions_and_reactions.feature`.

## Prerequisite State
All canonical action preconditions and state phases are ratified and representable.

## Scope
Included:
- Legal actions by phase/player, deterministic ordering, immutable return, facade delegation.

Excluded:
- Reaction arbitration and action application algorithms.

## Boundaries
Owns:
- `rulesets/tw16_mm_2025/actions.py` and `Game.legal_actions` delegation.

Does Not Own:
- Adapter masks/IDs or UI choices.

## Implementation Notes
Split rule predicates into focused pure functions where useful, but expose one authoritative
generator. Action equality must make a returned action safe to submit unchanged.

## Definition of Done
- Every phase/player combination has an explicit legality result.
- Out-of-window players receive no actions.
- Every accepted engine action must have appeared in this generator's output.

## How to Eval
- Run a table of positive/negative state fixtures for every action variant and phase.

## Acceptance Checklist
- [x] One authoritative generator is used by Game; observation consumption is deferred to TWCORE-OBS-001.
- [x] Ordering is deterministic.
- [x] Positive and negative scenarios cover every action.
- [x] Invalid submissions preserve state/events.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not mutate state or consume randomness.
- Do not resolve reactions.
- Do not expose numeric action IDs.

## Test Plan
- Unit tests: action predicate matrix.
- Integration/workflow tests: generated action accepted unchanged; absent action rejected.
- Manual smoke checks: inspect actions at every phase fixture.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
All consumers can rely on this output instead of reimplementing Mahjong legality.
