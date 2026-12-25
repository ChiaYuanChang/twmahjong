# twmahjong Development Specifications

This directory is the implementation source of truth for the core library. It is not the
post-development user documentation set.

## Reading order

1. [`project-scope.md`](project-scope.md)
2. [`architecture.md`](architecture.md)
3. [`public-api.md`](public-api.md)
4. [`domain-model.md`](domain-model.md)
5. [`state-machine.md`](state-machine.md)
6. [`rulesets/tw16-mm-2025.md`](rulesets/tw16-mm-2025.md)
7. [`event-protocol-and-replay.md`](event-protocol-and-replay.md)
8. [`observation.md`](observation.md)
9. [`determinism-and-invariants.md`](determinism-and-invariants.md)
10. [`acceptance-strategy.md`](acceptance-strategy.md)
11. [`open-decisions.md`](open-decisions.md)

## Requirement language

`MUST`, `MUST NOT`, `SHOULD`, and `MAY` are normative. Requirement IDs are stable references
used by feature scenarios and implementation tickets.

The source background remains [`../../twmahjong-background.md`](../../twmahjong-background.md). If the
background and a ratified specification conflict, stop implementation and record the decision in
`open-decisions.md`; do not silently choose one.

## Current status

- Package skeleton: complete.
- Web workbench and shared storage specifications live in the separate `twmahjong-lab` repository.
- M0–M6 core lifecycle, legality, replay, observations and validation implemented.
- Optional adapters and shared Arena are available. See [TWCORE-ARENA-001](../tickets/TWCORE-ARENA-001.md).
- Canonical ruleset decisions: `tw16-mm-2025@1` ratified by `TWCORE-SPEC-001` on 2026-09-02;
  `tw16-mm-2025@2` approved through DEC-016 on 2026-10-23.
