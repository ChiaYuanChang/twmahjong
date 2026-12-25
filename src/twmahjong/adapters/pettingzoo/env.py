"""PettingZoo AEC interface to the canonical Taiwanese 16-tile game."""

import numpy as np
from gymnasium import spaces
from pettingzoo import AECEnv

from twmahjong.adapters._encoding import NUM_ACTIONS, decode_action, encode_observation
from twmahjong.arena import DecisionResponse, MatchRunner, MatchSession
from twmahjong.core.decision import DecisionKind
from twmahjong.core.game import Game
from twmahjong.core.seat import Seat
from twmahjong.rulesets.tw16_mm_2025.ruleset import TW16MM2025

type _AECObservation = dict[str, dict[str, np.ndarray] | np.ndarray]
type _AECAction = int | np.integer | None


def _observation_space() -> spaces.Dict:
    action_mask = spaces.MultiBinary(NUM_ACTIONS)
    return spaces.Dict(
        {
            "observation": spaces.Dict(
                {
                    "own_concealed_counts": spaces.Box(0, 4, (34,), dtype=np.int32),
                    "own_concealed_mask": spaces.MultiBinary(136),
                    "public_melds": spaces.Box(0, 5, (4, 5, 34), dtype=np.int8),
                    "discards": spaces.Box(0, 4, (4, 34), dtype=np.int32),
                    "flowers": spaces.MultiBinary((4, 8)),
                    "concealed_counts": spaces.Box(0, 17, (4,), dtype=np.int32),
                    "scores": spaces.Box(-np.inf, np.inf, (4,), dtype=np.float32),
                    "round_meta": spaces.Box(0, np.iinfo(np.int32).max, (16,), dtype=np.int32),
                    "action_mask": action_mask,
                }
            ),
            "action_mask": action_mask,
        }
    )


class TWMahjongAECEnv(AECEnv[str, _AECObservation, _AECAction]):
    """Map PettingZoo turns to the core game's ordered decision windows."""

    metadata = {"name": "twmahjong_v0", "is_parallelizable": False}

    def __init__(self) -> None:
        super().__init__()
        self.possible_agents = [seat.value for seat in Seat]
        self.action_spaces = {agent: spaces.Discrete(NUM_ACTIONS) for agent in self.possible_agents}
        self.observation_spaces = {agent: _observation_space() for agent in self.possible_agents}

    def action_space(self, agent: str) -> spaces.Discrete:
        return self.action_spaces[agent]

    def observation_space(self, agent: str) -> spaces.Dict:
        return self.observation_spaces[agent]

    def reset(self, seed: int | None = None, options: dict[str, object] | None = None) -> None:
        """Start a fresh core game, using seed zero by default."""
        game = Game.create(TW16MM2025(), seed=0 if seed is None else seed)
        game.start()
        self._game = game
        self._runner = MatchRunner(MatchSession(game), dict.fromkeys(Seat))
        self._runner.run()
        decision = self._game.current_actor()

        self.agents = self.possible_agents.copy()
        self.rewards = dict.fromkeys(self.agents, 0)
        self._cumulative_rewards = dict.fromkeys(self.agents, 0)
        self.terminations = dict.fromkeys(self.agents, decision.kind is DecisionKind.TERMINAL)
        self.truncations = dict.fromkeys(self.agents, False)
        self.infos = {agent: {} for agent in self.agents}
        self._skip_agent_selection = None
        self.agent_selection = decision.eligible_actors[0].value if decision.eligible_actors else Seat.EAST.value

    def observe(self, agent: str) -> _AECObservation:
        encoded = encode_observation(self._game.observe(Seat(agent)), include_action_mask=True)
        # PettingZoo's masked action sampling looks for the mask at the top level.
        return {"observation": encoded, "action_mask": encoded["action_mask"]}

    def step(self, action: _AECAction) -> None:
        agent = self.agent_selection
        if self.terminations[agent] or self.truncations[agent]:
            self._was_dead_step(action)
            return
        if action is None:
            raise ValueError("a live agent requires an action ID")

        seat = Seat(agent)
        request = self._runner.session.request(seat)
        before = request.observation
        semantic_action = decode_action(int(action), before.legal_actions)
        self._runner.session.submit(DecisionResponse(decision_id=request.decision_id, action=semantic_action))
        self._runner.run()
        decision = self._game.current_actor()
        after = self._game.observe(seat)

        self._cumulative_rewards[agent] = 0
        self.rewards = {
            current.seat.value: current.score - previous.score
            for previous, current in zip(before.public_players, after.public_players, strict=True)
        }
        self._accumulate_rewards()
        if decision.kind is DecisionKind.TERMINAL:
            self.terminations = dict.fromkeys(self.agents, True)
            self._deads_step_first()
        else:
            self.agent_selection = decision.eligible_actors[0].value


def raw_env() -> TWMahjongAECEnv:
    """Create an unstarted Mahjong AEC environment."""
    return TWMahjongAECEnv()


def env() -> TWMahjongAECEnv:
    """Create a Mahjong AEC environment for PettingZoo callers."""
    return raw_env()
