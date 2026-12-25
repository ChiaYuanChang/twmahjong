"""Protocol and replay container contracts."""

from enum import StrEnum
from typing import Annotated, Self

from pydantic import Field, field_validator, model_validator

from twmahjong.core.event import Event
from twmahjong.core.exceptions import InvalidReplayPayloadError, UnsupportedProtocolVersionError
from twmahjong.core.meld import Meld, MeldKind
from twmahjong.core.model import DomainModel
from twmahjong.core.result import GameResult
from twmahjong.core.ruleset import RulesetDescriptor
from twmahjong.core.seat import Seat
from twmahjong.observation.events import (
    VisibleEvent,
    VisibleEventKind,
    VisibleFlowerReplacementDrawnPayload,
    VisibleKongDeclaredPayload,
    VisibleMeldCalledPayload,
    VisibleReactionClaimedPayload,
    VisibleTileDrawnPayload,
    VisibleTilesDealtPayload,
)
from twmahjong.observation.semantic import OBSERVATION_SCHEMA_VERSION

PROTOCOL_VERSION = "0.1"
SUPPORTED_PROTOCOL_VERSIONS = frozenset({PROTOCOL_VERSION})


def _require_supported_version(version: object) -> None:
    if not isinstance(version, str):
        raise InvalidReplayPayloadError("protocol_version must be a string")
    if version not in SUPPORTED_PROTOCOL_VERSIONS:
        raise UnsupportedProtocolVersionError(f"unsupported protocol version {version!r}")


class ReplayHeader(DomainModel):
    """Versions and deterministic inputs required to interpret a replay."""

    game_id: str = Field(min_length=1, strict=True)
    engine_version: str = Field(min_length=1, strict=True)
    protocol_version: str
    ruleset: RulesetDescriptor
    seed: int = Field(ge=0, lt=2**64, strict=True)
    players: tuple[Annotated[str, Field(min_length=1, strict=True)], ...] = Field(min_length=4, max_length=4)

    @field_validator("protocol_version")
    @classmethod
    def validate_protocol_version(cls, version: str) -> str:
        _require_supported_version(version)
        return version

    @field_validator("players")
    @classmethod
    def validate_players(cls, players: tuple[str, ...]) -> tuple[str, ...]:
        if len(set(players)) != len(players):
            raise ValueError("player identifiers must be unique")
        return players


class Replay(DomainModel):
    """Complete semantic replay container."""

    header: ReplayHeader
    events: tuple[Event, ...]
    result: GameResult | None = None

    @model_validator(mode="after")
    def validate_event_order(self) -> Self:
        previous_sequence = -1
        for event in self.events:
            if event.protocol_version != self.header.protocol_version:
                raise ValueError(f"event {event.sequence} protocol version must match the replay header")
            if event.sequence <= previous_sequence:
                raise ValueError("event sequences must be non-negative and strictly increasing")
            previous_sequence = event.sequence
        return self


class ProjectionKind(StrEnum):
    """Audience categories for versioned event exports."""

    PLAYER = "player"
    SPECTATOR = "spectator"
    AUTHORITATIVE = "authoritative"


def _require_public_viewer(kind: ProjectionKind, viewer: Seat | None) -> None:
    match kind:
        case ProjectionKind.PLAYER if isinstance(viewer, Seat):
            return
        case ProjectionKind.SPECTATOR if viewer is None:
            return
        case ProjectionKind.PLAYER:
            raise InvalidReplayPayloadError("player projection requires a Seat viewer")
        case ProjectionKind.SPECTATOR:
            raise InvalidReplayPayloadError("spectator projection requires a null viewer")
        case _:
            raise InvalidReplayPayloadError(f"invalid public projection kind {kind!r}")


_PRIVATE_REACTIONS = frozenset(
    {VisibleEventKind.REACTION_PASSED, VisibleEventKind.REACTION_CLAIMED, VisibleEventKind.PASSED_WIN_CHANGED}
)
_KONG_KINDS = frozenset({MeldKind.CONCEALED_KONG, MeldKind.EXPOSED_KONG, MeldKind.ADDED_KONG})


class PublicEventExport(DomainModel):
    """Versioned non-reconstructive history for a single viewer or spectators."""

    protocol_version: str
    observation_schema_version: str
    projection_kind: ProjectionKind
    viewer: Seat | None = None
    events: tuple[VisibleEvent, ...]

    @model_validator(mode="after")
    def validate_projection(self) -> Self:
        _require_supported_version(self.protocol_version)
        if self.observation_schema_version != OBSERVATION_SCHEMA_VERSION:
            raise ValueError(f"unsupported observation schema version {self.observation_schema_version!r}")
        _require_public_viewer(self.projection_kind, self.viewer)
        for event in self.events:
            self._validate_event_privacy(event)
        return self

    def _validate_event_privacy(self, event: VisibleEvent) -> None:
        owner = self.viewer is not None and self.viewer is event.actor
        if event.kind in _PRIVATE_REACTIONS and not owner:
            raise ValueError(f"{event.kind.value} is private to the responding seat")
        match event.payload:
            case VisibleReactionClaimedPayload(response=response) if response.actor is not event.actor:
                raise ValueError("reaction claim actor must match the responding seat")
            case VisibleTilesDealtPayload(allocations=allocations):
                if any(item.seat is not self.viewer and item.tile_instance_ids is not None for item in allocations):
                    raise ValueError("deal allocation IDs are private to their seat")
            case VisibleMeldCalledPayload(meld=meld):
                expected = MeldKind.CHI if event.kind is VisibleEventKind.CHI_CALLED else MeldKind.PON
                if meld.kind is not expected:
                    raise ValueError(f"{event.kind.value} requires a {expected.value} meld")
            case VisibleKongDeclaredPayload(meld=Meld(kind=kind)):
                if kind not in _KONG_KINDS:
                    raise ValueError("kong_declared requires a kong meld")
                if kind is MeldKind.CONCEALED_KONG and not owner:
                    raise ValueError("concealed kong IDs are private to the declaring seat")
            case VisibleTileDrawnPayload() | VisibleFlowerReplacementDrawnPayload() if not owner:
                details = (event.payload.tile_instance_id, event.payload.tile_code)
                if isinstance(event.payload, VisibleFlowerReplacementDrawnPayload):
                    details += (event.payload.replaced_flower_tile_instance_id,)
                if any(detail is not None for detail in details):
                    raise ValueError("concealed draw details are private to the drawing seat")
