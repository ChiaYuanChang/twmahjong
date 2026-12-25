"""Play one seat of a Mahjong game through Gymnasium."""

from collections.abc import Callable, Mapping
from typing import Literal

import gymnasium
import numpy as np
from gymnasium import spaces

from twmahjong.adapters._encoding import NUM_ACTIONS, build_action_mask, decode_action, encode_observation
from twmahjong.agents.base import Agent
from twmahjong.agents.clients import LLMClient
from twmahjong.agents.reference import reference_agents_for_seed
from twmahjong.agents.registry import HumanSeatConfig, PlayerSpec, PolicyFactories, build_players
from twmahjong.arena import DecisionResponse, MatchRunner, MatchSession
from twmahjong.arena.runner import Recorder
from twmahjong.core.game import Game
from twmahjong.core.phase import Phase
from twmahjong.core.seat import Seat
from twmahjong.observation.semantic import Observation
from twmahjong.rulesets import TW16MM2025
from twmahjong.rulesets.base import Ruleset

type _ObservationDict = dict[str, np.ndarray]
type _Agents = tuple[Agent, Agent, Agent, Agent]

_SEATS = tuple(Seat)


class TWMahjongGymEnv(gymnasium.Env[_ObservationDict, int]):
    """Control one seat while agents in table order act for the other seats.

    Rewards are changes in that seat's public score, optionally divided by 1,000.
    The first step includes any score changes during reset. The transition limit
    counts all applied actions and automatic advances after the initial deal.

    For training, pass opponents keyed by the three remaining seats. Each reset
    constructs fresh agents. Unseeded episodes then advance Gym's seed stream
    and info omits the wall seed. The optional recorder is privileged and must
    never be exposed to the learner. Legacy opponent_factory keeps seed zero
    on unseeded resets and includes the seed in trainer metadata.
    """

    def __init__(
        self,
        ruleset: Ruleset | None = None,
        controlled_seat: Seat = Seat.EAST,
        opponent_factory: Callable[[int], _Agents] = reference_agents_for_seed,
        reward_mode: Literal["score_delta", "normalized_score_delta"] = "score_delta",
        max_transitions: int = 10_000,
        *,
        opponents: Mapping[Seat, PlayerSpec] | None = None,
        opponent_recorder: Recorder | None = None,
        policy_factories: PolicyFactories | None = None,
        llm_clients: dict[tuple[str, str], LLMClient] | None = None,
    ) -> None:
        super().__init__()
        if reward_mode not in ("score_delta", "normalized_score_delta"):
            raise ValueError(f"Unknown reward mode: {reward_mode}")
        if max_transitions < 0:
            raise ValueError("max_transitions must be nonnegative")

        self.controlled_seat = controlled_seat
        self._ruleset = TW16MM2025() if ruleset is None else ruleset
        self._opponent_factory = opponent_factory
        self._reward_mode = reward_mode
        self._max_transitions = max_transitions
        self._game: Game | None = None
        if opponents is not None:
            if opponent_factory is not reference_agents_for_seed:
                raise ValueError("Choose opponents or opponent_factory, not both")
            if set(opponents) != set(Seat) - {controlled_seat} or any(
                isinstance(spec, HumanSeatConfig) for spec in opponents.values()
            ):
                raise ValueError("Provide exactly the three non-human opponents outside the controlled seat")
        self._opponent_recorder = opponent_recorder
        self._policies = policy_factories
        self._specs = dict(opponents) if opponents is not None else None
        self._clients = {} if llm_clients is None else llm_clients
        self._runner: MatchRunner
        self._previous_score = 0

        score_bound = np.finfo(np.float32).max
        int_bound = np.iinfo(np.int32).max
        self.action_space = spaces.Discrete(NUM_ACTIONS)
        self.observation_space = spaces.Dict(
            {
                "own_concealed_counts": spaces.Box(0, 4, (34,), dtype=np.int32),
                "own_concealed_mask": spaces.Box(0, 1, (136,), dtype=np.int8),
                "public_melds": spaces.Box(0, 5, (4, 5, 34), dtype=np.int8),
                "discards": spaces.Box(0, 4, (4, 34), dtype=np.int32),
                "flowers": spaces.Box(0, 1, (4, 8), dtype=np.int8),
                "concealed_counts": spaces.Box(0, 17, (4,), dtype=np.int32),
                "scores": spaces.Box(-score_bound, score_bound, (4,), dtype=np.float32),
                "round_meta": spaces.Box(
                    0, np.array([1] * 12 + [len(Phase) - 1, int_bound, int_bound, 1], dtype=np.int32), dtype=np.int32
                ),
                "action_mask": spaces.Box(0, 1, (NUM_ACTIONS,), dtype=np.int8),
            }
        )

    def reset(
        self, *, seed: int | None = None, options: dict[str, object] | None = None
    ) -> tuple[_ObservationDict, dict[str, object]]:
        """Start a fresh game and advance to the first controlled decision or episode boundary."""
        super().reset(seed=seed)
        self._game = None
        # Legacy factory mode keeps its reset-to-zero and privileged info contract.
        game_seed = seed if seed is not None else (0 if self._specs is None else int(self.np_random.integers(2**62)))
        game = Game.create(self._ruleset, seed=game_seed)
        game.start()
        players: dict[Seat, Agent | None]
        if self._specs is None:
            players = dict(zip(_SEATS, self._opponent_factory(game_seed), strict=True))
        else:
            players = build_players(
                self._specs,
                seed=game_seed,
                tile_catalog=self._ruleset.tile_catalog,
                llm_clients=self._clients,
                policy_factories=self._policies,
            )
        players[self.controlled_seat] = None
        if any(agent is None for seat, agent in players.items() if seat != self.controlled_seat):
            raise ValueError("Every opponent must provide an agent")
        self._runner = MatchRunner(MatchSession(game), players, recorder=self._opponent_recorder)
        self._previous_score = self._score(game.observe(self.controlled_seat))
        self._runner.run(max_transitions=self._max_transitions)
        observation, info = self._encode(game, game.observe(self.controlled_seat))
        self._game = game
        return observation, info

    def step(self, action: int) -> tuple[_ObservationDict, int | float, bool, bool, dict[str, object]]:
        """Apply a legal action and run other seats until control returns or the episode ends."""
        game = self._game
        if (
            game is None
            or self._runner.session.transitions >= self._max_transitions
            or game.current_actor().eligible_actors[:1] != (self.controlled_seat,)
        ):
            raise RuntimeError("reset() must start an active episode before step()")

        request = self._runner.session.request(self.controlled_seat)
        semantic_action = decode_action(int(action), request.observation.legal_actions, game.ruleset.tile_catalog)
        self._runner.session.submit(DecisionResponse(decision_id=request.decision_id, action=semantic_action))
        self._runner.run(max_transitions=self._max_transitions)

        current = game.observe(self.controlled_seat)
        score = self._score(current)
        delta = score - self._previous_score
        self._previous_score = score
        reward = delta / 1_000.0 if self._reward_mode == "normalized_score_delta" else delta
        terminated = game.is_game_terminal()
        truncated = not terminated and self._runner.session.transitions >= self._max_transitions
        observation, info = self._encode(game, current)
        return observation, reward, terminated, truncated, info

    def action_masks(self) -> np.ndarray:
        """Return the controlled seat's current legal-action mask."""
        game = self._game
        if game is None:
            raise RuntimeError("reset() must start a game before action_masks()")
        return build_action_mask(game.observe(self.controlled_seat), game.ruleset.tile_catalog)

    def _score(self, observation: Observation) -> int:
        return observation.public_players[_SEATS.index(self.controlled_seat)].score

    def _encode(self, game: Game, observation: Observation) -> tuple[_ObservationDict, dict[str, object]]:
        encoded = encode_observation(observation, include_action_mask=True, catalog=game.ruleset.tile_catalog)
        return encoded, {
            "action_mask": encoded["action_mask"],
            **({"seed": game.seed} if self._specs is None else {}),
            "round_index": observation.round_index,
            "controlled_seat": self.controlled_seat,
        }
