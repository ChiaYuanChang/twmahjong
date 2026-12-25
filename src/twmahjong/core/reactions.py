"""Pure reaction-window opening and response collection; no arbitration policy."""

from twmahjong.core.action import PassAction, SemanticAction
from twmahjong.core.event import EventKind, ReactionClaimedPayload, ReactionPassedPayload
from twmahjong.core.exceptions import InvalidActionError
from twmahjong.core.lifecycle import emit
from twmahjong.core.phase import Phase
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState, ReactionWindow
from twmahjong.core.transition import Transition
from twmahjong.rulesets.base import Ruleset


def open_reaction_window(state: GameState, ruleset: Ruleset) -> GameState:
    """Ask the authoritative generator which other seats have satisfiable reactions."""
    trigger = state.round.pending_discard or state.round.pending_added_kong
    if state.round.phase is not Phase.REACTION or trigger is None:
        raise InvalidActionError("reaction window requires a discard or added-kong trigger")
    seats = tuple(seat for seat in Seat if seat is not trigger.player)
    window = ReactionWindow(trigger_event_sequence=trigger.event_sequence, eligible_actors=seats)
    state = state.model_copy(update={"round": state.round.model_copy(update={"reaction_window": window})})
    eligible = tuple(seat for seat in seats if ruleset.legal_actions(state, seat))
    return state.model_copy(
        update={
            "round": state.round.model_copy(
                update={"reaction_window": window.model_copy(update={"eligible_actors": eligible})}
            )
        }
    )


def collect_reaction(state: GameState, action: SemanticAction) -> Transition:
    """Record one response ``Game.apply`` already accepted, in canonical seat order."""
    window = state.round.reaction_window
    responses = tuple(sorted((*window.responses, action), key=lambda response: tuple(Seat).index(response.actor)))
    state = state.model_copy(
        update={
            "round": state.round.model_copy(
                update={"reaction_window": window.model_copy(update={"responses": responses})}
            )
        }
    )
    if isinstance(action, PassAction):
        return emit(
            state,
            EventKind.REACTION_PASSED,
            ReactionPassedPayload(trigger_event_sequence=window.trigger_event_sequence),
            action.actor,
        )
    return emit(
        state,
        EventKind.REACTION_CLAIMED,
        ReactionClaimedPayload(trigger_event_sequence=window.trigger_event_sequence, response=action),
        action.actor,
    )


def selected_reaction(state: GameState, ruleset: Ruleset) -> SemanticAction | None:
    """Resolve the current window once every eligible seat has responded."""
    window = state.round.reaction_window
    trigger = state.round.pending_discard or state.round.pending_added_kong
    if window is None or trigger is None or not window.complete:
        raise InvalidActionError("reaction still requires player responses")
    return ruleset.resolve_reactions(trigger, window.responses)
