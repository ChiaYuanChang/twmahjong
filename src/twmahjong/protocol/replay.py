"""Replay reconstruction boundary."""

from twmahjong._version import __version__
from twmahjong.core.action import (
    AddedKongAction,
    ConcealedKongAction,
    DiscardAction,
    PassAction,
    SemanticAction,
    WinAction,
)
from twmahjong.core.decision import DecisionKind
from twmahjong.core.event import (
    AddedKongProposedPayload,
    Event,
    EventKind,
    KongDeclaredPayload,
    ReactionClaimedPayload,
    ReactionPassedPayload,
    TileDiscardedPayload,
    WinDeclaredPayload,
)
from twmahjong.core.exceptions import ReplayValidationError, TWMahjongError
from twmahjong.core.game import Game
from twmahjong.core.meld import Meld, MeldKind
from twmahjong.core.result import WinSource
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState
from twmahjong.protocol.schema import PROTOCOL_VERSION, Replay
from twmahjong.rulesets.base import Ruleset


def _validate_replay(replay: Replay, ruleset: Ruleset) -> None:
    if not isinstance(replay, Replay):
        raise ReplayValidationError("expected a Replay instance")
    try:
        # Validate nested values even when model_copy or model_construct bypassed validators.
        validated = Replay.model_validate(replay.model_dump(warnings="error"), strict=True)
    except (TWMahjongError, ValueError, TypeError) as error:
        raise ReplayValidationError(f"invalid replay: {error}") from error
    if validated != replay:
        raise ReplayValidationError("replay does not match its model contract")

    header = replay.header
    descriptor = ruleset.descriptor
    expected = {
        "protocol_version": PROTOCOL_VERSION,
        "ruleset": descriptor,
        "engine_version": __version__,
        "players": tuple(seat.value for seat in Seat),
        "game_id": f"{descriptor.ruleset_id}:{descriptor.ruleset_version}:{header.seed}",
    }
    for field, value in expected.items():
        if getattr(header, field) != value:
            raise ReplayValidationError(f"replay header {field} does not match the engine configuration")
    if not replay.events:
        raise ReplayValidationError("replay must contain events")
    for index, event in enumerate(replay.events):
        if event.sequence != index:
            raise ReplayValidationError(f"expected event sequence {index}, got {event.sequence}", sequence=index)


def _compare_events(recorded: tuple[Event, ...], generated: tuple[Event, ...], pos: int) -> int:
    for index, event in enumerate(generated, start=pos):
        if index >= len(recorded):
            raise ReplayValidationError(f"missing {event.kind.value} at sequence {index}", sequence=index)
        if event != recorded[index]:
            raise ReplayValidationError(
                f"recorded event at sequence {index} does not match generated {event.kind.value}", sequence=index
            )
    return pos + len(generated)


def _action_from_events(events: tuple[Event, ...], pos: int) -> SemanticAction:
    # A declined win can precede the action event in the same Game.apply batch.
    if events[pos].kind is EventKind.PASSED_WIN_CHANGED:
        pos += 1
    if pos == len(events):
        raise ReplayValidationError("missing action event after passed-win change", sequence=pos)

    event = events[pos]
    actor = event.actor
    if actor is not None:
        match event.payload:
            case TileDiscardedPayload(tile_instance_id=tile_id):
                return DiscardAction(actor=actor, tile_instance_id=tile_id)
            case KongDeclaredPayload(meld=Meld(kind=MeldKind.CONCEALED_KONG, tile_instance_ids=(_, _, _, _) as tiles)):
                return ConcealedKongAction(actor=actor, tile_instance_ids=tiles)
            case AddedKongProposedPayload(meld_index=meld_index, tile_instance_id=tile_id):
                return AddedKongAction(actor=actor, meld_index=meld_index, tile_instance_id=tile_id)
            case WinDeclaredPayload(winning=winning) if winning.source is WinSource.SELF_DRAW:
                return WinAction(
                    actor=actor, source=WinSource.SELF_DRAW, winning_tile_instance_id=winning.winning_tile_instance_id
                )
            case ReactionPassedPayload():
                return PassAction(actor=actor)
            case ReactionClaimedPayload(response=response):
                return response
    raise ReplayValidationError(f"expected an action event, got {event.kind.value}", sequence=event.sequence)


def reconstruct(replay: Replay, ruleset: Ruleset) -> GameState:
    """Reconstruct a game at a transition boundary and verify any recorded result."""
    _validate_replay(replay, ruleset)
    game = Game(ruleset=ruleset, seed=replay.header.seed)
    try:
        game.start()
    except (TWMahjongError, ValueError) as error:
        raise ReplayValidationError(f"could not start replay: {error}", sequence=0) from error

    events = replay.events
    pos = _compare_events(events, game.events, 0)
    while pos < len(events):
        decision = game.current_actor()
        if decision.kind is DecisionKind.TERMINAL:
            raise ReplayValidationError("unexpected event after game end", sequence=events[pos].sequence)
        action = None if decision.kind is DecisionKind.AUTOMATIC else _action_from_events(events, pos)
        try:
            transition = game.advance() if action is None else game.apply(action)
        except (TWMahjongError, ValueError) as error:
            raise ReplayValidationError(
                f"could not replay transition at sequence {pos}: {error}", sequence=pos
            ) from error
        pos = _compare_events(events, transition.events, pos)

    if replay.result is not None:
        if not game.is_game_terminal():
            raise ReplayValidationError("recorded result requires a completed game", sequence=pos)
        if game.state.result != replay.result or game.game_result() != replay.result:
            raise ReplayValidationError(
                "recorded result does not match reconstructed result", sequence=events[-1].sequence
            )
    return game.state
