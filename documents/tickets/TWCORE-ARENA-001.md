# TWCORE-ARENA-001 — Shared match execution and mixed training opponents

## Scope

Extend the outer application layer after TWCORE-OBS-001, TWCORE-ADAPTER-GYM-001
and TWCORE-ADAPTER-PZ-001. Preserve ARCH-001 through ARCH-008 and OBS-001 through OBS-007.
See [architecture](../specs/architecture.md) and the mixed-play scenarios in `twmahjong-lab`.

## Acceptance

- [x] The UI, benchmark, Gymnasium and PettingZoo use the same session and runner.
- [x] Agent factories, observation-only chat harnesses and masked policies can share a table.
- [x] Matched seeds and actions preserve state and event parity, including reactions and round boundaries.
- [x] A replacement table rejects a stale decision ID even for an identical deal.
- [x] The headless workspace package records individual participant outcomes and excludes assisted
  games from ranking. Existing CLI layouts and replay files remain usable.
- [x] Run offline mixed-opponent episodes and check learner inputs, legal masks and reward conservation.

## Forbidden side effects

Do not change rule, settlement, RNG or replay semantics. Do not import an ML framework in the
engine, pass hidden state to players, load arbitrary checkpoints from HTTP requests or require
a service to run an offline experiment. Training algorithms and production deployment remain separate.

## Verification

Run `uv run --all-extras pytest`, `uv run ruff check .`, `uv run ruff format --check .`
and `uv build` in the engine. Run the integration suite and
`uv run --extra gymnasium python training/mixed_episode.py` in `twmahjong-lab`.
