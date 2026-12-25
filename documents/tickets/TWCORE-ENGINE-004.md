# TWCORE-ENGINE-004: Round and Game Terminal Lifecycle

## Goal
Separate round termination, round results, next-round setup, and complete game termination.

## Source Contracts
- `../specs/public-api.md`: API-008.
- `../specs/state-machine.md`: STATE-006, STATE-007.
- `../specs/rulesets/tw16-mm-2025.md`: RULESET-011.
- `../features/game_lifecycle.feature`: terminal rejection scenario.

## Prerequisite State
Minimal engine flow works and DEC-002/013 define draw and match terminal behavior.

## Scope
Included:
- Exhaustive/abortive round termination, terminal guards, immutable round result, explicit next state.

Excluded:
- Win scoring/settlement details, implemented by later tickets.

## Boundaries
Owns:
- Terminal phase transitions and `is_round_terminal`/`is_game_terminal` behavior.

Does Not Own:
- Point transfers or dealer policy beyond accepting their result contracts.

## Implementation Notes
Provide extension points for win settlement without inventing temporary placeholder results.

## Definition of Done
- Approved draw endings yield exact round results.
- Round and game terminal methods are independent.
- Any post-terminal action fails without mutation.

## How to Eval
- Exhaust wall and execute each approved abortive draw fixture; submit a post-terminal action.

## Acceptance Checklist
- [x] Terminal reason and phase are explicit.
- [x] Round/game boundaries are separate.
- [x] Terminal guards preserve state/events.
- [x] Draw and post-terminal scenarios pass.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not calculate scoring or transfers.
- Do not silently start a new round from a terminal result.
- Do not accept actions after terminal state.

## Test Plan
- Unit tests: terminal predicates/guards.
- Integration/workflow tests: wall exhaustion through facade.
- Manual smoke checks: inspect result and next-phase boundary.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
Settlement/progression can plug terminal results into an established lifecycle boundary.

## Implementation and Verification

Implemented on 2026-10-08. Acceptance tests: `../../tests/core/test_engine.py`.
The full suite, Ruff checks/format verification, and `git diff --check` pass.
Development contracts describe explicit `advance()` boundaries; user docs remain deferred.

DEC-013 specifies no abortive draws, so no abortive rules or fixtures were invented.
Win settlement is accepted as an existing result contract only; scoring and transfer calculation
remain deferred to the settlement tickets. Round actions stay blocked until explicit progression.
Explicit progression implements dealer continuation and rotation, the dealer repeat count, game
end when the North dealer loses the deal or any score is negative, and the final ranking.
