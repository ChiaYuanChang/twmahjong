# TWCORE-SCORE-002: Pattern Combination and Tai Calculation

## Goal
Resolve exclusions, stacking, caps/floors, and total tai from detected canonical patterns.

## Source Contracts
- `../specs/rulesets/tw16-mm-2025.md`: RULESET-009.
- `../features/winning_scoring_and_settlement.feature`: scoring scenario.

## Prerequisite State
Pattern detector catalog is complete and DEC-011 combination rules are ratified.

## Scope
Included:
- Deterministic candidate resolution, final included patterns, excluded reasons, total tai.

Excluded:
- Win legality and point transfers.

## Boundaries
Owns:
- `rulesets/tw16_mm_2025/scoring.py` aggregation behavior.

Does Not Own:
- Pattern predicate internals or settlement.

## Implementation Notes
Model exclusions/stacking explicitly rather than relying on detector execution order. Return a
typed `ScoringResult` extended with exclusion evidence if needed.

## Definition of Done
- Every matrix combination fixture produces exact included patterns and total tai.
- Input ordering does not affect output.
- Scoring remains pure.

## How to Eval
- Permute overlapping candidate sets and compare canonical output and total.

## Acceptance Checklist
- [x] Exclusions/stacking match DEC-011.
- [x] Caps/floors and zero/base cases are exact.
- [x] Output ordering is canonical.
- [x] Matrix, permutation, and purity tests pass.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not mutate state.
- Do not transfer points.
- Do not use detector list order as policy.

## Test Plan
- Unit tests: combination matrix, permutations, caps/floors.
- Integration/workflow tests: legal win through final ScoringResult.
- Manual smoke checks: compare representative totals to rule matrix.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
Settlement can rely on immutable final pattern/tai results.

## Implementation verification (2026-10-20)

`scoring.py` implements explicit exclusions, canonical output, and maximum-tai selection
over all validated decompositions. `test_scoring.py` covers the exclusion matrix, every input
permutation, zero/no-cap cases, ordinary three-tai and called-sequence workflows, and physical
input order stability. Final scoring includes selected winning context and exclusion reasons.

Validation: full `pytest` suite **747 passed**; Ruff lint/format, distribution build, and
`git diff --check` passed. Verification uses controlled fixtures, not a full-game simulation gate.

## Amendment (approved 2026-10-23, DEC-016, `tw16-mm-2025@2`)

- Mutually exclusive candidates supplied together are invalid input and rejected. The six exclusion
  edges between such pairs could never apply and are removed; the remaining edges implement the
  spec's explicit exclusion rules, including redundant defensive edges. A test checks the graph is closed, acyclic,
  and disjoint from invalid pairs, which lets `combine_patterns` resolve it in one pass.
- `excluded_by` is a scoring contract: the retained dominator with the most tai, then the smallest
  ID. Version 1 left this to iteration order (for example, an earthly win with five concealed
  triplets recorded `five_concealed_triplets` for `concealed_hand`; it now records `earthly_win`).
Shared Ruff correction and latest M4 validation (**756 passed**, 2026-10-23): see
[SETTLE-001 follow-up verification](TWCORE-SETTLE-001.md#follow-up-verification-2026-10-23).
