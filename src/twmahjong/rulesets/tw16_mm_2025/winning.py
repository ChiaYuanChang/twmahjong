"""Pure five-meld-plus-pair validation with deterministic decomposition evidence."""

from enum import StrEnum
from functools import cache, lru_cache

from pydantic import Field

from twmahjong.core.action import WinAction
from twmahjong.core.hand import Hand
from twmahjong.core.meld import MeldKind
from twmahjong.core.model import DomainModel
from twmahjong.core.phase import Phase
from twmahjong.core.result import WinningDecomposition, WinningGroup, WinningGroupKind, WinSource
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState, PendingDiscard
from twmahjong.core.tile import Tile, TileInstance
from twmahjong.rulesets.tw16_mm_2025.catalog import CANONICAL_TILE_CATALOG

_CANONICAL_TILES_BY_ID = {tile.instance_id: tile.tile for tile in CANONICAL_TILE_CATALOG.physical_tiles}
_COUNT_INDEX_BY_TILE = {
    tile: index
    for index, tile in enumerate(tile for tile in CANONICAL_TILE_CATALOG.semantic_tiles if not tile.is_flower)
}
_COUNT_INDEX_BY_ID = {
    tile_id: _COUNT_INDEX_BY_TILE[tile] for tile_id, tile in _CANONICAL_TILES_BY_ID.items() if not tile.is_flower
}


class WinValidationReason(StrEnum):
    """Stable semantic outcome, without scoring or timing-pattern detection."""

    LEGAL = "legal"
    PASSED_WIN = "passed_win"
    INVALID_CONTEXT = "invalid_context"
    INVALID_TILES = "invalid_tiles"
    INVALID_MELD = "invalid_meld"
    INVALID_TILE_COUNT = "invalid_tile_count"
    NO_STRUCTURE = "no_structure"


class WinValidation(DomainModel):
    """Every semantic decomposition, distinguishing only where the winning tile sits."""

    reason: WinValidationReason = Field(default=..., description="Stable validation outcome.")
    decompositions: tuple[WinningDecomposition, ...] = Field(default=(), description="Deterministic physical evidence.")

    @property
    def legal(self) -> bool:
        """Whether the structure and current declaration context are legal."""
        return self.reason is WinValidationReason.LEGAL


def winning_action(state: GameState, player: Seat) -> WinAction | None:
    """Identify the current winning tile/source without testing hand structure."""
    if state.round.phase is Phase.SELF_ACTION and state.round.turn is player:
        initial = state.round.initial_dealer_tile_instance_id
        last = state.round.last_draw
        tile = None
        if initial is not None and player is state.round.dealer and not any(p.hand.melds for p in state.players):
            tile = initial
        elif last is not None and last.player is player:
            tile = last.tile_instance_id
        if tile in state.player(player).hand.concealed_tile_ids:
            return WinAction(actor=player, source=WinSource.SELF_DRAW, winning_tile_instance_id=tile)
    if state.round.phase is Phase.REACTION:
        window = state.round.reaction_window
        trigger = state.round.pending_discard or state.round.pending_added_kong
        if (
            window is not None
            and player in window.eligible_actors
            and trigger is not None
            and trigger.player is not player
            and trigger.event_sequence == window.trigger_event_sequence
        ):
            return WinAction(
                actor=player,
                source=WinSource.DISCARD if isinstance(trigger, PendingDiscard) else WinSource.ROB_KONG,
                winning_tile_instance_id=trigger.tile_instance_id,
            )
    return None


def validate_win(state: GameState, action: WinAction) -> WinValidation:
    """Validate a declaration in its passed-win and turn/window context, then its hand structure."""
    if state.player(action.actor).rule_state.passed_win:
        return WinValidation(reason=WinValidationReason.PASSED_WIN)
    if winning_action(state, action.actor) != action:
        return WinValidation(reason=WinValidationReason.INVALID_CONTEXT)
    return validate_structure(state.tiles, state.player(action.actor).hand, action)


@lru_cache(maxsize=32_768)
def _suit_has_only_melds(counts: tuple[int, ...]) -> bool:
    for rank, count in enumerate(counts):
        if not count:
            continue
        # The lowest remaining rank must be in a triplet or start a sequence.
        if count >= 3 and _suit_has_only_melds((*counts[:rank], count - 3, *counts[rank + 1 :])):
            return True
        return (
            rank <= 6
            and counts[rank + 1] > 0
            and counts[rank + 2] > 0
            and _suit_has_only_melds(
                (*counts[:rank], count - 1, counts[rank + 1] - 1, counts[rank + 2] - 1, *counts[rank + 3 :])
            )
        )
    return True


def _has_valid_structure_counts(counts: list[int]) -> bool:
    """Test canonical concealed counts after the tile total and exposed melds have been validated."""
    honors = counts[27:]
    honor_pairs = honors.count(2)
    if honor_pairs > 1 or any(count not in (0, 2, 3) for count in honors):
        return False

    pair_needed = honor_pairs == 0
    for start in (0, 9, 18):
        suit = tuple(counts[start : start + 9])
        remainder = sum(suit) % 3
        if remainder == 0:
            if not _suit_has_only_melds(suit):
                return False
        elif remainder == 2 and pair_needed:
            if not any(
                count >= 2 and _suit_has_only_melds((*suit[:rank], count - 2, *suit[rank + 1 :]))
                for rank, count in enumerate(suit)
            ):
                return False
            pair_needed = False
        else:
            return False
    return not pair_needed


def validate_structure(catalog: tuple[TileInstance, ...], hand: Hand, action: WinAction) -> WinValidation:
    """Five-meld-plus-pair search over physical tiles only; flowers are bonuses, no special hands exist.

    Reads no phase, turn, reaction window, or passed-win state, so hypothetical hands need no fake context.
    """
    ids = tuple(
        sorted(
            (
                *hand.concealed_tile_ids,
                *(() if action.source is WinSource.SELF_DRAW else (action.winning_tile_instance_id,)),
            )
        )
    )
    canonical_catalog = catalog is CANONICAL_TILE_CATALOG.physical_tiles
    tiles = _CANONICAL_TILES_BY_ID if canonical_catalog else {tile.instance_id: tile.tile for tile in catalog}
    all_ids = (*ids, *(i for meld in hand.melds for i in meld.tile_instance_ids), *hand.flower_tile_ids)
    if (
        len(set(all_ids)) != len(all_ids)
        or any(i not in tiles for i in all_ids)
        or any(tiles[i].is_flower for i in ids)
        or any(not tiles[i].is_flower for i in hand.flower_tile_ids)
    ):
        return WinValidation(reason=WinValidationReason.INVALID_TILES)

    def sequence(group: tuple[int, ...]) -> bool:
        semantic = tuple(tiles[i] for i in group)
        if len(semantic) != 3 or not semantic[0].is_suited:
            return False
        ranks = sorted(int(tile.value) for tile in semantic)
        return len({tile.family for tile in semantic}) == 1 and ranks == list(range(ranks[0], ranks[0] + 3))

    existing_groups = []
    for meld in hand.melds:
        group = tuple(sorted(meld.tile_instance_ids))
        if any(tiles[i].is_flower for i in group):
            return WinValidation(reason=WinValidationReason.INVALID_MELD)
        if meld.kind is MeldKind.CHI:
            valid, kind = sequence(group), WinningGroupKind.SEQUENCE
        else:
            kong = meld.kind in {MeldKind.CONCEALED_KONG, MeldKind.EXPOSED_KONG, MeldKind.ADDED_KONG}
            valid = len(group) == (4 if kong else 3) and len({tiles[i].code for i in group}) == 1
            kind = WinningGroupKind.KONG if kong else WinningGroupKind.TRIPLET
        if not valid:
            return WinValidation(reason=WinValidationReason.INVALID_MELD)
        existing_groups.append((kind, group, meld.kind is MeldKind.CONCEALED_KONG))
    if len(hand.melds) > 5 or len(ids) != 3 * (5 - len(hand.melds)) + 2:
        return WinValidation(reason=WinValidationReason.INVALID_TILE_COUNT)

    counts = [0] * len(_COUNT_INDEX_BY_TILE)
    for tile_id in ids:
        index = _COUNT_INDEX_BY_ID[tile_id] if canonical_catalog else _COUNT_INDEX_BY_TILE.get(tiles[tile_id])
        if index is None:
            # Keep the physical search for catalogs with noncanonical tile definitions.
            break
        counts[index] += 1
    else:
        if (canonical_catalog or max(counts) <= 4) and not _has_valid_structure_counts(counts):
            return WinValidation(reason=WinValidationReason.NO_STRUCTURE)

    existing = tuple(
        WinningGroup(kind=kind, tile_instance_ids=group, concealed=concealed)
        for kind, group, concealed in existing_groups
    )

    def group_key(group: WinningGroup) -> tuple[tuple[str, ...], str, tuple[int, ...]]:
        return (tuple(tiles[i].code for i in group.tile_instance_ids), group.kind.value, group.tile_instance_ids)

    winning = action.winning_tile_instance_id

    def pick(remaining: tuple[int, ...], needed: tuple[Tile, ...]) -> tuple[tuple[int, ...], ...]:
        """Physical choices for one shape: only the winning tile is distinguishable from its copies."""
        options: list[tuple[int, ...]] = []
        for slot in (None, *range(len(needed))):
            if slot is not None and (winning not in remaining or tiles[winning] != needed[slot]):
                continue
            pool = [i for i in remaining if i != winning]
            chosen: list[int] = []
            for index, tile in enumerate(needed):
                copy = winning if index == slot else next((i for i in pool if tiles[i] == tile), None)
                if copy is None:
                    break
                if copy in pool:
                    pool.remove(copy)
                chosen.append(copy)
            else:
                options.append(tuple(sorted(chosen)))
        return tuple(dict.fromkeys(options))

    @cache
    def groups(remaining: tuple[int, ...]) -> tuple[tuple[WinningGroup, ...], ...]:
        if not remaining:
            return ((),)
        tile = tiles[remaining[0]]
        shapes = [(WinningGroupKind.TRIPLET, (tile, tile, tile))]
        if tile.is_suited and int(tile.value) <= 7:
            follow = tuple(
                next(
                    (tiles[i] for i in remaining if tiles[i].family is tile.family and tiles[i].value == str(rank)),
                    None,
                )
                for rank in (int(tile.value) + 1, int(tile.value) + 2)
            )
            if None not in follow:
                shapes.append((WinningGroupKind.SEQUENCE, (tile, *follow)))
        result = set()
        for kind, needed in shapes:
            for physical in pick(remaining, needed):
                concealed = not (
                    kind is WinningGroupKind.TRIPLET
                    and action.source is not WinSource.SELF_DRAW
                    and winning in physical
                )
                group = WinningGroup(kind=kind, tile_instance_ids=physical, concealed=concealed)
                for tail in groups(tuple(i for i in remaining if i not in physical)):
                    result.add(tuple(sorted((group, *tail), key=group_key)))
        return tuple(sorted(result, key=lambda value: tuple(group_key(group) for group in value)))

    decompositions = set()
    for tile in dict.fromkeys(tiles[i] for i in ids):
        for pair in pick(ids, (tile, tile)):
            for tail in groups(tuple(i for i in ids if i not in pair)):
                decompositions.add(
                    WinningDecomposition(
                        groups=tuple(sorted((*existing, *tail), key=group_key)), pair_tile_instance_ids=pair
                    )
                )

    def signature(value: WinningDecomposition) -> tuple[object, ...]:
        """Semantic identity: group shapes/codes and where the winning tile sits."""
        return (
            tuple(sorted((group_key(group)[:2], winning in group.tile_instance_ids) for group in value.groups)),
            tiles[value.pair_tile_instance_ids[0]].code,
            winning in value.pair_tile_instance_ids,
        )

    # Group formation order can yield several physical representatives of one semantic split; keep the first.
    canonical: dict[tuple[object, ...], WinningDecomposition] = {}
    for value in sorted(
        decompositions,
        key=lambda value: (
            tuple(group_key(group) for group in value.groups),
            tuple(tiles[i].code for i in value.pair_tile_instance_ids),
            value.pair_tile_instance_ids,
        ),
    ):
        canonical.setdefault(signature(value), value)
    ordered = tuple(canonical.values())
    return WinValidation(
        reason=WinValidationReason.LEGAL if ordered else WinValidationReason.NO_STRUCTURE, decompositions=ordered
    )
