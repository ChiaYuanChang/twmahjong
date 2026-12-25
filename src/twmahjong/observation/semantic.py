"""Framework-neutral semantic observation contracts."""

from pydantic import Field

from twmahjong.core.action import SemanticAction
from twmahjong.core.meld import Meld
from twmahjong.core.model import DomainModel
from twmahjong.core.phase import Phase
from twmahjong.core.seat import Seat
from twmahjong.core.tile import TileInstance, Wind

# ConcealedMeldObservation lives beside the visible-event payload that also projects it, so that this
# module can depend on events.py without an import cycle; it is re-exported here as part of semantic-v1.
from twmahjong.observation.events import ConcealedMeldObservation, VisibleEvent

__all__ = [
    "OBSERVATION_SCHEMA_VERSION",
    "ConcealedMeldObservation",
    "Observation",
    "PublicPlayerObservation",
]

OBSERVATION_SCHEMA_VERSION = "semantic-v1"


class PublicPlayerObservation(DomainModel):
    """Information legally visible about one player."""

    seat: Seat = Field(default=..., description="Observed player's table seat.")
    melds: tuple[Meld | ConcealedMeldObservation, ...] = Field(
        default=...,
        description="Melds visible to the observer; another player's concealed kong is a code/count summary.",
    )
    concealed_tile_count: int = Field(default=..., description="Public number of concealed tiles held.")
    discard_tile_ids: tuple[int, ...] = Field(
        default=...,
        description="Physical tile IDs currently in the discard area.",
    )
    flower_tile_ids: tuple[int, ...] = Field(
        default=...,
        description="Physical flower tile IDs visible in the flower area.",
    )
    score: int = Field(default=..., description="Player score visible to the observer.")


class Observation(DomainModel):
    """Allowlisted semantic view for one player; never embeds GameState, seed, or game ID."""

    schema_version: str = Field(
        default=OBSERVATION_SCHEMA_VERSION,
        description="Version of the semantic observation schema.",
    )
    player: Seat = Field(default=..., description="Seat receiving this observation.")
    phase: Phase = Field(default=..., description="Current public game phase.")
    turn: Seat = Field(default=..., description="Seat owning the current turn or automatic operation.")
    round_index: int = Field(default=..., description="Zero-based round index.")
    dealer: Seat = Field(default=..., description="Dealer seat for the round.")
    dealer_repeat_count: int = Field(
        default=...,
        description="Number of consecutive dealer continuations before this round.",
    )
    round_wind: Wind = Field(default=..., description="Semantic wind of the round.")
    own_concealed_tiles: tuple[TileInstance, ...] = Field(
        default=...,
        description="Viewer's concealed physical tiles.",
    )
    own_passed_win: bool = Field(default=..., description="Viewer's own passed-win restriction.")
    public_players: tuple[PublicPlayerObservation, ...] = Field(
        default=...,
        description="Public observations for all players.",
    )
    legal_actions: tuple[SemanticAction, ...] = Field(
        default=...,
        description="Authoritative semantic actions currently legal for the viewer.",
    )
    visible_events: tuple[VisibleEvent, ...] = Field(
        default=...,
        description="Viewer-local allowlisted event history.",
    )
    visible_event_sequence: int = Field(
        default=...,
        description="Sequence of the last visible event, or -1 when none is visible.",
    )
