"""Read-only checks for authoritative state and focused checks for engine behavior."""

from collections import Counter, defaultdict
from collections.abc import Iterator
from copy import deepcopy
from dataclasses import dataclass

from twmahjong.core.action import SemanticAction, WinAction
from twmahjong.core.decision import DecisionKind
from twmahjong.core.event import Event, EventKind, ScoreSettledPayload
from twmahjong.core.exceptions import InvalidActionError, TerminalStateError
from twmahjong.core.game import Game
from twmahjong.core.meld import Meld, MeldKind
from twmahjong.core.model import DomainModel
from twmahjong.core.phase import Phase
from twmahjong.core.result import RoundEndReason, SettlementTransfer, WinningResult, WinSource
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState
from twmahjong.observation.builder import ObservationBuilder
from twmahjong.observation.events import (
    VisibleAddedKongProposedPayload,
    VisibleFlowerReplacementDrawnPayload,
    VisibleKongDeclaredPayload,
    VisibleReactionClaimedPayload,
    VisibleRoundStartedPayload,
    VisibleTileDrawnPayload,
    VisibleTilesDealtPayload,
)
from twmahjong.observation.semantic import Observation
from twmahjong.protocol import PROTOCOL_VERSION, Replay, ReplayHeader, reconstruct
from twmahjong.rulesets.base import Ruleset
from twmahjong.rulesets.tw16_mm_2025.catalog import CANONICAL_TILE_CATALOG

_INITIAL_SCORE = 30_000
_CANONICAL_TILES = {tile.instance_id: tile for tile in CANONICAL_TILE_CATALOG.physical_tiles}


@dataclass(frozen=True, slots=True)
class InvariantViolation:
    """One machine-readable invariant failure."""

    invariant_id: str
    message: str


def _mark_tile_locations(seen: bytearray, tile_ids: tuple[int, ...]) -> bool:
    for tile_id in tile_ids:
        if not 0 <= tile_id < 144 or seen[tile_id]:
            return False
        seen[tile_id] += 1
    return True


def _has_canonical_tile_locations(state: GameState) -> bool:
    seen = bytearray(144)
    if not _mark_tile_locations(seen, state.round.wall.remaining_tile_ids):
        return False
    for player in state.players:
        hand = player.hand
        if not (
            _mark_tile_locations(seen, hand.concealed_tile_ids)
            and _mark_tile_locations(seen, hand.flower_tile_ids)
            and _mark_tile_locations(seen, player.discards)
        ):
            return False
        for meld in hand.melds:
            if not _mark_tile_locations(seen, meld.tile_instance_ids):
                return False
    return seen.count(1) == 144


def _validate_tile_locations(state: GameState) -> Iterator[InvariantViolation]:
    if (
        len(state.tiles) == 144
        and state.tiles is CANONICAL_TILE_CATALOG.physical_tiles
        and _has_canonical_tile_locations(state)
    ):
        return

    locations: dict[int, list[str]] = defaultdict(list)

    def record(tile_ids: tuple[int, ...], location: str) -> None:
        for index, tile_id in enumerate(tile_ids):
            locations[tile_id].append(f"{location}[{index}]")

    record(state.round.wall.remaining_tile_ids, "live wall.remaining_tile_ids")
    for player in state.players:
        seat = player.seat.value
        record(player.hand.concealed_tile_ids, f"{seat}.hand.concealed_tile_ids")
        for index, meld in enumerate(player.hand.melds):
            record(meld.tile_instance_ids, f"{seat}.hand.melds[{index}].tile_instance_ids")
        record(player.hand.flower_tile_ids, f"{seat}.hand.flower_tile_ids")
        record(player.discards, f"{seat}.discards")

    inventory = {tile.instance_id for tile in state.tiles}
    for tile_id in sorted(inventory | locations.keys()):
        places = locations.get(tile_id, [])
        if tile_id not in inventory:
            yield InvariantViolation("INV-001", f"unknown physical ID {tile_id} at {', '.join(places)}")
        if len(places) > 1:
            yield InvariantViolation("INV-001", f"physical ID {tile_id} occurs in {', '.join(places)}")
        elif not places:
            yield InvariantViolation("INV-001", f"physical ID {tile_id} is missing from all locations")


def _validate_inventory(state: GameState) -> Iterator[InvariantViolation]:
    if state.tiles is CANONICAL_TILE_CATALOG.physical_tiles:
        return
    counts = Counter(tile.instance_id for tile in state.tiles)
    for tile_id in sorted(_CANONICAL_TILES.keys() | counts.keys()):
        count = counts[tile_id]
        expected = int(tile_id in _CANONICAL_TILES)
        if count != expected:
            yield InvariantViolation(
                "INV-002", f"physical ID {tile_id} has {count} catalog entries, expected {expected}"
            )
    for tile in state.tiles:
        expected_tile = _CANONICAL_TILES.get(tile.instance_id)
        if expected_tile is not None and tile != expected_tile:
            yield InvariantViolation(
                "INV-002",
                f"physical ID {tile.instance_id} has an incorrect tile definition or copy index "
                f"(expected {expected_tile.tile.code}, copy {expected_tile.copy_index})",
            )


def validate_decision_eligibility(
    state: GameState, action: SemanticAction, ruleset: Ruleset
) -> tuple[InvariantViolation, ...]:
    """Check a proposed action against a decision and its authoritative legal actions."""
    try:
        decision = state.round.decision
        if decision.kind not in {DecisionKind.PLAYER, DecisionKind.REACTION}:
            return (InvariantViolation("INV-003", f"{decision.kind.value} is not a player decision"),)
        if action.actor not in decision.eligible_actors:
            return (InvariantViolation("INV-003", f"{action.actor.value} is not eligible to act"),)
        if action not in ruleset.legal_actions(state.model_copy(deep=True), action.actor):
            return (InvariantViolation("INV-003", f"{action.kind.value} is not legal for {action.actor.value}"),)
    except Exception as error:
        return (InvariantViolation("INV-003", f"decision eligibility failed with {type(error).__name__}"),)
    return ()


def _validate_rejection(
    game: Game,
    invariant_id: str,
    expected_error: type[Exception],
    operation: str,
    *args: object,
) -> tuple[InvariantViolation, ...]:
    probe = deepcopy(game)
    state_before = probe.state.model_copy(deep=True)
    events_before = deepcopy(probe.events)
    violations = []
    try:
        getattr(probe, operation)(*args)
    except expected_error:
        pass
    except Exception as error:
        violations.append(
            InvariantViolation(
                invariant_id, f"{operation} raised {type(error).__name__}, expected {expected_error.__name__}"
            )
        )
    else:
        violations.append(InvariantViolation(invariant_id, f"{operation} accepted an action it must reject"))
    try:
        state_changed = probe.state != state_before
    except ValueError:
        state_changed = True
    if state_changed:
        violations.append(InvariantViolation(invariant_id, f"{operation} changed state"))
    if probe.events != events_before:
        violations.append(InvariantViolation(invariant_id, f"{operation} changed events"))
    return tuple(violations)


def validate_invalid_action_atomicity(game: Game, invalid_action: object) -> tuple[InvariantViolation, ...]:
    """Check that an invalid submission raises InvalidActionError and is atomic."""
    return _validate_rejection(game, "INV-004", InvalidActionError, "apply", invalid_action)


def validate_terminal_rejection(game: Game, action: SemanticAction) -> tuple[InvariantViolation, ...]:
    """Probe the terminal action guards using independent copies of the game."""
    if not game.state.round.is_terminal:
        return ()
    violations = _validate_rejection(game, "INV-005", TerminalStateError, "apply", action)
    if game.state.is_terminal:
        violations += _validate_rejection(game, "INV-005", TerminalStateError, "advance")
    return violations


def validate_purity(
    state: GameState, ruleset: Ruleset, *, winner: Seat | None = None
) -> tuple[InvariantViolation, ...]:
    """Compare state before and after constructing each view and scoring an applicable win."""
    violations = []
    for seat in Seat:
        probe = state.model_copy(deep=True)
        try:
            ObservationBuilder.build(probe, seat, legal_actions=ruleset.legal_actions(probe, seat))
        except Exception as error:
            violations.append(
                InvariantViolation("INV-006", f"observation for {seat.value} raised {type(error).__name__}")
            )
        if probe != state:
            violations.append(InvariantViolation("INV-006", f"observation for {seat.value} changed state"))

    if winner is not None:
        probe = state.model_copy(deep=True)
        try:
            ruleset.score_win(probe, winner)
        except Exception as error:
            violations.append(
                InvariantViolation("INV-006", f"scoring for {winner.value} raised {type(error).__name__}")
            )
        if probe != state:
            violations.append(InvariantViolation("INV-006", f"scoring for {winner.value} changed state"))
    return tuple(violations)


def validate_event_sequence(
    state: GameState, events: tuple[Event, ...] | None = None
) -> tuple[InvariantViolation, ...]:
    """Check the event cursor, any reaction sequences, and the supplied event log."""
    violations = []
    next_sequence = state.next_event_sequence
    if next_sequence < 0:
        violations.append(InvariantViolation("INV-007", f"negative next_event_sequence {next_sequence}"))
    if events is not None:
        for expected, event in enumerate(events):
            if event.sequence != expected:
                violations.append(
                    InvariantViolation("INV-007", f"event at index {expected} has sequence {event.sequence}")
                )
        if next_sequence != len(events):
            violations.append(
                InvariantViolation("INV-007", f"next_event_sequence {next_sequence}, expected {len(events)}")
            )

    round_state = state.round
    sequences = []
    if round_state.reaction_window is not None:
        sequences.append(round_state.reaction_window.trigger_event_sequence)
    for trigger in (round_state.pending_discard, round_state.pending_added_kong):
        if trigger is not None and trigger.event_sequence not in sequences:
            sequences.append(trigger.event_sequence)
    for sequence in sequences:
        if not 0 <= sequence < next_sequence:
            violations.append(
                InvariantViolation(
                    "INV-007", f"trigger sequence {sequence} is outside the event range [0, {next_sequence})"
                )
            )
    return tuple(violations)


def validate_replay_equivalence(game: Game) -> tuple[InvariantViolation, ...]:
    """Reconstruct the authoritative history in a fresh game and compare the results."""
    state = game.state
    try:
        replay = Replay(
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
        reconstructed = reconstruct(replay, game.ruleset)
    except Exception as error:
        return (InvariantViolation("INV-008", f"replay reconstruction failed with {type(error).__name__}"),)
    if reconstructed != state:
        return (InvariantViolation("INV-008", "reconstructed state or terminal result differs from the original"),)
    return ()


def _observation_fields(value: object) -> Iterator[tuple[str, object]]:
    if isinstance(value, DomainModel):
        yield from vars(value).items()
        yield from (value.model_extra or {}).items()
    elif isinstance(value, dict):
        yield from value.items()


def _validate_visible_value(
    value: object,
    path: str,
    hidden: set[int],
    game_id: str,
    *,
    winning: WinningResult | None,
    public_kong_tile: int | None,
    tile_field: bool = False,
) -> Iterator[InvariantViolation]:
    if isinstance(value, (tuple, list)):
        for index, item in enumerate(value):
            yield from _validate_visible_value(
                item,
                f"{path}[{index}]",
                hidden,
                game_id,
                winning=winning,
                public_kong_tile=public_kong_tile,
                tile_field=tile_field,
            )
        return
    if (tile_field and type(value) is int and value in hidden) or (isinstance(value, str) and value == game_id):
        yield InvariantViolation("INV-009", f"{path} reveals hidden value {value!r}")
        return
    # Only the authoritative winning decomposition and the current added-kong proposal reveal concealed IDs.
    if winning is not None and isinstance(value, WinningResult) and value == winning:
        hidden = hidden - _winning_tile_ids(winning)
    for field, item in _observation_fields(value):
        field_path = f"{path}.{field}"
        if field in {"seed", "game_id", "wall_tile_ids", "remaining_tile_ids"}:
            yield InvariantViolation("INV-009", f"{field_path} exposes privileged metadata")
            continue
        allowed_kong_tile = (
            public_kong_tile is not None
            and item == public_kong_tile
            and (
                isinstance(value, VisibleAddedKongProposedPayload)
                and field == "tile_instance_id"
                or isinstance(value, WinAction)
                and value.source is WinSource.ROB_KONG
                and field == "winning_tile_instance_id"
            )
        )
        if not allowed_kong_tile:
            yield from _validate_visible_value(
                item,
                field_path,
                hidden,
                game_id,
                winning=winning,
                public_kong_tile=public_kong_tile,
                tile_field=field == "instance_id"
                or field.endswith(("tile_ids", "tile_instance_id", "tile_instance_ids")),
            )


def _winning_tile_ids(winning: WinningResult) -> set[int]:
    return {
        winning.winning_tile_instance_id,
        *winning.decomposition.pair_tile_instance_ids,
        *(tile_id for group in winning.decomposition.groups for tile_id in group.tile_instance_ids),
    }


def validate_observation_privacy(state: GameState, observation: Observation) -> tuple[InvariantViolation, ...]:
    """Inspect typed physical ID fields across the snapshot, actions, and visible event history."""
    viewer = observation.player
    wall = set(state.round.wall.remaining_tile_ids)
    concealed = {
        tile_id for player in state.players if player.seat is not viewer for tile_id in player.hand.concealed_tile_ids
    }
    concealed.update(
        tile_id
        for player in state.players
        if player.seat is not viewer
        for meld in player.hand.melds
        if meld.kind is MeldKind.CONCEALED_KONG
        for tile_id in meld.tile_instance_ids
    )
    pending = state.round.pending_added_kong
    kong_tile = pending.tile_instance_id if pending is not None and pending.tile_instance_id not in wall else None
    result = state.round.result
    winning = result.winning if result is not None else None
    if winning is not None:
        # A corrupted winning result cannot turn a wall tile or another player's tile into public information.
        hand = state.player(winning.winner).hand
        winner_tiles = set(hand.concealed_tile_ids)
        for meld in hand.melds:
            winner_tiles.update(meld.tile_instance_ids)
        winning_ids = _winning_tile_ids(winning)
        if not winning_ids <= winner_tiles or winning_ids & wall:
            winning = None
    hidden = wall | concealed
    # A claimed winning tile was already public and may also appear in its former owner's deal or draw.
    history_hidden = hidden
    if winning is not None and winning.source in {WinSource.DISCARD, WinSource.ROB_KONG}:
        history_hidden = hidden - {winning.winning_tile_instance_id}
    violations = []
    for field, value in _observation_fields(observation):
        if field == "visible_events":
            continue
        violations.extend(
            _validate_visible_value(
                {field: value},
                f"{viewer.value} observation",
                hidden,
                state.game_id,
                winning=winning,
                public_kong_tile=kong_tile,
            )
        )

    current_round = True
    for index, event in enumerate(observation.visible_events):
        payload = event.payload
        if isinstance(payload, VisibleRoundStartedPayload):
            current_round = payload.round_index == state.round.round_index
        path = f"{viewer.value} observation.visible_events[{index}]"
        violations.extend(
            _validate_visible_value(
                event,
                path,
                history_hidden if current_round else set(),
                state.game_id,
                winning=winning,
                public_kong_tile=kong_tile,
            )
        )
        # These fields are private to their owner even for prior rounds, whose IDs have since been redealt.
        if isinstance(payload, VisibleTilesDealtPayload):
            for allocation in payload.allocations:
                if allocation.seat is not viewer and allocation.tile_instance_ids:
                    violations.append(InvariantViolation("INV-009", f"{path} reveals {allocation.seat.value}'s deal"))
        if event.actor is not viewer and (
            isinstance(payload, (VisibleTileDrawnPayload, VisibleFlowerReplacementDrawnPayload))
            and payload.tile_instance_id is not None
            or isinstance(payload, VisibleKongDeclaredPayload)
            and isinstance(payload.meld, Meld)
            and payload.meld.kind is MeldKind.CONCEALED_KONG
            or isinstance(payload, VisibleReactionClaimedPayload)
        ):
            violations.append(InvariantViolation("INV-009", f"{path} reveals another seat's private tile details"))
    return tuple(violations)


def validate_non_deadlock(state: GameState, ruleset: Ruleset) -> tuple[InvariantViolation, ...]:
    """Check that each actor who owes an action has at least one legal option."""
    round_state = state.round
    if round_state.phase is Phase.SELF_ACTION:
        actors = (round_state.turn,)
    elif round_state.phase is Phase.REACTION and round_state.reaction_window is not None:
        actors = round_state.reaction_window.pending_actors
    else:
        return ()
    violations = []
    for actor in actors:
        try:
            actions = ruleset.legal_actions(state, actor)
        except Exception as error:
            violations.append(
                InvariantViolation("INV-010", f"legal actions unavailable for {actor.value}: {type(error).__name__}")
            )
        else:
            if not actions:
                violations.append(InvariantViolation("INV-010", f"{actor.value} has no legal action"))
    return tuple(violations)


def _validate_round_phase(state: GameState) -> Iterator[InvariantViolation]:
    round_state = state.round
    window = round_state.reaction_window
    discard = round_state.pending_discard
    kong = round_state.pending_added_kong
    if round_state.phase is not Phase.REACTION:
        for name, value in (("reaction_window", window), ("pending_discard", discard), ("pending_added_kong", kong)):
            if value is not None:
                yield InvariantViolation("INV-011", f"{name} exists outside the reaction phase")
        return
    if window is None:
        yield InvariantViolation("INV-011", "reaction phase is missing its reaction window")
    if (discard is None) == (kong is None):
        yield InvariantViolation("INV-011", "reaction phase requires exactly one trigger")
    players = {player.seat: player for player in state.players}
    for trigger in (discard, kong):
        if trigger is None:
            continue
        if trigger.player is not round_state.turn:
            yield InvariantViolation("INV-011", f"trigger from {trigger.player.value} does not match the turn")
        if window is not None and trigger.event_sequence != window.trigger_event_sequence:
            yield InvariantViolation("INV-011", "window and trigger event sequences differ")
        if not 0 <= trigger.event_sequence < state.next_event_sequence:
            yield InvariantViolation("INV-011", f"trigger sequence {trigger.event_sequence} is outside the event range")
    if discard is not None:
        discarder = players.get(discard.player)
        if discarder is None or discard.tile_instance_id not in discarder.discards:
            yield InvariantViolation(
                "INV-011", f"pending tile {discard.tile_instance_id} is not in the discarder’s discards"
            )
    if kong is not None:
        proposer = players.get(kong.player)
        if proposer is None or kong.tile_instance_id not in proposer.hand.concealed_tile_ids:
            yield InvariantViolation("INV-011", f"proposed tile {kong.tile_instance_id} is not in the proposer’s hand")
        melds = proposer.hand.melds if proposer is not None else ()
        pon = melds[kong.meld_index] if 0 <= kong.meld_index < len(melds) else None
        tiles = {tile.instance_id: tile.tile for tile in state.tiles}
        proposed = tiles.get(kong.tile_instance_id)
        if (
            pon is None
            or pon.kind is not MeldKind.PON
            or len(set(pon.tile_instance_ids)) != 3
            or len(pon.tile_instance_ids) != 3
            or pon.claimed_from in {None, kong.player}
            or pon.claimed_tile_instance_id not in pon.tile_instance_ids
            or kong.tile_instance_id in pon.tile_instance_ids
            or proposed is None
            or proposed.is_flower
            or any(tiles.get(tile_id) != proposed for tile_id in pon.tile_instance_ids)
        ):
            yield InvariantViolation("INV-011", f"added kong has no valid matching pon at meld index {kong.meld_index}")


def _validate_transfer(transfer: SettlementTransfer, label: str) -> Iterator[InvariantViolation]:
    if transfer.payer is transfer.receiver or min(transfer.points, transfer.pattern_tai, transfer.relation_tai) < 0:
        yield InvariantViolation("INV-012", f"{label} has an invalid payer, receiver or negative amount")
    expected = 1_000 + 200 * (transfer.pattern_tai + transfer.relation_tai)
    if transfer.points != expected:
        yield InvariantViolation("INV-012", f"{label} has {transfer.points} points, expected {expected}")


def _validate_results(state: GameState, events: tuple[Event, ...] | None) -> Iterator[InvariantViolation]:
    round_state = state.round
    result = round_state.result
    if (result is not None) != round_state.is_terminal:
        yield InvariantViolation("INV-012", f"round result does not match phase {round_state.phase.value}")
    if (state.result is not None) != state.is_terminal:
        yield InvariantViolation("INV-012", f"game result does not match phase {round_state.phase.value}")

    scores = {player.seat: player.score for player in state.players}
    total = sum(player.score for player in state.players)
    if total != 4 * _INITIAL_SCORE:
        yield InvariantViolation("INV-012", f"total player score is {total}, expected 120000")
    if state.result is not None and (
        dict(state.result.final_scores) != scores or len(state.result.final_scores) != len(scores)
    ):
        yield InvariantViolation("INV-012", "final scores differ from state player scores")

    settlement = result.settlement if result is not None else None
    if result is not None:
        winning, scoring = result.winning, result.scoring
        if result.reason is RoundEndReason.WIN and (winning is None or scoring is None or settlement is None):
            yield InvariantViolation("INV-012", "winning round is missing its win, scoring or settlement")
        if result.reason is RoundEndReason.WALL_EXHAUSTED and (winning or scoring or settlement):
            yield InvariantViolation("INV-012", "exhaustive draw contains a win, scoring or settlement")
        if settlement is not None:
            for index, transfer in enumerate(settlement.transfers):
                label = f"round transfer {index}"
                yield from _validate_transfer(transfer, label)
                if scoring is not None and transfer.pattern_tai != scoring.total_tai:
                    yield InvariantViolation("INV-012", f"{label} has tai inconsistent with the scoring result")
                relation = (
                    1 + 2 * round_state.dealer_repeat_count
                    if round_state.dealer in (transfer.payer, transfer.receiver)
                    else 0
                )
                if transfer.relation_tai != relation:
                    yield InvariantViolation("INV-012", f"{label} has incorrect dealer relation tai")
            if winning is not None:
                payers = (
                    tuple(seat for seat in Seat if seat is not winning.winner)
                    if winning.source is WinSource.SELF_DRAW
                    else (winning.payer,)
                )
                if Counter(transfer.payer for transfer in settlement.transfers) != Counter(payers) or any(
                    transfer.receiver is not winning.winner for transfer in settlement.transfers
                ):
                    yield InvariantViolation("INV-012", "round transfers do not match the win's payers and receiver")

    if events is not None:
        accounted = dict.fromkeys(Seat, _INITIAL_SCORE)
        round_settlements = []
        for event in events:
            if event.kind is EventKind.ROUND_STARTED:
                round_settlements.clear()
            if isinstance(event.payload, ScoreSettledPayload):
                event_settlement = event.payload.settlement
                round_settlements.append(event_settlement)
                for index, transfer in enumerate(event_settlement.transfers):
                    if event_settlement != settlement:
                        yield from _validate_transfer(transfer, f"event {event.sequence} transfer {index}")
                    if transfer.payer not in accounted or transfer.receiver not in accounted:
                        yield InvariantViolation(
                            "INV-012", f"event {event.sequence} transfer {index} names an unknown seat"
                        )
                        continue
                    accounted[transfer.payer] -= transfer.points
                    accounted[transfer.receiver] += transfer.points
        if accounted != scores:
            yield InvariantViolation("INV-012", "player scores do not match the recorded transfers")
        if round_settlements != ([] if settlement is None else [settlement]):
            yield InvariantViolation("INV-012", "current round settlement differs from recorded settlement events")


def validate_invariants(
    state: GameState, *, ruleset: Ruleset | None = None, events: tuple[Event, ...] | None = None
) -> tuple[InvariantViolation, ...]:
    """Return all detected snapshot violations in invariant ID order."""
    return (
        *_validate_tile_locations(state),
        *_validate_inventory(state),
        *validate_event_sequence(state, events),
        *(validate_non_deadlock(state, ruleset) if ruleset is not None else ()),
        *_validate_round_phase(state),
        *_validate_results(state, events),
    )


def validate_game_invariants(game: Game) -> tuple[InvariantViolation, ...]:
    """Combine snapshot checks with every player's privacy check and replay equivalence."""
    state = game.state
    violations = list(validate_invariants(state, ruleset=game.ruleset, events=game.events))
    probe = deepcopy(game)
    for seat in Seat:
        try:
            observation = probe.observe(seat)
            violations.extend(validate_observation_privacy(state, observation))
        except Exception as error:
            violations.append(
                InvariantViolation(
                    "INV-009", f"observation for {seat.value} could not be checked: {type(error).__name__}"
                )
            )
    violations.extend(validate_replay_equivalence(game))
    return tuple(sorted(violations, key=lambda violation: violation.invariant_id))
