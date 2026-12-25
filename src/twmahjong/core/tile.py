"""Semantic and physical tile contracts."""

from enum import StrEnum
from typing import Self

from pydantic import Field, model_validator

from twmahjong.core.model import DomainModel


class TileFamily(StrEnum):
    """Top-level tile families without ruleset-specific validation."""

    CHARACTER = "character"
    DOT = "dot"
    BAMBOO = "bamboo"
    WIND = "wind"
    DRAGON = "dragon"
    SEASON = "season"
    PLANT = "plant"


class Wind(StrEnum):
    """Semantic wind values, distinct from fixed player seats."""

    EAST = "east"
    SOUTH = "south"
    WEST = "west"
    NORTH = "north"


class Tile(DomainModel):
    """Semantic identity shared by equivalent physical tiles."""

    code: str = Field(default=..., description="Stable semantic tile code.")
    family: TileFamily = Field(default=..., description="Top-level family of the tile.")
    value: str = Field(default=..., description="Ruleset-facing semantic tile value.")

    @property
    def is_flower(self) -> bool:
        """Return whether this semantic tile is a season or plant bonus tile."""
        return self.family in {TileFamily.SEASON, TileFamily.PLANT}

    @property
    def is_suited(self) -> bool:
        """Return whether this semantic tile is a ranked character, dot, or bamboo tile."""
        return self.family in {TileFamily.CHARACTER, TileFamily.DOT, TileFamily.BAMBOO}


class TileInstance(DomainModel):
    """One physical tile that must occupy exactly one game-state location."""

    instance_id: int = Field(default=..., description="Unique physical tile identifier.")
    tile: Tile = Field(default=..., description="Semantic tile represented by this instance.")
    copy_index: int = Field(
        default=...,
        description="Zero-based copy index among instances of the semantic tile.",
    )


class TileCatalog(DomainModel):
    """An immutable semantic catalog and its ordered physical composition."""

    semantic_tiles: tuple[Tile, ...] = Field(
        default=...,
        description="Ordered unique semantic tiles in this catalog.",
    )
    physical_tiles: tuple[TileInstance, ...] = Field(
        default=...,
        description="Ordered physical tile composition for the catalog.",
    )

    @model_validator(mode="after")
    def validate_catalog(self) -> Self:
        semantic_codes = tuple(tile.code for tile in self.semantic_tiles)
        if len(set(semantic_codes)) != len(semantic_codes):
            raise ValueError("semantic tile codes must be unique")

        instance_ids = tuple(tile.instance_id for tile in self.physical_tiles)
        if len(set(instance_ids)) != len(instance_ids):
            raise ValueError("physical tile instance IDs must be unique")

        physical_copy_keys = tuple((instance.tile.code, instance.copy_index) for instance in self.physical_tiles)
        if len(set(physical_copy_keys)) != len(physical_copy_keys):
            raise ValueError("semantic tile copy indexes must be unique")

        semantic_tiles = set(self.semantic_tiles)
        unknown_tiles = tuple(instance.tile for instance in self.physical_tiles if instance.tile not in semantic_tiles)
        if unknown_tiles:
            raise ValueError("every physical tile must reference a semantic tile in the catalog")

        if any(instance.copy_index < 0 for instance in self.physical_tiles):
            raise ValueError("physical tile copy indexes must be nonnegative")
        return self
