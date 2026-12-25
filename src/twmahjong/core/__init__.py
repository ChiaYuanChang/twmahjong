"""Framework-neutral domain contracts and game facade."""

from twmahjong.core.action import (
    Action,
    ActionKind,
    AddedKongAction,
    ChiAction,
    ConcealedKongAction,
    DiscardAction,
    ExposedKongAction,
    PassAction,
    PonAction,
    SemanticAction,
    WinAction,
)
from twmahjong.core.decision import DecisionContext, DecisionKind
from twmahjong.core.event import DrawSource, Event, EventKind, EventPayload
from twmahjong.core.game import Game
from twmahjong.core.hand import Hand
from twmahjong.core.meld import Meld, MeldKind
from twmahjong.core.phase import Phase
from twmahjong.core.result import (
    GameEndReason,
    GameResult,
    PatternResult,
    RoundEndReason,
    RoundResult,
    ScoringResult,
    SettlementResult,
    SettlementTransfer,
    WinningDecomposition,
    WinningGroup,
    WinningGroupKind,
    WinningResult,
    WinSource,
)
from twmahjong.core.ruleset import RulesetDescriptor
from twmahjong.core.seat import Seat
from twmahjong.core.state import (
    GameState,
    LastDraw,
    PendingAddedKong,
    PendingDiscard,
    PlayerRuleState,
    PlayerState,
    ReactionWindow,
    RoundState,
    WallState,
)
from twmahjong.core.tile import Tile, TileCatalog, TileFamily, TileInstance, Wind
from twmahjong.core.transition import Transition

__all__ = [
    "Action",
    "ActionKind",
    "AddedKongAction",
    "ChiAction",
    "ConcealedKongAction",
    "DecisionContext",
    "DecisionKind",
    "DiscardAction",
    "DrawSource",
    "Event",
    "EventKind",
    "EventPayload",
    "ExposedKongAction",
    "Game",
    "GameEndReason",
    "GameResult",
    "GameState",
    "Hand",
    "LastDraw",
    "Meld",
    "MeldKind",
    "PassAction",
    "PatternResult",
    "PendingAddedKong",
    "PendingDiscard",
    "Phase",
    "PlayerRuleState",
    "PlayerState",
    "PonAction",
    "ReactionWindow",
    "RoundEndReason",
    "RoundResult",
    "RoundState",
    "RulesetDescriptor",
    "ScoringResult",
    "Seat",
    "SemanticAction",
    "SettlementResult",
    "SettlementTransfer",
    "Tile",
    "TileCatalog",
    "TileFamily",
    "TileInstance",
    "Transition",
    "WallState",
    "WinAction",
    "WinSource",
    "Wind",
    "WinningDecomposition",
    "WinningGroup",
    "WinningGroupKind",
    "WinningResult",
]
