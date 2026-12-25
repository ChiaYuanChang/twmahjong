"""Framework-neutral facade owning immutable state, event log, and seeded RNG."""

from copy import copy

from twmahjong._version import __version__
from twmahjong.core.action import (
    Action,
    AddedKongAction,
    ChiAction,
    ConcealedKongAction,
    DiscardAction,
    ExposedKongAction,
    PonAction,
    SemanticAction,
    WinAction,
)
from twmahjong.core.calls import apply_call
from twmahjong.core.decision import DecisionContext
from twmahjong.core.event import Event, EventKind, GameStartedPayload
from twmahjong.core.exceptions import InvalidActionError, TerminalStateError
from twmahjong.core.hand import Hand
from twmahjong.core.kongs import apply_exposed_kong, declare_kong, finalize_added_kong
from twmahjong.core.lifecycle import discard, draw, emit, end_game, resolve_empty_window, start_round
from twmahjong.core.phase import Phase
from twmahjong.core.reactions import collect_reaction, open_reaction_window, selected_reaction
from twmahjong.core.result import GameResult, RoundResult
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState, PlayerState, RoundState
from twmahjong.core.temporary import decline_win, set_passed_win
from twmahjong.core.tile import TileInstance, Wind
from twmahjong.core.transition import Transition
from twmahjong.core.wall import WallRNG, build_wall
from twmahjong.core.wins import apply_win
from twmahjong.observation.builder import ObservationBuilder
from twmahjong.observation.projection import IncrementalProjector
from twmahjong.observation.semantic import Observation
from twmahjong.rulesets.base import Ruleset


class Game:
    """One game's state and event history, committed only after successful transitions."""

    def __init__(self, ruleset: Ruleset, seed: int | None = None) -> None:
        self.ruleset = ruleset
        self.seed = seed
        self._state: GameState | None = None
        self._events: tuple[Event, ...] = ()
        self._rng: WallRNG | None = None
        self._reset_projection()

    def __copy__(self) -> "Game":
        game = type(self).__new__(type(self))
        game.__dict__.update(self.__dict__)
        game._reset_projection()
        return game

    def _reset_projection(self) -> None:
        self._projection_events: tuple[Event, ...] | None = None
        self._projection_tiles: tuple[TileInstance, ...] | None = None
        self._projection_catalog: dict[int, TileInstance] = {}
        self._event_projectors: dict[Seat, IncrementalProjector] = {}

    @classmethod
    def create(cls, ruleset: Ruleset, seed: int | None = None) -> "Game":
        """Create an unstarted game with an explicit ruleset and seed."""
        return cls(ruleset=ruleset, seed=seed)

    @property
    def state(self) -> GameState:
        """Return immutable authoritative state after initialization."""
        if self._state is None:
            raise ValueError("game has not started")
        return self._state

    @property
    def events(self) -> tuple[Event, ...]:
        """Return the immutable privileged semantic event history."""
        return self._events

    def _initialize(self, seed: int | None) -> GameState:
        if seed is None:
            raise ValueError("an explicit integer seed is required")
        rng = WallRNG(seed)
        wall = build_wall(self.ruleset.tile_catalog, rng)
        players = tuple(PlayerState(player_id=seat.value, seat=seat, hand=Hand(), score=30_000) for seat in Seat)
        tiles = self.ruleset.tile_catalog.physical_tiles
        state = GameState(
            game_id=f"{self.ruleset.descriptor.ruleset_id}:{self.ruleset.descriptor.ruleset_version}:{seed}",
            engine_version=__version__,
            ruleset=self.ruleset.descriptor,
            seed=seed,
            tiles=tiles,
            players=players,
            round=RoundState(
                round_index=0,
                dealer=Seat.EAST,
                dealer_repeat_count=0,
                round_wind=Wind.EAST,
                turn=Seat.EAST,
                phase=Phase.GAME_START,
                wall=wall,
            ),
        )
        # Retain the catalog's tuple identity when state validation kept its tile instances.
        if type(tiles) is tuple and all(before is after for before, after in zip(tiles, state.tiles, strict=True)):
            state = state.model_copy(update={"tiles": tiles})
        started = emit(
            state,
            EventKind.GAME_STARTED,
            GameStartedPayload(
                game_id=state.game_id,
                ruleset=state.ruleset,
                seed=seed,
                players=tuple(p.player_id for p in players),
            ),
        )
        dealt = start_round(started.state, wall)
        self._state = dealt.state
        self._events = started.events + dealt.events
        self._reset_projection()
        self._rng = rng
        self.seed = seed
        return self.state

    def start(self) -> GameState:
        """Initialize once; use reset explicitly to restart."""
        if self._state is not None:
            raise ValueError("game already started; use reset")
        return self._initialize(self.seed)

    def reset(self, seed: int | None = None) -> GameState:
        """Restart with a fresh owned stream; omitted seed reuses the current seed."""
        return self._initialize(self.seed if seed is None else seed)

    def current_actor(self) -> DecisionContext:
        """Describe player, reaction, automatic, or game-terminal ownership."""
        return self.state.round.decision

    def current_player(self) -> Seat:
        """Return a player only for a sole-player decision."""
        player = self.current_actor().sole_actor
        if player is None:
            raise InvalidActionError("current window has no sole player")
        return player

    def legal_actions(self, player: Seat) -> tuple[SemanticAction, ...]:
        """Use the ruleset's authoritative generator."""
        return self.ruleset.legal_actions(self.state, player)

    def _commit(self, transition: Transition) -> Transition:
        previous = self._events
        self._state = transition.state
        self._events += transition.events
        if self._projection_events is previous:
            self._projection_events = self._events
        return transition

    def _start_next_round(self, state: GameState) -> Transition:
        """Shuffle the next wall from a copy of the owned stream, adopted only once the round starts."""
        rng = copy(self._rng)
        transition = start_round(state, build_wall(self.ruleset.tile_catalog, rng))
        self._rng = rng
        return transition

    def apply(self, action: SemanticAction) -> Transition:
        """Validate once, record any declined win, then atomically commit a response, discard or kong."""
        state = self.state
        if state.round.is_terminal:
            raise TerminalStateError("round or game has ended")
        offered = self.legal_actions(action.actor) if isinstance(action, Action) else ()
        if not isinstance(action, Action) or action not in offered:
            raise InvalidActionError("action is absent from authoritative legal actions")
        restricted = decline_win(state, action, offered)
        if state.round.phase is Phase.REACTION:
            transition = collect_reaction(restricted.state, action)
        elif isinstance(action, (ConcealedKongAction, AddedKongAction)):
            transition = declare_kong(restricted.state, action, self.ruleset)
        elif isinstance(action, DiscardAction):
            discarded = discard(restricted.state, action)
            reset = set_passed_win(discarded.state, action.actor, False)
            transition = Transition(
                state=open_reaction_window(reset.state, self.ruleset), events=discarded.events + reset.events
            )
        elif isinstance(action, WinAction):
            transition = apply_win(restricted.state, action, self.ruleset)
        else:
            raise InvalidActionError("unsupported self action")
        return self._commit(Transition(state=transition.state, events=restricted.events + transition.events))

    def advance(self) -> Transition:
        """Resolve a complete reaction window, draw or progress a completed round."""
        state = self.state
        if state.is_terminal:
            raise TerminalStateError("game has ended")
        if state.round.phase is Phase.ROUND_END:
            return self._commit(end_game(state) or self._start_next_round(state))
        if state.round.phase is Phase.REACTION:
            selected = selected_reaction(state, self.ruleset)
            if isinstance(selected, (ChiAction, PonAction)):
                return self._commit(apply_call(state, selected))
            if isinstance(selected, ExposedKongAction):
                return self._commit(apply_exposed_kong(state, selected))
            if selected is None and state.round.pending_added_kong is not None:
                return self._commit(finalize_added_kong(state))
            if isinstance(selected, WinAction):
                return self._commit(apply_win(state, selected, self.ruleset))
            state = resolve_empty_window(state)
        elif state.round.phase is not Phase.DRAW:
            raise InvalidActionError("current window is not an automatic transition")
        return self._commit(draw(state))

    def observe(self, player: Seat) -> Observation:
        """Build an allowlisted observation for one player."""
        state = self.state
        actions = self.legal_actions(player)
        events = self.events
        if self._projection_tiles is not state.tiles:
            self._projection_tiles = state.tiles
            self._projection_catalog = {tile.instance_id: tile for tile in state.tiles}
            self._event_projectors.clear()
        if self._projection_events is not events:
            self._projection_events = events
            self._event_projectors.clear()
        projector = self._event_projectors.get(player)
        if projector is None:
            projector = IncrementalProjector(tiles=self._projection_catalog, viewer=player)
            self._event_projectors[player] = projector
        projector.extend(events[projector.event_count :])
        visible_events = projector.snapshot()
        # The projector already validated each event. Reuse the immutable tuple without rescanning it.
        return ObservationBuilder.build(state, player, legal_actions=actions).model_copy(
            update={
                "visible_events": visible_events,
                "visible_event_sequence": visible_events[-1].sequence if visible_events else -1,
            }
        )

    def is_round_terminal(self) -> bool:
        """Round end and game end both close the current round."""
        return self.state.round.is_terminal

    def is_game_terminal(self) -> bool:
        """Only GAME_END closes the whole game."""
        return self.state.is_terminal

    def round_result(self) -> RoundResult:
        """Return the immutable terminal round result."""
        if not self.is_round_terminal() or self.state.round.result is None:
            raise ValueError("round has not ended")
        return self.state.round.result

    def game_result(self) -> GameResult:
        """Return a complete game's immutable result."""
        if not self.is_game_terminal() or self.state.result is None:
            raise ValueError("game has not ended")
        return self.state.result
