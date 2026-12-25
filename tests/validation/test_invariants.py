"""Global invariant checks for the canonical tw16-mm-2025 version 2 ruleset."""

import random
from collections import Counter
from dataclasses import FrozenInstanceError

import pytest

from twmahjong import TW16MM2025, Game
from twmahjong.core.action import AddedKongAction, DiscardAction, PassAction, PonAction, SemanticAction, WinAction
from twmahjong.core.decision import DecisionKind
from twmahjong.core.event import EventKind, KongDeclaredPayload
from twmahjong.core.exceptions import InvalidActionError
from twmahjong.core.meld import MeldKind
from twmahjong.core.phase import Phase
from twmahjong.core.result import GameEndReason, GameResult, RoundEndReason, RoundResult, ScoringResult, WinSource
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState, PendingAddedKong, PendingDiscard, ReactionWindow, WallState
from twmahjong.core.transition import Transition
from twmahjong.observation.builder import ObservationBuilder
from twmahjong.observation.events import VisibleTilesDealtPayload
from twmahjong.observation.semantic import Observation
from twmahjong.validation import (
    InvariantViolation,
    validate_decision_eligibility,
    validate_event_sequence,
    validate_game_invariants,
    validate_invalid_action_atomicity,
    validate_invariants,
    validate_non_deadlock,
    validate_observation_privacy,
    validate_purity,
    validate_replay_equivalence,
    validate_terminal_rejection,
)


def _ids(violations: tuple[InvariantViolation, ...]) -> tuple[str, ...]:
    return tuple(violation.invariant_id for violation in violations)


@pytest.fixture
def game() -> Game:
    game = Game(TW16MM2025(), seed=42)
    assert (game.ruleset.descriptor.ruleset_id, game.ruleset.descriptor.ruleset_version) == ("tw16-mm-2025", 2)
    game.start()
    return game


def _discard_from_east(game: Game) -> DiscardAction:
    return next(action for action in game.legal_actions(Seat.EAST) if isinstance(action, DiscardAction))


def _with_round(state: GameState, **changes: object) -> GameState:
    return state.model_copy(update={"round": state.round.model_copy(update=changes)})


def _with_score_deltas(state: GameState, deltas: dict[Seat, int]) -> GameState:
    return state.model_copy(
        update={
            "players": tuple(
                player.model_copy(update={"score": player.score + deltas.get(player.seat, 0)})
                for player in state.players
            )
        }
    )


def _duplicate_tile_18(state: GameState) -> GameState:
    assert 18 in state.round.wall.remaining_tile_ids
    east = state.player(Seat.EAST)
    hand = east.hand.model_copy(update={"concealed_tile_ids": (*east.hand.concealed_tile_ids, 18)})
    return state.model_copy(update={"players": (east.model_copy(update={"hand": hand}), *state.players[1:])})


def test_inv_001_reports_physical_id_18_in_east_hand_and_live_wall_without_repair(game: Game) -> None:
    state = _duplicate_tile_18(game.state)
    snapshot = state.model_copy(deep=True)
    rng_state = random.getstate()

    violations = validate_invariants(state, ruleset=game.ruleset, events=game.events)

    assert _ids(violations) == ("INV-001",)
    assert all(
        text in violations[0].message for text in ("physical ID 18", "east.hand.concealed_tile_ids", "live wall")
    )
    with pytest.raises(FrozenInstanceError):
        violations[0].message = "changed"
    assert state == snapshot
    assert random.getstate() == rng_state


def test_inv_001_reports_missing_and_unknown_locations(game: Game) -> None:
    remaining = game.state.round.wall.remaining_tile_ids
    state = _with_round(game.state, wall=WallState(remaining_tile_ids=(999, *remaining[1:])))

    violations = validate_invariants(state)

    assert _ids(violations) == ("INV-001", "INV-001")
    assert f"physical ID {remaining[0]}" in violations[0].message
    assert "unknown physical ID 999" in violations[1].message


@pytest.mark.parametrize("damage", ("duplicate", "definition", "copy_index", "missing", "extra"))
def test_inv_002_checks_canonical_physical_catalog(game: Game, damage: str) -> None:
    first, *others = game.state.tiles
    match damage:
        case "duplicate":
            tiles = (first, first, *others)
        case "definition":
            tile = first.tile.model_copy(update={"value": "corrupted"})
            tiles = (first.model_copy(update={"tile": tile}), *others)
        case "copy_index":
            tiles = (first.model_copy(update={"copy_index": others[0].copy_index}), *others)
        case "missing":
            tiles = tuple(others)
        case "extra":
            tiles = (*game.state.tiles, first.model_copy(update={"instance_id": 999}))
    state = game.state.model_copy(update={"tiles": tiles})

    expected = ("INV-001", "INV-002") if damage in {"missing", "extra"} else ("INV-002",)
    assert _ids(validate_invariants(state)) == expected


def test_inv_003_checks_active_eligible_actor_and_authoritative_action(game: Game) -> None:
    action = _discard_from_east(game)
    state = game.state
    ruleset = game.ruleset
    assert validate_decision_eligibility(state, action, ruleset) == ()
    assert _ids(validate_decision_eligibility(_with_round(state, phase=Phase.DRAW), action, ruleset)) == ("INV-003",)
    assert _ids(validate_decision_eligibility(state, PassAction(actor=Seat.SOUTH), ruleset)) == ("INV-003",)
    assert _ids(validate_decision_eligibility(state, PassAction(actor=Seat.EAST), ruleset)) == ("INV-003",)
    game.apply(action)
    for actor in game.current_actor().eligible_actors:
        assert validate_decision_eligibility(game.state, PassAction(actor=actor), ruleset) == ()


def test_inv_004_detects_rejection_that_mutates_state_and_events(game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
    assert validate_invalid_action_atomicity(game, object()) == ()
    state, events = game.state, game.events

    def broken_apply(self: Game, action: object) -> Transition:
        object.__setattr__(self.state.round, "turn", Seat.WEST)
        self._events = ()
        raise InvalidActionError("fault injected after changing the game")

    monkeypatch.setattr(Game, "apply", broken_apply)
    violations = validate_invalid_action_atomicity(game, object())

    assert _ids(violations) == ("INV-004", "INV-004")
    assert tuple(violation.message for violation in violations) == ("apply changed state", "apply changed events")
    assert game.state == state and game.state.round.turn is Seat.EAST
    assert game.events == events


@pytest.mark.parametrize("phase", (Phase.ROUND_END, Phase.GAME_END))
def test_inv_005_probes_terminal_guards_independently(
    game: Game, phase: Phase, monkeypatch: pytest.MonkeyPatch
) -> None:
    action = _discard_from_east(game)
    game._state = _with_round(game.state, phase=phase)
    assert validate_terminal_rejection(game, action) == ()
    state, events = game.state, game.events

    def broken_apply(self: Game, action: SemanticAction) -> Transition:
        return Transition(state=self.state, events=())

    def broken_advance(self: Game) -> Transition:
        self._events = ()
        raise InvalidActionError("incorrect terminal error")

    monkeypatch.setattr(Game, "apply", broken_apply)
    monkeypatch.setattr(Game, "advance", broken_advance)
    violations = validate_terminal_rejection(game, action)
    messages = tuple(violation.message for violation in violations)

    assert _ids(violations) == ("INV-005",) * (3 if phase is Phase.GAME_END else 1)
    assert messages[0].startswith("apply accepted")
    if phase is Phase.GAME_END:
        assert messages[1].startswith("advance raised InvalidActionError")
        assert messages[2] == "advance changed events"
    assert (game.state, game.events) == (state, events)


def test_inv_006_checks_all_seats_and_isolates_mutating_observation_and_scoring(
    game: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = game.state
    snapshot = state.model_copy(deep=True)
    builder = ObservationBuilder.build
    viewed = []

    def mutating_builder(probe: GameState, seat: Seat, **kwargs: object) -> Observation:
        viewed.append(seat)
        object.__setattr__(probe.player(seat), "score", -1)
        return builder(probe, seat, **kwargs)

    def mutating_score(probe: GameState, winner: Seat) -> ScoringResult:
        object.__setattr__(probe.round.wall, "remaining_tile_ids", ())
        return ScoringResult(winner=winner, patterns=())

    assert validate_purity(state, game.ruleset) == ()
    monkeypatch.setattr(ObservationBuilder, "build", staticmethod(mutating_builder))
    monkeypatch.setattr(game.ruleset, "score_win", mutating_score)
    violations = validate_purity(state, game.ruleset, winner=Seat.EAST)

    assert viewed == list(Seat)
    assert _ids(violations) == ("INV-006",) * 5
    assert violations[-1].message == "scoring for east changed state"
    assert state == snapshot


def test_inv_007_reports_misordered_events_and_wrong_cursor(game: Game) -> None:
    events = (game.events[1], game.events[0], *game.events[2:])
    state = game.state.model_copy(update={"next_event_sequence": len(events) + 1})

    violations = validate_event_sequence(state, events)

    assert _ids(violations) == ("INV-007",) * 3
    assert validate_invariants(state, events=events) == violations
    negative = game.state.model_copy(update={"next_event_sequence": -1})
    assert _ids(validate_invariants(negative)) == ("INV-007",)


def test_inv_007_and_inv_011_overlap_on_an_out_of_range_trigger_without_events(game: Game) -> None:
    game.apply(_discard_from_east(game))
    state = game.state
    sequence = state.next_event_sequence
    discard = state.round.pending_discard.model_copy(update={"event_sequence": sequence})
    window = state.round.reaction_window.model_copy(update={"trigger_event_sequence": sequence})

    assert _ids(validate_invariants(_with_round(state, pending_discard=discard, reaction_window=window))) == (
        "INV-007",
        "INV-011",
    )


def test_inv_008_reports_state_mismatch_and_replay_rejection(game: Game) -> None:
    state, events = game.state, game.events
    assert validate_replay_equivalence(game) == ()
    game._state = _with_round(state, turn=Seat.SOUTH)
    assert _ids(validate_replay_equivalence(game)) == ("INV-008",)
    game._state = state
    game._events = (events[1], events[0], *events[2:])
    assert _ids(validate_replay_equivalence(game)) == ("INV-008",)
    assert _ids(validate_game_invariants(game)) == ("INV-007", "INV-007", "INV-008")


def test_inv_009_reports_nested_private_ids_and_privileged_metadata(
    game: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = game.state
    south_tile = state.player(Seat.SOUTH).hand.concealed_tile_ids[0]
    wall_tile = state.round.wall.remaining_tile_ids[0]
    observation = game.observe(Seat.EAST)
    assert validate_observation_privacy(state, observation) == ()
    leaked = observation.model_copy(
        update={
            "own_concealed_tiles": (*observation.own_concealed_tiles, state.tile(south_tile)),
            "legal_actions": (*observation.legal_actions, DiscardAction(actor=Seat.EAST, tile_instance_id=wall_tile)),
            "seed": state.seed,
        }
    )
    events = list(leaked.visible_events)
    event = events[0]
    events[0] = event.model_copy(update={"payload": event.payload.model_copy(update={"game_id": state.game_id})})
    leaked = leaked.model_copy(update={"visible_events": tuple(events)})

    violations = validate_observation_privacy(state, leaked)

    assert _ids(violations) == ("INV-009",) * 4
    assert any(
        "own_concealed_tiles" in violation.message and str(south_tile) in violation.message for violation in violations
    )
    assert any("legal_actions" in violation.message and str(wall_tile) in violation.message for violation in violations)
    assert any(".seed" in violation.message for violation in violations)
    assert any(".payload.game_id" in violation.message for violation in violations)

    observe = Game.observe

    def leaking_observe(self: Game, seat: Seat) -> Observation:
        return leaked if seat is Seat.EAST else observe(self, seat)

    monkeypatch.setattr(Game, "observe", leaking_observe)
    assert validate_game_invariants(game) == violations


def test_inv_009_catches_leaked_opponent_deal_in_an_older_round(game: Game) -> None:
    observation = game.observe(Seat.EAST)
    events = list(observation.visible_events)
    index = next(i for i, event in enumerate(events) if isinstance(event.payload, VisibleTilesDealtPayload))
    deal = events[index].payload
    allocations = list(deal.allocations)
    allocations[1] = allocations[1].model_copy(update={"tile_instance_ids": (18,)})
    events[index] = events[index].model_copy(
        update={"payload": deal.model_copy(update={"allocations": tuple(allocations)})}
    )
    leaked = observation.model_copy(update={"visible_events": tuple(events)})

    assert _ids(validate_observation_privacy(_with_round(game.state, round_index=1), leaked)) == ("INV-009",)


def test_inv_010_checks_each_pending_actor_and_ignores_complete_windows(
    game: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(game.ruleset, "legal_actions", lambda state, actor: ())
    assert _ids(validate_non_deadlock(game.state, game.ruleset)) == ("INV-010",)
    trigger = PendingDiscard(player=Seat.EAST, tile_instance_id=18, event_sequence=0)
    window = ReactionWindow(
        trigger_event_sequence=0,
        eligible_actors=(Seat.NORTH, Seat.SOUTH, Seat.WEST),
        responses=(PassAction(actor=Seat.WEST),),
    )
    state = _with_round(game.state, phase=Phase.REACTION, pending_discard=trigger, reaction_window=window)
    violations = validate_non_deadlock(state, game.ruleset)
    assert _ids(violations) == ("INV-010", "INV-010")
    assert tuple(violation.message for violation in violations) == (
        "south has no legal action",
        "north has no legal action",
    )
    complete = window.model_copy(update={"responses": tuple(PassAction(actor=seat) for seat in window.eligible_actors)})
    assert validate_non_deadlock(_with_round(state, reaction_window=complete), game.ruleset) == ()


def test_inv_011_reports_missing_window_and_inconsistent_discard_trigger(game: Game) -> None:
    game.apply(_discard_from_east(game))
    state = game.state
    assert validate_invariants(state) == ()
    assert _ids(validate_invariants(_with_round(state, reaction_window=None))) == ("INV-011",)
    assert _ids(validate_invariants(_with_round(state, pending_discard=None))) == ("INV-011",)
    discard = state.round.pending_discard.model_copy(update={"player": Seat.WEST, "event_sequence": 0})
    assert _ids(validate_invariants(_with_round(state, pending_discard=discard))) == ("INV-011",) * 3


def test_inv_011_checks_added_kong_location_and_pon(game: Game) -> None:
    kong = PendingAddedKong(player=Seat.EAST, tile_instance_id=18, meld_index=1, event_sequence=0)
    state = _with_round(
        game.state,
        phase=Phase.REACTION,
        pending_added_kong=kong,
        reaction_window=ReactionWindow(trigger_event_sequence=0, eligible_actors=()),
    )
    violations = validate_invariants(state)
    assert _ids(violations) == ("INV-011", "INV-011")
    assert "proposer" in violations[0].message
    assert "pon at meld index 1" in violations[1].message


def test_inv_012_checks_result_presence_and_conserved_score(game: Game) -> None:
    state = game.state
    assert _ids(validate_invariants(_with_round(state, phase=Phase.GAME_END))) == ("INV-012", "INV-012")
    result = GameResult(
        reason=GameEndReason.DEALER_CYCLE_COMPLETE,
        ranking=tuple(Seat),
        final_scores=tuple((seat, 30_000) for seat in Seat),
        rounds_played=1,
    )
    draw = RoundResult(reason=RoundEndReason.WALL_EXHAUSTED)
    state = _with_score_deltas(_with_round(state, result=draw), {Seat.EAST: 1})
    state = state.model_copy(update={"result": result})
    assert _ids(validate_invariants(state)) == ("INV-012",) * 4


def test_inv_012_accounts_for_scores_per_seat_when_events_are_supplied(game: Game) -> None:
    state = _with_score_deltas(game.state, {Seat.EAST: -200, Seat.SOUTH: 200})
    assert validate_invariants(state) == ()
    violations = validate_invariants(state, events=game.events)
    assert _ids(violations) == ("INV-012",)
    assert "player scores do not match the recorded transfers" == violations[0].message


def test_snapshot_aggregates_multiple_invariants_in_stable_order(game: Game) -> None:
    state = _duplicate_tile_18(game.state)
    state = _with_round(state, reaction_window=ReactionWindow(trigger_event_sequence=0, eligible_actors=()))
    state = _with_score_deltas(state, {Seat.SOUTH: 1})
    state = state.model_copy(update={"next_event_sequence": len(game.events) + 2})
    snapshot = state.model_copy(deep=True)

    first = validate_invariants(state, ruleset=game.ruleset, events=game.events)
    assert _ids(first) == ("INV-001", "INV-007", "INV-011", "INV-012", "INV-012")
    assert validate_invariants(state, ruleset=game.ruleset, events=game.events) == first
    assert state == snapshot


def _assert_game_valid(game: Game) -> None:
    state, events = game.state, game.events
    rng = random.getstate()
    assert validate_game_invariants(game) == ()
    assert game.state is state and game.events is events
    assert random.getstate() == rng


def test_seed_42_validates_every_transition_through_game_end(game: Game) -> None:
    codes = {tile.instance_id: tile.tile.code for tile in game.state.tiles}
    phases = set()
    rounds: set[int] = set()
    _assert_game_valid(game)
    for _ in range(1500):
        state = game.state
        phases.add(state.round.phase)
        rounds.add(state.round.round_index)
        assert validate_invariants(state, ruleset=game.ruleset, events=game.events) == ()
        decision = game.current_actor()
        if decision.kind is DecisionKind.TERMINAL:
            break
        if decision.kind is DecisionKind.AUTOMATIC:
            game.advance()
            continue
        actor = decision.eligible_actors[0]
        actions = game.legal_actions(actor)
        action = actions[0]
        if isinstance(action, DiscardAction):
            counts = Counter(codes[i] for i in state.player(actor).hand.concealed_tile_ids)
            action = min(
                (candidate for candidate in actions if isinstance(candidate, DiscardAction)),
                key=lambda candidate: (counts[codes[candidate.tile_instance_id]], candidate.tile_instance_id),
            )
        assert validate_decision_eligibility(state, action, game.ruleset) == ()
        game.apply(action)
    else:
        pytest.fail("seed-42 game did not end within 1500 transitions")

    assert phases >= {Phase.SELF_ACTION, Phase.REACTION, Phase.ROUND_END, Phase.GAME_END}
    assert len(rounds) > 1
    assert {event.kind for event in game.events} >= {
        EventKind.CHI_CALLED,
        EventKind.PON_CALLED,
        EventKind.ROUND_DRAWN,
        EventKind.HAND_SCORED,
        EventKind.SCORE_SETTLED,
        EventKind.GAME_ENDED,
    }
    assert {event.payload.meld.kind for event in game.events if isinstance(event.payload, KongDeclaredPayload)} == {
        MeldKind.CONCEALED_KONG,
        MeldKind.EXPOSED_KONG,
        MeldKind.ADDED_KONG,
    }
    assert validate_terminal_rejection(game, DiscardAction(actor=Seat.EAST, tile_instance_id=18)) == ()
    _assert_game_valid(game)


def test_robbed_kong_keeps_tile_conservation_and_public_proposal(game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
    # South calls pon on East's m1, then offers its fourth copy while West is waiting for m1.
    hands = {
        Seat.EAST: (2,),
        Seat.SOUTH: (0, 1, 3, 126),
        Seat.WEST: (4, 8, 12, 13, 14, 40, 41, 42, 80, 81, 82, 108, 109, 110, 120, 121),
    }
    draws = (124, 128, 132, 135)
    reserved = {*draws, *(tile_id for hand in hands.values() for tile_id in hand)}
    filler = iter(tile_id for tile_id in range(136) if tile_id not in reserved)
    for seat in Seat:
        fixed = hands.get(seat, ())
        size = 17 if seat is Seat.EAST else 16
        hands[seat] = fixed + tuple(next(filler) for _ in range(size - len(fixed)))
    deal = tuple(tile_id for start in range(0, 16, 4) for seat in Seat for tile_id in hands[seat][start : start + 4])
    prefix = (*deal, hands[Seat.EAST][-1], *draws)
    wall = WallState(remaining_tile_ids=(*prefix, *(i for i in range(144) if i not in prefix)))
    monkeypatch.setattr("twmahjong.core.game.build_wall", lambda catalog, rng: wall)
    game.reset()
    _assert_game_valid(game)

    def apply(action: SemanticAction) -> None:
        game.apply(action)
        _assert_game_valid(game)

    def pass_and_advance() -> None:
        for seat in game.current_actor().eligible_actors:
            apply(PassAction(actor=seat))
        game.advance()
        _assert_game_valid(game)

    apply(DiscardAction(actor=Seat.EAST, tile_instance_id=2))
    apply(PonAction(actor=Seat.SOUTH, hand_tile_instance_ids=(0, 1), claimed_tile_instance_id=2))
    pass_and_advance()
    for seat, tile_id in ((Seat.SOUTH, 126), (Seat.WEST, 124), (Seat.NORTH, 128), (Seat.EAST, 132)):
        apply(DiscardAction(actor=seat, tile_instance_id=tile_id))
        pass_and_advance()
    apply(AddedKongAction(actor=Seat.SOUTH, meld_index=0, tile_instance_id=3))
    assert validate_purity(game.state, game.ruleset, winner=Seat.WEST) == ()
    apply(WinAction(actor=Seat.WEST, source=WinSource.ROB_KONG, winning_tile_instance_id=3))
    game.advance()
    _assert_game_valid(game)
    result = game.round_result()
    assert result.reason is RoundEndReason.WIN
    assert result.winning.source is WinSource.ROB_KONG
    assert game.state.player(Seat.SOUTH).hand.melds[0].kind is MeldKind.PON
    assert validate_terminal_rejection(game, DiscardAction(actor=Seat.EAST, tile_instance_id=18)) == ()

    transfers = result.settlement.transfers
    bad_transfer = transfers[0].model_copy(update={"points": -1})
    settlement = result.settlement.model_copy(update={"transfers": (bad_transfer, *transfers[1:])})
    state = _with_round(game.state, result=result.model_copy(update={"settlement": settlement}))
    assert _ids(validate_invariants(state)) == ("INV-012", "INV-012")
