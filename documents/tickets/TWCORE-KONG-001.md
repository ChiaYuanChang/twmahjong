# TWCORE-KONG-001: Kong Variants and Replacement Lifecycle

## Goal
Implement concealed, exposed, and added kong flows including reactions and replacement draws.

## Source Contracts
- `../specs/rulesets/tw16-mm-2025.md`: RULESET-005, RULESET-006, RULESET-012.
- `../features/melds_kongs_and_temporary_rules.feature`: kong scenario.

## Prerequisite State
DEC-008 and replacement policies are ratified; reaction/meld and minimal engine transitions work.

## Scope
Included:
- All approved kong variants, robbing window if configured, meld upgrade, replacement draw,
  exhaustion behavior, event order.

Excluded:
- Kong-related scoring pattern detection.

## Boundaries
Owns:
- Canonical kong handlers and kong replacement state-machine path.

Does Not Own:
- Base reaction priority or scoring.

## Implementation Notes
Treat added-kong declaration and finalization as separate states if the ratified robbing policy
requires an intervening reaction window. Never commit irreversible tile moves before that window.

## Definition of Done
- Each kong variant follows exact phase/event/replacement semantics.
- Approved robbing and exhaustion cases pass.
- Tile conservation holds through declaration and replacement.

## How to Eval
- Execute fixtures for every kong variant, rejected/stale declarations, robbery, flower replacement
  after kong if applicable, and exhausted replacement source.

## Acceptance Checklist
- [x] All canonical kong variants work.
- [x] Robbing policy is represented explicitly.
- [x] Exactly the approved replacement behavior occurs.
- [x] Scenario and invariant tests pass.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not reuse normal draw semantics when replacement source differs.
- Do not finalize an added kong before an approved reaction window.
- Do not calculate scoring.

## Test Plan
- Unit tests: handlers and phase transitions.
- Integration/workflow tests: full kong lifecycle per variant.
- Manual smoke checks: event and location ledger.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
Winning and scoring tickets can rely on finalized canonical meld representations for every kong.

Implementation boundary: rob-kong selection and prevention of kong finalization are implemented.
Terminal win application remains the later settlement boundary, as for all other win sources;
no scoring or terminal result is synthesized by this ticket.
