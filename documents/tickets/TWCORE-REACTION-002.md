# TWCORE-REACTION-002: Deterministic Reaction Arbitration

## Goal
Resolve a complete reaction candidate set solely by canonical priority and seat-order policy.

## Source Contracts
- `../specs/state-machine.md`: STATE-008.
- `../specs/rulesets/tw16-mm-2025.md`: RULESET-006.
- `../specs/determinism-and-invariants.md`: DET-002.
- `../features/legal_actions_and_reactions.feature`: arrival-order scenario.

## Prerequisite State
DEC-007 is ratified and reaction candidate collection yields a complete immutable set.

## Scope
Included:
- Priority ranking, seat-order tie break, multiple-winner policy, deterministic selected outcome.

Excluded:
- Candidate eligibility and applying the selected action.

## Boundaries
Owns:
- `rulesets/tw16_mm_2025/reactions.py` resolver behavior.

Does Not Own:
- Network timeouts or bot scheduling.

## Implementation Notes
Normalize candidates before comparison. Explicitly represent a no-reaction result and any approved
multi-winner result; update the placeholder return contract if multiple winners are ratified.

## Definition of Done
- Every priority/tie combination matches approved fixtures.
- All candidate input permutations return equivalent results.
- Empty/all-pass inputs resolve deterministically.

## How to Eval
- Property-test permutations of each candidate set and compare the complete result value.

## Acceptance Checklist
- [x] Priority and ties match DEC-007.
- [x] Multiple-winner policy is explicit.
- [x] Arrival/dictionary order cannot alter outcome.
- [x] Matrix and permutation tests pass.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not mutate game state.
- Do not inspect timestamps or response order.
- Do not regenerate candidate legality.

## Test Plan
- Unit tests: priority matrix, tie cases, empty/all-pass.
- Integration/workflow tests: complete reaction window to selected outcome.
- Manual smoke checks: shuffle candidate list repeatedly.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
Meld/kong/win transitions can apply the resolver's deterministic outcome.
