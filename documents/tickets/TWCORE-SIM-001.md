# TWCORE-SIM-001: Reference Agents and M6 Simulation Gate

## Goal
Complete the approved deterministic game count with reference agents, zero invariant failures, and zero deadlocks.

## Source Contracts
- `../specs/acceptance-strategy.md`: TEST-006.
- `../specs/determinism-and-invariants.md`: INV-010 and M6 gate.
- `../specs/open-decisions.md`: DEC-015.
- `../features/protocol_replay_and_validation.feature`: simulation scenario.

## Prerequisite State
Complete core lifecycle, legal actions, observations, results, and invariant validation are stable.

## Scope
Included:
- Deterministic reference/random agent, per-game step guard, seed allocation, batch report, failure replay capture.

Excluded:
- Learning agents, parallel/distributed training, performance claims beyond the approved gate.

## Boundaries
Owns:
- Reference agent implementation and `validation/simulator.py`.

Does Not Own:
- Rule fixes discovered by the run; those receive targeted regression tickets.

## Implementation Notes
Agents choose only from supplied semantic legal actions using an explicitly seeded source. Persist
or print reproducible nonsecret failure inputs and replays, not opaque stack traces alone.

## Definition of Done
- Approved seed set/count completes.
- Report records versions, seeds/count, completions, invariant failures, and deadlocks.
- Failures are reproducible from captured replay/seed and block M6.

## How to Eval
- Run the approved M6 command twice and compare aggregate/failure outputs; replay any captured failure.

## Acceptance Checklist
- [x] Reference agents never implement rule legality.
- [x] Step/deadlock guards are explicit.
- [x] Approved run completes with zero failures/deadlocks.
- [x] Determinism and failure-replay checks pass.
- [x] Specs/features remain synchronized; user docs remain deferred.

## Forbidden Side Effects
- Do not add PPO/DQN/training code.
- Do not bypass invalid states to finish the count.
- Do not silently retry with different seeds.

## Test Plan
- Unit tests: deterministic action selection and report accounting.
- Integration/workflow tests: small CI batch plus approved M6 batch.
- Manual smoke checks: replay one fixed seed end to end.

## Persistent Doc Updates
None outside development specs.

## Handoff Notes
Core M0-M6 is acceptance-ready; optional adapters and post-development docs may begin.

## Implementation verification & M6 gate report (2026-12-21)

- Implemented `ReferenceAgent` (amended DEC-015 win-first + meld/proto-meld heuristic with `twmahjong/reference-agent/v1\0` SHA-256 tie-breaking), `ReferenceStreamRNG`, and `canonical_action_sort_key` in `src/twmahjong/agents/reference.py`, plus `simulate`, `run_reference_simulation`, `SimulationReport`, `SeedDigest`, and `SimulationFailure` in `src/twmahjong/validation/simulator.py`.
- Applied semantic-preserving optimizations in `winning.py`, `actions.py`, `state.py`, `game.py`, `observation/projection.py`, `invariants.py`, and `simulator.py`; verified `953 passed` (`pytest`), `ruff check .`, `ruff format --check .` (128 files), and differential equivalence tests.
- 4-worker reference benchmark (1,000 games `0..999`): `1000/1000` completed in `21.616s` (`524,277` transitions; projected `36.0m` for 100,000 games, under the 60-minute reference budget).
- **Formal M6 Gate (run twice at commit `43cb246c28bd407535c7a91178de93c290155171`):**
  - Environment: engine `0.1.0`, ruleset `tw16-mm-2025@2`, protocol `0.1`, Python `3.13.18`, `macOS-27.3-arm64-arm-64bit-Mach-O`.
  - Run 1 (`workers=16`, seeds `0..99999`): `100,000/100,000` completed, `0` invariant failures, `0` deadlocks, `0` unhandled exceptions, `53,142,553` transitions, `845.68s`.
  - Run 2 (`workers=12`, seeds `0..99999`): `100,000/100,000` completed, `0` invariant failures, `0` deadlocks, `0` unhandled exceptions, `53,142,553` transitions, `1044.39s`.
  - Smoke digests (identical across Run 1 and Run 2):
    - `0`: 589 transitions | events `6093a34b6a4fac3554bf4c5e5f3b8bb771318ae96b5bd225e9d88fef78e8a84e` | result `3cd305950886826a0d96767b9ddbb787e81c7254d49a93a79aed43d652b1bcbb`
    - `1`: 677 transitions | events `d3e6d93630b41e9ac1589e1887f8ecd070dd5ba7546d8518d2f8a0a31a1387d7` | result `e4993d43805008a1d945bd301fbdfab76b0e34ddb62020f28f8ad7ae2d277a00`
    - `2`: 454 transitions | events `28afbfe7dffb40574029acdcf6d98d400621d17df32cff1a59ea2ee879a5e4d2` | result `b9dce346a39cf5b0a37d038b5a4078132504f8265818137bce18a0588d4881a9`
    - `3`: 362 transitions | events `b481f27a019637f4363d420ddb3c35d4b3f47c3c12511bf572d88f264f6bfef0` | result `55aa2be885011c0c5186aa5ca148920a1b285b9b76942471a71125d8db1bdde0`
    - `42`: 434 transitions | events `f2c2784fcea105287c5c627041a5eb1ac52f6d2c82d70589254b0df9d2e2fff3` | result `e323f91de1e55e0a836c3b9d45a0cbbeda37b552cbe7bb516526b0435e052f35`
    - `255`: 563 transitions | events `2b50bc4691562efff4545255816482232acb8ee71242f23a4ef8e5590ed591fc` | result `b3b8b8ae3e639831404470863052de016c5f83082c063b158b95f6473bbe498d`
    - `1024`: 775 transitions | events `cad7b28d1a8513054b7673d3b995aadbf92656e95203837d5a4559c30d94cf1b` | result `c5dfe1ecaf240aab84cd91e82d24225161e2b0756fee6a8fb07d80a3aac15a16`
    - `65535`: 746 transitions | events `63f013e6cc769cd18322c3cf352fcc49c8d7a105d95d3c4d2779f9e70f655947` | result `e7a3a7a1cfca56a43bc58ebeace90335ffbe3607cc166dc2fd45114de1f9e490`
    - `99999`: 783 transitions | events `f75064f7afb63a772be7fda81435408ff62485a0ff79f8ff306c548e774d3319` | result `db79f05cc24f830777b9b1472c44348495cc666c7eda0e64c9d3d0fd34000bc4`
