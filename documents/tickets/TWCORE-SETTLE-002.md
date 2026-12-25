# TWCORE-SETTLE-002: Dealer, Round, and Game Progression

## Goal
Advance settled rounds through canonical dealer/round metadata until an explicit game result exists.

## Source Contracts
- `../specs/public-api.md`: API-008.
- `../specs/rulesets/tw16-mm-2025.md`: RULESET-003, RULESET-010.
- `../features/winning_scoring_and_settlement.feature`: progression scenario.

## Prerequisite State
DEC-002 is ratified and round settlement applies validated score transfers.

## Scope
Included:
- Dealer continuation/rotation, counters if approved, new-round initialization, game end, final result.

Excluded:
- Settlement calculation and any tournament/arena logic.

## Boundaries
Owns:
- Match progression service/transition and `Game.game_result()`.

Does Not Own:
- External leaderboards or multi-game sessions.

## Implementation Notes
Use settlement output plus current round metadata as explicit inputs. New-round randomness continues
through the engine-owned deterministic source according to the ratified contract.

## Definition of Done
- Every continuation/rotation case produces exact next metadata.
- Game termination occurs only at approved conditions.
- Final scores and rounds played are deterministic.

## How to Eval
- Execute multi-round fixtures through dealer continuation, rotation, and final game end.

## Acceptance Checklist
- [x] Dealer and round progression match DEC-002.
- [x] New round and game end are distinct.
- [x] Final result is immutable and deterministic.
- [x] Multi-round workflow tests pass.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not recalculate settlement.
- Do not create arena/tournament features.
- Do not end games on unspecified thresholds.

## Test Plan
- Unit tests: progression table.
- Integration/workflow tests: deterministic complete match fixtures.
- Manual smoke checks: metadata timeline review.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
The complete core game lifecycle now has authoritative round and game results.

TWCORE-ENGINE-004 already implements dealer continuation and rotation, the dealer repeat count,
new-round initialization from the owned shuffle stream, game end when the North dealer loses the
deal or any score is negative, and the final ranking. The remaining work here is the multi-round
progression tests once settlement is wired in, and acceptance of the checklist above.

## Implementation verification (2026-10-20)

Existing ENGINE-004 progression is retained. `test_settled_progression.py` now exercises real
scoring and settlement across a six-hand deterministic workflow, draw/dealer continuation,
rotation through North, fresh walls from the owned stream, immutable final ranking, and
negative-score termination before a new deal. No additional progression rule was introduced.

Validation: full `pytest` suite **747 passed**; Ruff lint/format, distribution build, and
`git diff --check` passed. Verification uses controlled fixtures, not a full-game simulation gate.

## Amendment (approved 2026-10-23, DEC-016, `tw16-mm-2025@2`)

- No progression change.
Shared Ruff correction and latest M4 validation (**756 passed**, 2026-10-23): see
[SETTLE-001 follow-up verification](TWCORE-SETTLE-001.md#follow-up-verification-2026-10-23).
