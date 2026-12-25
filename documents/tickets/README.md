# twmahjong Ticket Index

2026-10-19 全量盘点、推荐执行顺序、依赖与交付门槛见 [交付路线](delivery-roadmap.md)。

Tickets are ordered by recommended execution sequence. A prerequisite names completed state; it is
not permission to combine tickets into one change. `draft` tickets become `ready` only when their
rule decisions and prior contract state are complete.

| ID | Title | Status | Prerequisite state | Validation surface | Source coverage |
|---|---|---|---|---|---|
| TWCORE-FOUNDATION-001 | Installable library skeleton | done | Initial repository | Import/build smoke | API-001, API-002, API-010, ARCH-001..007 |
| TWCORE-SPEC-001 | Ratify canonical rule matrix | done | Background and open-decision register exist | Spec review + fixture examples | RULESET-001..012, DEC-001..015 |
| TWCORE-DOMAIN-001 | Canonical tile catalog and physical wall | done | DEC-001 ratified | Unit + conservation fixtures | DOMAIN-001..004, INV-001, INV-002 |
| TWCORE-DOMAIN-002 | Hand, meld, player, and temporary-state contracts | done | Relevant canonical rule sections ratified | Model unit tests | DOMAIN-005..007, DOMAIN-013 |
| TWCORE-DOMAIN-003 | Round/game/action/event/result contracts | done | Lifecycle and result decisions ratified | Contract tests | DOMAIN-008..013, STATE-001, STATE-002 |
| TWCORE-ENGINE-001 | Owned RNG and deterministic wall | done | Canonical wall and shuffle contract complete | Same-seed tests | DET-001..004, RULESET-002 |
| TWCORE-ENGINE-002 | Deal and flower replacement | done | Deterministic wall plus deal/flower decisions | BDD + conservation | RULESET-003, RULESET-004, RULESET-012 |
| TWCORE-ENGINE-003 | Start, reset, draw, discard, and apply | done | Domain contracts and initial deal complete | Facade workflow tests | API-003, API-004, API-006, STATE-001..005 |
| TWCORE-ENGINE-004 | Round and game terminal lifecycle | done | Minimal turn engine works | Terminal workflow tests | API-008, STATE-006, STATE-007, RULESET-011 |
| TWCORE-LEGAL-001 | Authoritative legal-action generation | done | State-machine transitions and rules available | Rule/action matrix tests | API-005, SCOPE-002, STATE-003 |
| TWCORE-REACTION-001 | Reaction window and candidate collection | draft | Legal-action boundary complete | Reaction fixtures | STATE-002, RULESET-005 |
| TWCORE-REACTION-002 | Deterministic reaction arbitration | draft | DEC-007 ratified and candidates modeled | Permutation tests | STATE-008, RULESET-006, DET-002 |
| TWCORE-MELD-001 | Chi and pon transitions | draft | Reactions and DEC-006 complete | BDD + conservation | RULESET-005, DOMAIN-006 |
| TWCORE-KONG-001 | Kong variants and replacement lifecycle | draft | DEC-008 and replacement policy complete | Scenario + invariant tests | RULESET-005, RULESET-012 |
| TWCORE-TEMP-001 | Passed-win and temporary restrictions | draft | DEC-009 ratified | State-transition scenarios | STATE-009, RULESET-007 |
| TWCORE-WIN-001 | Winning-structure validation | draft | DEC-010 ratified and hand model stable | Winning fixture matrix | RULESET-008 |
| TWCORE-SCORE-001 | Pattern detection catalog | done | DEC-011 ratified and wins validate | Pattern fixtures | RULESET-009, ARCH-008 |
| TWCORE-SCORE-002 | Pattern combination and tai calculation | done | Pattern detectors complete | Exclusion/stacking matrix | RULESET-009, ARCH-008 |
| TWCORE-SETTLE-001 | Round settlement | done | DEC-012/013 ratified and scoring complete | Transfer conservation tests | RULESET-010, RULESET-011 |
| TWCORE-SETTLE-002 | Dealer, round, and game progression | done | Round settlement and DEC-002 complete | Multi-round workflow | API-008, RULESET-003, RULESET-010 |
| TWCORE-OBS-001 | Hidden-information-safe observation | done | Game legal-actions/state contracts stable | Privacy/property tests | OBS-001..007 |
| TWCORE-PROTOCOL-001 | Typed events and canonical JSON | done | Event vocabulary and DEC-014 ratified | Schema/round-trip tests | EVENT-001..007, SCOPE-003 |
| TWCORE-REPLAY-001 | Lossless replay reconstruction | done | Protocol and deterministic transitions stable | Equivalence/tamper tests | REPLAY-001..005, INV-008 |
| TWCORE-VALID-001 | Global invariant validator | done | Canonical state locations and wall known | Injected-failure tests | INV-001..012 |
| TWCORE-SIM-001 | Reference agents and M6 simulation gate | done | Full core lifecycle and invariants complete | Deterministic batch report | TEST-006, DEC-015, INV-010 |
| TWCORE-ADAPTER-PZ-001 | Optional PettingZoo AEC adapter | done | Public API/observation stable | Adapter parity tests | SCOPE-001, OBS-007, TEST-007 |
| TWCORE-ADAPTER-GYM-001 | Optional Gymnasium adapter | done | Public API/observation stable | Adapter parity tests | SCOPE-001, OBS-007, TEST-007 |
| TWCORE-ADAPTER-OS-001 | Optional OpenSpiel adapter | done | Public API/observation stable | Adapter parity tests | SCOPE-001, OBS-007, TEST-007 |

## Release sequence

```text
M0: SPEC
M1: DOMAIN
M2: ENGINE-001..004 + LEGAL
M3: REACTION + MELD + KONG + TEMP + WIN
M4: SCORE + SETTLE
M5: OBS + PROTOCOL + REPLAY
M6: VALID + SIM
Post-core: optional adapters
```

Docs remain deferred. Each implementation ticket must keep specs and executable features current;
user/maintainer documentation is a separate post-development workstream.
