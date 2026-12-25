"""OpenSpiel Game, State, and Observer for the canonical Taiwanese 16-tile ruleset."""

from copy import copy

import numpy as np
import pyspiel

from twmahjong import TW16MM2025, Game
from twmahjong.adapters._encoding import (
    NUM_ACTIONS,
    OBSERVATION_FLAT_SIZE,
    action_description,
    decode_action,
    encode_action,
    encode_observation_flat,
)
from twmahjong.core.decision import DecisionKind
from twmahjong.core.seat import Seat

_SEATS = tuple(Seat)
_SEAT_INDEX = {seat: player for player, seat in enumerate(_SEATS)}
_GAME_TYPE = pyspiel.GameType(
    short_name="python_twmahjong",
    long_name="Taiwanese 16-Tile Mahjong",
    dynamics=pyspiel.GameType.Dynamics.SEQUENTIAL,
    chance_mode=pyspiel.GameType.ChanceMode.EXPLICIT_STOCHASTIC,
    information=pyspiel.GameType.Information.IMPERFECT_INFORMATION,
    utility=pyspiel.GameType.Utility.ZERO_SUM,
    reward_model=pyspiel.GameType.RewardModel.TERMINAL,
    max_num_players=4,
    min_num_players=4,
    provides_information_state_string=True,
    provides_information_state_tensor=True,
    provides_observation_string=True,
    provides_observation_tensor=True,
    parameter_specification={"seed": -1, "num_seeds": 16},
)


class TWMahjongOpenSpielGame(pyspiel.Game):
    """Configure the root distribution over deterministic core games."""

    def __init__(self, params: dict[str, int] | None = None) -> None:
        parameters = {"seed": -1, "num_seeds": 16, **(params or {})}
        self._seed = parameters["seed"]
        self._num_seeds = parameters["num_seeds"]
        if type(self._seed) is not int or self._seed < -1:
            raise ValueError("seed must be -1 or a non-negative integer")
        if type(self._num_seeds) is not int or (self._seed == -1 and self._num_seeds < 1):
            raise ValueError("num_seeds must be an integer and positive when seed is -1")
        game_info = pyspiel.GameInfo(
            num_distinct_actions=NUM_ACTIONS,
            max_chance_outcomes=max(1, self._num_seeds),
            num_players=4,
            min_utility=-120000.0,
            max_utility=120000.0,
            utility_sum=0.0,
            max_game_length=10000,
        )
        super().__init__(_GAME_TYPE, game_info, parameters)

    def new_initial_state(self) -> "TWMahjongOpenSpielState":
        return TWMahjongOpenSpielState(self)

    def make_py_observer(
        self, iig_obs_type: pyspiel.IIGObservationType | None = None, params: dict[str, object] | None = None
    ) -> "TWMahjongOpenSpielObserver":
        return TWMahjongOpenSpielObserver(iig_obs_type, params)


class _CoreGameBranch:
    """Give OpenSpiel's deep copy an independent facade over immutable core snapshots."""

    def __init__(self, game: Game | None = None) -> None:
        self.game = game

    def __deepcopy__(self, memo: dict[int, object]) -> "_CoreGameBranch":
        game = copy(self.game)  # The core copy resets projection caches.
        if game is not None:
            game._rng = copy(game._rng)
        return _CoreGameBranch(game)


class TWMahjongOpenSpielState(pyspiel.State):
    """Expose each core decision as a sequential OpenSpiel node."""

    def __init__(self, game: TWMahjongOpenSpielGame) -> None:
        super().__init__(game)
        self._branch = _CoreGameBranch()

    @property
    def game(self) -> Game | None:
        """The core game owned by this branch, available after the root deal."""
        return self._branch.game

    def current_player(self) -> int:
        if self.game is None:
            return pyspiel.PlayerId.CHANCE
        if self.is_terminal():
            return pyspiel.PlayerId.TERMINAL
        return _SEAT_INDEX[self.game.current_actor().eligible_actors[0]]

    def chance_outcomes(self) -> list[tuple[int, float]]:
        if self.game is not None:
            return []
        config = self.get_game()
        if config._seed >= 0:
            return [(config._seed, 1.0)]
        probability = 1.0 / config._num_seeds
        return [(seed, probability) for seed in range(config._num_seeds)]

    def _legal_actions(self, player: int) -> list[int]:
        if self.game is None:
            return []
        return sorted(encode_action(action) for action in self.game.observe(_SEATS[player]).legal_actions)

    def _apply_action(self, action: int) -> None:
        game = self.game
        if game is None:
            config = self.get_game()
            valid_seed = action == config._seed if config._seed >= 0 else 0 <= action < config._num_seeds
            if not valid_seed:
                raise ValueError(f"Seed is not a legal chance outcome: {action}")
            game = Game.create(TW16MM2025(), seed=action)
            game.start()
        else:
            decision = game.current_actor()
            if decision.kind is DecisionKind.TERMINAL:
                raise ValueError("Game has ended")
            observation = game.observe(decision.eligible_actors[0])
            game.apply(decode_action(action, observation.legal_actions))

        while game.current_actor().kind is DecisionKind.AUTOMATIC:
            game.advance()
        self._branch.game = game

    def _action_to_string(self, player: int, action: int) -> str:
        if player == pyspiel.PlayerId.CHANCE:
            return f"Deal {action}"
        return action_description(action)

    def is_terminal(self) -> bool:
        return self.game is not None and self.game.is_game_terminal()

    def returns(self) -> list[float]:
        if self.game is None:
            return [0.0] * len(_SEATS)
        return [float(player.score - 30_000) for player in self.game.state.players]

    def __str__(self) -> str:
        if self.game is None:
            return "Pre-deal"
        return f"Round {self.game.state.round.round_index}, {self.game.state.round.phase}"


class TWMahjongOpenSpielObserver:
    """Encode only the semantic observation for the viewing seat."""

    def __init__(
        self, iig_obs_type: pyspiel.IIGObservationType | None = None, params: dict[str, object] | None = None
    ) -> None:
        if params:
            raise ValueError("Observation parameters are unsupported")
        if iig_obs_type is not None and (
            not iig_obs_type.public_info or iig_obs_type.private_info != pyspiel.PrivateInfoType.SINGLE_PLAYER
        ):
            raise ValueError("Observations require public information and the viewing player's private information")

        self._perfect_recall = iig_obs_type is not None and iig_obs_type.perfect_recall
        self.tensor = np.zeros(OBSERVATION_FLAT_SIZE + self._perfect_recall, dtype=np.float32)
        self.dict = {"observation": self.tensor[:OBSERVATION_FLAT_SIZE]}
        if self._perfect_recall:
            self.dict["visible_event_sequence"] = self.tensor[OBSERVATION_FLAT_SIZE:]

    def set_from(self, state: TWMahjongOpenSpielState, player: int) -> None:
        if state.game is None:
            self.tensor.fill(0)
            return
        observation = state.game.observe(_SEATS[player])
        self.dict["observation"][:] = encode_observation_flat(observation, include_action_mask=False)
        if self._perfect_recall:
            self.dict["visible_event_sequence"][0] = observation.visible_event_sequence

    def string_from(self, state: TWMahjongOpenSpielState, player: int) -> str:
        if state.game is None:
            return "Pre-deal"
        observation = state.game.observe(_SEATS[player])
        if self._perfect_recall:
            return observation.model_dump_json(exclude_none=True)
        return observation.model_dump_json(exclude={"visible_events", "visible_event_sequence"}, exclude_none=True)


def load_game(seed: int = -1, num_seeds: int = 16) -> TWMahjongOpenSpielGame:
    """Load the registered Mahjong game with the given root chance parameters."""
    return pyspiel.load_game(_GAME_TYPE.short_name, {"seed": seed, "num_seeds": num_seeds})


pyspiel.register_game(_GAME_TYPE, TWMahjongOpenSpielGame)
