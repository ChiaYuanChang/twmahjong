"""Canonical ruleset identity; behavior is implemented by ruleset tickets."""

from twmahjong.core.action import SemanticAction
from twmahjong.core.result import ScoringResult, SettlementResult
from twmahjong.core.ruleset import RulesetDescriptor
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState, PendingAddedKong, PendingDiscard
from twmahjong.core.tile import TileCatalog
from twmahjong.rulesets.tw16_mm_2025.actions import generate_legal_actions
from twmahjong.rulesets.tw16_mm_2025.catalog import CANONICAL_TILE_CATALOG
from twmahjong.rulesets.tw16_mm_2025.reactions import resolve_reactions
from twmahjong.rulesets.tw16_mm_2025.scoring import score_win
from twmahjong.rulesets.tw16_mm_2025.settlement import settle_win


class Taiwanese16:
    """Version-two identity and immutable domain catalog for the canonical ruleset."""

    _descriptor = RulesetDescriptor(
        ruleset_id="tw16-mm-2025",
        ruleset_version=2,
    )

    @property
    def descriptor(self) -> RulesetDescriptor:
        """Return the canonical ruleset identity."""
        return self._descriptor

    @property
    def tile_catalog(self) -> TileCatalog:
        """Return the exact 42-code, 144-instance canonical tile catalog."""
        return CANONICAL_TILE_CATALOG

    def legal_actions(self, state: GameState, player: Seat) -> tuple[SemanticAction, ...]:
        """Delegate to the canonical authoritative generator."""
        return generate_legal_actions(state, player)

    def resolve_reactions(
        self, trigger: PendingDiscard | PendingAddedKong, candidates: tuple[SemanticAction, ...]
    ) -> SemanticAction | None:
        """Select one response using canonical priority and clockwise seat order."""
        return resolve_reactions(trigger, candidates)

    def score_win(self, state: GameState, winner: Seat) -> ScoringResult:
        """Score the canonical normal winning hand."""
        return score_win(state, winner)

    def settle_win(
        self, state: GameState, winners: tuple[Seat, ...], scoring: tuple[ScoringResult, ...]
    ) -> SettlementResult:
        """Convert final canonical scoring into transfers."""
        return settle_win(state, winners, scoring)


TW16MM2025 = Taiwanese16
