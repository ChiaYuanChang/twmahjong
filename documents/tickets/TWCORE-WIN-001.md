# TWCORE-WIN-001: Winning-Structure Validation

## Goal
Determine legal canonical wins without scoring or mutating game state.

## Source Contracts
- `../specs/rulesets/tw16-mm-2025.md`: RULESET-008.
- `../specs/architecture.md`: ARCH-008.
- `../features/winning_scoring_and_settlement.feature`: invalid-win scenario.

## Prerequisite State
DEC-010 defines every normal/special winning structure and temporary restrictions are available.

## Scope
Included:
- Structural decomposition, context eligibility, special hands, deterministic explanation result.

Excluded:
- Pattern tai detection, point settlement, or state mutation.

## Boundaries
Owns:
- `rulesets/tw16_mm_2025/winning.py` and winning fixtures.

Does Not Own:
- Win action transition after validation.

## Implementation Notes
Return a typed validation result with enough decomposition/evidence for scoring and debugging; do
not reduce the long-term contract to an unexplained boolean.

## Definition of Done
- Approved winning fixtures validate with expected structure.
- Near-miss and illegal-context fixtures fail with stable reasons.
- Validation is pure and deterministic.

## How to Eval
- Run exhaustive fixture matrix including meld counts, flowers, special hands, winning source, and
  active restrictions.

## Acceptance Checklist
- [x] All DEC-010 structures are covered.
- [x] Invalid structures/context reject win.
- [x] Result contains deterministic evidence.
- [x] Purity and fixture tests pass.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not calculate tai or transfers.
- Do not mutate/reorder the hand.
- Do not embed unratified special hands.

## Test Plan
- Unit tests: positive/negative structure matrix and decomposition stability.
- Integration/workflow tests: legal-actions include/exclude win correctly.
- Manual smoke checks: inspect validation evidence for representative hands.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
Pattern detection can consume validated decompositions rather than rediscovering hand legality.
Replace LEGAL-001's interim `_can_win` in `rulesets/tw16_mm_2025/actions.py` with this module's
validation so win legality has one source; reaction wins need the claimed tile as input.
