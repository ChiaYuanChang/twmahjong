# TWCORE-TEMP-001: Passed-Win and Temporary Restrictions

## Goal
Apply and clear 過水 and other canonical temporary restrictions through explicit state transitions.

## Source Contracts
- `../specs/state-machine.md`: STATE-009.
- `../specs/rulesets/tw16-mm-2025.md`: RULESET-007.
- `../features/melds_kongs_and_temporary_rules.feature`: passed-win scenario.

## Prerequisite State
DEC-009 defines trigger, restricted wins/actions, scope, and reset transition for every restriction.

## Scope
Included:
- Typed restriction state, pass-trigger transition, legal-action filtering, exact reset transitions.

Excluded:
- Winning structure or score evaluation.

## Boundaries
Owns:
- Canonical temporary rule-state transitions and their legality predicates.

Does Not Own:
- Generic pass collection or winning validation.

## Implementation Notes
Store explicit rule state rather than deriving it repeatedly from event history. Events remain an
audit trail, not the primary restriction database.

## Definition of Done
- Each configured trigger sets exact state and changes legal actions.
- No unapproved transition clears a restriction.
- Replay-visible events contain enough semantic information to reproduce state.

## How to Eval
- Run trigger/restricted/reset fixtures plus negative resets for every temporary rule.

## Acceptance Checklist
- [x] Trigger/effect/reset are explicit.
- [x] Legal actions respect active restrictions.
- [x] Reset happens only at ratified transitions.
- [x] Scenario and replay-oriented tests pass.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not infer active restrictions only from historical scans.
- Do not clear state on unrelated draws/events.
- Do not block wins outside the exact ratified scope.

## Test Plan
- Unit tests: state reducers and legality predicates.
- Integration/workflow tests: pass-to-reset lifecycle.
- Manual smoke checks: inspect restriction state after each transition.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
Winning/legal-action behavior can rely on complete explicit temporary restrictions.
