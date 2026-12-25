"""Canonical tile catalog for ``tw16-mm-2025@2``."""

from twmahjong.core.exceptions import InvalidTileCatalogError
from twmahjong.core.tile import Tile, TileCatalog, TileFamily, TileInstance, Wind


def _suited_tiles(prefix: str, family: TileFamily) -> tuple[Tile, ...]:
    return tuple(Tile(code=f"{prefix}{rank}", family=family, value=str(rank)) for rank in range(1, 10))


def _named_tiles(
    codes: tuple[str, ...],
    family: TileFamily,
) -> tuple[Tile, ...]:
    return tuple(Tile(code=code, family=family, value=code) for code in codes)


def _build_semantic_tiles() -> tuple[Tile, ...]:
    return (
        *_suited_tiles("m", TileFamily.CHARACTER),
        *_suited_tiles("p", TileFamily.DOT),
        *_suited_tiles("s", TileFamily.BAMBOO),
        *_named_tiles(tuple(wind.value for wind in Wind), TileFamily.WIND),
        *_named_tiles(("red", "green", "white"), TileFamily.DRAGON),
        *_named_tiles(("spring", "summer", "autumn", "winter"), TileFamily.SEASON),
        *_named_tiles(
            ("plum", "orchid", "chrysanthemum", "bamboo_flower"),
            TileFamily.PLANT,
        ),
    )


def _build_physical_tiles(semantic_tiles: tuple[Tile, ...]) -> tuple[TileInstance, ...]:
    instances: list[TileInstance] = []
    instance_id = 0
    for tile in semantic_tiles:
        copy_count = 1 if tile.is_flower else 4
        for copy_index in range(copy_count):
            instances.append(
                TileInstance(
                    instance_id=instance_id,
                    tile=tile,
                    copy_index=copy_index,
                )
            )
            instance_id += 1
    return tuple(instances)


_SEMANTIC_TILES = _build_semantic_tiles()
CANONICAL_TILE_CATALOG = TileCatalog(
    semantic_tiles=_SEMANTIC_TILES,
    physical_tiles=_build_physical_tiles(_SEMANTIC_TILES),
)


def validate_tile_catalog(catalog: TileCatalog) -> None:
    """Validate exact ``tw16-mm-2025@2`` membership, copies, IDs, and order."""
    if catalog != CANONICAL_TILE_CATALOG:
        raise InvalidTileCatalogError("tile catalog does not match canonical tw16-mm-2025@2 composition")
