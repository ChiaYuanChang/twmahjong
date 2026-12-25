"""Ruleset identity shared by domain and policy contracts."""

from pydantic import Field

from twmahjong.core.model import DomainModel


class RulesetDescriptor(DomainModel):
    """Identity versioned independently from the engine package."""

    ruleset_id: str = Field(default=..., description="Stable identifier of the ruleset.")
    ruleset_version: int = Field(
        default=...,
        description="Monotonic ruleset contract version.",
    )
