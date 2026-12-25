"""Authoritative full-state contracts."""

from typing import Self

from pydantic import Field, model_validator

from twmahjong.core.action import SemanticAction
from twmahjong.core.decision import DecisionContext
from twmahjong.core.event import DrawSource
from twmahjong.core.hand import Hand
from twmahjong.core.model import DomainModel
from twmahjong.core.phase import Phase
from twmahjong.core.result import GameResult, RoundResult
from twmahjong.core.ruleset import RulesetDescriptor
from twmahjong.core.seat import Seat
from twmahjong.core.tile import TileInstance, Wind

_SEAT_INDEX = {seat: index for index, seat in enumerate(Seat)}


class PlayerRuleState(DomainModel):
    """Canonical temporary restrictions for one player."""

    passed_win: bool = Field(
        default=False,
        description="Whether all wins remain blocked until this player completes their next accepted discard.",
    )


class PlayerState(DomainModel):
    """Complete private and public state for one player."""

    player_id: str = Field(default=..., description="Stable player identifier.")
    seat: Seat = Field(default=..., description="Seat occupied by the player.")
    hand: Hand = Field(default=..., description="Private and exposed tile locations.")
    discards: tuple[int, ...] = Field(
        default=(),
        description="Physical tile IDs in the player's discard area.",
    )
    score: int = Field(default=0, description="Current player score.")
    rule_state: PlayerRuleState = Field(
        default_factory=PlayerRuleState,
        description="Temporary ruleset restrictions for the player.",
    )


class WallState(DomainModel):
    """Remaining wall order; normal draws use the front and replacements the back."""

    remaining_tile_ids: tuple[int, ...] = Field(
        default=(),
        description="Physical tile IDs remaining in authoritative wall order.",
    )

    @property
    def live_front_tile_id(self) -> int | None:
        """Return the next normal draw without consuming it."""
        return self.remaining_tile_ids[0] if self.remaining_tile_ids else None

    @property
    def replacement_back_tile_id(self) -> int | None:
        """Return the next replacement draw without consuming it."""
        return self.remaining_tile_ids[-1] if self.remaining_tile_ids else None


class LastDraw(DomainModel):
    """Metadata for the most recent accepted draw used by later rules."""

    player: Seat = Field(default=..., description="Seat that drew the tile.")
    tile_instance_id: int = Field(default=..., description="Physical tile instance drawn.")
    source: DrawSource = Field(default=..., description="Authoritative source of the draw.")


class PendingDiscard(DomainModel):
    """The public discard currently awaiting reaction resolution."""

    player: Seat = Field(default=..., description="Seat that made the pending discard.")
    tile_instance_id: int = Field(default=..., description="Physical tile instance discarded.")
    event_sequence: int = Field(
        default=...,
        description="Sequence of the discard event opening the reaction window.",
    )


class PendingAddedKong(DomainModel):
    """A proposed fourth tile retained in the concealed hand until rob-kong resolution."""

    player: Seat = Field(default=..., description="Seat proposing the added kong.")
    meld_index: int = Field(default=..., ge=0, description="Index of the exposed pon being upgraded.")
    tile_instance_id: int = Field(default=..., description="Physical fourth tile proposed.")
    event_sequence: int = Field(
        default=...,
        description="Sequence of the added-kong event opening the reaction window.",
    )


class ReactionWindow(DomainModel):
    """Deterministic reaction collection state for one triggering event."""

    trigger_event_sequence: int = Field(
        default=...,
        description="Sequence of the event that opened the reaction window.",
    )
    eligible_actors: tuple[Seat, ...] = Field(
        default=...,
        description="Candidate seats eligible to submit one response each; empty means automatic resolution.",
    )
    responses: tuple[SemanticAction, ...] = Field(
        default=(),
        description="Responses collected so far; each action's actor is the responding seat.",
    )

    @property
    def pending_actors(self) -> tuple[Seat, ...]:
        """Seats still owing a response, in fixed seat order."""
        responded = {action.actor for action in self.responses}
        return tuple(seat for seat in Seat if seat in self.eligible_actors and seat not in responded)

    @property
    def complete(self) -> bool:
        """Unavailable seats need no response; eligible seats must explicitly respond."""
        return not self.pending_actors

    @model_validator(mode="after")
    def validate_responses(self) -> Self:
        if len(set(self.eligible_actors)) != len(self.eligible_actors):
            raise ValueError("reaction-window eligible actors must be unique")
        response_players = tuple(response.actor for response in self.responses)
        if len(set(response_players)) != len(response_players):
            raise ValueError("each eligible player may respond at most once")
        if not set(response_players).issubset(self.eligible_actors):
            raise ValueError("reaction responses must come from eligible actors")
        return self


class RoundState(DomainModel):
    """Complete state for the active round; decision and terminal flag derive from it.

    Cross-field consistency (phase-scoped window/trigger, turn ownership, terminal result) is a
    VALID-001 invariant, not a model validator, because ``model_copy(update=...)`` skips validators.
    """

    round_index: int = Field(default=..., description="Zero-based round index.")
    dealer: Seat = Field(default=..., description="Dealer seat for the round.")
    dealer_repeat_count: int = Field(
        default=...,
        description="Number of consecutive dealer continuations before this round.",
    )
    round_wind: Wind = Field(default=..., description="Semantic wind of the round.")
    turn: Seat = Field(default=..., description="Seat owning the current turn or automatic draw/replacement operation.")
    phase: Phase = Field(default=..., description="Authoritative phase of the round.")
    wall: WallState = Field(default=..., description="Remaining authoritative wall state.")
    last_draw: LastDraw | None = Field(
        default=None,
        description="Most recent accepted draw, when one exists.",
    )
    initial_dealer_tile_instance_id: int | None = Field(
        default=None,
        ge=0,
        description="Dealer's extra dealt tile, following its flower-replacement chain; cleared on first discard/draw.",
    )
    pending_discard: PendingDiscard | None = Field(
        default=None,
        description="Pending discard that may receive reactions.",
    )
    pending_added_kong: PendingAddedKong | None = Field(
        default=None,
        description="Pending added kong that may be robbed.",
    )
    reaction_window: ReactionWindow | None = Field(
        default=None,
        description="Reaction collection state, when the phase is reaction.",
    )
    result: RoundResult | None = Field(
        default=None,
        description="Terminal round result, when the phase has ended.",
    )

    @property
    def decision(self) -> DecisionContext:
        """Return the decision window implied by the phase, turn owner, and reaction window."""
        if self.phase is Phase.SELF_ACTION:
            return DecisionContext.player(self.turn)
        if self.phase is Phase.REACTION:
            if self.reaction_window is None:
                raise ValueError("reaction phase has no reaction window")
            if self.reaction_window.complete:
                return DecisionContext.automatic()
            return DecisionContext.reaction(self.reaction_window.pending_actors)
        if self.phase is Phase.GAME_END:
            return DecisionContext.terminal()
        return DecisionContext.automatic()

    @property
    def is_terminal(self) -> bool:
        """Return whether this round has ended."""
        return self.phase in {Phase.ROUND_END, Phase.GAME_END}


class GameState(DomainModel):
    """Authoritative state; never return this object as a player observation."""

    game_id: str = Field(default=..., description="Stable identifier assigned to the game.")
    engine_version: str = Field(default=..., description="Engine contract version.")
    ruleset: RulesetDescriptor = Field(
        default=...,
        description="Ruleset identity used to interpret the state.",
    )
    seed: int = Field(default=..., description="Deterministic random seed for the game.")
    tiles: tuple[TileInstance, ...] = Field(
        default=...,
        description="Complete physical tile catalog owned by the game state.",
    )
    players: tuple[PlayerState, ...] = Field(
        default=...,
        description="Authoritative state for every player.",
    )
    round: RoundState = Field(default=..., description="Authoritative active-round state.")
    next_event_sequence: int = Field(
        default=0,
        ge=0,
        description="Sequence assigned to the next emitted event; Game owns the event log.",
    )
    result: GameResult | None = Field(
        default=None,
        description="Terminal game result, when the game has ended.",
    )

    @property
    def is_terminal(self) -> bool:
        """Return whether the complete game has ended."""
        return self.round.phase is Phase.GAME_END

    def player(self, seat: Seat) -> PlayerState:
        """Return the player occupying one seat."""
        if isinstance(seat, Seat):
            index = _SEAT_INDEX[seat]
            if index < len(self.players) and self.players[index].seat is seat:
                return self.players[index]
        return next(player for player in self.players if player.seat is seat)

    def tile(self, instance_id: int) -> TileInstance:
        """Return one physical tile instance by ID."""
        if isinstance(instance_id, int) and 0 <= instance_id < len(self.tiles):
            tile = self.tiles[instance_id]
            if tile.instance_id == instance_id:
                return tile
        return next(tile for tile in self.tiles if tile.instance_id == instance_id)
