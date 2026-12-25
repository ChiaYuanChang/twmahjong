"""Typed decision-window contracts."""

from enum import StrEnum
from typing import Self

from pydantic import Field, model_validator

from twmahjong.core.model import DomainModel
from twmahjong.core.seat import Seat


class DecisionKind(StrEnum):
    """The kind of decision expected by the state machine."""

    PLAYER = "player"
    REACTION = "reaction"
    AUTOMATIC = "automatic"
    TERMINAL = "terminal"


class DecisionContext(DomainModel):
    """Identify eligible actors, or an automatic/terminal transition boundary."""

    kind: DecisionKind = Field(
        default=...,
        description="Type of transition decision represented by this context.",
    )
    eligible_actors: tuple[Seat, ...] = Field(
        default=(),
        description="Seats allowed to respond in this decision window.",
    )

    @model_validator(mode="after")
    def validate_actor_cardinality(self) -> Self:
        if len(set(self.eligible_actors)) != len(self.eligible_actors):
            raise ValueError("eligible actors must be unique")
        if self.kind is DecisionKind.PLAYER and len(self.eligible_actors) != 1:
            raise ValueError("a player decision requires exactly one eligible actor")
        if self.kind is DecisionKind.REACTION and not self.eligible_actors:
            raise ValueError("a reaction decision requires at least one eligible actor")
        if self.kind in {DecisionKind.AUTOMATIC, DecisionKind.TERMINAL} and self.eligible_actors:
            raise ValueError("automatic and terminal contexts cannot have eligible actors")
        return self

    @classmethod
    def player(cls, actor: Seat) -> "DecisionContext":
        """Construct a sole-player decision context."""
        return cls(kind=DecisionKind.PLAYER, eligible_actors=(actor,))

    @classmethod
    def reaction(cls, eligible_actors: tuple[Seat, ...]) -> "DecisionContext":
        """Construct a multi-player reaction context."""
        return cls(kind=DecisionKind.REACTION, eligible_actors=eligible_actors)

    @classmethod
    def automatic(cls) -> "DecisionContext":
        """Construct an automatic environment-transition context."""
        return cls(kind=DecisionKind.AUTOMATIC)

    @classmethod
    def terminal(cls) -> "DecisionContext":
        """Construct a terminal context with no eligible actor."""
        return cls(kind=DecisionKind.TERMINAL)

    @property
    def sole_actor(self) -> Seat | None:
        """Return the sole actor, when this is a player decision."""
        if self.kind is DecisionKind.PLAYER:
            return self.eligible_actors[0]
        return None
