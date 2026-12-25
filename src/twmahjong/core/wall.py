"""Engine-owned SHA-256 stream and canonical Fisher-Yates wall construction.

Order compatibility is scoped to this shuffle algorithm and engine version; no
cross-engine-version compatibility is promised.
"""

from hashlib import sha256

from twmahjong.core.state import WallState
from twmahjong.core.tile import TileCatalog

SHUFFLE_ALGORITHM = "twmahjong-wall-shuffle-v1"
_DOMAIN = b"twmahjong/wall-shuffle/v1\0"


class WallRNG:
    """One game/reset's bounded stream, independent of Python global randomness."""

    def __init__(self, seed: int) -> None:
        if type(seed) is not int or not 0 <= seed < 2**64:
            raise ValueError("seed must be an integer from 0 through 2^64 - 1")
        self.seed = seed
        self.counter = 0
        self._values: tuple[int, ...] = ()

    def below(self, bound: int) -> int:
        """Draw uniformly below a positive bound using rejection sampling."""
        if type(bound) is not int or not 1 <= bound <= 2**64:
            raise ValueError("bound must be an integer from 1 through 2^64")
        limit = (2**64 // bound) * bound
        while True:
            if not self._values:
                digest = sha256(_DOMAIN + self.seed.to_bytes(8, "big") + self.counter.to_bytes(8, "big")).digest()
                self.counter += 1
                self._values = tuple(int.from_bytes(digest[i : i + 8], "big") for i in range(0, 32, 8))
            value, *remaining = self._values
            self._values = tuple(remaining)
            if value < limit:
                return value % bound


def build_wall(catalog: TileCatalog, rng: WallRNG) -> WallState:
    """Shuffle the full physical inventory; front/back share one unreserved wall."""
    ids = [tile.instance_id for tile in catalog.physical_tiles]
    for index in range(len(ids) - 1, 0, -1):
        other = rng.below(index + 1)
        ids[index], ids[other] = ids[other], ids[index]
    return WallState(remaining_tile_ids=tuple(ids))
