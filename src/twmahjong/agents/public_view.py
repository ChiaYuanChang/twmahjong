"""Allowlisted table information shared by observation-only agents."""

from collections import Counter
from collections.abc import Mapping
from enum import StrEnum
from typing import Any

from twmahjong.core.meld import Meld
from twmahjong.core.model import DomainModel
from twmahjong.core.phase import Phase
from twmahjong.core.seat import Seat
from twmahjong.core.tile import TileCatalog, Wind
from twmahjong.observation.events import (
    ConcealedMeldObservation,
    VisibleAddedKongProposedPayload,
    VisibleEvent,
    VisibleFlowerReplacementDrawnPayload,
    VisibleFlowerRevealedPayload,
    VisibleGameStartedPayload,
    VisibleKongDeclaredPayload,
    VisibleMeldCalledPayload,
    VisiblePassedWinChangedPayload,
    VisibleReactionClaimedPayload,
    VisibleRoundStartedPayload,
    VisibleTileDiscardedPayload,
    VisibleTileDrawnPayload,
    VisibleWinDeclaredPayload,
)
from twmahjong.observation.semantic import Observation
from twmahjong.rulesets import TW16MM2025

TOTAL_TILE_COUNT = 144


class RelativeSeat(StrEnum):
    SELF = "self"
    DOWNSTREAM = "downstream"
    ACROSS = "across"
    UPSTREAM = "upstream"


RELATIVE_SEAT_LABELS: dict[RelativeSeat, str] = {
    RelativeSeat.SELF: "自家",
    RelativeSeat.DOWNSTREAM: "下家",
    RelativeSeat.ACROSS: "對家",
    RelativeSeat.UPSTREAM: "上家",
}


def relative_seat_for(viewer: Seat, target: Seat) -> RelativeSeat:
    seats = tuple(Seat)
    return tuple(RelativeSeat)[(seats.index(target) - seats.index(viewer)) % len(seats)]


class PublicPlayerView(DomainModel):
    seat: Seat
    relative_seat: RelativeSeat
    relative_label: str
    score: int
    concealed_tile_count: int
    melds: tuple[str, ...]
    discard_tiles: tuple[str, ...]
    flower_tiles: tuple[str, ...]


class PublicView(DomainModel):
    player: Seat
    phase: Phase
    turn: Seat
    round_index: int
    dealer: Seat
    dealer_repeat_count: int
    round_wind: Wind
    own_passed_win: bool
    own_concealed_tiles: tuple[str, ...]
    own_tile_counts: dict[str, int]
    public_players: tuple[PublicPlayerView, ...]
    public_visible_counts: dict[str, int]
    estimated_wall_remaining: int
    visible_event_sequence: int
    recent_events: tuple[str, ...]
    active_claim_tile: dict[str, str | None] | None


def build_tile_lookup(tile_catalog: TileCatalog | None, observation: Observation | None = None) -> dict[int, str]:
    """Resolve physical IDs using a public catalog or codes supplied by the viewer's observation."""
    if tile_catalog is None and observation and observation.visible_events:
        # Public chi and added-kong payloads can carry IDs alone.
        started = observation.visible_events[0].payload
        ruleset = TW16MM2025()
        if isinstance(started, VisibleGameStartedPayload) and started.ruleset == ruleset.descriptor:
            tile_catalog = ruleset.tile_catalog
    if tile_catalog is not None:
        return {tile.instance_id: tile.tile.code for tile in tile_catalog.physical_tiles}
    if observation is None:
        return {}
    lookup = {tile.instance_id: tile.tile.code for tile in observation.own_concealed_tiles}
    for event in observation.visible_events:
        match event.payload:
            case VisibleTileDiscardedPayload() | VisibleFlowerRevealedPayload() as tile:
                lookup[tile.tile_instance_id] = tile.tile_code
            case VisibleTileDrawnPayload() | VisibleFlowerReplacementDrawnPayload() as draw:
                if event.actor == observation.player and draw.tile_instance_id is not None and draw.tile_code:
                    lookup[draw.tile_instance_id] = draw.tile_code
    return lookup


def meld_summary(meld: Meld | ConcealedMeldObservation, lookup: Mapping[int, str]) -> str:
    if isinstance(meld, ConcealedMeldObservation):
        return f"{meld.kind} {meld.tile_code} x{meld.tile_count}"
    codes = " ".join(sorted(lookup.get(i, "?") for i in meld.tile_instance_ids))
    source = f" from {meld.claimed_from}" if meld.claimed_from is not None else ""
    return f"{meld.kind} {codes}{source}"


def event_summary(event: VisibleEvent, viewer: Seat, lookup: Mapping[int, str]) -> str:
    parts = [str(event.sequence)]
    if event.actor is not None:
        parts.append(event.actor.value)
    parts.append(event.kind.value)
    match event.payload:
        case VisibleTileDiscardedPayload() | VisibleFlowerRevealedPayload() as tile:
            parts.append(tile.tile_code)
        case VisibleTileDrawnPayload() | VisibleFlowerReplacementDrawnPayload() as draw:
            if event.actor == viewer and draw.tile_code:
                parts.append(draw.tile_code)
        case VisibleAddedKongProposedPayload(tile_instance_id=i):
            parts.append(lookup.get(i, "?"))
        case VisibleMeldCalledPayload(meld=meld) | VisibleKongDeclaredPayload(meld=meld):
            parts.append(meld_summary(meld, lookup))
        case VisiblePassedWinChangedPayload(passed_win=passed):
            parts.append(str(passed))
        case VisibleReactionClaimedPayload(response=action):
            parts.append(action.kind.value)
        case VisibleRoundStartedPayload(round_index=index, dealer=dealer):
            parts.append(f"{index} dealer {dealer}")
        case VisibleWinDeclaredPayload(winning=winning):
            parts.append(winning.source.value)
    return " ".join(parts)


def active_claim(observation: Observation, lookup: Mapping[int, str]) -> dict[str, str | None] | None:
    if observation.phase is not Phase.REACTION:
        return None
    for event in reversed(observation.visible_events):
        payload = event.payload
        if isinstance(payload, VisibleTileDiscardedPayload):
            code = payload.tile_code
        elif isinstance(payload, VisibleAddedKongProposedPayload):
            code = lookup.get(payload.tile_instance_id)
        else:
            continue
        return {"kind": event.kind.value, "actor": event.actor, "tile_code": code}
    return None


def build_public_view(observation: Observation, tile_lookup: Mapping[int, str] | None = None) -> PublicView:
    """Count current locations only. Claimed discards already belong to melds."""
    lookup = tile_lookup if tile_lookup is not None else build_tile_lookup(None, observation)
    hand = tuple(sorted(tile.tile.code for tile in observation.own_concealed_tiles))
    visible: Counter[str] = Counter()
    players = []
    for player in observation.public_players:
        relative = relative_seat_for(observation.player, player.seat)
        discards = tuple(lookup.get(i, "?") for i in player.discard_tile_ids)
        flowers = tuple(lookup.get(i, "?") for i in player.flower_tile_ids)
        visible.update(discards)
        visible.update(flowers)
        for meld in player.melds:
            if isinstance(meld, ConcealedMeldObservation):
                visible[meld.tile_code] += meld.tile_count
            else:
                visible.update(lookup.get(i, "?") for i in meld.tile_instance_ids)
        players.append(
            PublicPlayerView(
                seat=player.seat,
                relative_seat=relative,
                relative_label=RELATIVE_SEAT_LABELS[relative],
                score=player.score,
                concealed_tile_count=player.concealed_tile_count,
                melds=tuple(meld_summary(meld, lookup) for meld in player.melds),
                discard_tiles=discards,
                flower_tiles=flowers,
            )
        )

    concealed = sum(player.concealed_tile_count for player in players)
    placed = visible.total()
    # Unresolved IDs occupy space even though their semantic codes are unknown.
    visible.pop("?", None)
    return PublicView(
        player=observation.player,
        phase=observation.phase,
        turn=observation.turn,
        round_index=observation.round_index,
        dealer=observation.dealer,
        dealer_repeat_count=observation.dealer_repeat_count,
        round_wind=observation.round_wind,
        own_passed_win=observation.own_passed_win,
        own_concealed_tiles=hand,
        own_tile_counts=dict(Counter(hand)),
        public_players=tuple(players),
        public_visible_counts=dict(visible),
        estimated_wall_remaining=max(0, TOTAL_TILE_COUNT - concealed - placed),
        visible_event_sequence=observation.visible_event_sequence,
        recent_events=tuple(
            event_summary(event, observation.player, lookup) for event in observation.visible_events[-12:]
        ),
        active_claim_tile=active_claim(observation, lookup),
    )


def public_view_to_dict(view: PublicView) -> dict[str, Any]:
    """Return JSON primitives for prompts and decision logs."""
    return view.model_dump(mode="json")
