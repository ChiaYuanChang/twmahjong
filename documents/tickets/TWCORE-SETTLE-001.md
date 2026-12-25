# TWCORE-SETTLE-001: Round Settlement

## Goal
Convert terminal winners/scoring or draw outcome into exact point transfers and dealer continuation.

## Source Contracts
- `../specs/rulesets/tw16-mm-2025.md`: RULESET-010, RULESET-011.
- `../specs/architecture.md`: ARCH-008.
- `../features/winning_scoring_and_settlement.feature`: settlement scenario.

## Prerequisite State
DEC-012/013 are ratified and final scoring/draw results are available.

## Scope
Included:
- Payer/receiver calculation, point conversion, dealer continuation, draw settlement, conservation.

Excluded:
- Next-round creation or match termination.

## Boundaries
Owns:
- `rulesets/tw16_mm_2025/settlement.py` and settlement result contracts.

Does Not Own:
- Pattern detection or mutation of next-round state.

## Implementation Notes
Return transfers, do not directly mutate player scores. The engine applies the result atomically and
emits settlement events after validation.

## Definition of Done
- Every win/draw fixture produces exact transfers and continuation flag.
- Aggregate score delta obeys the ratified conservation policy.
- Invalid/mismatched scoring inputs fail before state mutation.

## How to Eval
- Run self-draw, discard-win, multiple-winner if approved, dealer/nondealer, and draw fixtures.

## Acceptance Checklist
- [x] Transfers match DEC-012/013.
- [x] Dealer continuation is explicit.
- [x] Score conservation/fees follow policy.
- [x] Fixture and atomic-apply tests pass.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not implement pattern predicates in settlement; delegate canonical scoring to the scoring module.
- Do not start the next round.
- Do not mutate GameState during calculation.

## Test Plan
- Unit tests: transfer matrix and invalid inputs.
- Integration/workflow tests: terminal result through atomic score update/events.
- Manual smoke checks: four-seat before/after ledger.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
Match progression can rely on validated transfers and a dealer-continuation decision.

## Implementation verification (2026-10-20)

`settlement.py` calculates final transfers without detecting patterns or mutating state.
`core/wins.py` applies the result and winning-tile relocation atomically.
`test_settlement.py` covers all seats/dealers/sources at repeat counts zero and two, exact
point examples, zero pattern tai, invalid context, and invalid/uncombined metadata.
`test_settled_progression.py` checks conserved four-seat before/after ledgers, event order,
physical tile conservation, and failed-calculation rollback; kong tests verify robbery.

Validation: full `pytest` suite **747 passed**; Ruff lint/format, distribution build, and
`git diff --check` passed. Verification uses controlled fixtures, not a full-game simulation gate.

## Amendment (approved 2026-10-23, DEC-016, `tw16-mm-2025@2`)

- `settle_win` re-derives canonical scoring with `score_win` and rejects any supplied result whose
  contract fields differ (winner, selected win, pattern IDs/tai, exclusions); pattern evidence is
  diagnostic and not compared. Forged patterns now fail, as the Definition of Done requires.
  Settlement delegates to scoring instead of owning pattern predicates, as required by the
  Forbidden Side Effects above. Tests that supplied fabricated patterns now use real hands.
  Scoring twice per win is accepted until measurement shows a cost.
- `apply_win` no longer checks that transfer deltas sum to zero: every transfer debits and credits
  the same amount, so the check could never fail.
- Correction to the original verification records in SCORE-001/002 and SETTLE-001/002: their
  Ruff format check covered `src` and `tests` only. The full-repo check failed on three tracked
  skill Markdown files under `.agents` and `.claude`; `ruff.toml` now excludes those directories.

Historical intermediate verification (2026-10-21): **754 passed**. The latest shared M4
verification is recorded below; other M4 tickets link here instead of duplicating this record.

## Follow-up verification (2026-10-23)

The project owner approved the eight M4 review decisions in chat on 2026-10-23; DEC-016 and the
ruleset version history now record that approval date. Added rejection cases for forged exclusion
reasons and selected decompositions, including unchanged-state assertions.

Validation: full `pytest` suite **756 passed**; full-repo Ruff lint and format check (114 files),
`git diff --check`, and offline source/wheel build passed. Build used a writable temporary uv cache.
Full-game simulation and the M6 replay acceptance gate were not run.
