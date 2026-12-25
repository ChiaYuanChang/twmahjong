# TWCORE-REACTION-001: Reaction Window and Candidate Collection

## Goal
Open a reaction window after a trigger and collect each eligible seat's semantic choices.

## Source Contracts
- `../specs/state-machine.md`: STATE-002, STATE-005.
- `../specs/rulesets/tw16-mm-2025.md`: RULESET-005.
- `../features/legal_actions_and_reactions.feature`: candidate collection scenario.

## Prerequisite State
Complete legal-action generation exists and DEC-006/007 identify eligible reaction types/seats.

## Scope
Included:
- Reaction-window state, eligible seats, offered reactions/pass, submission collection/completion.

Excluded:
- Priority resolution and resulting meld/win transition.

## Boundaries
Owns:
- Reaction-window state/contracts and candidate collection lifecycle.

Does Not Own:
- Timing/network transport or arbitration policy.

## Implementation Notes
Collection order is metadata at most and must not decide outcome. Define when a seat is considered
complete and how unavailable seats are represented without wall-clock behavior.

## Definition of Done
- Approved discard/kong triggers open exact reaction windows.
- Every eligible seat receives exact choices; ineligible seats receive none.
- Candidate set is deterministic regardless of submission order.

## How to Eval
- Use fixtures for no reaction, one seat, several seats, explicit passes, and window completion.

## Acceptance Checklist
- [x] Eligibility is ruleset-derived.
- [x] Pass and completion are explicit.
- [x] Candidate set is timing-independent.
- [x] Collection scenarios cover all trigger types.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not choose a winning reaction.
- Do not wait on real time or network responses.
- Do not mutate melds/scores during collection.

## Test Plan
- Unit tests: eligibility and completion state.
- Integration/workflow tests: discard-to-candidate-set.
- Manual smoke checks: permute response order and compare set.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
Arbitration can consume a complete typed candidate set independent of collection order.
