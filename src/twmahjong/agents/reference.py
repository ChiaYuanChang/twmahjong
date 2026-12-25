"""Deterministic selection from the legal actions supplied by the engine."""

from functools import lru_cache
from hashlib import sha256

from twmahjong.core.action import (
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
from twmahjong.core.seat import Seat
from twmahjong.core.tile import TileFamily, Wind
from twmahjong.observation.semantic import Observation

REFERENCE_AGENT_DOMAIN = b"twmahjong/reference-agent/v1\0"
KIND_RANK = {
    ActionKind.WIN: 0,
    ActionKind.DECLARE_CONCEALED_KONG: 1,
    ActionKind.DECLARE_ADDED_KONG: 2,
    ActionKind.DECLARE_EXPOSED_KONG: 3,
    ActionKind.PON: 4,
    ActionKind.CHI: 5,
    ActionKind.DISCARD: 6,
    ActionKind.PASS: 7,
}
_SEATS = tuple(Seat)
_UINT64_SIZE = 2**64


def canonical_action_sort_key(action: SemanticAction) -> tuple[int, tuple[int, ...], int]:
    """Return the kind rank, sorted physical IDs, and fixed index of the action's seat."""
    match action:
        case WinAction(winning_tile_instance_id=tile_id):
            tile_ids = (tile_id,)
        case ConcealedKongAction(tile_instance_ids=ids):
            tile_ids = ids
        case ExposedKongAction() | PonAction() | ChiAction():
            tile_ids = (*action.hand_tile_instance_ids, action.claimed_tile_instance_id)
        case AddedKongAction(tile_instance_id=tile_id) | DiscardAction(tile_instance_id=tile_id):
            tile_ids = (tile_id,)
        case PassAction():
            tile_ids = ()
    return KIND_RANK[action.kind], tuple(sorted(tile_ids)), _SEATS.index(action.actor)


class ReferenceStreamRNG:
    """The independent, domain-separated SHA-256 stream for one reference agent."""

    def __init__(self, seed: int) -> None:
        if type(seed) is not int or not 0 <= seed < _UINT64_SIZE:
            raise ValueError("seed must be an integer from 0 through 2^64 - 1")
        self._prefix = REFERENCE_AGENT_DOMAIN + seed.to_bytes(8, "big")
        self._counter = 0
        self._values: tuple[int, ...] = ()

    def below(self, bound: int) -> int:
        """Draw uniformly below bound, consuming rejected words from the stream."""
        if type(bound) is not int or not 1 <= bound <= _UINT64_SIZE:
            raise ValueError("bound must be an integer from 1 through 2^64")
        limit = (_UINT64_SIZE // bound) * bound
        while True:
            if not self._values:
                digest = sha256(self._prefix + self._counter.to_bytes(8, "big")).digest()
                self._counter += 1
                self._values = tuple(int.from_bytes(digest[i : i + 8], "big") for i in range(0, 32, 8))
            value, *remaining = self._values
            self._values = tuple(remaining)
            if value < limit:
                return value % bound


class ReferenceAgent:
    """Take offered wins, then favor melds and useful incomplete groups."""

    def __init__(self, seed: int) -> None:
        self._rng = ReferenceStreamRNG(seed)

    def choose_action(self, observation: Observation) -> SemanticAction:
        """Return an action from the observation without mutating it."""
        actions = sorted(observation.legal_actions, key=canonical_action_sort_key)
        if not actions:
            raise ValueError("reference agent requires at least one legal action")
        if isinstance(actions[0], WinAction) or len(actions) == 1:
            return actions[0]

        counts = [0] * len(_COUNT_INDEX_BY_TILE)
        hand: dict[int, int | None] = {}
        extra_indices: dict[tuple[TileFamily, str], int] = {}
        for physical in observation.own_concealed_tiles:
            tile = physical.tile
            key = (tile.family, tile.value)
            index = _COUNT_INDEX_BY_TILE.get(key)
            if index is None and tile.family not in _SUITS:
                # Nonstandard unsuited tiles score like honors, while unknown suited ranks are ignored.
                index = extra_indices.get(key)
                if index is None:
                    index = len(counts)
                    extra_indices[key] = index
                    counts.append(0)
            hand[physical.instance_id] = index
        for index in hand.values():
            if index is not None:
                counts[index] += 1

        scores = [_action_score(action, hand, counts) for action in actions]
        best_score = max(scores)
        best = [action for action, score in zip(actions, scores, strict=True) if score == best_score]
        return best[self._rng.below(len(best))] if len(best) > 1 else best[0]


_SUITS = (TileFamily.CHARACTER, TileFamily.DOT, TileFamily.BAMBOO)
_RANKS = tuple(str(rank) for rank in range(1, 10))
_COUNT_INDEX_BY_TILE = {
    key: index
    for index, key in enumerate(
        (
            *((family, rank) for family in _SUITS for rank in _RANKS),
            *((TileFamily.WIND, wind.value) for wind in Wind),
            *((TileFamily.DRAGON, value) for value in ("red", "green", "white")),
        )
    )
}
_MELD_SCORE = 12
_PAIR_SCORE = 4
_FIRST_PAIR_BONUS = 3
_ADJACENT_SCORE = 5
_GAPPED_SCORE = 3


def _action_score(action: SemanticAction, hand: dict[int, int | None], counts: list[int]) -> tuple[int, int]:
    """Rank reaction claims by kind and compare the structure left after each action."""
    priority = bonus = 0
    match action:
        case ExposedKongAction(hand_tile_instance_ids=removed):
            priority = 3
        case PonAction(hand_tile_instance_ids=removed):
            priority = 2
        case ChiAction(hand_tile_instance_ids=removed):
            priority = 1
        case ConcealedKongAction(tile_instance_ids=removed):
            bonus = _MELD_SCORE + 1  # A completed meld and a replacement draw.
        case AddedKongAction(tile_instance_id=tile_id):
            removed = (tile_id,)
            bonus = 1  # The existing meld gains a replacement draw.
        case DiscardAction(tile_instance_id=tile_id):
            removed = (tile_id,)
        case PassAction() | WinAction():
            removed = ()
    removed_ids = dict.fromkeys(removed) if len(removed) > 1 else removed
    indices = [index for tile_id in removed_ids if (index := hand.get(tile_id)) is not None]
    for index in indices:
        counts[index] -= 1
    score = _hand_score(counts) + bonus
    for index in indices:
        counts[index] += 1
    return priority, score


def _hand_score(counts: list[int]) -> int:
    score = pair_bonus = 0
    for count in counts[27:]:
        if not count:
            continue
        triplets, remainder = divmod(count, 3)
        score += triplets * _MELD_SCORE
        if remainder == 2:
            score += _PAIR_SCORE
            pair_bonus = _FIRST_PAIR_BONUS
        else:
            score -= remainder

    for start in (0, 9, 18):
        base, with_pair = _suited_scores(tuple(counts[start : start + 9]))
        score += base
        pair_bonus = max(pair_bonus, with_pair - base)
    return score + pair_bonus


@lru_cache(maxsize=16_384)
def _suited_scores(counts: tuple[int, ...]) -> tuple[int, int]:
    """Score disjoint groups with and without a bonus for reserving one pair."""
    if not counts:
        return 0, 0
    count, rest = counts[0], counts[1:]
    if count == 0:
        return _suited_scores(rest)

    # Consume the lowest remaining rank as a singleton or the start of a group.
    groups: list[tuple[int, tuple[int, ...]]] = []
    if count >= 3:
        groups.append((_MELD_SCORE, (count - 3, *rest)))
    if len(rest) >= 1 and rest[0]:
        groups.append((_ADJACENT_SCORE, (count - 1, rest[0] - 1, *rest[1:])))
    if len(rest) >= 2 and rest[1]:
        groups.append((_GAPPED_SCORE, (count - 1, rest[0], rest[1] - 1, *rest[2:])))
        if rest[0]:
            groups.append((_MELD_SCORE, (count - 1, rest[0] - 1, rest[1] - 1, *rest[2:])))

    base, with_pair = _suited_scores((count - 1, *rest))
    if len(counts) in (1, 9):
        base -= 1
        with_pair -= 1
    for weight, remaining in groups:
        remaining_base, remaining_with_pair = _suited_scores(remaining)
        base = max(base, weight + remaining_base)
        with_pair = max(with_pair, weight + remaining_with_pair)
    if count >= 2:
        pair_base, pair_with_bonus = _suited_scores((count - 2, *rest))
        base = max(base, _PAIR_SCORE + pair_base)
        with_pair = max(with_pair, _PAIR_SCORE + pair_with_bonus, _PAIR_SCORE + _FIRST_PAIR_BONUS + pair_base)
    return base, with_pair


def reference_agents_for_seed(seed: int) -> tuple[ReferenceAgent, ReferenceAgent, ReferenceAgent, ReferenceAgent]:
    """Allocate independent agent streams in fixed seat order for a game seed below 2^62."""
    return (
        ReferenceAgent(4 * seed),
        ReferenceAgent(4 * seed + 1),
        ReferenceAgent(4 * seed + 2),
        ReferenceAgent(4 * seed + 3),
    )
