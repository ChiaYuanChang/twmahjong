"""Viewer-local visible event contracts; never authoritative replay records."""

from enum import StrEnum
from typing import Literal, Self

from pydantic import Field, model_validator

from twmahjong.core.action import ChiAction, ExposedKongAction, PonAction, WinAction
from twmahjong.core.event import DrawSource
from twmahjong.core.meld import Meld, MeldKind
from twmahjong.core.model import DomainModel
from twmahjong.core.result import GameResult, RoundResult, ScoringResult, SettlementResult, WinningResult
from twmahjong.core.ruleset import RulesetDescriptor
from twmahjong.core.seat import Seat


class ConcealedMeldObservation(DomainModel):
    """Public concealed-kong summary without private physical tile IDs."""

    kind: Literal[MeldKind.CONCEALED_KONG] = Field(
        default=MeldKind.CONCEALED_KONG,
        description="Public concealed meld category.",
    )
    tile_code: str = Field(default=..., description="Public semantic tile code.")
    tile_count: int = Field(default=..., description="Public number of tiles in the meld.")


class VisibleEventKind(StrEnum):
    """Event kinds a viewer may receive, including derived public projections."""

    GAME_STARTED = "game_started"
    ROUND_STARTED = "round_started"
    TILES_DEALT = "tiles_dealt"
    FLOWER_REVEALED = "flower_revealed"
    FLOWER_REPLACEMENT_DRAWN = "flower_replacement_drawn"
    TILE_DRAWN = "tile_drawn"
    TILE_DISCARDED = "tile_discarded"
    CHI_CALLED = "chi_called"
    PON_CALLED = "pon_called"
    KONG_DECLARED = "kong_declared"
    ADDED_KONG_PROPOSED = "added_kong_proposed"
    REACTION_PASSED = "reaction_passed"
    REACTION_CLAIMED = "reaction_claimed"
    PASSED_WIN_CHANGED = "passed_win_changed"
    REACTION_WINDOW_CLOSED = "reaction_window_closed"
    WIN_DECLARED = "win_declared"
    ROUND_DRAWN = "round_drawn"
    HAND_SCORED = "hand_scored"
    SCORE_SETTLED = "score_settled"
    ROUND_ENDED = "round_ended"
    GAME_ENDED = "game_ended"


class VisibleGameStartedPayload(DomainModel):
    """Public game identity; seed and game ID are never projected."""

    ruleset: RulesetDescriptor = Field(default=..., description="Ruleset identity used to interpret the game.")
    players: tuple[str, ...] = Field(default=..., description="Stable player identifiers in seat order.")


class VisibleRoundStartedPayload(DomainModel):
    """Public round metadata; wall order is never projected."""

    round_index: int = Field(default=..., description="Zero-based round index.")
    dealer: Seat = Field(default=..., description="Dealer seat for the round.")
    dealer_repeat_count: int = Field(
        default=...,
        description="Number of consecutive dealer continuations before this round.",
    )


class VisibleSeatAllocation(DomainModel):
    """One seat's initial deal: a public count, physical IDs only for the viewer's own seat."""

    seat: Seat = Field(default=..., description="Seat receiving the allocation.")
    tile_count: int = Field(default=..., description="Public number of tiles dealt to the seat.")
    tile_instance_ids: tuple[int, ...] | None = Field(
        default=None,
        description="Physical tile IDs, present only when the viewer owns the seat.",
    )


class VisibleTilesDealtPayload(DomainModel):
    """Initial deal with opponent allocations reduced to counts."""

    allocations: tuple[VisibleSeatAllocation, ...] = Field(default=..., description="Per-seat initial deal.")


class VisibleFlowerRevealedPayload(DomainModel):
    """One flower moved into the actor's public flower area."""

    tile_instance_id: int = Field(default=..., description="Physical flower tile instance revealed.")
    tile_code: str = Field(default=..., description="Semantic code of the revealed flower.")
    source: DrawSource = Field(default=..., description="Source of the revealed tile.")


class VisibleFlowerReplacementDrawnPayload(DomainModel):
    """A flower replacement draw; opponents and spectators see only its source."""

    source: Literal[DrawSource.FLOWER_REPLACEMENT] = Field(
        default=DrawSource.FLOWER_REPLACEMENT,
        description="Public source of the draw.",
    )
    replaced_flower_tile_instance_id: int | None = Field(
        default=None,
        description="Revealed flower instance that caused the replacement draw, present for the actor.",
    )
    tile_instance_id: int | None = Field(default=None, description="Drawn physical tile, actor only.")
    tile_code: str | None = Field(default=None, description="Drawn semantic code, actor only.")


class VisibleTileDrawnPayload(DomainModel):
    """A concealed draw; opponents and spectators see only its source."""

    source: DrawSource = Field(default=..., description="Public source of the draw.")
    tile_instance_id: int | None = Field(default=None, description="Drawn physical tile, actor only.")
    tile_code: str | None = Field(default=None, description="Drawn semantic code, actor only.")


class VisibleTileDiscardedPayload(DomainModel):
    """One public discard."""

    tile_instance_id: int = Field(default=..., description="Physical tile instance discarded.")
    tile_code: str = Field(default=..., description="Semantic code of the discarded tile.")


class VisibleMeldCalledPayload(DomainModel):
    """A public chi or pon produced by a resolved reaction."""

    meld: Meld = Field(default=..., description="Exposed meld produced by the call.")


class VisibleKongDeclaredPayload(DomainModel):
    """A committed kong; non-owners see a concealed kong only as code and count."""

    meld: Meld | ConcealedMeldObservation = Field(
        default=...,
        description="Exact kong, or a concealed-kong summary for non-owners.",
    )


class VisibleAddedKongProposedPayload(DomainModel):
    """A public added-kong proposal awaiting rob-kong resolution."""

    meld_index: int = Field(default=..., ge=0, description="Index of the original exposed pon.")
    tile_instance_id: int = Field(default=..., description="Fourth tile proposed for the kong.")


class VisibleReactionPassedPayload(DomainModel):
    """The viewer's own pass; never projected to other seats."""

    trigger_event_sequence: int = Field(
        default=...,
        description="Viewer-local sequence of the event that opened the reaction window.",
    )


class VisibleReactionClaimedPayload(DomainModel):
    """The viewer's own claim; never projected to other seats."""

    trigger_event_sequence: int = Field(
        default=...,
        description="Viewer-local sequence of the event that opened the reaction window.",
    )
    response: ChiAction | PonAction | ExposedKongAction | WinAction = Field(
        default=...,
        discriminator="kind",
        description="The viewer's submitted claim.",
    )


class VisiblePassedWinChangedPayload(DomainModel):
    """The viewer's own passed-win restriction change; never projected to other seats."""

    passed_win: bool = Field(default=..., description="New restriction value.")


class ReactionWindowClosedPayload(DomainModel):
    """Public notice that a reaction window resolved, without candidates or responses."""

    trigger_event_sequence: int = Field(
        default=...,
        description="Viewer-local sequence of the event that opened the reaction window.",
    )


class VisibleWinDeclaredPayload(DomainModel):
    """The winner's validated win; losers' concealed hands are not part of it."""

    winning: WinningResult = Field(default=..., description="Validated winning result.")


class VisibleRoundDrawnPayload(DomainModel):
    """A round ending by wall exhaustion; no hands are revealed."""


class VisibleHandScoredPayload(DomainModel):
    """Public pattern scoring of the winning hand."""

    scoring: ScoringResult = Field(default=..., description="Pattern scores for the winning hand.")


class VisibleScoreSettledPayload(DomainModel):
    """Public point transfers."""

    settlement: SettlementResult = Field(default=..., description="Point transfers for the round.")


class VisibleRoundEndedPayload(DomainModel):
    """Public terminal round result."""

    result: RoundResult = Field(default=..., description="Terminal result of the round.")


class VisibleGameEndedPayload(DomainModel):
    """Public terminal game result."""

    result: GameResult = Field(default=..., description="Terminal result of the game.")


type VisibleEventPayload = (
    VisibleGameStartedPayload
    | VisibleRoundStartedPayload
    | VisibleTilesDealtPayload
    | VisibleFlowerRevealedPayload
    | VisibleFlowerReplacementDrawnPayload
    | VisibleTileDrawnPayload
    | VisibleTileDiscardedPayload
    | VisibleMeldCalledPayload
    | VisibleKongDeclaredPayload
    | VisibleAddedKongProposedPayload
    | VisibleReactionPassedPayload
    | VisibleReactionClaimedPayload
    | VisiblePassedWinChangedPayload
    | ReactionWindowClosedPayload
    | VisibleWinDeclaredPayload
    | VisibleRoundDrawnPayload
    | VisibleHandScoredPayload
    | VisibleScoreSettledPayload
    | VisibleRoundEndedPayload
    | VisibleGameEndedPayload
)


_PAYLOAD_TYPES: dict[VisibleEventKind, type[DomainModel]] = {
    VisibleEventKind.GAME_STARTED: VisibleGameStartedPayload,
    VisibleEventKind.ROUND_STARTED: VisibleRoundStartedPayload,
    VisibleEventKind.TILES_DEALT: VisibleTilesDealtPayload,
    VisibleEventKind.FLOWER_REVEALED: VisibleFlowerRevealedPayload,
    VisibleEventKind.FLOWER_REPLACEMENT_DRAWN: VisibleFlowerReplacementDrawnPayload,
    VisibleEventKind.TILE_DRAWN: VisibleTileDrawnPayload,
    VisibleEventKind.TILE_DISCARDED: VisibleTileDiscardedPayload,
    VisibleEventKind.CHI_CALLED: VisibleMeldCalledPayload,
    VisibleEventKind.PON_CALLED: VisibleMeldCalledPayload,
    VisibleEventKind.KONG_DECLARED: VisibleKongDeclaredPayload,
    VisibleEventKind.ADDED_KONG_PROPOSED: VisibleAddedKongProposedPayload,
    VisibleEventKind.REACTION_PASSED: VisibleReactionPassedPayload,
    VisibleEventKind.REACTION_CLAIMED: VisibleReactionClaimedPayload,
    VisibleEventKind.PASSED_WIN_CHANGED: VisiblePassedWinChangedPayload,
    VisibleEventKind.REACTION_WINDOW_CLOSED: ReactionWindowClosedPayload,
    VisibleEventKind.WIN_DECLARED: VisibleWinDeclaredPayload,
    VisibleEventKind.ROUND_DRAWN: VisibleRoundDrawnPayload,
    VisibleEventKind.HAND_SCORED: VisibleHandScoredPayload,
    VisibleEventKind.SCORE_SETTLED: VisibleScoreSettledPayload,
    VisibleEventKind.ROUND_ENDED: VisibleRoundEndedPayload,
    VisibleEventKind.GAME_ENDED: VisibleGameEndedPayload,
}


class VisibleEvent(DomainModel):
    """One allowlisted event in a viewer's contiguous local history."""

    sequence: int = Field(
        default=..., ge=0, description="Contiguous viewer-local sequence; hidden events leave no gap."
    )
    kind: VisibleEventKind = Field(default=..., description="Visible kind of this event.")
    actor: Seat | None = Field(default=None, description="Seat that performed the event, when player-scoped.")
    payload: VisibleEventPayload = Field(default=..., description="Kind-specific allowlisted payload.")

    @model_validator(mode="before")
    @classmethod
    def parse_payload_by_kind(cls, data: object) -> object:
        """Resolve structurally identical payloads (for example pass versus window close) by kind."""
        if not isinstance(data, dict) or not isinstance(data.get("payload"), dict):
            return data
        try:
            payload_type = _PAYLOAD_TYPES[VisibleEventKind(data.get("kind"))]
        except ValueError:
            return data
        return {**data, "payload": payload_type.model_validate(data["payload"])}

    @model_validator(mode="after")
    def validate_payload_kind(self) -> Self:
        expected = _PAYLOAD_TYPES[self.kind]
        if not isinstance(self.payload, expected):
            raise ValueError(f"{self.kind.value} requires {expected.__name__}, got {type(self.payload).__name__}")
        return self
