"""Atomic application of a ruleset's validated win, scoring and settlement."""

from twmahjong.core.action import WinAction
from twmahjong.core.event import (
    EventKind,
    HandScoredPayload,
    RoundEndedPayload,
    ScoreSettledPayload,
    WinDeclaredPayload,
)
from twmahjong.core.exceptions import InvalidActionError
from twmahjong.core.lifecycle import emit, replace_player, update_hand
from twmahjong.core.phase import Phase
from twmahjong.core.result import RoundEndReason, RoundResult, WinSource
from twmahjong.core.state import GameState
from twmahjong.core.transition import Transition
from twmahjong.rulesets.base import Ruleset


def apply_win(state: GameState, action: WinAction, ruleset: Ruleset) -> Transition:
    """Calculate everything before relocating the winning tile or committing scores/events."""
    scoring = ruleset.score_win(state, action.actor)
    settlement = ruleset.settle_win(state, (action.actor,), (scoring,))
    winning = scoring.winning
    if winning is None:
        raise InvalidActionError("scoring must select a winning context")
    trigger = state.round.pending_discard or state.round.pending_added_kong
    if action.source is not WinSource.SELF_DRAW:
        tile = action.winning_tile_instance_id
        payer = state.player(trigger.player)
        if action.source is WinSource.DISCARD:
            state = replace_player(
                state, payer.model_copy(update={"discards": tuple(i for i in payer.discards if i != tile)})
            )
        else:
            state = update_hand(
                state, payer.seat, concealed_tile_ids=tuple(i for i in payer.hand.concealed_tile_ids if i != tile)
            )
        state = update_hand(
            state, action.actor, concealed_tile_ids=(*state.player(action.actor).hand.concealed_tile_ids, tile)
        )
    deltas = {p.seat: 0 for p in state.players}
    for transfer in settlement.transfers:
        if transfer.payer is transfer.receiver or transfer.points < 0:
            raise InvalidActionError("invalid settlement transfer")
        deltas[transfer.payer] -= transfer.points
        deltas[transfer.receiver] += transfer.points
    result = RoundResult(reason=RoundEndReason.WIN, winning=winning, scoring=scoring, settlement=settlement)
    events = ()
    for kind, payload, actor in (
        (EventKind.WIN_DECLARED, WinDeclaredPayload(winning=winning), action.actor),
        (EventKind.HAND_SCORED, HandScoredPayload(scoring=scoring), None),
    ):
        transition = emit(state, kind, payload, actor)
        state, events = transition.state, events + transition.events
    state = state.model_copy(
        update={
            "players": tuple(p.model_copy(update={"score": p.score + deltas[p.seat]}) for p in state.players),
            "round": state.round.model_copy(
                update={
                    "phase": Phase.ROUND_END,
                    "result": result,
                    "pending_discard": None,
                    "pending_added_kong": None,
                    "reaction_window": None,
                }
            ),
        }
    )
    settled = emit(state, EventKind.SCORE_SETTLED, ScoreSettledPayload(settlement=settlement))
    ended = emit(settled.state, EventKind.ROUND_ENDED, RoundEndedPayload(result=result))
    return Transition(state=ended.state, events=events + settled.events + ended.events)
