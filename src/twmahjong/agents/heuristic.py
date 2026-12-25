"""Deterministic, observation-only Taiwanese Mahjong strategy."""

from collections.abc import Mapping
from enum import StrEnum
from typing import Literal

from twmahjong.agents.goal import AgentGoal, EffectivePosture, GoalMode, resolve_agent_goal
from twmahjong.agents.public_view import PublicView, build_public_view, build_tile_lookup
from twmahjong.agents.reference import ReferenceStreamRNG, canonical_action_sort_key
from twmahjong.algorithms.hand import (
    DRAGONS,
    StartingHandEvaluation,
    big_hand_keep_bonus,
    evaluate_starting_hand,
    is_dragon_code as is_dragon_code,
    is_honor_code,
    is_suited_code,
    is_terminal_code,
    structure_score,
)
from twmahjong.arena import DecisionDiagnostics
from twmahjong.core.action import (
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
from twmahjong.core.model import DomainModel
from twmahjong.core.tile import TileCatalog
from twmahjong.observation.semantic import Observation


class PersonalityKind(StrEnum):
    AGGRESSIVE = "aggressive"
    BALANCED = "balanced"
    BIG_HAND = "big_hand"
    SPEED = "speed"


class PersonalityProfile(DomainModel):
    name: str
    claim_threshold: float
    ting_eagerness: float
    honor_keep_bonus: float
    terminal_keep_bonus: float


PERSONALITY_PROFILES = {
    PersonalityKind.AGGRESSIVE: PersonalityProfile(
        name="衝鋒型", claim_threshold=0.0, ting_eagerness=1.5, honor_keep_bonus=0.3, terminal_keep_bonus=0.2
    ),
    PersonalityKind.BALANCED: PersonalityProfile(
        name="穩健型", claim_threshold=2.0, ting_eagerness=1.0, honor_keep_bonus=1.2, terminal_keep_bonus=0.8
    ),
    PersonalityKind.BIG_HAND: PersonalityProfile(
        name="大牌型", claim_threshold=3.0, ting_eagerness=0.5, honor_keep_bonus=3.0, terminal_keep_bonus=0.5
    ),
    PersonalityKind.SPEED: PersonalityProfile(
        name="速胡型", claim_threshold=0.5, ting_eagerness=2.5, honor_keep_bonus=0.0, terminal_keep_bonus=0.0
    ),
}


def danger_score(tile_code: str, view: PublicView) -> float:
    seen = view.public_visible_counts.get(tile_code, 0)
    danger = max(0, 3 - seen) * 1.5
    if is_honor_code(tile_code) and seen == 0 and view.estimated_wall_remaining < 40:
        danger += 2.0
    return danger


type _Claim = ChiAction | PonAction | ExposedKongAction | ConcealedKongAction | AddedKongAction


def _claim_improvement(
    action: _Claim,
    hand: Mapping[int, str],
    strategy: StartingHandEvaluation,
    score_before: float,
    meld_count: int,
) -> float | None:
    """Remove only the exact physical copies contributed by the claimant."""
    if isinstance(action, AddedKongAction):
        consumed = (action.tile_instance_id,)
    elif isinstance(action, ConcealedKongAction):
        consumed = action.tile_instance_ids
    else:
        consumed = action.hand_tile_instance_ids

    if strategy.target == "碰碰胡" and isinstance(action, ChiAction):
        return None
    # All tiles in a legal claim share a suit or are identical honors.
    code = hand[consumed[0]]
    if strategy.target in ("清一色", "混一色"):
        if is_suited_code(code) and code[0] != strategy.target_suit:
            return None
        if strategy.target == "清一色" and is_honor_code(code):
            return None

    remaining = [code for tile_id, code in hand.items() if tile_id not in consumed]
    meld_bonus = 2.0 if isinstance(action, (ExposedKongAction, ConcealedKongAction, AddedKongAction)) else 0.0
    return structure_score(remaining) + meld_bonus - score_before + (meld_count + 1) * 0.5


class HeuristicAgent:
    """Keep one opening strategy per round and select only offered actions."""

    def __init__(
        self,
        seed: int = 0,
        *,
        personality: PersonalityKind | Literal["random"] = PersonalityKind.BALANCED,
        defense: float | None = None,
        goal_mode: GoalMode = GoalMode.BALANCED,
        tile_catalog: TileCatalog | None = None,
    ) -> None:
        rng = ReferenceStreamRNG(seed)
        if personality == "random":
            personality = tuple(PersonalityKind)[rng.below(len(PersonalityKind))]
            if defense is None:
                defense = rng.below(1 << 53) / (1 << 53)
        self.personality = PersonalityKind(personality)
        self.profile = PERSONALITY_PROFILES[self.personality]
        self.defense = 0.5 if defense is None else defense
        self.goal_mode = GoalMode(goal_mode)
        self.last_goal: AgentGoal | None = None
        self._lookup = build_tile_lookup(tile_catalog) if tile_catalog is not None else None
        self._round_index: int | None = None
        self._strategy = StartingHandEvaluation()

    @property
    def decision_diagnostics(self) -> DecisionDiagnostics:
        return DecisionDiagnostics(
            model=f"heuristic:{self.personality}",
            goal_mode=self.goal_mode.value,
            goal_posture=self.last_goal.posture.value if self.last_goal else None,
        )

    def _update_strategy(self, view: PublicView) -> None:
        if self._round_index != view.round_index:
            self._round_index = view.round_index
            self._strategy = evaluate_starting_hand(view.own_concealed_tiles)

        target = self._strategy.target
        if target is None:
            return
        late = view.estimated_wall_remaining < 40
        if target in ("清一色", "混一色"):
            off_suit = sum(
                code[0] != self._strategy.target_suit if is_suited_code(code) else target == "清一色"
                for code in view.own_concealed_tiles
            )
            abandon = off_suit > 5 or (late and off_suit > 2)
        elif target == "碰碰胡":
            singles = sum(count == 1 for count in view.own_tile_counts.values())
            abandon = singles > 7 or (late and singles > 4)
        else:
            # A small three dragons hand can tolerate one dragon pair.
            available = [4 - view.public_visible_counts.get(code, 0) for code in DRAGONS]
            abandon = min(available) < 2 or sum(n < 3 for n in available) > int(target == "小三元")
        if abandon:
            self._strategy = StartingHandEvaluation()

    def _discard_score(self, code: str, view: PublicView, posture: EffectivePosture) -> float:
        hand = view.own_concealed_tiles
        remaining = list(hand)
        remaining.remove(code)
        active_defense = self.defense
        keep = 0.0
        if posture is EffectivePosture.DEFENSE:
            active_defense = max(active_defense, 0.85)
        else:
            keep = big_hand_keep_bonus(code, hand, self._strategy.target, self._strategy.target_suit)
            if posture is EffectivePosture.HIGH_TAI:
                keep *= 1.25
            elif posture is EffectivePosture.FAST_WIN:
                active_defense = min(active_defense, 0.25)
        if posture is not EffectivePosture.FAST_WIN and view.own_tile_counts[code] == 1:
            if is_honor_code(code):
                keep += self.profile.honor_keep_bonus
            elif is_terminal_code(code):
                keep += self.profile.terminal_keep_bonus
        penalty = danger_score(code, view) * active_defense * 0.8 if active_defense > 0.3 else 0.0
        return structure_score(remaining) - keep - penalty

    def choose_action(self, observation: Observation) -> SemanticAction:
        self.last_goal = None
        actions = sorted(observation.legal_actions, key=canonical_action_sort_key)
        if not actions:
            raise ValueError("heuristic agent requires at least one legal action")
        view = build_public_view(observation, self._lookup)
        self.last_goal = resolve_agent_goal(view, self.goal_mode)
        if isinstance(actions[0], WinAction) or len(actions) == 1:
            return actions[0]

        posture = self.last_goal.posture
        self._update_strategy(view)
        hand = {tile.instance_id: tile.tile.code for tile in observation.own_concealed_tiles}
        claims = [action for action in actions if not isinstance(action, (DiscardAction, PassAction, WinAction))]
        if claims:
            claim_threshold = self.profile.claim_threshold
            if posture in (EffectivePosture.DEFENSE, EffectivePosture.HIGH_TAI):
                claim_threshold += 1.0
            elif posture is EffectivePosture.FAST_WIN:
                claim_threshold = max(0.0, claim_threshold - 1.0)
            score_before = structure_score(view.own_concealed_tiles)
            meld_count = next(len(player.melds) for player in view.public_players if player.seat == view.player)
            best = None
            best_score = float("-inf")
            for action in claims:
                improvement = _claim_improvement(action, hand, self._strategy, score_before, meld_count)
                if improvement is not None and improvement > best_score:
                    best, best_score = action, improvement
            if best is not None and best_score >= claim_threshold:
                return best

        # Identical copies tie. Keep the first canonical action for each code.
        discards: dict[str, DiscardAction] = {}
        for action in actions:
            if isinstance(action, PassAction):
                return action
            if isinstance(action, DiscardAction):
                discards.setdefault(hand[action.tile_instance_id], action)
        if not discards:
            return actions[0]
        return discards[max(discards, key=lambda code: self._discard_score(code, view, posture))]
