"""Winning, scoring, and settlement result contracts."""

from enum import StrEnum
from typing import Self

from pydantic import Field, model_validator

from twmahjong.core.model import DomainModel
from twmahjong.core.seat import Seat


class RoundEndReason(StrEnum):
    """Terminal reasons kept separate from scoring details."""

    WIN = "win"
    WALL_EXHAUSTED = "wall_exhausted"


class GameEndReason(StrEnum):
    """Canonical reasons a complete game can terminate."""

    DEALER_CYCLE_COMPLETE = "dealer_cycle_complete"
    NEGATIVE_SCORE = "negative_score"


class WinSource(StrEnum):
    """How the winning tile entered the winning result."""

    SELF_DRAW = "self_draw"
    DISCARD = "discard"
    ROB_KONG = "rob_kong"


class WinningGroupKind(StrEnum):
    """Group kinds retained by a canonical winning decomposition."""

    SEQUENCE = "sequence"
    TRIPLET = "triplet"
    KONG = "kong"


class WinningGroup(DomainModel):
    """One physical group in the selected winning decomposition."""

    kind: WinningGroupKind = Field(default=..., description="Kind of winning group.")
    tile_instance_ids: tuple[int, ...] = Field(
        default=...,
        description="Physical tile instances forming the group.",
    )
    concealed: bool = Field(
        default=...,
        description="Whether the group remained concealed at win time.",
    )


class WinningDecomposition(DomainModel):
    """The canonical five-group-plus-pair decomposition selected for a win."""

    groups: tuple[WinningGroup, ...] = Field(
        default=...,
        description="Canonical groups selected for the winning decomposition.",
    )
    pair_tile_instance_ids: tuple[int, int] = Field(
        default=...,
        description="Two physical tile instances forming the winning pair.",
    )


class WinningResult(DomainModel):
    """A validated legal win, before pattern scoring or settlement."""

    winner: Seat = Field(default=..., description="Seat that completed the winning hand.")
    source: WinSource = Field(
        default=...,
        description="Source by which the winning tile entered the hand.",
    )
    winning_tile_instance_id: int = Field(
        default=...,
        description="Physical tile instance completing the winning hand.",
    )
    decomposition: WinningDecomposition = Field(
        default=...,
        description="Canonical winning-hand decomposition.",
    )
    payer: Seat | None = Field(
        default=None,
        description="Single paying seat for discard-based wins, when applicable.",
    )

    @model_validator(mode="after")
    def validate_payer(self) -> Self:
        if self.source is WinSource.SELF_DRAW and self.payer is not None:
            raise ValueError("a self-draw win cannot have a single payer")
        if self.source in {WinSource.DISCARD, WinSource.ROB_KONG} and self.payer is None:
            raise ValueError("discard and rob-kong wins require a payer")
        return self


class PatternResult(DomainModel):
    """One detected scoring pattern."""

    pattern_id: str = Field(default=..., description="Stable identifier of the scoring pattern.")
    tai: int = Field(default=..., ge=0, description="Tai contributed by this pattern.")
    evidence: tuple[str, ...] = Field(default=(), description="Semantic evidence supporting this pattern.")


class PatternExclusion(DomainModel):
    """Explicit reason a detected candidate contributes no tai."""

    pattern_id: str = Field(description="Excluded candidate ID.")
    excluded_by: str = Field(description="Retained pattern whose rule excludes the candidate.")


class ScoringResult(DomainModel):
    """Pure scoring output before point transfers."""

    winner: Seat = Field(default=..., description="Seat receiving the scoring result.")
    patterns: tuple[PatternResult, ...] = Field(
        default=...,
        description="Unique scoring patterns detected for the winning hand.",
    )

    exclusions: tuple[PatternExclusion, ...] = Field(default=(), description="Canonical exclusion evidence.")
    winning: WinningResult | None = Field(default=None, description="Selected validated win and source context.")

    @model_validator(mode="after")
    def validate_patterns(self) -> Self:
        if self.winning is not None and self.winning.winner is not self.winner:
            raise ValueError("scoring and winning context must name the same winner")
        pattern_ids = tuple(pattern.pattern_id for pattern in self.patterns)
        if len(set(pattern_ids)) != len(pattern_ids):
            raise ValueError("scoring result pattern IDs must be unique")
        return self

    @property
    def decomposition(self) -> WinningDecomposition | None:
        """Selected physical decomposition, when scoring has validated a winning context."""
        return None if self.winning is None else self.winning.decomposition

    @property
    def total_tai(self) -> int:
        """Return the sum of tai contributed by all scoring patterns."""
        return sum(pattern.tai for pattern in self.patterns)


class SettlementTransfer(DomainModel):
    """One point transfer produced by settlement."""

    payer: Seat = Field(default=..., description="Seat paying this transfer.")
    receiver: Seat = Field(default=..., description="Seat receiving this transfer.")
    points: int = Field(default=..., description="Point amount transferred.")
    pattern_tai: int = Field(default=..., description="Tai from the scored pattern total.")
    relation_tai: int = Field(default=..., description="Tai from the payer/winner relation.")


class SettlementResult(DomainModel):
    """Round-level point transfers and continuation outcome."""

    transfers: tuple[SettlementTransfer, ...] = Field(
        default=...,
        description="Atomic point transfers produced by settlement.",
    )
    dealer_continues: bool = Field(
        default=...,
        description="Whether the dealer retains the next-round dealer position.",
    )


class RoundResult(DomainModel):
    """Terminal result for one round."""

    reason: RoundEndReason = Field(default=..., description="Reason this round ended.")
    winning: WinningResult | None = Field(
        default=None,
        description="Validated winning result, present only for a win.",
    )
    scoring: ScoringResult | None = Field(
        default=None,
        description="Scoring result, present only for a win.",
    )
    settlement: SettlementResult | None = Field(
        default=None,
        description="Settlement result, present only for a win.",
    )

    @model_validator(mode="after")
    def validate_terminal_results(self) -> Self:
        results = (self.winning, self.scoring, self.settlement)
        if self.reason is RoundEndReason.WIN and any(result is None for result in results):
            raise ValueError("a winning round requires winning, scoring, and settlement results")
        if self.reason is RoundEndReason.WALL_EXHAUSTED and any(result is not None for result in results):
            raise ValueError("an exhaustive draw cannot contain win or settlement results")
        if self.winning is not None and self.scoring is not None:
            if self.winning.winner is not self.scoring.winner:
                raise ValueError("winning and scoring results must name the same winner")
        return self


class GameResult(DomainModel):
    """Terminal result for a complete game."""

    reason: GameEndReason = Field(default=..., description="Reason the complete game ended.")
    final_scores: tuple[tuple[Seat, int], ...] = Field(
        default=...,
        description="Final score for each ranked seat.",
    )
    ranking: tuple[Seat, ...] = Field(
        default=...,
        description="Seats ordered from highest to lowest final score.",
    )
    rounds_played: int = Field(
        default=...,
        description="Number of completed rounds in the game.",
    )

    @model_validator(mode="after")
    def validate_ranking(self) -> Self:
        score_seats = tuple(seat for seat, _score in self.final_scores)
        if len(set(score_seats)) != len(score_seats):
            raise ValueError("final scores must contain each seat at most once")
        if len(set(self.ranking)) != len(self.ranking):
            raise ValueError("final ranking seats must be unique")
        if set(score_seats) != set(self.ranking):
            raise ValueError("final scores and ranking must contain the same seats")
        return self
