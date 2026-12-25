"""Atomic state transition result contract."""

from pydantic import Field

from twmahjong.core.event import Event
from twmahjong.core.model import DomainModel
from twmahjong.core.state import GameState


class Transition(DomainModel):
    """A new authoritative state and the events emitted while reaching it."""

    state: GameState = Field(default=..., description="New authoritative state after the transition.")
    events: tuple[Event, ...] = Field(default=..., description="Ordered events emitted by this transition.")
