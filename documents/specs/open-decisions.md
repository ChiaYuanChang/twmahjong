# Canonical Decision Register

All decisions owned by `TWCORE-SPEC-001` were ratified on 2026-09-02. DEC-016, the
`tw16-mm-2025@2` amendment, was approved on 2026-10-23. The normative behavior lives
in [`rulesets/tw16-mm-2025.md`](rulesets/tw16-mm-2025.md); this register preserves the selected and
rejected alternatives. Later tickets MUST NOT reinterpret these decisions silently.

| ID | Status | Decision | Normative section | Blocks released |
|---|---|---|---|---|
| DEC-001 | ratified | Canonical tile inventory and physical ordering | 1 | DOMAIN-001, ENGINE-001 |
| DEC-002 | ratified | Seats, dealer, scores, match length, progression | 2, 10 | ENGINE-004, SETTLE-002 |
| DEC-003 | ratified | Shuffle and initial deal | 3 | ENGINE-001, ENGINE-002 |
| DEC-004 | ratified | Flowers and replacement draws | 3 | ENGINE-002 |
| DEC-005 | ratified | Self-actions and discard/turn rules | 4 | ENGINE-003, LEGAL-001 |
| DEC-006 | ratified | Chi eligibility and choices | 5, 6 | MELD-001, REACTION-001 |
| DEC-007 | ratified | Reaction priority and winner policy | 5 | REACTION-002 |
| DEC-008 | ratified | Kong variants, robbing kong, replacements | 6 | KONG-001 |
| DEC-009 | ratified | Passed-win trigger, scope, reset | 7 | TEMP-001 |
| DEC-010 | ratified | Winning structures and exceptional wins | 8 | WIN-001 |
| DEC-011 | ratified | Pattern catalog, tai, exclusion, stacking | 9 | SCORE-001, SCORE-002 |
| DEC-012 | ratified | Point transfer and dealer continuation | 2, 10 | SETTLE-001 |
| DEC-013 | ratified | Exhaustion, draw, terminal settlement | 3, 10 | ENGINE-004, SETTLE-001 |
| DEC-014 | ratified | Event privacy and export projections | 11 | PROTOCOL-001, OBS-001 |
| DEC-015 | ratified | M6 seeds, scale, correctness/runtime gate | 12 | SIM-001 |
| DEC-016 | ratified | Version 2: earthly flower chain, exclusion contract | 8, 9 | SCORE-001, SCORE-002, SETTLE-001 |

## DEC-001: Tile inventory and physical identity

- **Chosen behavior:** 144 tiles: 108 suited, 16 winds, 12 dragons, and eight unique flowers.
  Integer physical IDs `0..143` follow the exact catalog formula in ruleset section 1.
- **Rejected alternatives:** 136-tile no-flower wall; duplicate flower copies; string-only physical
  identity; implementation-defined catalog ordering.
- **Source/interpretation:** Approved project interpretation based on the background's
  `Tile`/`TileInstance` separation and standard 42-code inventory.
- **Normal example:** `m1#0` is ID 0 and `white#2` is ID 134.
- **Edge example:** ID 143 is `bamboo_flower`, not a suited bamboo tile.
- **Affected requirements:** RULESET-002, DOMAIN-001..004, INV-001, INV-002.
- **Approval date:** 2026-09-02.

## DEC-002: Seats, dealer, scores, and match progression

- **Chosen behavior:** Input order maps to fixed East/South/West/North seats, East deals first,
  everyone starts at 30,000, and version 1 plays one East round. Dealer retains after dealer win or
  exhaustive draw; otherwise dealer advances. Game ends after North loses dealer tenure or a score
  becomes negative.
- **Rejected alternatives:** Dice-based seating/dealer; zero-score-only accounting; South/West/North
  rounds; fixed hand count that ignores dealer repeats; target-score overtime.
- **Source/interpretation:** Mahjong Masters supplies the 30,000-point tournament baseline;
  one-East-round lifecycle and deterministic seat mapping are approved project interpretations.
- **Normal example:** South wins while East deals, so South becomes dealer at repeat count zero.
- **Edge example:** North dealer wins at repeat two and remains dealer at repeat three.
- **Affected requirements:** RULESET-003, RULESET-010, DOMAIN-008, API-008, STATE-007.
- **Approval date:** 2026-09-02.

## DEC-003: Shuffle and initial deal

- **Chosen behavior:** `twmahjong-wall-shuffle-v1` uses a specified SHA-256 bounded stream and
  descending Fisher-Yates. Four rounds of four tiles are dealt dealer-first, then one extra tile to
  the dealer: 17/16/16/16 before flower replacement.
- **Rejected alternatives:** Python `random.shuffle`; hash-sort shuffling; dice/wall-break modeling;
  one-tile-at-a-time deal; unspecified modulo bias.
- **Source/interpretation:** Approved deterministic project interpretation implementing DET-001..004.
- **Normal example:** Two seed-42 games produce identical wall arrays and initial deal events.
- **Edge example:** a bounded random value in the rejection range is discarded instead of reduced
  modulo the bound.
- **Affected requirements:** RULESET-003, DET-001..004, TEST-004.
- **Approval date:** 2026-09-02.

## DEC-004: Flower and replacement lifecycle

- **Chosen behavior:** Initial flowers replace dealer-first by seat and acquisition order. Flowers
  always reveal immediately; every flower/kong replacement draws from the wall back and chains over
  replacement flowers. Normal draws use the front.
- **Rejected alternatives:** Replacing during packet deal; simultaneous unordered replacement;
  replacement from the front; fixed dead wall; retaining flowers in the concealed hand.
- **Source/interpretation:** Mahjong Masters supplies ordered initial replacement; direction,
  chaining, and exhaustion are approved project interpretations.
- **Normal example:** South replaces two initial flowers before West begins replacement.
- **Edge example:** a replacement flower produces another public flower event and another back draw.
- **Affected requirements:** RULESET-004, RULESET-012, DOMAIN-005, INV-001.
- **Approval date:** 2026-09-02.

## DEC-005: Self-actions and turn/discard rules

- **Chosen behavior:** Dealer starts in self-action with 17 tiles. Later turns draw from the front,
  replace flowers, then offer legal win/concealed-kong/added-kong/discard actions. Any concealed
  non-flower instance may be discarded. Chi/pon callers discard without a front draw.
- **Rejected alternatives:** Mandatory discard of the drawn tile; declared-ready/riichi actions;
  discard before draw; plausible no-op handling for illegal actions.
- **Source/interpretation:** Approved project interpretation constrained by the explicit state machine.
- **Normal example:** after drawing `m5#2`, the player may discard an older concealed tile.
- **Edge example:** an invalid added-kong action changes neither state nor event sequence.
- **Affected requirements:** RULESET-005, API-004..006, STATE-001..005, INV-003, INV-004.
- **Approval date:** 2026-09-02.

## DEC-006: Chi eligibility and choice identity

- **Chosen behavior:** Only the next clockwise seat may chi a suited discard. Every valid sequence
  and exact concealed physical-ID pair is offered separately; the caller then discards without
  drawing.
- **Rejected alternatives:** Chi from any seat; honor chi; resolver-selected sequence; semantic-only
  action that loses physical identity.
- **Source/interpretation:** Approved project interpretation following Taiwanese 16-tile call flow.
- **Normal example:** South may use `m3,m4` to chi East's `m5`.
- **Edge example:** with `m3,m4,m6,m7`, South receives separate `345` and `567` choices.
- **Affected requirements:** RULESET-005, DOMAIN-006, DOMAIN-010, TEST-005.
- **Approval date:** 2026-09-02.

## DEC-007: Reaction priority and multiple winners

- **Chosen behavior:** `win > exposed kong > pon > chi`. Same-category ties use nearest clockwise
  seat from the discarder. Version 1 resolves exactly one winner and ignores response arrival order.
- **Rejected alternatives:** Multi-winner settlement; response-time priority; chi completion before
  later pon; arbitrary enum/dictionary order; pon outranking a legal win.
- **Source/interpretation:** Mahjong Masters supplies win over pon over chi; exposed-kong placement,
  deterministic seat tie-break, and single-winner policy are approved project interpretations.
- **Normal example:** West's pon defeats South's chi on East's discard.
- **Edge example:** South and North both submit win on East's discard; South alone wins.
- **Affected requirements:** RULESET-006, STATE-008, DET-002.
- **Approval date:** 2026-09-02.

## DEC-008: Kong and robbing-kong behavior

- **Chosen behavior:** Exposed, concealed, and added kongs are distinct. Every completed kong takes
  one back replacement. Only an added kong opens a robbing-kong win window; if robbed, the original
  pon remains and no replacement occurs.
- **Rejected alternatives:** Robbing concealed/exposed kong; front replacement; four-kong abort;
  converting the pon before robbing-kong resolution; drawing from both back and front.
- **Source/interpretation:** Robbing added kong follows the selected scoring convention; all other
  lifecycle details are approved project interpretations.
- **Normal example:** an exposed kong records four IDs and exactly one back replacement.
- **Edge example:** a robbed added kong leaves its exposed pon unchanged.
- **Affected requirements:** RULESET-005, RULESET-012, DOMAIN-006, STATE-005.
- **Approval date:** 2026-09-02.

## DEC-009: Passed-win (`過水`)

- **Chosen behavior:** Choosing any non-win response/action while a win is legal blocks every win
  kind until that player completes their next accepted discard. A submitted win displaced by the
  single-winner seat tie-break is not a pass.
- **Rejected alternatives:** Same-tile-only water; lower-tai-only water; self-draw bypass; reset at
  next draw/turn; reconstruction only from event history.
- **Source/interpretation:** Mahjong Masters supplies passed-win until a later discard; applying it to
  all win kinds and resetting on the accepted discard transition are approved deterministic
  interpretations.
- **Normal example:** South passes, later draws and discards, then becomes eligible to win again.
- **Edge example:** another player's pon skips South's expected turn; South remains restricted.
- **Affected requirements:** RULESET-007, DOMAIN-007, STATE-009.
- **Approval date:** 2026-09-02.

## DEC-010: Winning structures

- **Chosen behavior:** Every win is five melds plus one pair over 17 non-flower tiles; kongs occupy
  one meld slot. Heavenly, earthly, and human wins are timing patterns over this same structure.
- **Rejected alternatives:** Seven pairs; thirteen orphans; unconnected hands; flower-only instant
  wins; minimum-tai requirement; arbitrary first-turn wins without a valid hand.
- **Source/interpretation:** Five-meld-plus-pair is the selected 16-tile structure; the limited
  exception set is an approved project interpretation.
- **Normal example:** five valid melds and one identical pair can win by self-draw or discard.
- **Edge example:** seventeen tiles arranged only as pairs are not a version-1 win.
- **Affected requirements:** RULESET-008, DOMAIN-012.
- **Approval date:** 2026-09-02.

## DEC-011: Scoring patterns, stacking, floor, and cap

- **Chosen behavior:** Ruleset section 9 defines 32 machine-readable pattern definitions from 1 to
  16 tai, qualified IDs for repeatable pattern families, explicit exclusions, maximum-tai
  decomposition selection, zero-tai floor, and no cap. Declared ready and flower-only wins are absent.
- **Rejected alternatives:** Unbounded household pattern discovery; 24-tai catalog; implicit
  exclusion by display name; first decomposition wins; blanket 16-tai cap.
- **Source/interpretation:** The selected pattern names/values are a core-oriented subset of Mahjong
  Masters. Exclusion graph, no-cap policy, and deterministic decomposition tie-break are approved
  project interpretations.
- **Normal example:** ordinary concealed self-draw scores 1 + 1 + 1 = 3 before shape patterns.
- **Edge example:** eight flowers score 8, excluding both flower-set and matching-flower entries.
- **Affected requirements:** RULESET-009, ARCH-008, INV-006.
- **Approval date:** 2026-09-02.

## DEC-012: Point conversion and dealer relation

- **Chosen behavior:** Each payer transfer is `1000 + 200 * (pattern_tai + relation_tai)`.
  Relation tai is `1 + 2*repeat_count` when dealer is payer or winner. Discard has one payer;
  self-draw has three. Transfers are zero-sum; no honba exists.
- **Rejected alternatives:** Exponential tai conversion; all players paying a discard win; shared
  loser liability; non-zero-sum bank; honba; cap/debt forgiveness.
- **Source/interpretation:** Mahjong Masters supplies 1000 base, 200 per tai, dealer, and repeat/pull
  concepts; exact zero-sum transfer formula is an approved project interpretation.
- **Normal example:** 4-tai nondealer-to-nondealer discard payment is 1,800.
- **Edge example:** dealer repeat two self-draw of 3 tai charges each opponent 2,600.
- **Affected requirements:** RULESET-010, DOMAIN-012, INV-006.
- **Approval date:** 2026-09-02.

## DEC-013: Exhaustion, draw, and terminal progression

- **Chosen behavior:** Failure of a required front or back draw is exhaustive draw: no score
  transfer, dealer retains, repeat increments. There are no abortive draws or tenpai/noten payments.
- **Rejected alternatives:** Four-wind/four-kong abort; fixed dead wall; noten payments; dealer
  advancement on draw; revealing all concealed hands.
- **Source/interpretation:** Approved project interpretation chosen for a deterministic first ruleset.
- **Normal example:** no reaction to the last discard leads to failed next draw and exhaustive draw.
- **Edge example:** a last back replacement that is itself a flower requires another replacement;
  failure ends the hand immediately.
- **Affected requirements:** RULESET-011, RULESET-012, STATE-006, STATE-007.
- **Approval date:** 2026-09-02.

## DEC-014: Event privacy and export

- **Chosen behavior:** One privileged authoritative replay retains full IDs, seed, and wall order.
  Player/spectator event streams are non-reconstructive allowlist projections: own concealed IDs
  are private, public actions are visible, opponent draws and passed-win state are hidden, and seed
  is never included in those projections.
- **Rejected alternatives:** One globally public full stream; serialize-then-delete redaction;
  exposing seed after game; exposing reaction candidates; hiding public meld IDs.
- **Source/interpretation:** Approved project interpretation implementing EVENT-006 and OBS-001..005.
- **Normal example:** East sees the ID/code East drew; opponents see actor and draw source only.
- **Edge example:** a private passed win does not reveal the candidate or restriction to spectators.
- **Affected requirements:** EVENT-006, OBS-001..005, INV-009.
- **Approval date:** 2026-09-02.

## DEC-015: Simulation scale, seeds, and budget

- **Chosen behavior:** M6 runs seeds `0..99_999`, deterministic per-seat agents, a 10,000-transition
  per-game limit, fixed smoke digests, zero correctness failures, and a 60-minute reference budget
  on CPython 3.13 with four workers/8 GiB. Reference agents select deterministically from
  `observation.legal_actions` using win-first + meld/proto-meld heuristic evaluation and break ties
  across canonically sorted actions using the `twmahjong/reference-agent/v1\0` SHA-256 stream
  seeded with `4*s + seat_index` (clarified 2026-12-21 after probing proved pure uniform-random
  discards loop in exhaustive draws retaining the dealer and exceed 10,000 transitions).
- **Rejected alternatives:** Pure uniform-random discards over all actions (never completes East-round
  dealer rotation within 10,000 transitions); random unrecorded seed samples; success percentages
  below 100%; no transition bound; machine-independent hard timing; simulation without replayable
  agent choices.
- **Source/interpretation:** Background target of 100,000+ games plus approved project budget and
  deterministic seed contract; heuristic baseline reference policy approved by owner in `Reply / A-001`.
- **Normal example:** worker reordering leaves every per-seed digest unchanged.
- **Edge example:** one 10,000-transition nonterminal game is one deadlock and fails the gate.
- **Affected requirements:** TEST-006, INV-010, DET-001..004.
- **Approval date:** 2026-09-02 (amended 2026-12-21).

## DEC-016: Version 2 scoring amendment

- **Chosen behavior:** Bump the ruleset to `tw16-mm-2025@2`. `earthly_win` follows the first
  live-front draw's flower-replacement chain and excludes `supplement_win`. Mutually exclusive
  pattern candidates supplied together are invalid input; exclusion edges implement the spec's explicit
  exclusion rules, including redundant defensive edges for patterns that cannot legally co-occur.
  `excluded_by` names the retained dominator with the most tai, then the smallest ID, and is part of the scoring contract. A replacement draw that empties the
  wall does not make the following discard `last_discard`.
- **Rejected alternatives:** Recording the earthly-win change as a version-1 clarification (it
  changes 1 tai into 16 for the same position); keeping the literal live-draw-only reading;
  deduplicating mutually exclusive inputs; leaving `excluded_by` to implementation order.
- **Source/interpretation:** Mahjong Masters lists only chi, pon, and exposed kong as earthly-win
  disqualifiers; section 8 already follows the flower chain for `heavenly_win`; the version-1 graph
  already had `earthly_win` exclude `supplement_win`, an edge reachable only under this reading.
  Decided in the M4 scoring/settlement review.
- **Normal example:** a nondealer's first live draw is a flower, the replacement completes the hand,
  and no call has happened: `earthly_win` 16 scores and `supplement_win` is excluded.
- **Edge example:** earthly win with five concealed triplets excludes `concealed_hand` with
  `excluded_by = earthly_win` (16 tai beats 8); version 1 recorded `five_concealed_triplets`.
- **Affected requirements:** RULESET-001, RULESET-008, RULESET-009, ARCH-008.
- **Approved by:** the project owner.
- **Approval date:** 2026-10-23.

## Change control

Changing a chosen behavior requires a new ruleset version unless the change is proven
behavior-preserving. Editorial clarification MUST retain these IDs and add an approval note; it
must not alter examples, legal actions, scoring, settlement, privacy, or deterministic outputs.
