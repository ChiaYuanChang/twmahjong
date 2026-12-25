"""Hand structure heuristics over tile codes, independent of any agent or rules engine state."""

from collections import Counter
from collections.abc import Sequence

from twmahjong.core.model import DomainModel

_SUITS = "mps"
DRAGONS = ("red", "green", "white")
_HONORS = frozenset(("east", "south", "west", "north", *DRAGONS))


def is_suited_code(tile_code: str) -> bool:
    return len(tile_code) == 2 and tile_code[0] in _SUITS and tile_code[1] in "123456789"


def is_honor_code(tile_code: str) -> bool:
    return tile_code in _HONORS


def is_dragon_code(tile_code: str) -> bool:
    return tile_code in DRAGONS


def is_terminal_code(tile_code: str) -> bool:
    return is_suited_code(tile_code) and tile_code[1] in "19"


class StartingHandEvaluation(DomainModel):
    target: str | None = None
    target_suit: str | None = None


def evaluate_starting_hand(tile_codes: Sequence[str]) -> StartingHandEvaluation:
    """Pick a target from the initial concentration of dragons, suits or matching groups."""
    counts = Counter(tile_codes)
    dragon_pairs = sum(counts[code] >= 2 for code in DRAGONS)
    if dragon_pairs == 3:
        return StartingHandEvaluation(target="大三元")
    if dragon_pairs == 2 and all(counts[code] for code in DRAGONS):
        return StartingHandEvaluation(target="小三元")

    suits = Counter(code[0] for code in tile_codes if is_suited_code(code))
    suit = max(_SUITS, key=suits.__getitem__)
    honors = sum(counts[code] for code in _HONORS)
    if suits[suit] >= 12:
        return StartingHandEvaluation(target="清一色", target_suit=suit)
    if suits[suit] >= 8 and suits[suit] + honors >= 12:
        return StartingHandEvaluation(target="混一色", target_suit=suit)
    if sum(count >= 2 for count in counts.values()) >= 5:
        return StartingHandEvaluation(target="碰碰胡")
    return StartingHandEvaluation()


def structure_score(tile_codes: Sequence[str]) -> float:
    """Score each distinct code, counting both directions of each suited connection."""
    counts = Counter(tile_codes)
    # Accumulate tenths so that equal structures tie regardless of iteration order.
    tenths = 0
    for code, count in counts.items():
        tenths += 100 if count >= 3 else 40 if count == 2 else 10
        if is_suited_code(code):
            rank = int(code[1])
            for offset, weight in ((-2, 7), (-1, 16), (1, 16), (2, 7)):
                if f"{code[0]}{rank + offset}" in counts:
                    tenths += weight
        elif count == 1 and is_honor_code(code):
            tenths -= 15
    return tenths / 10


def big_hand_keep_bonus(
    tile_code: str, hand_codes: Sequence[str], target: str | None, target_suit: str | None
) -> float:
    if target in ("清一色", "混一色"):
        if is_suited_code(tile_code):
            return 3.0 if tile_code[0] == target_suit else -2.0
        if target == "混一色" and is_honor_code(tile_code):
            return 2.0
    elif target == "碰碰胡":
        count = hand_codes.count(tile_code)
        if count >= 2:
            return 2.0
        if count == 1 and is_suited_code(tile_code):
            return -1.0
    elif target in ("大三元", "小三元") and is_dragon_code(tile_code):
        return 4.0
    return 0.0
