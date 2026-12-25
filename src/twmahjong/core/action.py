"""Semantic player action contracts."""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field

from twmahjong.core.model import DomainModel
from twmahjong.core.result import WinSource
from twmahjong.core.seat import Seat


class ActionKind(StrEnum):
    """Canonical semantic action kinds, independent of adapter action IDs."""

    DISCARD = "discard"
    CHI = "chi"
    PON = "pon"
    DECLARE_CONCEALED_KONG = "declare_concealed_kong"
    DECLARE_EXPOSED_KONG = "declare_exposed_kong"
    DECLARE_ADDED_KONG = "declare_added_kong"
    WIN = "win"
    PASS = "pass"


class Action(DomainModel):
    """Base contract for actions accepted by the core engine."""

    actor: Seat = Field(default=..., description="Player seat submitting the action.")

    kind: ActionKind = Field(default=..., description="Stable semantic action kind.")


class DiscardAction(Action):
    """Discard one physical tile from the concealed hand."""

    tile_instance_id: int = Field(
        default=...,
        description="Physical tile instance removed from the concealed hand.",
    )

    kind: Literal[ActionKind.DISCARD] = Field(
        default=ActionKind.DISCARD,
        description="Stable semantic action kind.",
    )


class ChiAction(Action):
    """Claim a discard to form a sequence."""

    hand_tile_instance_ids: tuple[int, int] = Field(
        default=...,
        description="Two physical tiles contributed from the actor's hand.",
    )
    claimed_tile_instance_id: int = Field(
        default=...,
        description="Physical discarded tile claimed for the chi.",
    )

    kind: Literal[ActionKind.CHI] = Field(
        default=ActionKind.CHI,
        description="Stable semantic action kind.",
    )


class PonAction(Action):
    """Claim a discard to form a triplet."""

    hand_tile_instance_ids: tuple[int, int] = Field(
        default=...,
        description="Two physical tiles contributed from the actor's hand.",
    )
    claimed_tile_instance_id: int = Field(
        default=...,
        description="Physical discarded tile claimed for the pon.",
    )

    kind: Literal[ActionKind.PON] = Field(
        default=ActionKind.PON,
        description="Stable semantic action kind.",
    )


class ConcealedKongAction(Action):
    """Declare a four-tile concealed kong."""

    tile_instance_ids: tuple[int, int, int, int] = Field(
        default=...,
        description="Four matching physical tiles declared as a concealed kong.",
    )

    kind: Literal[ActionKind.DECLARE_CONCEALED_KONG] = Field(
        default=ActionKind.DECLARE_CONCEALED_KONG,
        description="Stable semantic action kind.",
    )


class ExposedKongAction(Action):
    """Claim a discard with three matching concealed tiles."""

    hand_tile_instance_ids: tuple[int, int, int] = Field(
        default=...,
        description="Three physical tiles contributed from the actor's hand.",
    )
    claimed_tile_instance_id: int = Field(
        default=...,
        description="Physical discarded tile claimed for the exposed kong.",
    )

    kind: Literal[ActionKind.DECLARE_EXPOSED_KONG] = Field(
        default=ActionKind.DECLARE_EXPOSED_KONG,
        description="Stable semantic action kind.",
    )


class AddedKongAction(Action):
    """Upgrade an exposed pon using one matching concealed tile."""

    meld_index: int = Field(
        default=...,
        ge=0,
        description="Index of the exposed pon being upgraded.",
    )
    tile_instance_id: int = Field(
        default=...,
        description="Matching physical tile added to the exposed pon.",
    )

    kind: Literal[ActionKind.DECLARE_ADDED_KONG] = Field(
        default=ActionKind.DECLARE_ADDED_KONG,
        description="Stable semantic action kind.",
    )


class WinAction(Action):
    """Declare a win in a self-action or reaction window."""

    source: WinSource = Field(
        default=...,
        description="Source by which the winning tile entered the result.",
    )
    winning_tile_instance_id: int = Field(
        default=...,
        description="Physical tile instance completing the winning hand.",
    )

    kind: Literal[ActionKind.WIN] = Field(
        default=ActionKind.WIN,
        description="Stable semantic action kind.",
    )


class PassAction(Action):
    """Decline the currently available reaction opportunities."""

    kind: Literal[ActionKind.PASS] = Field(
        default=ActionKind.PASS,
        description="Stable semantic action kind.",
    )


type SemanticAction = Annotated[
    (
        DiscardAction
        | ChiAction
        | PonAction
        | ConcealedKongAction
        | ExposedKongAction
        | AddedKongAction
        | WinAction
        | PassAction
    ),
    Field(discriminator="kind"),
]
