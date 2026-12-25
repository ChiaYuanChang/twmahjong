"""Pure authoritative semantic action generation for the canonical ruleset."""

from itertools import combinations

from twmahjong.core.action import (
    AddedKongAction,
    ChiAction,
    ConcealedKongAction,
    DiscardAction,
    ExposedKongAction,
    PassAction,
    PonAction,
    SemanticAction,
)
from twmahjong.core.meld import MeldKind
from twmahjong.core.phase import Phase
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState, PendingDiscard
from twmahjong.core.tile import Tile
from twmahjong.rulesets.tw16_mm_2025.catalog import CANONICAL_TILE_CATALOG
from twmahjong.rulesets.tw16_mm_2025.winning import _CANONICAL_TILES_BY_ID, validate_win, winning_action


def _tile(state: GameState, tile_id: int) -> Tile:
    if state.tiles is CANONICAL_TILE_CATALOG.physical_tiles:
        tile = _CANONICAL_TILES_BY_ID.get(tile_id)
        if tile is not None:
            return tile
    return state.tile(tile_id).tile


def _self_actions(state: GameState, player: Seat) -> tuple[SemanticAction, ...]:
    hand = state.player(player).hand
    tiles = {tile_id: _tile(state, tile_id) for tile_id in hand.concealed_tile_ids}
    ids = tuple(sorted(tile_id for tile_id in hand.concealed_tile_ids if not tiles[tile_id].is_flower))
    actions: list[SemanticAction] = []
    win = winning_action(state, player)
    if win is not None and validate_win(state, win).legal:
        actions.append(win)
    groups: dict[str, list[int]] = {}
    for tile_id in ids:
        groups.setdefault(tiles[tile_id].code, []).append(tile_id)
    kongs = sorted((g[0], g[1], g[2], g[3]) for g in groups.values() if len(g) == 4)
    actions.extend(ConcealedKongAction(actor=player, tile_instance_ids=group) for group in kongs)
    added = []
    for index, meld in enumerate(hand.melds):
        if ids and meld.kind is MeldKind.PON:
            pon = _tile(state, meld.tile_instance_ids[0])
            added.extend((tile_id, index) for tile_id in groups.get(pon.code, ()) if tiles[tile_id] == pon)
    actions.extend(
        AddedKongAction(actor=player, meld_index=index, tile_instance_id=tile_id) for tile_id, index in sorted(added)
    )
    actions.extend(DiscardAction(actor=player, tile_instance_id=tile) for tile in ids)
    return tuple(actions)


def _reaction_actions(state: GameState, player: Seat) -> tuple[SemanticAction, ...]:
    window = state.round.reaction_window
    if window is None or player not in window.eligible_actors or any(a.actor is player for a in window.responses):
        return ()
    trigger = state.round.pending_discard or state.round.pending_added_kong
    if trigger is None or trigger.player is player or trigger.event_sequence != window.trigger_event_sequence:
        return ()
    claimed = trigger.tile_instance_id
    is_discard = isinstance(trigger, PendingDiscard)
    actions: list[SemanticAction] = []
    player_state = state.player(player)
    if not player_state.rule_state.passed_win:
        win = winning_action(state, player)
        if win is not None and validate_win(state, win).legal:
            actions.append(win)
    if is_discard:
        tile = _tile(state, claimed)
        ids = tuple(sorted(player_state.hand.concealed_tile_ids))
        tiles = tuple((tile_id, _tile(state, tile_id)) for tile_id in ids)
        matching = tuple(tile_id for tile_id, concealed in tiles if concealed == tile)
        actions.extend(
            ExposedKongAction(actor=player, hand_tile_instance_ids=group, claimed_tile_instance_id=claimed)
            for group in combinations(matching, 3)
        )
        actions.extend(
            PonAction(actor=player, hand_tile_instance_ids=group, claimed_tile_instance_id=claimed)
            for group in combinations(matching, 2)
        )
        if player is trigger.player.next and tile.is_suited:
            by_rank: dict[str, list[int]] = {}
            for tile_id, concealed in tiles:
                if concealed.family is tile.family:
                    by_rank.setdefault(concealed.value, []).append(tile_id)
            pairs: list[tuple[int, int]] = []
            rank = int(tile.value)
            for start in range(max(1, rank - 2), min(rank, 7) + 1):
                low, high = (by_rank.get(str(other), ()) for other in range(start, start + 3) if other != rank)
                pairs.extend((min(a, b), max(a, b)) for a in low for b in high)
            actions.extend(
                ChiAction(actor=player, hand_tile_instance_ids=pair, claimed_tile_instance_id=claimed)
                for pair in sorted(pairs)
            )
    # A seat with no claim/win opportunity does not acquire a pass-only decision.
    if actions:
        actions.append(PassAction(actor=player))
    return tuple(actions)


def generate_legal_actions(state: GameState, player: Seat) -> tuple[SemanticAction, ...]:
    """Return canonical immutable choices without mutating state or resolving reactions."""
    if state.round.phase is Phase.SELF_ACTION:
        return _self_actions(state, player) if state.round.turn is player else ()
    if state.round.phase is Phase.REACTION:
        return _reaction_actions(state, player)
    # All other phases are automatic boundaries or terminal and accept no player action.
    return ()
