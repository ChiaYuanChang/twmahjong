# Architecture Specification

## Package boundaries

```text
twmahjong (public facade)
├── core          semantic domain contracts and state-machine facade
├── rulesets      versioned rule policy and canonical implementation
├── observation   allowlist-based player views
├── protocol      versioned event wire format and replay
├── validation    invariants and simulation harness
├── arena         decision contracts, participant factories and match control
├── algorithms    reusable hand evaluation
├── agents        observation-only strategies, chat clients and harnesses
└── adapters      optional external framework integration
```

## Dependency rules

- **ARCH-001:** Domain value modules under `core/` MUST NOT import adapters or ML frameworks.
- **ARCH-002:** `rulesets` MAY depend on core contracts; core rule transitions MUST NOT be
  duplicated in an adapter.
- **ARCH-003:** `observation/` MUST transform full state through an allowlist and MUST NOT mutate it.
- **ARCH-004:** `protocol/` MUST serialize semantic events and MUST NOT become a second transition
  engine.
- **ARCH-005:** `validation/` MAY inspect complete state but MUST NOT repair or mutate invalid state.
- **ARCH-006:** Optional adapters MUST be installable/importable without becoming required core
  dependencies.
- **ARCH-007:** Cross-package boundaries MUST use typed contracts; reused loose dictionaries are
  forbidden.
- **ARCH-008:** Scoring evaluation MUST be pure, and settlement MUST remain a separate operation.

`core.game.Game` is the public orchestration facade and may reference the narrow `Ruleset` and
`Observation` contracts. Lower-level core values such as `Tile`, `Hand`, and `Action` remain free
of outer-layer imports. `core.lifecycle` is the transition engine for the canonical ruleset; the
`Ruleset` protocol supplies the tile catalog, legal actions, reaction arbitration, pure scoring,
and pure settlement. `core.wins` applies the returned results atomically without importing canonical
pattern policy.

## State ownership

`Game` owns the authoritative current `GameState`, explicitly seeded randomness, and ordered event
sequence. Callers receive immutable values. Once transition logic exists, one accepted action
produces one atomic `Transition` containing the new state plus its semantic events.

## Failure model

- Invalid submitted actions raise `InvalidActionError` and MUST leave state/events unchanged.
- Actions against a terminal round or game raise `TerminalStateError` and MUST leave state/events
  unchanged.
- Declared skeleton capabilities raise `FeatureNotImplementedError` with a ticket ID until
  implemented.
- Protocol validation failures use typed protocol exceptions introduced by the protocol ticket.

## Source layout constraints

- Runtime code lives under `../../src/twmahjong`.
- Tests live under `../../tests` and mirror behavioral domains.
- Specs, executable feature scenarios, and tickets live in `../specs`, `../features`, and `../tickets`.
- No framework adapter may import an optional dependency at `import twmahjong` time.

## Scoring and settlement contracts

- `patterns.PatternContext` carries a validated `WinningResult`, the pre-win state, and the full
  semantic wait set. The wait set comes from `winning.validate_structure`, the pure hand-structure
  search that `validate_win` also uses after its passed-win and turn/window checks. Cohesive pure
  detector families return `PatternCandidate` values with stable
  IDs, tai, and nonempty evidence, without applying exclusions.
- `scoring.combine_patterns` applies the DEC-011/DEC-016 graph independently of input order. It
  returns canonical included IDs and `PatternExclusion` reasons chosen by the DEC-016 rule. Mutually
  exclusive inputs, duplicate/unknown IDs, and incorrect tai metadata are rejected as invalid.
- `score_win` evaluates all legal decompositions. `ScoringResult.winning` records the selected
  decomposition, tile, source, and payer; `decomposition` and `total_tai` are derived properties.
  Pattern evidence survives in the result. Decomposition ties follow RULESET-008.
- `settle_win` re-derives canonical scoring with `score_win` and rejects any supplied
  `ScoringResult` whose contract fields differ: winner, selected `winning`, pattern IDs and tai, and
  exclusions. Pattern evidence is diagnostic and not compared. It then returns payer transfers and
  dealer continuation. Settlement owns no pattern predicates; scoring twice per win is accepted until
  measurement shows a cost.
- `Game.apply` accepts a self-draw win directly. Discard/rob-kong wins are collected as reactions
  and applied by `Game.advance` after arbitration. The winning tile moves from its source to the
  winner exactly once; a robbed pon remains unchanged.
- A successful win emits `win_declared`, `hand_scored`, `score_settled`, then `round_ended`.
  Calculation failure commits neither state nor events. Progression remains a separate `advance`.
  Exhaustive draws retain the existing no-scoring/no-settlement result contract.

### M6 scoring cost measurement

The M4 review reported about 10–13 ms per `score_win` call and about 25 ms for the two scoring
passes per win. These are local observations, not a portable benchmark. M6's 100,000 games with
four workers in 60 minutes imply an ideal average budget of 144 ms of worker time per game.
Measure complete simulation throughput, wins and hands per game, and time spent scoring before
changing validation: the cost per win must be multiplied by the observed wins per game. The
second scoring pass remains required to reject forged or stale settlement input.

## Application boundaries (TWCORE-ARENA-001)

`twmahjong` builds the standalone engine wheel with Pydantic as its runtime dependency.
The separate `twmahjong-lab` repository depends on the engine and packages the headless
`twmahjong-benchmark` and the Web service `twmahjong-web`. The benchmark CLI is
`twmahjong-benchmark`, and the previous local HTTP table runs as `twmahjong-legacy-table`.

- **ARENA-001** — Each started Game has one MatchSession writer. MatchRunner handles automatic
  advances, external seats and transition/round limits. Only Game commits state and events.
  The UI owns synchronization and unlocks during inference. A replaced session cannot commit
  late results. Opaque decision IDs belong to a session and viewer and are absent from replay.
  An outstanding response for another seat remains valid within the same reaction window.
  Engine arbitration remains independent of response order.
- **ARENA-002** — The Agent contract takes only a semantic Observation. A Participant supplies
  a stable ID, version and a zero-argument factory for an isolated agent per game. Only trusted
  application code may construct players or inspect all-seat decision logs. This interface
  assumes trusted local Python plugins and provides no process sandbox.
- **ARENA-003** — Gymnasium with explicit opponents constructs only the three other seats at
  reset. Its unseeded resets draw episode seeds from the environment RNG. Explicit seeds
  reproduce deals. The original opponent_factory path preserves seed-zero resets and seed
  metadata for existing trainers. Neither path passes trainer metadata to a policy.
  PettingZoo retains AEC bookkeeping. OpenSpiel retains its clone/chance protocol.
- **ARENA-004** — Each participant's net score is measured from its own initial score.
  A verified match at the configured boundary counts as completed. Any recorded fallback
  excludes the entire match from ranked averages. Failed matches have no ranked scores.
  Per-decision diagnostics distinguish valid adopted choices from fallback choices.
  The original Qwen statistics remain compatibility fields for legacy batch readers.
