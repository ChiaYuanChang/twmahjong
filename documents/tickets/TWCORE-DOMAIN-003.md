# TWCORE-DOMAIN-003: Round, Game, Action, Event, and Result Contracts

## Goal
Finalize typed contracts for the full state machine and all public transition inputs/outputs.

## Source Contracts
- `../specs/domain-model.md`: DOMAIN-008..013.
- `../specs/state-machine.md`: STATE-001, STATE-002.
- `../specs/public-api.md`: API-004, API-008.

## Prerequisite State
Lifecycle, reaction, winning, and result shapes are ratified; player-state contracts are complete.

## Scope
Included:
- Round/game state fields, semantic action variants, base event envelope, scoring/settlement/result
  types, decision context, and transition envelope.

Excluded:
- Event wire payload implementation and behavior.

## Boundaries
Owns:
- Remaining modules under `core/` and compatibility of `Game` method annotations.

Does Not Own:
- Ruleset algorithms, serialization, or adapter encodings.

## Implementation Notes
Remove placeholder/generic fields where the ratified contracts allow precise types. Ensure every
nonterminal phase can represent its expected decision context.

## Definition of Done
- All canonical states/actions/results are representable without cross-boundary loose dictionaries.
- Type contracts distinguish round/game terminal outcomes and scoring/settlement.
- Values are immutable and equality-safe for determinism tests.

## How to Eval
- Type-check/construct one fixture for every phase, action variant, event kind, and result kind.

## Acceptance Checklist
- [x] Every declared phase has sufficient typed state.
- [x] Every semantic action has a typed variant.
- [x] Results remain separated by concern.
- [x] Contract tests cover construction and equality.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not implement transitions or legality.
- Do not introduce RL action IDs.
- Do not embed full state in observations or events.

## Test Plan
- Unit tests: constructors, equality, immutability, exhaustiveness checks.
- Integration/workflow tests: Public facade annotations/imports.
- Manual smoke checks: represent one state per phase.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
Engine implementation can depend on stable immutable input/output contracts.

- Automatic draw/replacement phases carry an explicit `turn`; `RoundState.decision` and
  `is_terminal` are derived from phase, `turn`, and the reaction window. ENGINE-002 owns initial
  flower-processing traversal and turn updates.
- `ADDED_KONG_PROPOSED` records the fourth tile before rob-kong resolution; `KONG_DECLARED`
  records a committed kong. `HAND_SCORED` records pure scoring before `SCORE_SETTLED` transfers.
- Progression uses the following `ROUND_STARTED` or `GAME_ENDED` boundary; PROTOCOL-001 and
  ENGINE-004 must validate the terminal order: win, scoring, settlement, round end, progression.
- OBS-001/PROTOCOL-001 own the public `reaction_window_closed` projection and concealed-kong
  public meld shape; an authoritative reaction response must not be exposed directly.
- ENGINE-003 may build states with `model_copy(update=...)`; it skips model validators, so
  aggregate consistency is checked by VALID-001 (INV-011, INV-012) in tests and simulation.
- Event payloads carry no actor; `Event.actor` is the single acting/receiving seat. Win actions
  use one `win` kind with `source`.
- `GameState` keeps `next_event_sequence` instead of the event log; `Game` appends each
  `Transition.events` to its own log and advances the counter in the same transition.
