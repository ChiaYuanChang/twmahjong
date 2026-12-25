"""Explicit state-machine phases."""

from enum import StrEnum


class Phase(StrEnum):
    """Phases declared by the engine contract."""

    GAME_START = "game_start"
    ROUND_START = "round_start"
    DEALING = "dealing"
    FLOWER_REPLACEMENT = "flower_replacement"
    DRAW = "draw"
    SELF_ACTION = "self_action"
    DISCARD = "discard"
    REACTION = "reaction"
    KONG_REPLACEMENT = "kong_replacement"
    ROUND_END = "round_end"
    GAME_END = "game_end"
