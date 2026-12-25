"""Ruleset boundary contracts."""

from typing import Protocol

from twmahjong.core.action import SemanticAction
from twmahjong.core.result import ScoringResult, SettlementResult
from twmahjong.core.ruleset import RulesetDescriptor
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState, PendingAddedKong, PendingDiscard
from twmahjong.core.tile import TileCatalog


class Ruleset(Protocol):
    """Minimum contract accepted by the framework-neutral game facade."""

    @property
    def descriptor(self) -> RulesetDescriptor:
        """Return the stable identity of this ruleset."""
        ...

    @property
    def tile_catalog(self) -> TileCatalog:
        """Return the ruleset's immutable canonical tile composition."""
        ...

    def legal_actions(self, state: GameState, player: Seat) -> tuple[SemanticAction, ...]:
        """Return authoritative semantic actions for this decision window."""
        ...

    def resolve_reactions(
        self, trigger: PendingDiscard | PendingAddedKong, candidates: tuple[SemanticAction, ...]
    ) -> SemanticAction | None:
        """Resolve a complete candidate set without regenerating legality."""
        ...

    def score_win(self, state: GameState, winner: Seat) -> ScoringResult:
        """Return final scoring and the selected legal decomposition."""
        ...

    def settle_win(
        self, state: GameState, winners: tuple[Seat, ...], scoring: tuple[ScoringResult, ...]
    ) -> SettlementResult:
        """Return pure validated transfers and dealer continuation."""
        ...
