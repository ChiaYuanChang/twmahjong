"""Canonical semantic tile and physical wall contract tests."""

from collections import Counter

import pytest
from pydantic import ValidationError

from twmahjong.core.exceptions import InvalidTileCatalogError
from twmahjong.core.tile import Tile, TileCatalog, TileFamily, TileInstance
from twmahjong.rulesets.tw16_mm_2025 import (
    CANONICAL_TILE_CATALOG,
    TW16MM2025,
    validate_tile_catalog,
)


def test_canonical_catalog_has_exact_semantic_family_counts() -> None:
    catalog = TW16MM2025().tile_catalog

    assert len(catalog.semantic_tiles) == 42
    assert Counter(tile.family for tile in catalog.semantic_tiles) == {
        TileFamily.CHARACTER: 9,
        TileFamily.DOT: 9,
        TileFamily.BAMBOO: 9,
        TileFamily.WIND: 4,
        TileFamily.DRAGON: 3,
        TileFamily.SEASON: 4,
        TileFamily.PLANT: 4,
    }
    assert tuple(tile.code for tile in catalog.semantic_tiles) == (
        *(f"m{rank}" for rank in range(1, 10)),
        *(f"p{rank}" for rank in range(1, 10)),
        *(f"s{rank}" for rank in range(1, 10)),
        "east",
        "south",
        "west",
        "north",
        "red",
        "green",
        "white",
        "spring",
        "summer",
        "autumn",
        "winter",
        "plum",
        "orchid",
        "chrysanthemum",
        "bamboo_flower",
    )


def test_canonical_physical_catalog_has_exact_counts_ids_and_order() -> None:
    physical_tiles = CANONICAL_TILE_CATALOG.physical_tiles

    assert len(physical_tiles) == 144
    assert tuple(tile.instance_id for tile in physical_tiles) == tuple(range(144))
    assert Counter(tile.tile.code for tile in physical_tiles) == {
        **{f"m{rank}": 4 for rank in range(1, 10)},
        **{f"p{rank}": 4 for rank in range(1, 10)},
        **{f"s{rank}": 4 for rank in range(1, 10)},
        "east": 4,
        "south": 4,
        "west": 4,
        "north": 4,
        "red": 4,
        "green": 4,
        "white": 4,
        "spring": 1,
        "summer": 1,
        "autumn": 1,
        "winter": 1,
        "plum": 1,
        "orchid": 1,
        "chrysanthemum": 1,
        "bamboo_flower": 1,
    }

    assert physical_tiles[0] == TileInstance(
        instance_id=0,
        tile=Tile(code="m1", family=TileFamily.CHARACTER, value="1"),
        copy_index=0,
    )
    assert physical_tiles[71] == TileInstance(
        instance_id=71,
        tile=Tile(code="p9", family=TileFamily.DOT, value="9"),
        copy_index=3,
    )
    assert physical_tiles[134] == TileInstance(
        instance_id=134,
        tile=Tile(code="white", family=TileFamily.DRAGON, value="white"),
        copy_index=2,
    )
    assert physical_tiles[143] == TileInstance(
        instance_id=143,
        tile=Tile(
            code="bamboo_flower",
            family=TileFamily.PLANT,
            value="bamboo_flower",
        ),
        copy_index=0,
    )


def test_catalog_values_are_equal_immutable_and_reproducible() -> None:
    first = TW16MM2025().tile_catalog
    second = TW16MM2025().tile_catalog

    assert first == second
    assert first is second
    validate_tile_catalog(first)

    with pytest.raises(ValidationError):
        first.physical_tiles[0].instance_id = 99  # type: ignore[misc]


def test_generic_catalog_rejects_duplicate_semantic_codes() -> None:
    tile = Tile(code="m1", family=TileFamily.CHARACTER, value="1")

    with pytest.raises(ValidationError, match="semantic tile codes"):
        TileCatalog(semantic_tiles=(tile, tile), physical_tiles=())


def test_generic_catalog_rejects_duplicate_instance_ids() -> None:
    first = Tile(code="m1", family=TileFamily.CHARACTER, value="1")
    second = Tile(code="m2", family=TileFamily.CHARACTER, value="2")

    with pytest.raises(ValidationError, match="instance IDs"):
        TileCatalog(
            semantic_tiles=(first, second),
            physical_tiles=(
                TileInstance(instance_id=0, tile=first, copy_index=0),
                TileInstance(instance_id=0, tile=second, copy_index=0),
            ),
        )


def test_generic_catalog_rejects_unknown_semantic_references() -> None:
    known = Tile(code="m1", family=TileFamily.CHARACTER, value="1")
    unknown = Tile(code="m2", family=TileFamily.CHARACTER, value="2")

    with pytest.raises(ValidationError, match="reference a semantic tile"):
        TileCatalog(
            semantic_tiles=(known,),
            physical_tiles=(TileInstance(instance_id=0, tile=unknown, copy_index=0),),
        )


def test_generic_catalog_rejects_duplicate_copy_indexes() -> None:
    tile = Tile(code="m1", family=TileFamily.CHARACTER, value="1")

    with pytest.raises(ValidationError, match="copy indexes"):
        TileCatalog(
            semantic_tiles=(tile,),
            physical_tiles=(
                TileInstance(instance_id=0, tile=tile, copy_index=0),
                TileInstance(instance_id=1, tile=tile, copy_index=0),
            ),
        )


def test_canonical_validator_rejects_missing_extra_or_reordered_instances() -> None:
    catalog = CANONICAL_TILE_CATALOG
    missing = TileCatalog(
        semantic_tiles=catalog.semantic_tiles,
        physical_tiles=catalog.physical_tiles[:-1],
    )
    extra_tile = TileInstance(
        instance_id=144,
        tile=catalog.semantic_tiles[0],
        copy_index=4,
    )
    extra = TileCatalog(
        semantic_tiles=catalog.semantic_tiles,
        physical_tiles=(*catalog.physical_tiles, extra_tile),
    )
    reordered = TileCatalog(
        semantic_tiles=catalog.semantic_tiles,
        physical_tiles=(
            catalog.physical_tiles[1],
            catalog.physical_tiles[0],
            *catalog.physical_tiles[2:],
        ),
    )

    for invalid_catalog in (missing, extra, reordered):
        with pytest.raises(InvalidTileCatalogError, match="canonical"):
            validate_tile_catalog(invalid_catalog)
