"""Deterministic reference selection and simulation accounting for tw16-mm-2025@2."""

import json
import platform
import random
from concurrent.futures import ProcessPoolExecutor
from copy import copy
from dataclasses import FrozenInstanceError
from functools import partial
from hashlib import sha256
from itertools import islice
from multiprocessing import get_context

import pytest

from twmahjong import TW16MM2025, Game, __version__
from twmahjong.agents import (
    REFERENCE_AGENT_DOMAIN,
    ReferenceAgent,
    ReferenceStreamRNG,
    canonical_action_sort_key,
)
from twmahjong.core import game as game_module
from twmahjong.core.action import (
    AddedKongAction,
    ChiAction,
    ConcealedKongAction,
    DiscardAction,
    ExposedKongAction,
    PassAction,
    PonAction,
    SemanticAction,
    WinAction,
)
from twmahjong.core.decision import DecisionKind
from twmahjong.core.event import Event, EventKind
from twmahjong.core.phase import Phase
from twmahjong.core.result import WinSource
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState, WallState
from twmahjong.core.tile import TileCatalog
from twmahjong.core.transition import Transition
from twmahjong.core.wall import WallRNG
from twmahjong.observation import Observation
from twmahjong.observation.builder import ObservationBuilder
from twmahjong.observation.projection import project_events
from twmahjong.protocol import PROTOCOL_VERSION, loads, reconstruct
from twmahjong.rulesets.base import Ruleset
from twmahjong.validation import (
    InvariantViolation,
    SeedDigest,
    SimulationFailure,
    SimulationReport,
    reference_agents_for_seed,
    run_reference_simulation,
    simulate,
    simulator,
    validate_invariants,
)


def test_reference_stream_matches_sha256_words_across_blocks() -> None:
    assert REFERENCE_AGENT_DOMAIN == b"twmahjong/reference-agent/v1\0"
    rng = ReferenceStreamRNG(42)
    assert [rng.below(2**64) for _ in range(5)] == [
        1065850069464349805,
        1779730992951230056,
        14957551728490417786,
        6802840768242648800,
        9715107383048762768,
    ]


def test_reference_stream_consumes_rejected_words_and_reduces_accepted_words() -> None:
    rng = ReferenceStreamRNG(42)
    bound = 2**63 + 1
    assert [rng.below(bound) for _ in range(4)] == [
        1065850069464349805,
        1779730992951230056,
        6802840768242648800,
        68325963157124261,
    ]
    assert rng.below(10) == 5  # The next word is 12900239909299755715.


def test_canonical_action_order_uses_kind_physical_ids_and_fixed_seat_order() -> None:
    actions_and_keys = (
        (WinAction(actor=Seat.WEST, source=WinSource.ROB_KONG, winning_tile_instance_id=72), (0, (72,), 2)),
        (ConcealedKongAction(actor=Seat.NORTH, tile_instance_ids=(11, 8, 10, 9)), (1, (8, 9, 10, 11), 3)),
        (AddedKongAction(actor=Seat.SOUTH, meld_index=2, tile_instance_id=11), (2, (11,), 1)),
        (
            ExposedKongAction(actor=Seat.EAST, hand_tile_instance_ids=(11, 9, 10), claimed_tile_instance_id=8),
            (3, (8, 9, 10, 11), 0),
        ),
        (PonAction(actor=Seat.SOUTH, hand_tile_instance_ids=(10, 9), claimed_tile_instance_id=8), (4, (8, 9, 10), 1)),
        (ChiAction(actor=Seat.WEST, hand_tile_instance_ids=(8, 0), claimed_tile_instance_id=4), (5, (0, 4, 8), 2)),
        (ChiAction(actor=Seat.EAST, hand_tile_instance_ids=(9, 0), claimed_tile_instance_id=4), (5, (0, 4, 9), 0)),
        (DiscardAction(actor=Seat.NORTH, tile_instance_id=0), (6, (0,), 3)),
        (DiscardAction(actor=Seat.EAST, tile_instance_id=1), (6, (1,), 0)),
        (DiscardAction(actor=Seat.SOUTH, tile_instance_id=1), (6, (1,), 1)),
        (DiscardAction(actor=Seat.WEST, tile_instance_id=1), (6, (1,), 2)),
        (DiscardAction(actor=Seat.NORTH, tile_instance_id=1), (6, (1,), 3)),
        (PassAction(actor=Seat.EAST), (7, (), 0)),
    )
    for action, key in actions_and_keys:
        assert canonical_action_sort_key(action) == key
    ordered = [action for action, _ in actions_and_keys]
    assert sorted(reversed(ordered), key=canonical_action_sort_key) == ordered


@pytest.fixture
def reference_game() -> Game:
    game = Game(TW16MM2025(), seed=42)
    game.start()
    return game


def _reference_observation(
    game: Game, tile_ids: tuple[int, ...], actions: tuple[SemanticAction, ...], *, phase: Phase = Phase.SELF_ACTION
) -> Observation:
    tiles = game.ruleset.tile_catalog.physical_tiles
    return game.observe(Seat.EAST).model_copy(
        update={
            "own_concealed_tiles": tuple(tiles[tile_id] for tile_id in tile_ids),
            "legal_actions": actions,
            "phase": phase,
        }
    )


def test_reference_agents_are_seeded_and_never_mutate_observations_or_call_random(
    reference_game: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    best = (DiscardAction(actor=Seat.EAST, tile_instance_id=108), DiscardAction(actor=Seat.EAST, tile_instance_id=112))
    breaks_sequence = DiscardAction(actor=Seat.EAST, tile_instance_id=4)
    observation = _reference_observation(reference_game, (0, 4, 8, 108, 112), (breaks_sequence, *best))
    reversed_observation = observation.model_copy(update={"legal_actions": observation.legal_actions[::-1]})
    originals = observation.model_dump(), reversed_observation.model_dump()
    original_game = reference_game.state, reference_game.events

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("reference agent used the random module")

    for name in ("random", "choice", "choices", "shuffle", "randrange", "getrandbits", "Random", "SystemRandom"):
        monkeypatch.setattr(random, name, forbidden)

    for seat_index, agent in enumerate(reference_agents_for_seed(42)):
        stream = ReferenceStreamRNG(4 * 42 + seat_index)
        ordered_agent = ReferenceAgent(4 * 42 + seat_index)
        for _ in range(10):
            expected = best[stream.below(len(best))]
            assert agent.choose_action(reversed_observation) is expected
            assert ordered_agent.choose_action(observation) is expected
    assert (observation.model_dump(), reversed_observation.model_dump()) == originals
    assert (reference_game.state, reference_game.events) == original_game


@pytest.mark.parametrize(
    ("phase", "source"), [(Phase.SELF_ACTION, WinSource.SELF_DRAW), (Phase.REACTION, WinSource.DISCARD)]
)
def test_reference_agent_takes_first_canonical_win_without_rng(
    reference_game: Game, monkeypatch: pytest.MonkeyPatch, phase: Phase, source: WinSource
) -> None:
    def forbidden(*args: object, **kwargs: object) -> int:
        pytest.fail("reference agent used the stream to choose a win")

    monkeypatch.setattr(ReferenceStreamRNG, "below", forbidden)
    win = WinAction(actor=Seat.EAST, source=source, winning_tile_instance_id=0)
    later_win = win.model_copy(update={"winning_tile_instance_id": 1})
    other = (
        PassAction(actor=Seat.EAST) if phase is Phase.REACTION else DiscardAction(actor=Seat.EAST, tile_instance_id=0)
    )
    observation = _reference_observation(reference_game, (0, 1), (later_win, other, win), phase=phase)
    assert ReferenceAgent(42).choose_action(observation) is win


@pytest.mark.parametrize(
    ("tile_ids", "chosen_id", "other_id"),
    [
        ((0, 4, 8, 108), 108, 4),
        ((108, 109, 110, 132), 132, 108),
        ((12, 13, 16), 16, 12),
        ((12, 13, 16, 108, 109), 12, 16),
        ((12, 16, 108), 108, 12),
        ((12, 20, 108), 108, 12),
        ((0, 20), 0, 20),
    ],
    ids=("sequence", "triplet", "first-pair", "extra-pair", "adjacent", "gapped", "terminal"),
)
def test_reference_agent_preserves_discard_hand_structure(
    reference_game: Game, tile_ids: tuple[int, ...], chosen_id: int, other_id: int
) -> None:
    chosen = DiscardAction(actor=Seat.EAST, tile_instance_id=chosen_id)
    other = DiscardAction(actor=Seat.EAST, tile_instance_id=other_id)
    observation = _reference_observation(reference_game, tile_ids, (other, chosen))
    assert ReferenceAgent(42).choose_action(observation) is chosen


def test_reference_agent_prefers_reaction_claims_in_priority_order(reference_game: Game) -> None:
    actions = (
        PassAction(actor=Seat.EAST),
        ChiAction(actor=Seat.EAST, hand_tile_instance_ids=(0, 4), claimed_tile_instance_id=8),
        PonAction(actor=Seat.EAST, hand_tile_instance_ids=(9, 10), claimed_tile_instance_id=8),
        ExposedKongAction(actor=Seat.EAST, hand_tile_instance_ids=(9, 10, 11), claimed_tile_instance_id=8),
    )
    agent = ReferenceAgent(42)
    for index, expected in enumerate(actions):
        observation = _reference_observation(
            reference_game, (0, 4, 9, 10, 11), actions[: index + 1][::-1], phase=Phase.REACTION
        )
        assert agent.choose_action(observation) is expected


def test_reference_agent_preserves_a_triplet_when_choosing_a_chi(reference_game: Game) -> None:
    chosen = ChiAction(actor=Seat.EAST, hand_tile_instance_ids=(12, 16), claimed_tile_instance_id=8)
    breaks_triplet = ChiAction(actor=Seat.EAST, hand_tile_instance_ids=(0, 4), claimed_tile_instance_id=8)
    observation = _reference_observation(
        reference_game, (0, 1, 2, 4, 12, 16, 108, 109), (breaks_triplet, chosen), phase=Phase.REACTION
    )
    assert ReferenceAgent(42).choose_action(observation) is chosen


@pytest.mark.parametrize(
    ("kong", "tile_ids", "discard_id"),
    [
        (ConcealedKongAction(actor=Seat.EAST, tile_instance_ids=(108, 109, 110, 111)), (108, 109, 110, 111, 112), 112),
        (AddedKongAction(actor=Seat.EAST, meld_index=0, tile_instance_id=108), (108, 112, 113), 108),
    ],
)
def test_reference_agent_takes_self_action_kongs_that_preserve_structure(
    reference_game: Game, kong: SemanticAction, tile_ids: tuple[int, ...], discard_id: int
) -> None:
    discard = DiscardAction(actor=Seat.EAST, tile_instance_id=discard_id)
    observation = _reference_observation(reference_game, tile_ids, (discard, kong))
    assert ReferenceAgent(42).choose_action(observation) is kong


def test_reference_simulation_completes_all_canonical_smoke_seeds() -> None:
    seeds = (0, 1, 2, 3, 42, 255, 1_024, 65_535, 99_999)
    report = run_reference_simulation(seeds, check_invariants=True)

    assert (report.ruleset_id, report.ruleset_version) == ("tw16-mm-2025", 2)
    assert report.games_completed == len(seeds)
    assert report.deadlocks == report.invariant_failures == report.unhandled_exceptions == 0
    assert report.failures == ()
    assert tuple(digest.seed for digest in report.smoke_digests if digest.completed) == seeds


@pytest.mark.parametrize("seed", [0, 3])
def test_observations_match_full_projection_at_every_step_of_multi_round_games(seed: int) -> None:
    game = Game(TW16MM2025(), seed=seed)
    game.start()
    agents = dict(zip(Seat, reference_agents_for_seed(seed), strict=True))
    previous = {}
    while True:
        observations = {}
        for seat in Seat:
            expected_events = project_events(game.events, tiles=game.state.tiles, viewer=seat)
            observation = game.observe(seat)
            assert observation == ObservationBuilder.build(
                game.state, seat, legal_actions=game.legal_actions(seat), visible_events=expected_events
            )
            if seat in previous:
                prior = previous[seat].visible_events
                assert observation.visible_events[len(prior) - 1] is prior[-1]
            observations[seat] = observation
        if game.is_game_terminal():
            assert game.state.round.round_index > 0
            break
        decision = game.current_actor()
        if decision.kind is DecisionKind.AUTOMATIC:
            game.advance()
        else:
            seat = decision.eligible_actors[0]
            game.apply(agents[seat].choose_action(observations[seat]))
        previous = observations


def test_projection_cache_follows_reset_catalog_changes_and_game_copies(reference_game: Game) -> None:
    game = reference_game
    first = game.observe(Seat.EAST)
    assert game.state.tiles is game.ruleset.tile_catalog.physical_tiles
    assert game.observe(Seat.EAST).visible_events is first.visible_events
    branch = copy(game)
    discard = next(action for action in first.legal_actions if isinstance(action, DiscardAction))
    branch.apply(discard)
    assert branch.observe(Seat.EAST).visible_events == project_events(
        branch.events, tiles=branch.state.tiles, viewer=Seat.EAST
    )
    assert game.observe(Seat.EAST) == first

    # Reordered fixture catalogs and seats still resolve by physical ID and seat identity.
    state = branch.state
    tile_id = discard.tile_instance_id
    tiles = list(state.tiles)
    tiles[tile_id] = tiles[tile_id].model_copy(update={"tile": state.tile((tile_id + 4) % 136).tile})
    branch._state = state.model_copy(update={"tiles": tuple(reversed(tiles)), "players": state.players[::-1]})
    assert branch.state.tile(tile_id) is tiles[tile_id]
    assert branch.state.player(Seat.EAST) is state.player(Seat.EAST)
    assert branch.observe(Seat.SOUTH).visible_events == project_events(
        branch.events, tiles=branch.state.tiles, viewer=Seat.SOUTH
    )
    assert branch.observe(Seat.EAST).visible_events == project_events(
        branch.events, tiles=branch.state.tiles, viewer=Seat.EAST
    )

    game.reset(seed=3)
    assert game.observe(Seat.EAST).visible_events == project_events(
        game.events, tiles=game.state.tiles, viewer=Seat.EAST
    )
    assert game.observe(Seat.EAST) != first


def test_transition_limit_records_a_reproducible_nonterminal_replay() -> None:
    report = run_reference_simulation((42,), max_transitions=5)
    rerun = run_reference_simulation((42,), max_transitions=5)

    assert (report.games_requested, report.games_completed, report.deadlocks, report.transitions) == (1, 0, 1, 5)
    assert report.invariant_failures == report.unhandled_exceptions == 0
    assert report.smoke_digests == ()
    assert report.failures == rerun.failures
    (failure,) = report.failures
    assert isinstance(failure, SimulationFailure)
    assert (failure.seed, failure.reason, failure.transitions) == (42, "deadlock", 5)
    assert failure.replay_json is not None
    replay = loads(failure.replay_json)
    assert replay.header.seed == 42
    assert replay.result is None
    assert not reconstruct(replay, TW16MM2025()).is_terminal


class _DiscardThenPass:
    def choose_action(self, observation: Observation) -> SemanticAction:
        if observation.player is Seat.EAST:
            return DiscardAction(actor=Seat.EAST, tile_instance_id=93)
        return PassAction(actor=observation.player)


def test_invariant_failure_stops_before_next_reaction_response(monkeypatch: pytest.MonkeyPatch) -> None:
    def validate(state: GameState, *, ruleset: Ruleset, events: tuple[Event, ...]) -> tuple[InvariantViolation, ...]:
        assert validate_invariants(state, ruleset=ruleset, events=events) == ()
        if events[-1].kind is EventKind.REACTION_PASSED:
            return (InvariantViolation("INV-007", "forced failure after first reaction"),)
        return ()

    monkeypatch.setattr(simulator, "validate_invariants", validate)
    agent = _DiscardThenPass()
    report = simulate(TW16MM2025(), (agent, agent, agent, agent), (1,), max_transitions=5)

    assert (report.games_completed, report.invariant_failures, report.deadlocks, report.unhandled_exceptions) == (
        0,
        1,
        0,
        0,
    )
    (failure,) = report.failures
    assert (failure.seed, failure.reason, failure.transitions) == (1, "invariant_failure", 2)
    assert failure.invariant_ids == ("INV-007",)
    assert "forced failure after first reaction" in failure.detail
    assert failure.replay_json is not None
    replay = loads(failure.replay_json)
    assert replay.events[-1].actor is Seat.SOUTH
    assert reconstruct(replay, TW16MM2025()).round.decision.eligible_actors == (Seat.NORTH,)

    unchecked = simulate(TW16MM2025(), (agent, agent, agent, agent), (1,), max_transitions=2, check_invariants=False)
    assert unchecked.invariant_failures == 0
    assert unchecked.deadlocks == 1
    assert unchecked.failures[0].replay_json == failure.replay_json


@pytest.mark.parametrize("fault", ["sequence", "cursor", "scores"])
def test_incremental_validation_reports_full_invariant_failures_on_the_first_bad_step(
    monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    apply = Game.apply
    expected: tuple[InvariantViolation, ...] = ()

    def inject_fault(game: Game, action: SemanticAction) -> Transition:
        nonlocal expected
        transition = apply(game, action)
        state = game.state
        if fault == "sequence":
            game._events = (*game.events[:-1], game.events[-1].model_copy(update={"sequence": 0}))
        elif fault == "cursor":
            game._state = state.model_copy(update={"next_event_sequence": state.next_event_sequence + 1})
        else:
            first, second, *others = state.players
            game._state = state.model_copy(
                update={
                    "players": (
                        first.model_copy(update={"score": first.score + 1}),
                        second.model_copy(update={"score": second.score - 1}),
                        *others,
                    )
                }
            )
        expected = validate_invariants(game.state, ruleset=game.ruleset, events=game.events)
        return transition

    monkeypatch.setattr(Game, "apply", inject_fault)
    agent = _DiscardThenPass()
    report = simulate(TW16MM2025(), (agent, agent, agent, agent), (1,))
    (failure,) = report.failures
    assert expected
    assert (failure.reason, failure.transitions) == ("invariant_failure", 1)
    assert failure.invariant_ids == tuple(dict.fromkeys(violation.invariant_id for violation in expected))
    detail, _, replay_error = failure.detail.partition("\nReplay capture failed: ")
    assert detail == "\n".join(f"{violation.invariant_id}: {violation.message}" for violation in expected)
    if fault == "sequence":
        assert failure.replay_json is None and "event sequences" in replay_error
    else:
        assert failure.replay_json is not None and not replay_error


def test_unhandled_agent_exception_is_reported_and_other_games_run() -> None:
    class BrokenAgent:
        def choose_action(self, observation: Observation) -> SemanticAction:
            raise RuntimeError("forced agent exception")

    def agents(seed: int) -> tuple[BrokenAgent | ReferenceAgent, ...]:
        if seed == 42:
            broken = BrokenAgent()
            return broken, broken, broken, broken
        return reference_agents_for_seed(seed)

    report = simulate(TW16MM2025(), agents, (43, 42), max_transitions=1)

    assert (report.games_requested, report.games_completed, report.transitions) == (2, 0, 1)
    assert (report.invariant_failures, report.deadlocks, report.unhandled_exceptions) == (0, 1, 1)
    failure, deadlock = report.failures
    assert (failure.seed, failure.reason, failure.detail, failure.transitions) == (
        42,
        "unhandled_exception",
        "RuntimeError: forced agent exception",
        0,
    )
    assert failure.replay_json is not None
    game = Game(TW16MM2025(), seed=42)
    assert reconstruct(loads(failure.replay_json), game.ruleset) == game.start()
    assert (deadlock.seed, deadlock.reason, deadlock.transitions) == (43, "deadlock", 1)


class _FirstLegalAgent:
    def choose_action(self, observation: Observation) -> SemanticAction:
        return observation.legal_actions[0]


def _winning_wall(catalog: TileCatalog, rng: WallRNG) -> WallState:
    # Give the dealer four wind triplets, a dragon triplet and a dragon pair on the extra dealt tile.
    hand = (108, 109, 110, 112, 113, 114, 116, 117, 118, 120, 121, 122, 124, 125, 126, 128, 129)
    others = iter(tile.instance_id for tile in catalog.physical_tiles if tile.instance_id not in hand)
    dealt = tuple(tile for start in range(0, 16, 4) for tile in (*hand[start : start + 4], *islice(others, 12)))
    return WallState(remaining_tile_ids=(*dealt, hand[-1], *others))


def _install_winning_wall_in_worker() -> None:
    game_module.build_wall = _winning_wall


def _expected_digest(seed: int) -> SeedDigest:
    def digest(value: object) -> str:
        payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return sha256(payload.encode("utf-8")).hexdigest()

    game = Game(TW16MM2025(), seed=seed)
    game.start()
    transitions = 0
    while not game.is_game_terminal():
        assert transitions < 20
        if game.current_actor().kind is DecisionKind.AUTOMATIC:
            game.advance()
        else:
            game.apply(WinAction(actor=Seat.EAST, source=WinSource.SELF_DRAW, winning_tile_instance_id=129))
        transitions += 1
    return SeedDigest(
        seed,
        digest([event.model_dump() for event in game.events]),
        digest(game.game_result().model_dump()),
        transitions,
        True,
    )


def test_process_workers_preserve_canonical_smoke_digests_and_report_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(game_module, "build_wall", _winning_wall)
    monkeypatch.setattr(
        simulator,
        "ProcessPoolExecutor",
        partial(ProcessPoolExecutor, mp_context=get_context("spawn"), initializer=_install_winning_wall_in_worker),
    )
    agent = _FirstLegalAgent()
    agents = (agent, agent, agent, agent)
    ruleset = TW16MM2025()
    expected = (_expected_digest(1), _expected_digest(42))
    max_transitions = expected[0].transitions
    serial = simulate(ruleset, agents, (42, 1), max_transitions=max_transitions, smoke_seeds=(1, 42))
    parallel = simulate(ruleset, agents, (1, 42), max_transitions=max_transitions, smoke_seeds=(42, 1), workers=2)

    assert expected[0].event_digest != expected[1].event_digest
    for workers, report in ((1, serial), (2, parallel)):
        assert (report.games_requested, report.games_completed, report.workers) == (2, 2, workers)
        assert report.invariant_failures == report.deadlocks == report.unhandled_exceptions == 0
        assert report.failures == ()
        assert report.smoke_digests == expected
        assert report.transitions == sum(digest.transitions for digest in expected)
        assert (report.engine_version, report.ruleset_id, report.ruleset_version, report.protocol_version) == (
            __version__,
            "tw16-mm-2025",
            2,
            PROTOCOL_VERSION,
        )
        assert report.python_version == platform.python_version()
        assert report.hardware == platform.platform()
        assert report.seed_range == "1..42"
        assert report.elapsed_seconds > 0
    assert parallel.commit == serial.commit


def test_terminal_state_is_validated_before_completion(monkeypatch: pytest.MonkeyPatch) -> None:
    def validate(state: GameState, *, ruleset: Ruleset, events: tuple[Event, ...]) -> tuple[InvariantViolation, ...]:
        assert validate_invariants(state, ruleset=ruleset, events=events) == ()
        if state.is_terminal:
            return (InvariantViolation("INV-012", "forced terminal failure"),)
        return ()

    monkeypatch.setattr(game_module, "build_wall", _winning_wall)
    monkeypatch.setattr(simulator, "validate_invariants", validate)
    agent = _FirstLegalAgent()
    report = simulate(TW16MM2025(), (agent, agent, agent, agent), (42,), max_transitions=20, smoke_seeds=(42,))

    assert (report.games_completed, report.invariant_failures, report.deadlocks, report.unhandled_exceptions) == (
        0,
        1,
        0,
        0,
    )
    assert report.smoke_digests == ()
    (failure,) = report.failures
    assert failure.replay_json is not None
    assert reconstruct(loads(failure.replay_json), TW16MM2025()).is_terminal


def test_report_preserves_frozen_four_argument_contract() -> None:
    report = SimulationReport(1, 0, 0, 1)
    assert (report.games_requested, report.games_completed, report.invariant_failures, report.deadlocks) == (1, 0, 0, 1)
    assert report.transitions == report.unhandled_exceptions == 0
    assert report.failures == report.smoke_digests == ()
    with pytest.raises(FrozenInstanceError):
        report.games_completed = 1
