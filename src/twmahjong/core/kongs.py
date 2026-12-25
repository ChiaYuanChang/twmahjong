"""Canonical kong declaration, robbing boundary and back replacement lifecycle."""

from twmahjong.core.action import AddedKongAction, ConcealedKongAction, ExposedKongAction
from twmahjong.core.calls import claim_discard
from twmahjong.core.event import AddedKongProposedPayload, DrawSource, EventKind, KongDeclaredPayload
from twmahjong.core.lifecycle import draw, emit, update_hand
from twmahjong.core.meld import Meld, MeldKind
from twmahjong.core.phase import Phase
from twmahjong.core.reactions import open_reaction_window
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState, PendingAddedKong
from twmahjong.core.transition import Transition
from twmahjong.rulesets.base import Ruleset


def _commit_kong(
    state: GameState, actor: Seat, meld: Meld, consumed: tuple[int, ...], meld_index: int | None = None
) -> Transition:
    """Commit one physical meld before its mandatory replacement."""
    player = state.player(actor)
    melds = (
        (*player.hand.melds, meld)
        if meld_index is None
        else tuple(meld if index == meld_index else old for index, old in enumerate(player.hand.melds))
    )
    state = update_hand(
        state,
        actor,
        concealed_tile_ids=tuple(i for i in player.hand.concealed_tile_ids if i not in consumed),
        melds=melds,
    )
    state = state.model_copy(
        update={
            "round": state.round.model_copy(
                update={
                    "phase": Phase.KONG_REPLACEMENT,
                    "turn": actor,
                    "last_draw": None,
                    "initial_dealer_tile_instance_id": None,
                    "pending_discard": None,
                    "pending_added_kong": None,
                    "reaction_window": None,
                }
            )
        }
    )
    declared = emit(state, EventKind.KONG_DECLARED, KongDeclaredPayload(meld=meld), actor)
    replaced = draw(declared.state, DrawSource.KONG_REPLACEMENT)
    return Transition(state=replaced.state, events=declared.events + replaced.events)


def declare_kong(state: GameState, action: ConcealedKongAction | AddedKongAction, ruleset: Ruleset) -> Transition:
    """Concealed kongs commit directly; added kongs only propose, leaving physical tiles intact."""
    if isinstance(action, ConcealedKongAction):
        meld = Meld(kind=MeldKind.CONCEALED_KONG, tile_instance_ids=action.tile_instance_ids)
        return _commit_kong(state, action.actor, meld, action.tile_instance_ids)
    sequence = state.next_event_sequence
    state = state.model_copy(
        update={
            "round": state.round.model_copy(
                update={
                    "phase": Phase.REACTION,
                    "initial_dealer_tile_instance_id": None,
                    "pending_added_kong": PendingAddedKong(
                        player=action.actor,
                        meld_index=action.meld_index,
                        tile_instance_id=action.tile_instance_id,
                        event_sequence=sequence,
                    ),
                    "pending_discard": None,
                }
            )
        }
    )
    proposed = emit(
        state,
        EventKind.ADDED_KONG_PROPOSED,
        AddedKongProposedPayload(meld_index=action.meld_index, tile_instance_id=action.tile_instance_id),
        action.actor,
    )
    return Transition(state=open_reaction_window(proposed.state, ruleset), events=proposed.events)


def apply_exposed_kong(state: GameState, action: ExposedKongAction) -> Transition:
    """Consume the selected exposed-kong reaction and its source discard."""
    state, meld = claim_discard(state, action, MeldKind.EXPOSED_KONG)
    return _commit_kong(state, action.actor, meld, action.hand_tile_instance_ids)


def finalize_added_kong(state: GameState) -> Transition:
    """Upgrade the pon once ``Game.advance`` resolved the robbing window without a win."""
    pending = state.round.pending_added_kong
    pon = state.player(pending.player).hand.melds[pending.meld_index]
    meld = Meld(
        kind=MeldKind.ADDED_KONG,
        tile_instance_ids=tuple(sorted((*pon.tile_instance_ids, pending.tile_instance_id))),
        claimed_from=pon.claimed_from,
        claimed_tile_instance_id=pon.claimed_tile_instance_id,
    )
    return _commit_kong(state, pending.player, meld, (pending.tile_instance_id,), pending.meld_index)
