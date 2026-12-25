"""Player seat contracts."""

from enum import StrEnum


class Seat(StrEnum):
    """The four seats in table order."""

    EAST = "east"
    SOUTH = "south"
    WEST = "west"
    NORTH = "north"

    @property
    def next(self) -> "Seat":
        """Return the next seat clockwise, the ruleset's ``next(seat)``."""
        seats = tuple(Seat)
        return seats[(seats.index(self) + 1) % len(seats)]
