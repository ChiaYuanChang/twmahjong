"""Explicit canonical passed-win state transitions."""

from twmahjong.core.action import SemanticAction, WinAction
from twmahjong.core.event import EventKind, PassedWinChangedPayload
from twmahjong.core.lifecycle import emit, replace_player
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState, PlayerRuleState
from twmahjong.core.transition import Transition


def set_passed_win(state: GameState, actor: Seat, active: bool) -> Transition:
    """Emit only actual restriction changes; events carry the exact new state."""
    player = state.player(actor)
    if player.rule_state.passed_win is active:
        return Transition(state=state, events=())
    state = replace_player(state, player.model_copy(update={"rule_state": PlayerRuleState(passed_win=active)}))
    return emit(state, EventKind.PASSED_WIN_CHANGED, PassedWinChangedPayload(passed_win=active), actor)


def decline_win(state: GameState, action: SemanticAction, offered: tuple[SemanticAction, ...]) -> Transition:
    """Any voluntary non-win choice while a win is offered activates passed-win."""
    if not isinstance(action, WinAction) and any(isinstance(choice, WinAction) for choice in offered):
        return set_passed_win(state, action.actor, True)
    return Transition(state=state, events=())
