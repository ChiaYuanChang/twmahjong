"""Atomic physical-tile transitions for resolved discard claims."""

from twmahjong.core.action import ChiAction, ExposedKongAction, PonAction
from twmahjong.core.event import ChiCalledPayload, EventKind, PonCalledPayload
from twmahjong.core.lifecycle import emit, replace_player, update_hand
from twmahjong.core.meld import Meld, MeldKind
from twmahjong.core.phase import Phase
from twmahjong.core.state import GameState
from twmahjong.core.transition import Transition


def claim_discard(
    state: GameState, action: ChiAction | PonAction | ExposedKongAction, kind: MeldKind
) -> tuple[GameState, Meld]:
    """Take the claimed tile from its discarder exactly once and build the meld recording that provenance."""
    source = state.player(state.round.pending_discard.player)
    claimed = action.claimed_tile_instance_id
    meld = Meld(
        kind=kind,
        tile_instance_ids=tuple(sorted((*action.hand_tile_instance_ids, claimed))),
        claimed_from=source.seat,
        claimed_tile_instance_id=claimed,
    )
    discards = tuple(i for i in source.discards if i != claimed)
    return replace_player(state, source.model_copy(update={"discards": discards})), meld


def apply_call(state: GameState, action: ChiAction | PonAction) -> Transition:
    """Consume the selected call's discard and transfer control without a draw."""
    state, meld = claim_discard(state, action, MeldKind.CHI if isinstance(action, ChiAction) else MeldKind.PON)
    hand = state.player(action.actor).hand
    state = update_hand(
        state,
        action.actor,
        concealed_tile_ids=tuple(i for i in hand.concealed_tile_ids if i not in action.hand_tile_instance_ids),
        melds=(*hand.melds, meld),
    )
    state = state.model_copy(
        update={
            "round": state.round.model_copy(
                update={
                    "phase": Phase.SELF_ACTION,
                    "turn": action.actor,
                    "last_draw": None,
                    "initial_dealer_tile_instance_id": None,
                    "pending_discard": None,
                    "reaction_window": None,
                }
            )
        }
    )
    return emit(
        state,
        EventKind.CHI_CALLED if isinstance(action, ChiAction) else EventKind.PON_CALLED,
        ChiCalledPayload(meld=meld) if isinstance(action, ChiAction) else PonCalledPayload(meld=meld),
        action.actor,
    )
