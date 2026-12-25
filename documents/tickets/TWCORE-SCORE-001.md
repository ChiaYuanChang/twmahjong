# TWCORE-SCORE-001: Pattern Detection Catalog

## Goal
Detect each ratified scoring pattern independently from combination and settlement.

## Source Contracts
- `../specs/rulesets/tw16-mm-2025.md`: RULESET-009.
- `../specs/architecture.md`: ARCH-008.
- `../features/winning_scoring_and_settlement.feature`.

## Prerequisite State
DEC-011 pattern table is ratified and winning validation returns stable decomposition/context.

## Scope
Included:
- One pure detector per pattern or cohesive pattern family, stable IDs, evidence, positive/negative
  fixtures.

Excluded:
- Exclusion/stacking resolution, total tai, point transfers.

## Boundaries
Owns:
- Canonical pattern detector modules and fixture catalog.

Does Not Own:
- Settlement or state transition.

## Implementation Notes
Prefer focused pure functions over one giant scoring function. Each detector accepts validated hand
context and returns a typed pattern candidate with evidence.

## Definition of Done
- Every DEC-011 pattern has a detector and counterexample.
- Stable IDs/tai metadata match the matrix.
- Detectors do not mutate state or depend on detector order.

## How to Eval
- Run a coverage table mapping every canonical pattern to positive and negative fixtures.

## Acceptance Checklist
- [x] Pattern catalog has no missing/extra IDs.
- [x] Each detector has evidence and counterexample tests.
- [x] Detection is order-independent and pure.
- [x] Fixture coverage report passes.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not combine mutually exclusive patterns here.
- Do not calculate payments.
- Do not modify full game state.

## Test Plan
- Unit tests: per-pattern positive, negative, and overlapping candidates.
- Integration/workflow tests: validated hand to candidate set.
- Manual smoke checks: pattern coverage table review.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
Combination can rely on a complete unordered candidate set with stable IDs and evidence.

## Implementation verification (2026-10-20)

`patterns.py` implements the complete catalog in four cohesive pure detector families.
`tests/rulesets/test_scoring.py::test_every_canonical_pattern_has_positive_negative_evidence`
is the executable coverage table: one named case per canonical family, each requiring a positive,
counterexample, correct tai, evidence, unchanged context, and every detector permutation.
`test_catalog_ids_and_tai_match_normative_table` checks exact IDs/tai against section 9;
relative-wind/flower fixtures cover every qualified matching-flower ID.

Validation: full `pytest` suite **747 passed**; Ruff lint/format, distribution build, and
`git diff --check` passed. Verification uses controlled fixtures, not a full-game simulation gate.

## Amendment (approved 2026-10-23, DEC-016, `tw16-mm-2025@2`)

- `earthly_win` follows the first draw's flower-replacement chain. This changes scoring for the
  same position (1 tai becomes 16), so it ships as ruleset version 2, not a version-1 clarification.
- `last_discard` requires the discard made immediately by the final live-front drawer; a replacement
  draw that empties the wall does not qualify. Behavior is unchanged; it is now specified and tested.
- `wait_codes` calls `winning.validate_structure` directly instead of building a fake self-draw
  state. A test checks that the structure search matches `validate_win` and ignores passed-win,
  phase, turn, and last draw. WIN-001 rules are unchanged.
Shared Ruff correction and latest M4 validation (**756 passed**, 2026-10-23): see
[SETTLE-001 follow-up verification](TWCORE-SETTLE-001.md#follow-up-verification-2026-10-23).
