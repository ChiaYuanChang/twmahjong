# Domain Model Specification

## Identities and locations

- **DOMAIN-001:** `Tile` represents semantic identity; `TileInstance` represents one physical tile.
- **DOMAIN-002:** Every physical instance ID MUST be unique within a game.
- **DOMAIN-003:** Every physical tile MUST occupy exactly one tracked location.
- **DOMAIN-004:** A ruleset owns the canonical tile catalog and wall composition.

Tracked locations include the draw/replacement piles, concealed hands, melds, discards, flowers,
and any explicitly modeled transient claim/draw slot.

## Player and round state

- **DOMAIN-005:** A hand MUST distinguish concealed physical tiles, melds, and flowers.
- **DOMAIN-006:** A meld MUST retain its kind, physical tile IDs, and source seat when applicable.
- **DOMAIN-007:** `PlayerState` MUST contain private hand state, public discards/score, and explicit
  temporary rule state.
- **DOMAIN-008:** `RoundState` MUST contain an explicit phase, dealer, turn owner, and wall
  partitions, and MUST expose its decision context and terminal flag. Both are derived, not
  stored: `SELF_ACTION` is a player decision for `turn`, `REACTION` is a reaction decision for
  the reaction window's eligible actors when candidates exist, or an automatic decision when
  that window is empty. `GAME_END` is terminal, and every other phase is automatic; `ROUND_END` and `GAME_END` are terminal for the round. `RoundState.turn` MUST
  identify the seat owning the current turn or automatic draw/replacement operation, including
  automatic phases with no decision actor. During `REACTION`, `turn` MUST identify the
  discarder or added-kong proposer named by the pending trigger (INV-011).
- **DOMAIN-009:** `GameState` MUST be authoritative and contain everything required for transition
  and replay verification. It records `next_event_sequence`, not the event log: `Game` owns the
  ordered log and each `Transition` carries only the events it emitted, so state construction
  cost does not grow with game length.

## Actions, events, and results

- **DOMAIN-010:** Actions MUST be semantic typed variants such as discard, chi, pon, kong, win,
  and pass. Each action MUST retain an explicit `kind` field in its model representation;
  parsing action unions MUST select the variant by this discriminator rather than field shape.
  A win is the single `win` kind; its `source` distinguishes self-draw, discard, and rob-kong.
  A reaction window stores collected responses as semantic actions whose `actor` is the
  responding seat.
- **DOMAIN-011:** Events MUST be ordered, versioned semantic records with event-specific typed
  payloads. The envelope `actor` is the only record of the acting or receiving seat: it is
  required for flower, draw, discard, chi, pon, kong, added-kong proposal, pass, and win
  events, forbidden for all other kinds, and payloads do not repeat it. A claimed meld's actor
  MUST differ from its `claimed_from` seat, and a win event's actor MUST be its winner.
- **DOMAIN-012:** Winning legality, scoring result, settlement result, round result, and game result
  MUST remain distinct types.
- **DOMAIN-013:** Cross-boundary contracts MUST be immutable or treated as immutable.
  `Hand` and `Transition` MUST validate their nested values and store collection inputs as
  immutable tuples, without retaining caller-owned mutable lists.

The game terminal flag is derived from the `GAME_END` phase. `ROUND_END` is terminal for the
round but does not itself terminate the game. Result presence by phase is INV-012.

## Validation left to rulesets

Base data types do not decide tile counts, legal ranks, meld legality, hand size, or scoring. Those
constraints belong to a versioned ruleset and its validators so future variants can reuse the
semantic contracts without weakening the canonical implementation.

Model construction failures use Pydantic `ValidationError`; model validators raise `ValueError`.
Package exceptions such as `InvalidTileCatalogError` are raised by explicit operations outside
model construction. `RulesetDescriptor` is a core value; domain state and event values must not
depend on policy modules.

Model validators check only that one value is well-formed on its own: discriminators, field
bounds, meld provenance, decision-context cardinality, reaction-window responses, and result
presence by reason. Facts derivable from other fields are properties, not stored fields.
Invariants that relate parts of the aggregate state (phase-scoped windows and triggers, turn
ownership, terminal results, sequence continuity) belong to VALID-001, because
`model_copy(update=...)` skips model validators.

Added-kong meld indexes MUST be nonnegative in actions, pending state, and proposal events.
Index bounds against the current hand remain the responsibility of engine validation.
