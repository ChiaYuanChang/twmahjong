# TW Mahjong Core Infrastructure — Background

> Working title: `twmahjong`
>
> A deterministic, versioned, testable, and interoperable core environment for Taiwanese 16-tile Mahjong.

## 1. Background

The long-term goal is to research Reinforcement Learning (RL), self-play, and game-playing agents for Taiwanese 16-tile Mahjong. The first engineering problem, however, is not RL.

Before any policy model, PPO implementation, self-play trainer, or benchmark can be trusted, the game itself must exist as a precise computational environment. That environment must answer, without ambiguity:

- What is a tile and a physical tile instance?
- What is the canonical wall composition?
- How are initial hands dealt?
- When can a player draw, discard, chi, pon, kong, pass, or win?
- How are simultaneous reactions resolved?
- How are temporary restrictions such as 過水 represented and cleared?
- How are flowers represented and replacement draws handled?
- How is a winning hand validated?
- How are scoring patterns detected and combined?
- How are dealer continuation and settlement handled?
- What information is public, private, or hidden?
- What event sequence is sufficient to replay a game exactly?

If these rules exist only as scattered `if/else` statements, the simulator becomes hard to verify and unsuitable as a research benchmark.

The first repository should therefore focus on one responsibility:

> **Standardize Taiwanese Mahjong rules and game logic into a deterministic software environment.**

RL should consume this environment later rather than owning or reimplementing the rules.

---

## 2. Why Build the Environment First?

A reinforcement-learning agent does not learn the intended game. It learns the behavior of the environment implementation.

If the environment accepts an illegal action, resolves reactions incorrectly, leaks hidden information, calculates scoring incorrectly, or contains settlement bugs, a sufficiently capable RL agent may learn to exploit those defects.

Therefore simulator correctness is part of model correctness.

The dependency direction should be:

```text
Rules
  ↓
Formal Specification
  ↓
Game Engine
  ↓
Protocol / Replay
  ↓
Observation Interface
  ↓
RL Adapter
  ↓
Agents / Training
```

Never:

```text
RL code
  ↓
duplicated Mahjong rules
```

The core environment must be the **single source of truth** for game legality and state transitions.

---

## 3. Reference Architecture from Existing Ecosystems

### 3.1 Gymnasium

Gymnasium separates an environment from the agent through compact contracts such as:

```python
reset(seed=...)
step(action)
```

The environment owns transition dynamics, stochastic initialization, and episode termination. Deterministic seeding is especially relevant for Mahjong because identical experiments must be reproducible.

For `twmahjong`, the principle is useful, but Gymnasium should be an adapter rather than the core engine dependency.

### 3.2 PettingZoo

Mahjong is a multi-agent sequential game. PettingZoo's Agent Environment Cycle (AEC) model is designed for sequential multi-agent environments, changing turn order, and action masking.

Conceptually:

```text
Player A discards
    ↓
reaction window opens
    ↓
multiple players may have legal responses
    ↓
priority is resolved
    ↓
control moves to the resolved actor
```

This maps naturally to Mahjong, but the underlying Mahjong state machine should remain framework-neutral.

### 3.3 OpenSpiel

OpenSpiel separates a high-level `Game` from a concrete `State` and exposes concepts such as:

```text
current player
legal actions
apply action
terminal state
returns
observation / information state
```

It also explicitly supports stochastic and imperfect-information games.

The important lesson for Mahjong is:

```text
Full Game State != Player Observation
```

The simulator may know every concealed hand and wall tile; an agent must not.

### 3.4 mjai / Riichi Mahjong

The Riichi Mahjong ecosystem provides the closest architectural reference. `mjai` evolved into a de facto interchange format across multiple Mahjong AI projects. Modern standardization work explicitly treats it as a hub format for replay conversion and AI interoperability.

The lesson is not to copy mjai byte-for-byte.

The lesson is:

> **A standardized event and replay protocol dramatically increases interoperability.**

A Taiwanese Mahjong environment should therefore define a versioned semantic event protocol early.

---

## 4. Recommended Repository Name

### Primary recommendation

```text
twmahjong
```

Recommended configuration:

```text
Repository: twmahjong
Python package: twmahjong
```

Why:

- short and memorable;
- package-friendly;
- not coupled to RL;
- not coupled to a specific framework;
- broad enough for rules, engine, protocol, replay, validation, and adapters;
- can become the root namespace of a larger ecosystem.

Possible future repositories:

```text
twmahjong
twmahjong-rl
twmahjong-arena
twmahjong-datasets
twmahjong-tools
```

### Alternatives

```text
taiwan-mahjong-engine
twmahjong-engine
taiwan-mahjong-env
twmahjong-core
twmahjong-spec
```

Use `twmahjong-engine` if you want the repo purpose to be immediately obvious. Use `twmahjong` if you want a durable project namespace.

Recommended repository description:

> Deterministic Taiwanese Mahjong engine, ruleset specification, replay protocol, and research environment.

---

## 5. Repository Responsibility

The core repository should own:

```text
Ruleset
Game State
State Machine
Actions
Events
Legal Action Generation
Reaction Resolution
Winning Validation
Scoring
Settlement
Observation Construction
Replay
Deterministic Simulation
Validation Utilities
```

It should not own:

```text
PPO
DQN
Policy Gradient implementations
Neural network architectures
Self-play trainer
Distributed training
Experiment tracking
Model checkpoints
```

Those belong in a later RL layer.

---

## 6. Design Thesis

The central thesis is:

> **Every Mahjong rule should eventually map to an explicit software contract.**

Each rule should be expressible as:

```text
Precondition
Legal Action
State Transition
Side Effect
Priority
Terminal Effect
Scoring Effect
```

Example:

```text
Rule: PON

Preconditions:
- another player has just discarded tile X
- the acting player owns at least two matching concealed tiles
- the reaction window is open
- no higher-priority resolution has invalidated the action

Action:
- Pon(tile=X)

Transition:
- remove two X from concealed hand
- consume the discarded X
- create an exposed meld
- move control to the caller

Side effects:
- hand becomes open
- append a `pon` event

Next phase:
- caller must discard
```

This converts human rules into executable and testable contracts.

---

## 7. Canonical Ruleset Strategy

Taiwanese Mahjong has multiple household, platform, and tournament variants.

The engine should therefore support:

```text
Taiwanese Mahjong 16
        │
        └── Ruleset
             ├── tw16-mm-2025
             ├── future-ruleset-a
             └── custom-ruleset
```

The first version should implement exactly one canonical reference ruleset completely.

The objective is not:

> support all Taiwanese Mahjong variants.

The objective is:

> implement one versioned ruleset correctly enough to serve as a reference environment.

Ruleset and engine versions must be independent:

```yaml
ruleset_id: tw16-mm-2025
ruleset_version: 1
engine_version: 0.1.0
```

---

## 8. Core Domain Model

Recommended foundational types:

```text
Tile
TileInstance
Hand
Meld
Flower
Seat
PlayerState
RoundState
GameState
Action
Event
Ruleset
ScoringResult
SettlementResult
```

### Tile vs TileInstance

`Tile` describes semantic identity:

```text
5 Characters
East
Red Dragon
Plum Flower
```

`TileInstance` represents one physical object in one game:

```python
TileInstance(
    id=72,
    tile=Tile.character(5),
)
```

This enables a strong invariant:

> One physical tile instance can exist in exactly one location.

---

## 9. Full State vs Observation

This boundary must be explicit.

The engine owns complete internal state:

```text
wall order
all concealed hands
all melds
all discards
flowers
scores
turn/phase
temporary restrictions
RNG state
```

An agent receives only information legally visible to that player:

```text
own concealed hand
public discards
public melds
visible flowers
scores
round metadata
visible action history
legal actions
```

Therefore:

```text
GameState != Observation
```

Prefer an allowlist-based builder:

```python
ObservationBuilder.build(
    state=state,
    player_id=player_id,
)
```

Do not expose the entire `GameState` and remove a few fields afterward.

---

## 10. Explicit State Machine

Mahjong should be modeled as an explicit state machine.

Possible phases:

```text
GAME_START
ROUND_START
DEALING
FLOWER_REPLACEMENT
DRAW
SELF_ACTION
DISCARD
REACTION
KONG_REPLACEMENT
ROUND_END
GAME_END
```

Example:

```text
DRAW
  ↓
SELF_ACTION
  ├── WIN
  ├── CONCEALED_KONG
  ├── ADDED_KONG
  └── DISCARD
```

Then:

```text
DISCARD
  ↓
REACTION
  ├── WIN
  ├── KONG
  ├── PON
  ├── CHI
  └── NO_REACTION
```

Do not infer the game phase from loosely related historical fields.

---

## 11. Standard Core Function Contracts

These functions should become stable infrastructure boundaries.

### Game creation

```python
game = Game.create(
    ruleset=ruleset,
    seed=42,
)
```

Responsibilities:

- initialize deterministic RNG;
- initialize wall and seats;
- bind a ruleset;
- establish reproducible configuration.

### Reset

```python
state = game.reset(seed=42)
```

Expected property:

```text
same engine
+ same ruleset
+ same seed
=
same stochastic initialization
```

### Current actor

```python
game.current_actor()
```

The result should clearly identify whether the engine expects:

```text
a specific player decision
a reaction-resolution phase
an automatic environment transition
terminal state
```

### Legal actions

```python
actions = game.legal_actions(player_id)
```

This is one of the most important contracts.

It must be the **single source of truth** for legality.

RL code, bots, UI, replay tools, and protocol adapters must not implement their own duplicated rules.

### Apply action

```python
transition = game.apply(action)
```

Responsibilities:

```text
validate action
apply transition
produce semantic events
update phase
resolve automatic effects
update terminal status
```

Invalid actions should fail explicitly.

### Observe

```python
observation = game.observe(player_id)
```

Properties:

- semantic rather than tensor-specific;
- contains no illegal hidden information;
- deterministic for a given state.

### Terminal and results

```python
game.is_round_terminal()
game.is_game_terminal()
game.round_result()
game.game_result()
```

Round termination and match termination should remain separate concepts.

---

## 12. Semantic Actions

The engine should use domain actions:

```python
Discard(...)
Chi(...)
Pon(...)
ConcealedKong(...)
ExposedKong(...)
AddedKong(...)
Win(...)
Pass()
```

It should not use RL-specific action IDs internally.

Correct layering:

```text
Semantic Action
      ↓
RL Action Encoder
      ↓
Discrete ID
```

`Action ID 63` is an ML representation, not a Mahjong rule concept.

---

## 13. Reaction Resolution

Reaction arbitration deserves its own component:

```python
ReactionResolver.resolve(
    trigger_event,
    candidates,
    ruleset,
)
```

It should own:

```text
eligible reaction collection
priority
seat-order tie breaking
winning reaction resolution
deterministic outcome
```

Priority must never depend on:

```text
network timing
thread timing
bot response order
dictionary iteration order
```

Those are implementation artifacts, not Mahjong rules.

---

## 14. Temporary Rule State

Rules such as 過水 create temporary constraints.

They should be modeled explicitly:

```python
PlayerRuleState(
    passed_win=...,
)
```

Every temporary rule should define:

```text
trigger
restriction
reset condition
```

Avoid deriving important state by repeatedly reverse-engineering event history.

---

## 15. Winning, Scoring, and Settlement

These should be separate layers:

```text
WinningValidator
      ↓
PatternDetector
      ↓
ScoringEngine
      ↓
ScoringResult
      ↓
SettlementEngine
      ↓
SettlementResult
```

Questions are different:

```text
Is this hand a legal win?
Which scoring patterns exist?
How many tai is the hand worth?
Who transfers how many points?
Does the dealer continue?
```

Do not collapse them into one large `score_and_finish_round()` function.

---

## 16. Event Protocol

Every meaningful transition should produce a semantic event.

Example:

```json
{
  "protocol_version": "0.1",
  "seq": 81,
  "type": "discard",
  "actor": 2,
  "payload": {
    "tile": "5m"
  }
}
```

Candidate event vocabulary:

```text
game_started
round_started
tiles_dealt
flower_revealed
flower_replacement_drawn
tile_drawn
tile_discarded
chi_called
pon_called
kong_declared
reaction_passed
win_declared
round_drawn
score_settled
round_ended
game_ended
```

Event names and schemas should be versioned.

---

## 17. Event Sourcing and Replay

A major infrastructure target is:

```text
Initial Configuration
+
Ordered Event Stream
=
Reconstructed Game
```

This enables:

```text
Replay
Debugging
Dataset generation
Game visualization
Regression tests
Remote bots
Offline analysis
```

A replay should contain at least:

```yaml
game_id:
ruleset:
ruleset_version:
engine_version:
protocol_version:
seed:
players:
events:
result:
```

---

## 18. Determinism

Given:

```text
same engine version
same ruleset version
same seed
same actions
```

the result should be:

```text
same wall
same initial hands
same replacement draws
same events
same final state
same settlement
```

Randomness must therefore come from an explicitly owned RNG rather than uncontrolled global random calls.

---

## 19. Invariants

Examples of properties that must never be violated:

```text
Every physical tile exists in exactly one location.
No impossible fifth copy of a normal tile exists.
A player cannot act outside a valid decision window.
Only legal actions can mutate state.
A terminal round cannot accept another action.
Scoring evaluation cannot mutate GameState.
Replay reconstruction equals original state.
Observation cannot expose opponent concealed tiles.
```

Tile conservation should be continuously testable:

```text
wall
+ concealed hands
+ melds
+ discards
+ flowers
+ transient tiles
=
all physical tile instances
```

---

## 20. Testing Strategy

### Layer 1 — Unit Tests

```text
tile
hand
meld
winning structure
pattern detection
scoring
```

### Layer 2 — Rule Scenario Tests

Translate rules into executable `Given / When / Then` scenarios.

Example:

```text
Given:
a player had a legal win opportunity and passed

When:
another candidate winning tile appears while the restriction remains active

Then:
Win must not appear in legal_actions
```

These tests effectively become an executable rules specification.

### Layer 3 — Property / Invariant Tests

Generate large numbers of states and trajectories and verify global invariants.

### Layer 4 — Full Simulation

Run:

```text
100
1,000
10,000
100,000+
```

complete games using RandomAgent or deterministic reference agents.

The purpose is to detect rare transition bugs, deadlocks, and impossible states.

---

## 21. Adapter Architecture

The core should remain framework-neutral:

```text
twmahjong.core
       │
       ├── Gymnasium Adapter
       ├── PettingZoo Adapter
       ├── OpenSpiel Adapter
       ├── Remote Bot Adapter
       └── CLI / Replay Adapter
```

The engine describes Mahjong.

Adapters describe how external frameworks interact with Mahjong.

---

## 22. Proposed Repository Structure

```text
twmahjong/
│
├── README.md
├── BACKGROUND.md
├── pyproject.toml
│
├── docs/
│   ├── architecture.md
│   ├── protocol.md
│   └── ruleset.md
│
├── src/
│   └── twmahjong/
│       ├── core/
│       │   ├── tile.py
│       │   ├── hand.py
│       │   ├── meld.py
│       │   ├── state.py
│       │   ├── phase.py
│       │   ├── action.py
│       │   ├── event.py
│       │   ├── wall.py
│       │   ├── game.py
│       │   └── transition.py
│       │
│       ├── rulesets/
│       │   ├── base.py
│       │   └── tw16_mm_2025/
│       │       ├── rules.py
│       │       ├── actions.py
│       │       ├── reactions.py
│       │       ├── winning.py
│       │       ├── scoring.py
│       │       └── settlement.py
│       │
│       ├── protocol/
│       │   ├── schema.py
│       │   ├── serializer.py
│       │   └── replay.py
│       │
│       ├── observation/
│       │   ├── semantic.py
│       │   └── builder.py
│       │
│       ├── agents/
│       │   ├── base.py
│       │   └── random.py
│       │
│       ├── adapters/
│       │   ├── gymnasium/
│       │   ├── pettingzoo/
│       │   └── openspiel/
│       │
│       └── validation/
│           ├── invariants.py
│           ├── scenarios.py
│           └── simulator.py
│
└── tests/
    ├── unit/
    ├── rules/
    ├── scoring/
    ├── property/
    ├── replay/
    └── simulation/
```

---

## 23. Proposed Public API

The user-facing API should remain simple:

```python
from twmahjong import Game
from twmahjong.rulesets import TW16MM2025

game = Game(
    ruleset=TW16MM2025(),
    seed=42,
)

game.start()

while not game.is_game_terminal():
    player = game.current_player()

    observation = game.observe(player)
    actions = game.legal_actions(player)

    action = choose_action(observation, actions)
    game.apply(action)

print(game.game_result())
```

The implementation behind the API can be complex. The public contract should not be.

---

## 24. Versioning Strategy

Version independently:

```text
engine
ruleset
protocol
observation schema
```

Later RL repositories may add:

```text
action encoding
tensor encoding
model architecture
checkpoint
```

Example:

```yaml
engine: 0.3.0
ruleset: tw16-mm-2025@1
protocol: 0.2
observation: semantic-v1
```

---

## 25. Initial Non-Goals

The first repository should explicitly avoid:

```text
PPO / DQN implementation
Neural network models
Self-play training
Distributed RL
Web frontend
Online matchmaking
User accounts
Production game server
Supporting every Taiwanese Mahjong variant
Human-level AI
```

These are downstream consumers of the environment, not part of its initial responsibility.

---

## 26. Initial Milestones

### M0 — Ruleset Skeleton

Deliver:

```text
RULESET.md
GLOSSARY.md
INTERPRETATIONS.md
```

Definition of Done:

> Every implementation decision has a traceable rule definition.

### M1 — Domain Model

Implement:

```text
Tile
TileInstance
Hand
Meld
PlayerState
GameState
Action
Event
```

DoD:

> Ordinary game states can be represented without ad-hoc dictionaries.

### M2 — Minimal Turn Engine

Implement:

```text
shuffle
deal
draw
discard
turn rotation
basic termination
```

DoD:

> Four RandomAgents can complete a minimal game.

### M3 — Complete Action Logic

Add:

```text
flowers
chi
pon
kong
win
pass
reaction resolution
temporary restrictions
```

DoD:

> Core action lifecycle matches the selected canonical ruleset.

### M4 — Scoring and Settlement

DoD:

> All formal scoring scenarios pass executable tests.

### M5 — Replay Protocol

DoD:

```text
game
→ event log
→ replay
→ reconstructed game
```

is lossless.

### M6 — Simulation Validation

DoD:

```text
100k+ complete RandomAgent games
```

with no invariant failures or deadlocks.

Only after this point should RL become a primary development target.

---

## 27. Definition of Infrastructure Success

The first success criterion is not:

> An AI can play Mahjong well.

It is:

> An arbitrary agent can interact with a reliable Taiwanese Mahjong environment without needing to understand or reimplement Mahjong rules.

The interface:

```python
observation = game.observe(player)
actions = game.legal_actions(player)
game.apply(action)
```

should be sufficient for:

```text
RandomAgent
HeuristicAgent
Human UI
RL Agent
Remote Bot
Benchmark Runner
Replay Player
```

All of them must share the same authoritative environment.

---

## 28. Long-Term Ecosystem

Once the core is stable:

```text
twmahjong
    Core rules, engine, protocol, replay

twmahjong-rl
    RL algorithms, policies, self-play training

twmahjong-arena
    Evaluation and tournaments

twmahjong-datasets
    Human and self-play replay datasets

twmahjong-tools
    Replay viewer, converters, analysis
```

Initially, these do not need to exist as separate repositories.

The priority is establishing a stable `twmahjong` contract.

---

## 29. Project Statement

Suggested README wording:

> `twmahjong` is an open, deterministic, and versioned implementation of Taiwanese 16-tile Mahjong designed as foundational infrastructure for simulation, AI research, replay processing, and multi-agent reinforcement learning.
>
> The project first formalizes rules, state transitions, legal actions, scoring, observations, and replay semantics. Machine-learning algorithms intentionally remain outside the core engine so that every agent and research system shares one authoritative game implementation.

---

## 30. Engineering Principle

The guiding principle is:

```text
One rule
→ one explicit contract

One game state
→ one authoritative representation

One legal-action implementation
→ consumed everywhere

One transition engine
→ deterministic behavior

One event protocol
→ replay + interoperability

One observation boundary
→ no information leakage
```

Once these contracts are stable, RL becomes an application of the environment rather than a prerequisite for building it.

That is the intended role of `twmahjong`.

---

## References

- Gymnasium Environment API: https://gymnasium.farama.org/api/env/
- PettingZoo AEC API: https://pettingzoo.farama.org/main/api/aec/
- OpenSpiel: https://openspiel.readthedocs.io/en/latest/
- mjai format standardization project: https://github.com/Cryolite/mjai
- mjai simulator / competition infrastructure: https://github.com/smly/mjai.app
- RiichiEnv: https://github.com/smly/RiichiEnv
