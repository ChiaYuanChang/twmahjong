"""Viewer-local event projection constructed from a positive allowlist, never by redaction."""

from collections.abc import Mapping

from twmahjong.core.event import (
    AddedKongProposedPayload,
    ChiCalledPayload,
    Event,
    EventKind,
    FlowerReplacementDrawnPayload,
    FlowerRevealedPayload,
    GameEndedPayload,
    GameStartedPayload,
    HandScoredPayload,
    KongDeclaredPayload,
    PassedWinChangedPayload,
    PonCalledPayload,
    ReactionClaimedPayload,
    ReactionPassedPayload,
    RoundDrawnPayload,
    RoundEndedPayload,
    RoundStartedPayload,
    ScoreSettledPayload,
    TileDiscardedPayload,
    TileDrawnPayload,
    TilesDealtPayload,
    WinDeclaredPayload,
)
from twmahjong.core.meld import Meld, MeldKind
from twmahjong.core.seat import Seat
from twmahjong.core.tile import TileInstance
from twmahjong.observation.events import (
    ConcealedMeldObservation,
    ReactionWindowClosedPayload,
    VisibleAddedKongProposedPayload,
    VisibleEvent,
    VisibleEventKind,
    VisibleEventPayload,
    VisibleFlowerReplacementDrawnPayload,
    VisibleFlowerRevealedPayload,
    VisibleGameEndedPayload,
    VisibleGameStartedPayload,
    VisibleHandScoredPayload,
    VisibleKongDeclaredPayload,
    VisibleMeldCalledPayload,
    VisiblePassedWinChangedPayload,
    VisibleReactionClaimedPayload,
    VisibleReactionPassedPayload,
    VisibleRoundDrawnPayload,
    VisibleRoundEndedPayload,
    VisibleRoundStartedPayload,
    VisibleScoreSettledPayload,
    VisibleSeatAllocation,
    VisibleTileDiscardedPayload,
    VisibleTileDrawnPayload,
    VisibleTilesDealtPayload,
    VisibleWinDeclaredPayload,
)

_ACTOR_ONLY_KINDS = frozenset({EventKind.REACTION_PASSED, EventKind.REACTION_CLAIMED, EventKind.PASSED_WIN_CHANGED})
_WINDOW_OPENING_KINDS = frozenset({EventKind.TILE_DISCARDED, EventKind.ADDED_KONG_PROPOSED})
_WINDOW_CLOSING_KINDS = frozenset(
    {
        EventKind.CHI_CALLED,
        EventKind.PON_CALLED,
        EventKind.KONG_DECLARED,
        EventKind.WIN_DECLARED,
        EventKind.TILE_DRAWN,
        EventKind.ROUND_DRAWN,
    }
)


def project_meld(meld: Meld, *, owner: bool, tiles: Mapping[int, TileInstance]) -> Meld | ConcealedMeldObservation:
    """Only the owner sees a concealed kong's physical IDs; others see its code and count."""
    if meld.kind is MeldKind.CONCEALED_KONG and not owner:
        return ConcealedMeldObservation(
            tile_code=tiles[meld.tile_instance_ids[0]].tile.code,
            tile_count=len(meld.tile_instance_ids),
        )
    return meld


class IncrementalProjector:
    """Project appended events for one viewer and retain their local sequence numbers."""

    def __init__(self, *, tiles: Mapping[int, TileInstance], viewer: Seat | None = None) -> None:
        self._tiles = tiles
        self._viewer = viewer
        self._visible: list[VisibleEvent] = []
        self._local_sequences: dict[int, int] = {}
        self._open_trigger: int | None = None
        self._snapshot: tuple[VisibleEvent, ...] | None = ()
        self.event_count = 0

    def extend(self, events: tuple[Event, ...]) -> None:
        """Consume only events that follow the already projected prefix."""
        for event in events:
            owner = self._viewer is not None and self._viewer is event.actor
            if event.kind in _ACTOR_ONLY_KINDS and not owner:
                self.event_count += 1
                continue
            trigger = self._open_trigger
            closes = trigger is not None and _closes_window(event)
            sequence = len(self._visible) + closes
            projected = VisibleEvent(
                sequence=sequence,
                kind=VisibleEventKind(event.kind.value),
                actor=event.actor,
                payload=_project_payload(event, self._viewer, owner, self._tiles, self._local_sequences),
            )
            if closes:
                self._visible.append(
                    VisibleEvent(
                        sequence=sequence - 1,
                        kind=VisibleEventKind.REACTION_WINDOW_CLOSED,
                        payload=ReactionWindowClosedPayload(trigger_event_sequence=trigger),
                    )
                )
                self._open_trigger = None
            self._visible.append(projected)
            self._local_sequences[event.sequence] = sequence
            if event.kind in _WINDOW_OPENING_KINDS:
                self._open_trigger = sequence
            self._snapshot = None
            self.event_count += 1

    def snapshot(self) -> tuple[VisibleEvent, ...]:
        """Materialize the immutable visible history only after it grows."""
        if self._snapshot is None:
            self._snapshot = tuple(self._visible)
        return self._snapshot


def project_events(
    events: tuple[Event, ...],
    *,
    tiles: tuple[TileInstance, ...],
    viewer: Seat | None = None,
) -> tuple[VisibleEvent, ...]:
    """Return ``viewer``'s contiguous allowlisted history; ``viewer=None`` is the spectator view."""
    projector = IncrementalProjector(tiles={tile.instance_id: tile for tile in tiles}, viewer=viewer)
    projector.extend(events)
    return projector.snapshot()


def _closes_window(event: Event) -> bool:
    """A public resolution follows the window; a concealed kong is a self action, not a resolution."""
    if isinstance(event.payload, KongDeclaredPayload):
        return event.payload.meld.kind is not MeldKind.CONCEALED_KONG
    return event.kind in _WINDOW_CLOSING_KINDS


def _local_trigger(local_sequences: Mapping[int, int], trigger: int) -> int:
    if trigger not in local_sequences:
        raise ValueError(f"reaction trigger {trigger} is not part of the projected history")
    return local_sequences[trigger]


def _project_payload(
    event: Event,
    viewer: Seat | None,
    owner: bool,
    tiles: Mapping[int, TileInstance],
    local_sequences: Mapping[int, int],
) -> VisibleEventPayload:
    """Construct each visible payload from named allowlisted fields only."""
    match event.payload:
        case GameStartedPayload(ruleset=ruleset, players=players):
            return VisibleGameStartedPayload(ruleset=ruleset, players=players)
        case RoundStartedPayload(round_index=round_index, dealer=dealer, dealer_repeat_count=repeat):
            return VisibleRoundStartedPayload(round_index=round_index, dealer=dealer, dealer_repeat_count=repeat)
        case TilesDealtPayload(allocations=allocations):
            return VisibleTilesDealtPayload(
                allocations=tuple(
                    VisibleSeatAllocation(
                        seat=allocation.seat,
                        tile_count=len(allocation.tile_instance_ids),
                        tile_instance_ids=allocation.tile_instance_ids if allocation.seat is viewer else None,
                    )
                    for allocation in allocations
                )
            )
        case FlowerRevealedPayload(tile_instance_id=tile, source=source):
            return VisibleFlowerRevealedPayload(tile_instance_id=tile, tile_code=tiles[tile].tile.code, source=source)
        case FlowerReplacementDrawnPayload(replaced_flower_tile_instance_id=flower, tile_instance_id=tile):
            if owner:
                return VisibleFlowerReplacementDrawnPayload(
                    replaced_flower_tile_instance_id=flower, tile_instance_id=tile, tile_code=tiles[tile].tile.code
                )
            return VisibleFlowerReplacementDrawnPayload()
        case TileDrawnPayload(tile_instance_id=tile, source=source):
            if owner:
                return VisibleTileDrawnPayload(source=source, tile_instance_id=tile, tile_code=tiles[tile].tile.code)
            return VisibleTileDrawnPayload(source=source)
        case TileDiscardedPayload(tile_instance_id=tile):
            return VisibleTileDiscardedPayload(tile_instance_id=tile, tile_code=tiles[tile].tile.code)
        case ChiCalledPayload(meld=meld) | PonCalledPayload(meld=meld):
            return VisibleMeldCalledPayload(meld=meld)
        case KongDeclaredPayload(meld=meld):
            return VisibleKongDeclaredPayload(meld=project_meld(meld, owner=owner, tiles=tiles))
        case AddedKongProposedPayload(meld_index=meld_index, tile_instance_id=tile):
            return VisibleAddedKongProposedPayload(meld_index=meld_index, tile_instance_id=tile)
        case ReactionPassedPayload(trigger_event_sequence=trigger) if owner:
            return VisibleReactionPassedPayload(trigger_event_sequence=_local_trigger(local_sequences, trigger))
        case ReactionClaimedPayload(trigger_event_sequence=trigger, response=response) if owner:
            return VisibleReactionClaimedPayload(
                trigger_event_sequence=_local_trigger(local_sequences, trigger), response=response
            )
        case PassedWinChangedPayload(passed_win=passed_win) if owner:
            return VisiblePassedWinChangedPayload(passed_win=passed_win)
        case WinDeclaredPayload(winning=winning):
            return VisibleWinDeclaredPayload(winning=winning)
        case RoundDrawnPayload():
            return VisibleRoundDrawnPayload()
        case HandScoredPayload(scoring=scoring):
            return VisibleHandScoredPayload(scoring=scoring)
        case ScoreSettledPayload(settlement=settlement):
            return VisibleScoreSettledPayload(settlement=settlement)
        case RoundEndedPayload(result=result):
            return VisibleRoundEndedPayload(result=result)
        case GameEndedPayload(result=result):
            return VisibleGameEndedPayload(result=result)
    raise ValueError(f"no visibility policy projects {event.kind.value} for this viewer")
