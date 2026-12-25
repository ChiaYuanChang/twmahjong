# Public API Specification

## Stable entry point

```python
from twmahjong import Game, Taiwanese16, __version__

game = Game(ruleset=Taiwanese16(), seed=42)
state = game.start()
```

The public surface remains semantic and framework-neutral. `Taiwanese16` is the canonical ruleset class,
with descriptor `tw16-mm-2025@2`. `TW16MM2025` remains a compatibility alias.

## Required contracts

- **API-001:** `import twmahjong` MUST succeed with only core dependencies installed.
- **API-002:** `Game.create(ruleset=..., seed=...)` and direct construction MUST be supported.
- **API-003:** `start()` and `reset(seed=...)` MUST produce reproducible initialization.
- **API-004:** `current_actor()` MUST distinguish player, reaction, automatic, and terminal windows.
- **API-005:** `legal_actions(player)` MUST return immutable semantic actions.
- **API-006:** `apply(action)` MUST validate then atomically transition and emit semantic events.
- **API-007:** `observe(player)` MUST return a semantic observation, not `GameState`.
- **API-008:** round terminal/result and game terminal/result MUST be separate methods.
- **API-009:** Internal RL action IDs, tensors, and external framework types MUST NOT appear in the
  core public API.
- **API-010:** Unimplemented declared behavior MUST fail explicitly; it MUST NOT return plausible
  dummy game values.

## Compatibility

Breaking public Python API changes require an engine major-version change. Ruleset or protocol
changes alone do not require an engine major version when the Python API remains compatible.

## Minimal engine lifecycle (ENGINE-001..004)

- Initialization requires an explicit unsigned 64-bit integer seed. Construction may remain
  unstarted with `seed=None`; `start()` then raises `ValueError` instead of inventing entropy.
- `start()` initializes once; another `start()` raises `ValueError`. `reset(seed=...)` initializes
  a fresh owned RNG and clears the event log. `reset()` reuses the current seed.
- `state` and `events` expose immutable privileged engine values, not player observations.
  Initial player IDs are the four fixed seat values, and game IDs use
  `<ruleset_id>:<ruleset_version>:<seed>` as a deterministic replay label, not a globally unique ID.
- `apply(discard)` leaves the state in `REACTION`. At this milestone advanced candidates are not
  implemented, so its candidate window is empty, the decision is automatic, and no pass is offered.
- `advance()` executes an explicit automatic boundary: resolve an empty discard window and draw
  for the next seat, or consume a completed round result. It rejects player windows with
  `InvalidActionError` and completed games with `TerminalStateError`.
- `current_player()` raises `InvalidActionError` when there is no sole player decision.
- A failed required draw ends at `ROUND_END`; it does not silently start another round. A later
  explicit `advance()` retains the dealer and increments the repeat count for an exhaustive draw.
  The next wall consumes the same game's owned shuffle stream; reset restarts that stream.
- Terminal progression consumes completed settlement without recalculating scores or transfers.
  `ROUND_END` and `GAME_END` remain separate transitions.
- `round_result()` and `game_result()` raise `ValueError` until their corresponding result exists.
  Round actions are rejected after either terminal phase, with state and events untouched.

## Winning and settlement lifecycle (SCORE-001..002, SETTLE-001..002)

- `apply(win)` in a self-action window validates and scores all legal decompositions, calculates
  settlement, and atomically commits scores and the round result. It ends at `ROUND_END`.
- A discard or rob-kong `apply(win)` records a reaction response. Once every candidate responds,
  `advance()` arbitrates and applies the selected winner using the same atomic settlement path.
- Winning output records the selected decomposition and source; final scoring includes canonical
  pattern IDs, tai, evidence, and explicit exclusion reasons. Settlement independently records
  each payer, receiver, points, pattern tai, relation tai, and dealer continuation.
- A subsequent `advance()` continues/rotates the dealer and starts the next wall from the owned
  deterministic stream, or ends the game under RULESET-010. Negative scores take precedence over
  the next deal. The immutable `game_result()` contains settled scores, fixed-seat tie ranking,
  and the number of completed hands.
- Exhaustive draw continues to have no settlement object and no point transfers. Its next
  `advance()` retains the dealer and increments the repeat count.

## Optional application APIs

`twmahjong.arena` provides Agent, Participant, MatchSession, MatchRunner, DecisionRequest,
DecisionResponse, DecisionDiagnostics and StopReason. The caller starts Game and gives its
session exclusive write access. A runner returns INPUT at an external seat (None). Obtain
the pending request with `session.request()` and pass a response with the same decision ID
to `session.submit()`. Limits are absolute counts since session creation.

`twmahjong.adapters.policy.PolicyAgent` accepts a synchronous callable from NumPy observation
tensors to a masked integer action ID. The optional Gymnasium constructor accepts
`opponents`, `llm_clients`, `policy_factories` and a privileged `opponent_recorder`.
The workbench provides a separate benchmark that accepts four distinct Participants.
