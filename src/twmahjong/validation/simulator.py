"""Batch simulation with per-game failure replays and deterministic smoke digests."""

import platform
import subprocess
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import dataclass
from functools import partial
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from twmahjong._version import __version__
from twmahjong.agents.base import Agent
from twmahjong.agents.reference import reference_agents_for_seed as reference_agents_for_seed
from twmahjong.core.decision import DecisionKind
from twmahjong.core.event import ScoreSettledPayload
from twmahjong.core.game import Game
from twmahjong.core.seat import Seat
from twmahjong.protocol import PROTOCOL_VERSION, Replay, ReplayHeader, dumps
from twmahjong.protocol.serializer import _canonical_json
from twmahjong.rulesets import TW16MM2025
from twmahjong.rulesets.base import Ruleset
from twmahjong.validation.invariants import validate_invariants

type _AgentSeats = tuple[Agent, Agent, Agent, Agent]
type _AgentSource = _AgentSeats | Callable[[int], _AgentSeats]

_SEATS = tuple(Seat)
_SMOKE_SEEDS = (0, 1, 2, 3, 42, 255, 1_024, 65_535, 99_999)
_DEFAULT_VALIDATE_INVARIANTS = validate_invariants


@dataclass(frozen=True, slots=True)
class SeedDigest:
    """Canonical event and terminal-result fingerprints for a completed smoke seed."""

    seed: int
    event_digest: str
    result_digest: str
    transitions: int
    completed: bool


@dataclass(frozen=True, slots=True)
class SimulationFailure:
    """A failed game's seed, accepted transition count and privileged replay, if available."""

    seed: int
    reason: str
    detail: str
    transitions: int
    invariant_ids: tuple[str, ...] = ()
    replay_json: str | None = None


@dataclass(frozen=True, slots=True)
class SimulationReport:
    """Aggregate result of deterministic validation games."""

    games_requested: int
    games_completed: int
    invariant_failures: int
    deadlocks: int
    transitions: int = 0
    unhandled_exceptions: int = 0
    elapsed_seconds: float = 0.0
    smoke_digests: tuple[SeedDigest, ...] = ()
    failures: tuple[SimulationFailure, ...] = ()
    engine_version: str = __version__
    ruleset_id: str = ""
    ruleset_version: int = 0
    protocol_version: str = PROTOCOL_VERSION
    python_version: str = ""
    hardware: str = ""
    workers: int = 1
    seed_range: str = ""
    commit: str = ""


@dataclass(frozen=True, slots=True)
class _GameOutcome:
    transitions: int
    digest: SeedDigest | None = None
    failure: SimulationFailure | None = None


def _failure(
    game: Game, seed: int, reason: str, detail: str, transitions: int, invariant_ids: tuple[str, ...] = ()
) -> _GameOutcome:
    replay_json = None
    if game.events:
        try:
            state = game.state
            replay_json = dumps(
                Replay(
                    header=ReplayHeader(
                        game_id=state.game_id,
                        engine_version=state.engine_version,
                        protocol_version=PROTOCOL_VERSION,
                        ruleset=state.ruleset,
                        seed=state.seed,
                        players=tuple(player.player_id for player in state.players),
                    ),
                    events=game.events,
                    result=state.result,
                )
            )
        except Exception as error:
            detail += f"\nReplay capture failed: {type(error).__name__}: {error}"
    return _GameOutcome(
        transitions, failure=SimulationFailure(seed, reason, detail, transitions, invariant_ids, replay_json)
    )


def _run_game(
    seed: int,
    *,
    ruleset: Ruleset,
    agents: _AgentSource,
    max_transitions: int,
    check_invariants: bool,
    smoke_seeds: frozenset[int],
) -> _GameOutcome:
    game = Game(ruleset=ruleset, seed=seed)
    transitions = 0
    try:
        game.start()
        game_agents = agents(seed) if callable(agents) else deepcopy(agents)
        checked_events = 0
        checked_scores = None
        while True:
            if check_invariants:
                state, events = game.state, game.events
                scores = tuple((player.seat, player.score) for player in state.players)
                # A full check establishes the recorded scores and settles boundary checks.
                # Recheck the log on any unexpected change so existing reports and ordering are preserved.
                if (
                    validate_invariants is not _DEFAULT_VALIDATE_INVARIANTS
                    or state.round.is_terminal
                    or state.round.result is not None
                    or scores != checked_scores
                    or not checked_events <= len(events) == state.next_event_sequence
                    or any(
                        events[index].sequence != index or isinstance(events[index].payload, ScoreSettledPayload)
                        for index in range(checked_events, len(events))
                    )
                ):
                    violations = validate_invariants(state, ruleset=ruleset, events=events)
                    checked_scores = None if state.round.is_terminal else scores
                else:
                    violations = validate_invariants(state, ruleset=ruleset)
                if violations:
                    return _failure(
                        game,
                        seed,
                        "invariant_failure",
                        "\n".join(f"{violation.invariant_id}: {violation.message}" for violation in violations),
                        transitions,
                        tuple(dict.fromkeys(violation.invariant_id for violation in violations)),
                    )
                checked_events = len(events)
            if game.is_game_terminal():
                break
            if transitions >= max_transitions:
                return _failure(game, seed, "deadlock", f"Transition limit reached ({max_transitions})", transitions)

            decision = game.current_actor()
            match decision.kind:
                case DecisionKind.PLAYER | DecisionKind.REACTION:
                    # A reaction context lists remaining responders in fixed seat order.
                    seat = decision.eligible_actors[0]
                    game.apply(game_agents[_SEATS.index(seat)].choose_action(game.observe(seat)))
                case DecisionKind.AUTOMATIC:
                    game.advance()
                case _:
                    raise RuntimeError(f"Unexpected {decision.kind} decision in a nonterminal game")
            transitions += 1

        digest = None
        if seed in smoke_seeds:
            event_json = _canonical_json([event.model_dump(mode="json") for event in game.events])
            result_json = _canonical_json(game.game_result().model_dump(mode="json"))
            digest = SeedDigest(
                seed,
                sha256(event_json.encode("utf-8")).hexdigest(),
                sha256(result_json.encode("utf-8")).hexdigest(),
                transitions,
                True,
            )
        return _GameOutcome(transitions, digest=digest)
    except Exception as error:
        return _failure(game, seed, "unhandled_exception", f"{type(error).__name__}: {error}", transitions)


def _checkout_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).resolve().parent,
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def simulate(
    ruleset: Ruleset,
    agents: _AgentSource,
    seeds: tuple[int, ...],
    *,
    max_transitions: int = 10_000,
    workers: int = 1,
    check_invariants: bool = True,
    smoke_seeds: tuple[int, ...] = (),
) -> SimulationReport:
    """Run games independently and report outcomes in ascending seed order.

    A supplied agent tuple is copied per game. A factory must supply fresh agents.
    Multiple workers require a picklable ruleset and agent tuple or factory.
    """
    if workers < 1:
        raise ValueError("workers must be positive")
    if max_transitions < 0:
        raise ValueError("max_transitions must be nonnegative")

    started = perf_counter()
    ordered_seeds = sorted(seeds)
    run_game = partial(
        _run_game,
        ruleset=ruleset,
        agents=agents,
        max_transitions=max_transitions,
        check_invariants=check_invariants,
        smoke_seeds=frozenset(smoke_seeds),
    )
    if workers == 1 or not ordered_seeds:
        outcomes = tuple(map(run_game, ordered_seeds))
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            chunksize = max(1, min(16, len(ordered_seeds) // (4 * workers)))
            outcomes = tuple(pool.map(run_game, ordered_seeds, chunksize=chunksize))

    failures = tuple(outcome.failure for outcome in outcomes if outcome.failure is not None)
    descriptor = ruleset.descriptor
    return SimulationReport(
        games_requested=len(ordered_seeds),
        games_completed=len(ordered_seeds) - len(failures),
        invariant_failures=sum(failure.reason == "invariant_failure" for failure in failures),
        deadlocks=sum(failure.reason == "deadlock" for failure in failures),
        transitions=sum(outcome.transitions for outcome in outcomes),
        unhandled_exceptions=sum(failure.reason == "unhandled_exception" for failure in failures),
        elapsed_seconds=perf_counter() - started,
        smoke_digests=tuple(outcome.digest for outcome in outcomes if outcome.digest is not None),
        failures=failures,
        ruleset_id=descriptor.ruleset_id,
        ruleset_version=descriptor.ruleset_version,
        python_version=platform.python_version(),
        hardware=platform.platform(),
        workers=workers,
        seed_range=f"{ordered_seeds[0]}..{ordered_seeds[-1]}" if ordered_seeds else "",
        commit=_checkout_commit(),
    )


def run_reference_simulation(
    seeds: tuple[int, ...],
    *,
    ruleset: Ruleset | None = None,
    workers: int = 1,
    max_transitions: int = 10_000,
    check_invariants: bool = True,
    smoke_seeds: tuple[int, ...] = _SMOKE_SEEDS,
) -> SimulationReport:
    """Run the canonical reference agents and collect the requested M6 smoke digests."""
    return simulate(
        TW16MM2025() if ruleset is None else ruleset,
        reference_agents_for_seed,
        seeds,
        max_transitions=max_transitions,
        workers=workers,
        check_invariants=check_invariants,
        smoke_seeds=smoke_seeds,
    )
