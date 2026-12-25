"""Meld contracts."""

from enum import StrEnum
from typing import Self

from pydantic import Field, model_validator

from twmahjong.core.model import DomainModel
from twmahjong.core.seat import Seat


class MeldKind(StrEnum):
    """Semantic meld categories."""

    CHI = "chi"
    PON = "pon"
    CONCEALED_KONG = "concealed_kong"
    EXPOSED_KONG = "exposed_kong"
    ADDED_KONG = "added_kong"


class Meld(DomainModel):
    """A completed meld represented by physical tile identifiers."""

    kind: MeldKind = Field(default=..., description="Semantic kind of this meld.")
    tile_instance_ids: tuple[int, ...] = Field(
        default=...,
        description="Physical tile instances contained in the meld.",
    )
    claimed_from: Seat | None = Field(
        default=None,
        description="Seat that discarded the claimed tile, when applicable.",
    )
    claimed_tile_instance_id: int | None = Field(
        default=None,
        description="Physical tile instance claimed from another player's discard.",
    )

    @model_validator(mode="after")
    def validate_provenance(self) -> Self:
        has_source = self.claimed_from is not None
        has_claimed_tile = self.claimed_tile_instance_id is not None
        if has_source != has_claimed_tile:
            raise ValueError("claimed_from and claimed_tile_instance_id must either both be set or both be absent")
        if self.claimed_tile_instance_id not in {None, *self.tile_instance_ids}:
            raise ValueError("claimed tile must be present in the meld's physical tile IDs")
        if self.kind is MeldKind.CONCEALED_KONG and has_source:
            raise ValueError("a concealed kong cannot have claimed-tile provenance")
        if self.kind is not MeldKind.CONCEALED_KONG and not has_source:
            raise ValueError("an exposed meld must retain claimed-tile provenance")
        return self
