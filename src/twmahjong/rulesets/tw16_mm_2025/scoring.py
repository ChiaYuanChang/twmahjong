"""Pure DEC-011/DEC-016 resolution and maximum-tai decomposition selection."""

from twmahjong.core.action import WinAction
from twmahjong.core.exceptions import InvalidActionError
from twmahjong.core.hand import Hand
from twmahjong.core.result import PatternExclusion, PatternResult, ScoringResult, WinningResult, WinSource
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState
from twmahjong.rulesets.tw16_mm_2025.patterns import (
    PATTERN_TAI,
    PLANTS,
    SEASONS,
    PatternCandidate,
    PatternContext,
    detect_patterns,
)
from twmahjong.rulesets.tw16_mm_2025.winning import validate_structure, validate_win, winning_action

# Containment between patterns that legally co-occur, independent of detector or input order. The graph is
# transitively closed and acyclic (tested), so one pass over the present IDs finds every excluded candidate.
EXCLUSIONS = {
    "five_concealed_triplets": (
        "four_concealed_triplets",
        "three_concealed_triplets",
        "all_triplets",
        "concealed_hand",
        "concealed_self_draw_bonus",
    ),
    "four_concealed_triplets": ("three_concealed_triplets",),
    "big_three_dragons": ("dragon_triplet",),
    "little_three_dragons": ("dragon_triplet",),
    "big_four_winds": ("seat_wind", "round_wind"),
    "all_honors": ("all_triplets",),
    "all_flowers": ("season_set", "plant_set", "matching_flower"),
    "season_set": tuple(f"matching_flower:{code}" for code in SEASONS),
    "plant_set": tuple(f"matching_flower:{code}" for code in PLANTS),
    "fully_exposed_discard": ("concealed_hand",),
    "half_exposed_self_draw": ("concealed_hand",),
}
TIMING_EXCLUDES = (
    "concealed_hand",
    "self_draw",
    "concealed_self_draw_bonus",
    "supplement_win",
    "last_live_draw",
    "last_discard",
)
for _timing in ("heavenly_win", "earthly_win", "human_win"):
    EXCLUSIONS[_timing] = TIMING_EXCLUDES
# Mutually exclusive patterns supplied together are invalid input and rejected, never deduplicated.
INCOMPATIBLE = (
    {"big_three_dragons", "little_three_dragons"},
    {"big_four_winds", "little_four_winds"},
    {"fully_exposed_discard", "half_exposed_self_draw"},
    {"supplement_win", "last_live_draw"},
    {"rob_kong", "last_discard"},
    {"heavenly_win", "earthly_win", "human_win"},
    {"all_honors", "pure_flush", "half_flush"},
)


def excludes(dominator: str, target: str) -> bool:
    """Whether ``dominator``'s rule removes ``target``; a family rule covers every qualified member."""
    return any(target == rule or target.startswith(rule + ":") for rule in EXCLUSIONS.get(dominator, ()))


def combine_patterns(winner: Seat, candidates: tuple[PatternCandidate, ...]) -> ScoringResult:
    """Reject invalid candidate sets, then apply the closed containment graph with explicit reasons."""
    ids = {p.pattern_id for p in candidates}
    if len(ids) != len(candidates):
        raise ValueError("duplicate pattern candidates")
    for pattern in candidates:
        family, separator, code = pattern.pattern_id.partition(":")
        if family not in PATTERN_TAI or pattern.tai != PATTERN_TAI[family]:
            raise ValueError("unknown pattern or mismatched tai")
        allowed = {"dragon_triplet": {"red", "green", "white"}, "matching_flower": {*SEASONS, *PLANTS}}
        if (family in allowed and code not in allowed[family]) or (family not in allowed and separator):
            raise ValueError("invalid pattern qualifier")
    if any(len(ids & group) > 1 for group in INCOMPATIBLE):
        raise ValueError("mutually exclusive pattern candidates")
    tai = {p.pattern_id: p.tai for p in candidates}
    retained = {p for p in ids if not any(excludes(other, p) for other in ids if other != p)}
    # DEC-016: the reason is the retained dominator with the most tai, then the smallest ID.
    excluded = {
        p: min((d for d in retained if excludes(d, p)), key=lambda d: (-tai[d], d)) for p in sorted(ids - retained)
    }
    return ScoringResult(
        winner=winner,
        patterns=tuple(
            PatternResult(pattern_id=p.pattern_id, tai=p.tai, evidence=p.evidence)
            for p in sorted(candidates, key=lambda p: p.pattern_id)
            if p.pattern_id in retained
        ),
        exclusions=tuple(PatternExclusion(pattern_id=p, excluded_by=d) for p, d in excluded.items()),
    )


def wait_codes(state: GameState, action: WinAction) -> tuple[str, ...]:
    """Test all 34 semantic codes with the pure structure search, ignoring other players' holdings."""
    player = state.player(action.actor)
    before = tuple(i for i in player.hand.concealed_tile_ids if i != action.winning_tile_instance_id)
    occupied = {*before, *(i for m in player.hand.melds for i in m.tile_instance_ids)}
    options: dict[str, int] = {}
    for tile in state.tiles:
        if not tile.tile.is_flower and tile.instance_id not in occupied:
            options.setdefault(tile.tile.code, tile.instance_id)
    return tuple(
        code
        for code, tile in sorted(options.items())
        if validate_structure(
            state.tiles,
            Hand(
                concealed_tile_ids=(*before, tile), melds=player.hand.melds, flower_tile_ids=player.hand.flower_tile_ids
            ),
            WinAction(actor=action.actor, source=WinSource.SELF_DRAW, winning_tile_instance_id=tile),
        ).legal
    )


def score_win(state: GameState, winner: Seat) -> ScoringResult:
    """Validate, detect every decomposition, and select maximal tai with canonical tie breaking."""
    action = winning_action(state, winner)
    if action is None:
        raise InvalidActionError("scoring requires a current winning action")
    validation = validate_win(state, action)
    if not validation.legal:
        raise InvalidActionError(f"cannot score illegal win: {validation.reason}")
    waits = wait_codes(state, action)
    trigger = state.round.pending_discard or state.round.pending_added_kong
    scored = []
    for decomposition in validation.decompositions:
        winning = WinningResult(
            winner=winner,
            source=action.source,
            winning_tile_instance_id=action.winning_tile_instance_id,
            decomposition=decomposition,
            payer=None if action.source is WinSource.SELF_DRAW else trigger.player,
        )
        candidates = detect_patterns(PatternContext(state=state, winning=winning, wait_codes=waits))
        result = combine_patterns(winner, candidates)
        scored.append((result.model_copy(update={"winning": winning}), tuple(p.pattern_id for p in candidates)))
    # validate_win already orders decompositions by semantic codes and then physical evidence.
    return min(scored, key=lambda item: (-item[0].total_tai, item[1]))[0]
