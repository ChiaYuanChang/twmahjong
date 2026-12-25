# Determinism and Invariants Specification

## Determinism contract

Given the same engine version, ruleset identity, seed, and accepted action sequence, the engine MUST
produce the same wall, initial hands, replacement draws, events, final state, and settlement.

- **DET-001:** Randomness MUST come from an engine-owned seeded source.
- **DET-002:** Global random functions, wall-clock time, thread scheduling, network timing, hash
  iteration order, and bot response order MUST NOT influence rule outcomes.
- **DET-003:** Resetting with the same seed MUST reproduce initialization.
- **DET-004:** Tests MUST compare full semantic outputs, not only final scores.

## Required invariants

- **INV-001:** Every physical tile instance exists in exactly one location.
- **INV-002:** The wall contains exactly the canonical inventory; no impossible extra copy exists.
- **INV-003:** A player acts only in an eligible decision window.
- **INV-004:** An invalid action changes neither state nor events.
- **INV-005:** A terminal round/game accepts no further action.
- **INV-006:** Scoring and observation construction do not mutate full state.
- **INV-007:** Event sequence is contiguous and ordered, and `GameState.next_event_sequence` is one
  past the last emitted sequence.
- **INV-008:** Replay reconstruction is semantically equivalent to original state.
- **INV-009:** Player observations contain no hidden physical tile instances.
- **INV-010:** The state machine cannot deadlock in a nonterminal state with no automatic
  transition and no legal action.
- **INV-011:** Phase-scoped round state is consistent: a reaction window exists only during
  `REACTION`, and `REACTION` has exactly one pending discard or added-kong trigger whose player
  is `turn` and whose event sequence opened the window.
- **INV-012:** Terminal results agree with phase and settlement accounting: `RoundState.result`
  exists only in `ROUND_END` or `GAME_END`, `GameState.result` exists only in `GAME_END`,
  total player scores remain conserved at `120_000`, and `tw16-mm-2025` point transfers
  (`1_000 + 200 * (pattern_tai + relation_tai)` and dealer `relation_tai = 1 + 2 * repeat_count`)
  match `ScoringResult`, player balances, and recorded `score_settled` events.

Invariant validation reports failures; it MUST NOT repair state. M6 requires the approved large-run
count (background target: 100,000+) with zero invariant failures and zero deadlocks.

## Implemented wall ownership (ENGINE-001)

`core.wall.WallRNG` belongs to one game/reset and implements the ratified bounded SHA-256 stream.
The wall has one ordered sequence: live draws consume its front and replacements consume its back.
There is no reserved partition. Seed 42's full 144-ID ordering and approved fingerprint are checked
in `tests/core/test_engine.py`, including fresh-process comparison and global RNG isolation.
Compatibility is scoped to the engine version, ruleset identity, and `twmahjong-wall-shuffle-v1`;
no additional cross-engine-version guarantee is made.
