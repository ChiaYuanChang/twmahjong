# State Machine Specification

## Declared phases

```text
GAME_START -> ROUND_START -> DEALING -> FLOWER_REPLACEMENT
                                     -> DRAW -> SELF_ACTION
SELF_ACTION -> DISCARD | KONG_REPLACEMENT | ROUND_END
DISCARD -> REACTION
REACTION -> DISCARD | KONG_REPLACEMENT | DRAW | ROUND_END
ROUND_END -> ROUND_START | GAME_END
```

The canonical ruleset may refine automatic sub-transitions but MUST NOT infer phase only from
event history.

## Transition requirements

- **STATE-001:** Each state MUST name exactly one explicit phase.
- **STATE-002:** Each nonterminal state MUST identify a player decision, reaction window, or
  automatic environment transition.
- **STATE-003:** Only actions returned by the authoritative legal-action generator may mutate
  state.
- **STATE-004:** Applying one accepted action MUST atomically update state and append ordered events.
- **STATE-005:** Automatic effects caused by an accepted action MUST be deterministic and included
  in the same transition boundary or in explicitly defined automatic transitions.
- **STATE-006:** A terminal round MUST reject further round actions.
- **STATE-007:** Round end and game end MUST be separate transitions.
- **STATE-008:** Reaction priority MUST depend only on ruleset policy and seat order, never response
  timing or collection order.
- **STATE-009:** Temporary restrictions MUST declare their trigger, effect, and reset transition.

## Minimal lifecycle

M2 covers seeded start, canonical deal, draw, discard, turn rotation, and wall-exhaustion handling.
M3 adds flowers, chi, pon, kong, win, pass, reaction arbitration, and temporary restrictions.

## Explicit automatic boundaries in the minimal engine

An empty discard-candidate window is still represented by `REACTION` with a pending discard and
matching trigger sequence. Its decision is automatic; `advance()` clears the window and performs
the next front draw and flower replacements atomically. Nonempty windows retain reaction ownership
until every eligible seat submits one response; complete windows resolve on `advance()`. No pass is legal solely to drive an empty window.

`ROUND_END` has an automatic decision for explicit progression while all round actions are blocked.
`GAME_END` has a terminal decision. Progression starts a new dealt round or emits `game_ended` from
an existing terminal outcome; it never calculates settlement.

## Authoritative legal-action generation (LEGAL-001)

The canonical ruleset's `generate_legal_actions(state, player)` is the sole legality policy.
`Game.legal_actions` delegates through the ruleset; `Game.apply` checks membership before dispatch.
All automatic and terminal phases offer an empty tuple. `SELF_ACTION` offers choices only to the
turn owner; `REACTION` offers choices only to eligible seats that have not responded, with matching
trigger metadata. A seat without a physically satisfiable claim or win receives no pass-only window.

Choices are immutable and ordered by win, concealed kong, added kong, exposed kong, pon, chi,
discard, then pass. Within a category physical IDs are ascending, including all physical chi/pon
combinations. No wall availability condition suppresses kongs: replacement failure belongs to the
transition, which ends the hand as an exhaustive draw.

Generation delegates winning structure and context eligibility to WIN-001, including passed-win
restrictions and deterministic decomposition evidence. Discard, reaction collection, resolved chi/pon and kong application are implemented.
Winning terminal application remains deferred to settlement: submitting a self-win or advancing
a selected reaction win raises `FeatureNotImplementedError` without changing state or events. Generating candidates never opens or resolves a reaction window.

Initial dealer winning-tile provenance (approved 2026-10-17):

`RoundState.initial_dealer_tile_instance_id` starts with the dealer's extra seventeenth dealt
physical tile. If that tile is a flower, only its own replacement chain advances this ID until a
non-flower is obtained. Replacing other dealer flowers or another seat's flowers does not change
it. `last_draw` continues to describe the chronological most recent draw. Before any meld exists,
the dealer's initial self-draw declaration uses the tracked extra tile. The first accepted discard
or subsequent live draw clears this initial provenance; new rounds initialize it afresh.

## Reaction collection (REACTION-001)

Accepted discards and proposed added-kong triggers open a ruleset-derived window. Seats without
non-pass choices are unavailable and owe no response. Each eligible seat submits exactly one
current legal choice, including an explicit pass. Every response emits one actor-scoped event:
`reaction_passed` for a pass, otherwise `reaction_claimed` carrying the exact submitted action, so
partial windows and displaced claims replay exactly; both are private until resolution. Responses are stored in fixed seat order;
`pending_actors` excludes responded seats and `complete` means no responses remain outstanding.
Collection does not apply a meld or choose a winner. Complete windows are automatic boundaries.

## Reaction arbitration (REACTION-002)

A complete window resolves through the ruleset using only trigger source and typed responses.
Version 1 selects exactly one response by win, exposed kong, pon, chi, then clockwise distance
from the trigger seat. Passes do not compete; an empty/all-pass set returns no selected action.
`advance()` closes all-pass discard windows and draws for the next seat. Selected actions are
applied by their respective meld/kong/win transition boundaries; resolution itself is pure.

## Resolved chi/pon calls (MELD-001)

Only the selected response from a complete current window may apply. `Game` is the validation
boundary: every response was a member of the authoritative legal actions when collected and state is
immutable until `advance()`, so the call transition does not re-derive legality. It removes the exact
contributed concealed IDs and claimed discard, then records one meld with source seat and claimed
physical ID.
Control moves to the caller's `SELF_ACTION` required-discard window without a draw; draw provenance
is cleared so this call cannot offer a self-draw win. Pending discard and reaction state are closed.

## Passed-win transitions (TEMP-001)

A voluntary non-win action while a win is offered sets the actor's explicit `passed_win` flag.
`Game.apply` records this once, before the declining action's own events, for responses, kongs and
discards alike; a response records it even when later displaced. Submitting a win
never sets the flag, including a win displaced by the single-winner seat tie-break. An accepted
discard clears only its actor's flag after the discard event. Declining a self-win by discarding
therefore emits set, discard, clear in that order. Draws, calls, kong declarations and other seats'
actions do not clear it; a fresh round initializes unrestricted player state.
`passed_win_changed` records actor and exact boolean value for authoritative replay and is private
under the ruleset's existing temporary-state privacy policy.

## Winning validation (WIN-001)

`validate_win(state, action)` is pure and returns a stable reason plus every semantic decomposition
of five meld slots and one pair. Identical copies are interchangeable: physical evidence distinguishes
only the group holding the winning tile and otherwise uses ascending physical IDs. Existing kongs occupy one slot. Flowers remain separate bonuses;
no seven-pairs, orphan, unconnected or flower-only structure is accepted. Context identifies the
current dealt/drawn, discarded or proposed added-kong tile. Existing meld shapes, physical ID
uniqueness, tile count and passed-win restrictions are checked. A triplet completed by an external
winning tile is exposed in decomposition evidence. Validation neither scores timing patterns nor
applies a win; scoring and terminal win application remain in subsequent tickets.

## Kong lifecycle (KONG-001)

Concealed kongs commit directly without a robbing window. A selected exposed kong consumes its
source discard and three exact concealed IDs. A committed kong enters `KONG_REPLACEMENT`, emits
`kong_declared`, draws once from the wall back with source `kong_replacement`, then completes any
back flower chain in the same atomic transition. Success returns to `SELF_ACTION`; exhaustion ends
the round without scoring. Replacement provenance permits a subsequent self-draw win or another kong.

An added-kong declaration emits `added_kong_proposed` and opens a win/pass-only reaction window.
The pon and fourth tile stay in their original physical locations. Only a complete no-win result
may upgrade the pon, preserve its original claim provenance and take a replacement; the proposal was
validated when submitted and nothing can move those tiles while the window is open. A selected
rob-kong win keeps the pon and fourth tile intact and draws nothing; terminal winning-tile transfer,
win event, scoring and settlement are handed to SETTLE-001 rather than fabricated here.
