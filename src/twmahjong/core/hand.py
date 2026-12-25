"""Player hand contracts."""

from pydantic import Field

from twmahjong.core.meld import Meld
from twmahjong.core.model import DomainModel


class Hand(DomainModel):
    """Physical tile locations owned by one player."""

    concealed_tile_ids: tuple[int, ...] = Field(default=(), description="Concealed physical tile IDs.")
    melds: tuple[Meld, ...] = Field(default=(), description="Completed melds owned by the player.")
    flower_tile_ids: tuple[int, ...] = Field(default=(), description="Public flower tile IDs.")
