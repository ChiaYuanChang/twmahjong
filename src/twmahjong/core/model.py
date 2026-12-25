"""Shared Pydantic configuration for immutable domain contracts."""

from pydantic import BaseModel, ConfigDict


class DomainModel(BaseModel):
    """Base for validated, immutable, and explicitly shaped domain models."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        validate_assignment=True,
    )
