"""Shared agent goals derived from public scores and dealer progress."""

from enum import StrEnum

from twmahjong.agents.public_view import PublicView
from twmahjong.core.model import DomainModel
from twmahjong.core.seat import Seat


class GoalMode(StrEnum):
    BALANCED = "balanced"
    FAST_WIN = "fast_win"
    DEFENSE = "defense"
    HIGH_TAI = "high_tai"
    AUTO_SCORE = "auto_score"


class EffectivePosture(StrEnum):
    BALANCED = "balanced"
    FAST_WIN = "fast_win"
    DEFENSE = "defense"
    HIGH_TAI = "high_tai"


class ScoreContext(DomainModel):
    own_score: int
    leader_score: int
    second_score: int
    rank: int
    score_gap_to_leader: int
    score_lead_over_second: int
    is_dealer: bool
    dealer_repeat_count: int
    dealer_seat: Seat
    dealer_index: int
    rounds_remaining_min: int
    late_cycle: bool
    recommended_posture: EffectivePosture


class AgentGoal(DomainModel):
    mode: GoalMode = GoalMode.BALANCED
    posture: EffectivePosture
    score_context: ScoreContext
    summary: str


def derive_score_context(view: PublicView) -> ScoreContext:
    """Count tied seats separately for second place, but give them the same rank."""
    scores = {player.seat: player.score for player in view.public_players}
    own = scores[view.player]
    leader, second = sorted(scores.values(), reverse=True)[:2]
    lead = own - second
    gap = leader - own
    dealer_index = tuple(Seat).index(view.dealer)
    late = dealer_index >= 2
    is_dealer = view.player == view.dealer

    if lead >= (2_000 if late else 3_000):
        posture = EffectivePosture.DEFENSE
    elif gap >= (4_000 if late else 6_000):
        posture = EffectivePosture.HIGH_TAI
    elif is_dealer and view.dealer_repeat_count >= 1:
        posture = EffectivePosture.FAST_WIN
    else:
        posture = EffectivePosture.BALANCED

    return ScoreContext(
        own_score=own,
        leader_score=leader,
        second_score=second,
        rank=1 + sum(score > own for score in scores.values()),
        score_gap_to_leader=gap,
        score_lead_over_second=lead,
        is_dealer=is_dealer,
        dealer_repeat_count=view.dealer_repeat_count,
        dealer_seat=view.dealer,
        dealer_index=dealer_index,
        rounds_remaining_min=max(0, 3 - dealer_index),
        late_cycle=late,
        recommended_posture=posture,
    )


def resolve_agent_goal(view: PublicView, mode: GoalMode = GoalMode.BALANCED) -> AgentGoal:
    mode = GoalMode(mode)
    context = derive_score_context(view)
    posture = context.recommended_posture if mode is GoalMode.AUTO_SCORE else EffectivePosture(mode.value)
    margin = f"lead={context.score_lead_over_second:+d}" if context.rank == 1 else f"gap={context.score_gap_to_leader}"
    summary = (
        f"mode={mode} posture={posture} rank={context.rank} {margin} "
        f"dealer={context.dealer_seat} repeat={context.dealer_repeat_count}"
    )
    return AgentGoal(mode=mode, posture=posture, score_context=context, summary=summary)


_GUIDANCE = {
    EffectivePosture.BALANCED: "Balance hand speed and value against the risk of dealing in.",
    EffectivePosture.FAST_WIN: "Aim for a quick win. Claim tiles that bring the hand closer to ready.",
    EffectivePosture.DEFENSE: "Prefer safe discards and avoid risky calls, even if the hand slows down.",
    EffectivePosture.HIGH_TAI: "Pursue higher tai. Avoid calls that sacrifice a promising scoring pattern.",
}


def goal_guidance_text(goal: AgentGoal) -> str:
    return _GUIDANCE[goal.posture]
