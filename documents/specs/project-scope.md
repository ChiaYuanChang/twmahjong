# Project Scope

## Goal

`twmahjong` is a deterministic, versioned, testable, framework-neutral Python library for
Taiwanese 16-tile Mahjong. It is the single authority for legality and state transitions used by
UIs, bots, replay tools, research environments, and future RL adapters.

## In scope

- One canonical versioned ruleset: `tw16-mm-2025@2`.
- Semantic tile, state, action, event, result, and observation contracts.
- Deterministic wall creation, dealing, replacement draws, and game transitions.
- Authoritative legal-action generation and deterministic reaction arbitration.
- Winning validation, pattern detection, tai calculation, settlement, and match progression.
- Versioned event serialization and lossless replay.
- Hidden-information-safe player observations.
- Invariant validation and deterministic full-game simulation.
- Thin optional adapters after the framework-neutral core is stable.

## Application scope

The same repository hosts the optional local UI, shared match runner, mixed-opponent
training example and separately packaged benchmark. These depend on the engine.
See [TWCORE-ARENA-001](../tickets/TWCORE-ARENA-001.md).

## Out of scope for the core engine

- PPO, DQN, policy-gradient code, neural networks, model checkpoints, or training loops.
- Distributed self-play and experiment tracking.
- Web UI, accounts, matchmaking, or a production game server.
- Supporting every household or platform variant.
- Network timing as a game-rule input.
- RL-specific numeric action IDs or tensor encodings in the core.
- End-user and maintainer documentation during the implementation phase.

## Normative requirements

- **SCOPE-001:** Core rule behavior MUST remain independent of Gymnasium, PettingZoo,
  OpenSpiel, and ML packages.
- **SCOPE-002:** All consumers MUST use `Game.legal_actions()` and `Game.apply()` instead of
  duplicating rule logic.
- **SCOPE-003:** The engine, ruleset, protocol, and observation schema MUST carry independent
  versions.
- **SCOPE-004:** The first complete release MUST implement one fully decided canonical ruleset;
  partial support for several variants is not acceptable.
- **SCOPE-005:** Rules not resolved in the canonical rule matrix MUST remain unimplemented rather
  than being inferred from common practice.

## Delivery gates

| Gate | Outcome |
|---|---|
| M0 | Canonical rule decisions are ratified and traceable. |
| M1 | Domain state can be represented without ad-hoc cross-boundary dictionaries. |
| M2 | Deterministic deal, draw, discard, turn rotation, and basic termination work. |
| M3 | Flowers, calls, kongs, win, pass, reactions, and temporary rules work. |
| M4 | Winning, scoring, settlement, and match progression scenarios pass. |
| M5 | Canonical events serialize and replay to equivalent state. |
| M6 | Large deterministic simulations complete without invariant failures or deadlocks. |

Optional adapters begin only after their core contracts are stable; they are not part of M0-M6.
