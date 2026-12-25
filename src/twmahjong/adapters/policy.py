"""Optional NumPy bridge from a masked discrete policy to an observation-only agent."""

from collections.abc import Callable
from operator import index
from typing import SupportsIndex

import numpy as np

from twmahjong.adapters._encoding import decode_action, encode_observation
from twmahjong.core.action import SemanticAction
from twmahjong.core.tile import TileCatalog
from twmahjong.observation import Observation
from twmahjong.rulesets.tw16_mm_2025.catalog import CANONICAL_TILE_CATALOG


class PolicyAgent:
    """Use the same tensors and action IDs as Gymnasium, including the current mask."""

    def __init__(
        self,
        policy: Callable[[dict[str, np.ndarray]], SupportsIndex],
        *,
        catalog: TileCatalog = CANONICAL_TILE_CATALOG,
    ) -> None:
        self._policy = policy
        self._catalog = catalog

    def choose_action(self, observation: Observation) -> SemanticAction:
        tensors = encode_observation(observation, catalog=self._catalog)
        action_id = self._policy(tensors)
        if isinstance(action_id, (bool, np.bool_)):
            raise ValueError("A policy must select an integer action ID")
        return decode_action(index(action_id), observation.legal_actions, self._catalog)
