"""Framework-neutral reference agent contract."""

from typing import Protocol

from twmahjong.core.action import SemanticAction
from twmahjong.observation.semantic import Observation


class Agent(Protocol):
    """Choose one of the legal semantic actions in an observation."""

    def choose_action(self, observation: Observation) -> SemanticAction:
        """Return exactly one action supplied by the environment."""
        ...
