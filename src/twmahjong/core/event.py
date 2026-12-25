"""Versioned semantic event contracts."""

from enum import StrEnum
from typing import Self

from pydantic import Field, ValidationError, model_validator

from twmahjong.core.action import ChiAction, ExposedKongAction, PonAction, WinAction
from twmahjong.core.meld import Meld, MeldKind
from twmahjong.core.model import DomainModel
from twmahjong.core.result import (
    GameResult,
    RoundResult,
    ScoringResult,
    SettlementResult,
    WinningResult,
)
from twmahjong.core.ruleset import RulesetDescriptor
from twmahjong.core.seat import Seat


class EventKind(StrEnum):
    """Semantic event vocabulary owned by the core state machine."""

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
    WIN_DECLARED = "win_declared"
    ROUND_DRAWN = "round_drawn"
    HAND_SCORED = "hand_scored"
    SCORE_SETTLED = "score_settled"
    ROUND_ENDED = "round_ended"
    GAME_ENDED = "game_ended"


class DrawSource(StrEnum):
    """The authoritative source of a drawn physical tile."""

    LIVE_WALL = "live_wall"
    FLOWER_REPLACEMENT = "flower_replacement"
    KONG_REPLACEMENT = "kong_replacement"


class GameStartedPayload(DomainModel):
    """Deterministic inputs captured when a game starts."""

    game_id: str = Field(default=..., description="Stable identifier assigned to the game.")
    ruleset: RulesetDescriptor = Field(
        default=...,
        description="Ruleset identity used to interpret the game.",
    )
    seed: int = Field(default=..., description="Deterministic random seed for the game.")
    players: tuple[str, ...] = Field(
        default=...,
        description="Stable player identifiers in seat order.",
    )


class RoundStartedPayload(DomainModel):
    """Round metadata and authoritative initial wall order."""

    round_index: int = Field(default=..., description="Zero-based round index.")
    dealer: Seat = Field(default=..., description="Dealer seat for the round.")
    dealer_repeat_count: int = Field(
        default=...,
        description="Number of consecutive dealer continuations before this round.",
    )
    wall_tile_ids: tuple[int, ...] = Field(
        default=...,
        description="Authoritative shuffled wall order for the round.",
    )


class SeatTileAllocation(DomainModel):
    """Exact physical tiles dealt to one seat."""

    seat: Seat = Field(default=..., description="Seat receiving the allocation.")
    tile_instance_ids: tuple[int, ...] = Field(
        default=...,
        description="Physical tile IDs allocated to the seat.",
    )


class TilesDealtPayload(DomainModel):
    """Complete authoritative initial-deal allocation."""

    allocations: tuple[SeatTileAllocation, ...] = Field(
        default=...,
        description="Complete per-seat initial deal allocation.",
    )


class FlowerRevealedPayload(DomainModel):
    """One flower moved into the actor's public flower area."""

    tile_instance_id: int = Field(
        default=...,
        description="Physical flower tile instance revealed.",
    )
    source: DrawSource = Field(
        default=...,
        description="Authoritative source of the revealed tile.",
    )


class FlowerReplacementDrawnPayload(DomainModel):
    """One physical tile drawn from the wall back to replace the actor's flower."""

    replaced_flower_tile_instance_id: int = Field(
        default=...,
        description="Flower tile instance that caused the replacement draw.",
    )
    tile_instance_id: int = Field(
        default=...,
        description="Physical replacement tile instance drawn from the wall.",
    )


class TileDrawnPayload(DomainModel):
    """One physical tile drawn into the actor's concealed hand."""

    tile_instance_id: int = Field(
        default=...,
        description="Physical tile instance drawn.",
    )
    source: DrawSource = Field(default=..., description="Authoritative source of the draw.")


class TileDiscardedPayload(DomainModel):
    """One physical tile moved into the actor's public discard area."""

    tile_instance_id: int = Field(
        default=...,
        description="Physical tile instance moved to the discard area.",
    )


class ChiCalledPayload(DomainModel):
    """The exact exposed chi produced by a resolved reaction."""

    meld: Meld = Field(default=..., description="Exact exposed chi produced by the call.")

    @model_validator(mode="after")
    def validate_meld(self) -> Self:
        if self.meld.kind is not MeldKind.CHI:
            raise ValueError("chi_called requires a chi meld")
        return self


class PonCalledPayload(DomainModel):
    """The exact exposed pon produced by a resolved reaction."""

    meld: Meld = Field(default=..., description="Exact exposed pon produced by the call.")

    @model_validator(mode="after")
    def validate_meld(self) -> Self:
        if self.meld.kind is not MeldKind.PON:
            raise ValueError("pon_called requires a pon meld")
        return self


class KongDeclaredPayload(DomainModel):
    """The exact kong committed by the state machine."""

    meld: Meld = Field(default=..., description="Exact kong committed by the state machine.")

    @model_validator(mode="after")
    def validate_meld(self) -> Self:
        if self.meld.kind not in {
            MeldKind.CONCEALED_KONG,
            MeldKind.EXPOSED_KONG,
            MeldKind.ADDED_KONG,
        }:
            raise ValueError("kong_declared requires a kong meld")
        return self


class AddedKongProposedPayload(DomainModel):
    """A fourth tile the actor proposes while the original exposed pon remains unchanged."""

    meld_index: int = Field(default=..., ge=0, description="Index of the original exposed pon.")
    tile_instance_id: int = Field(default=..., description="Fourth tile held pending rob-kong resolution.")


class ReactionPassedPayload(DomainModel):
    """The actor's pass on one reaction-triggering event."""

    trigger_event_sequence: int = Field(
        default=...,
        description="Sequence of the event that opened the reaction window.",
    )


class ReactionClaimedPayload(DomainModel):
    """The actor's exact non-pass response, held privately until the window resolves."""

    trigger_event_sequence: int = Field(
        default=...,
        description="Sequence of the event that opened the reaction window.",
    )
    response: ChiAction | PonAction | ExposedKongAction | WinAction = Field(
        default=...,
        discriminator="kind",
        description="Submitted claim; arbitration may later select or displace it.",
    )


class PassedWinChangedPayload(DomainModel):
    """Exact private restriction state after declining a win or completing a discard."""

    passed_win: bool = Field(default=..., description="New restriction value; true on decline, false after discard.")


class WinDeclaredPayload(DomainModel):
    """A validated legal win before scoring and settlement."""

    winning: WinningResult = Field(
        default=...,
        description="Validated legal win before scoring and settlement.",
    )


class RoundDrawnPayload(DomainModel):
    """A round ending by wall exhaustion; the canonical ruleset has no other non-winning end."""


class HandScoredPayload(DomainModel):
    """Pure pattern scoring emitted before point transfers."""

    scoring: ScoringResult = Field(default=..., description="Pattern scores for the winning hand.")


class ScoreSettledPayload(DomainModel):
    """Atomic point transfers produced for a winning round."""

    settlement: SettlementResult = Field(
        default=...,
        description="Atomic point transfers produced for a winning round.",
    )


class RoundEndedPayload(DomainModel):
    """The immutable terminal result of one round."""

    result: RoundResult = Field(default=..., description="Immutable terminal result of the round.")


class GameEndedPayload(DomainModel):
    """The immutable terminal result of the complete game."""

    result: GameResult = Field(default=..., description="Immutable terminal result of the game.")


type EventPayload = (
    GameStartedPayload
    | RoundStartedPayload
    | TilesDealtPayload
    | FlowerRevealedPayload
    | FlowerReplacementDrawnPayload
    | TileDrawnPayload
    | TileDiscardedPayload
    | ChiCalledPayload
    | PonCalledPayload
    | KongDeclaredPayload
    | AddedKongProposedPayload
    | ReactionPassedPayload
    | ReactionClaimedPayload
    | PassedWinChangedPayload
    | WinDeclaredPayload
    | RoundDrawnPayload
    | ScoreSettledPayload
    | HandScoredPayload
    | RoundEndedPayload
    | GameEndedPayload
)


_PAYLOAD_TYPES: dict[EventKind, type[DomainModel]] = {
    EventKind.GAME_STARTED: GameStartedPayload,
    EventKind.ROUND_STARTED: RoundStartedPayload,
    EventKind.TILES_DEALT: TilesDealtPayload,
    EventKind.FLOWER_REVEALED: FlowerRevealedPayload,
    EventKind.FLOWER_REPLACEMENT_DRAWN: FlowerReplacementDrawnPayload,
    EventKind.TILE_DRAWN: TileDrawnPayload,
    EventKind.TILE_DISCARDED: TileDiscardedPayload,
    EventKind.CHI_CALLED: ChiCalledPayload,
    EventKind.PON_CALLED: PonCalledPayload,
    EventKind.KONG_DECLARED: KongDeclaredPayload,
    EventKind.ADDED_KONG_PROPOSED: AddedKongProposedPayload,
    EventKind.REACTION_PASSED: ReactionPassedPayload,
    EventKind.REACTION_CLAIMED: ReactionClaimedPayload,
    EventKind.PASSED_WIN_CHANGED: PassedWinChangedPayload,
    EventKind.WIN_DECLARED: WinDeclaredPayload,
    EventKind.ROUND_DRAWN: RoundDrawnPayload,
    EventKind.SCORE_SETTLED: ScoreSettledPayload,
    EventKind.HAND_SCORED: HandScoredPayload,
    EventKind.ROUND_ENDED: RoundEndedPayload,
    EventKind.GAME_ENDED: GameEndedPayload,
}

_ACTOR_EVENT_KINDS = frozenset(
    {
        EventKind.FLOWER_REVEALED,
        EventKind.FLOWER_REPLACEMENT_DRAWN,
        EventKind.TILE_DRAWN,
        EventKind.TILE_DISCARDED,
        EventKind.CHI_CALLED,
        EventKind.PON_CALLED,
        EventKind.KONG_DECLARED,
        EventKind.ADDED_KONG_PROPOSED,
        EventKind.REACTION_PASSED,
        EventKind.REACTION_CLAIMED,
        EventKind.PASSED_WIN_CHANGED,
        EventKind.WIN_DECLARED,
    }
)


class Event(DomainModel):
    """One ordered semantic transition record with a kind-safe payload."""

    protocol_version: str = Field(
        default=...,
        min_length=1,
        description="Version of the event protocol encoding.",
    )
    sequence: int = Field(default=..., ge=0, description="Monotonic event sequence number.")
    kind: EventKind = Field(default=..., description="Semantic kind of this event.")
    actor: Seat | None = Field(
        default=None,
        description="Seat that performed or receives a player-scoped event; absent otherwise.",
    )
    payload: EventPayload = Field(default=..., description="Kind-specific typed event payload.")

    @model_validator(mode="before")
    @classmethod
    def validate_payload_type(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data
        kind = data.get("kind")
        payload = data.get("payload")
        try:
            event_kind = kind if isinstance(kind, EventKind) else EventKind(kind)
        except (TypeError, ValueError):
            return data
        expected_payload_type = _PAYLOAD_TYPES[event_kind]
        if isinstance(payload, DomainModel) and not isinstance(payload, expected_payload_type):
            raise ValueError(
                f"{event_kind.value} requires {expected_payload_type.__name__}, got {type(payload).__name__}"
            )
        if isinstance(payload, dict):
            try:
                return {**data, "payload": expected_payload_type.model_validate(payload)}
            except ValidationError as error:
                raise ValidationError.from_exception_data(
                    error.title,
                    [{**line, "loc": ("payload", *line["loc"])} for line in error.errors()],
                ) from None
        return data

    @model_validator(mode="after")
    def validate_actor(self) -> Self:
        if self.kind in _ACTOR_EVENT_KINDS and self.actor is None:
            raise ValueError(f"{self.kind.value} requires an actor")
        if self.kind not in _ACTOR_EVENT_KINDS and self.actor is not None:
            raise ValueError(f"{self.kind.value} cannot have an actor")
        payload = self.payload
        if isinstance(payload, (ChiCalledPayload, PonCalledPayload, KongDeclaredPayload)):
            if self.actor is payload.meld.claimed_from:
                raise ValueError("meld actor cannot be the claimed tile source")
        if isinstance(payload, WinDeclaredPayload) and self.actor is not payload.winning.winner:
            raise ValueError("win actor must be the winner")
        if isinstance(payload, ReactionClaimedPayload) and self.actor is not payload.response.actor:
            raise ValueError("reaction claim actor must be the responding seat")
        return self
