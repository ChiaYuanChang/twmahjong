"""Canonical single-winner reaction priority, independent of response timing."""

from twmahjong.core.action import ActionKind, SemanticAction
from twmahjong.core.exceptions import InvalidActionError
from twmahjong.core.seat import Seat
from twmahjong.core.state import PendingAddedKong, PendingDiscard

_PRIORITY = {ActionKind.WIN: 0, ActionKind.DECLARE_EXPOSED_KONG: 1, ActionKind.PON: 2, ActionKind.CHI: 3}


def resolve_reactions(
    trigger: PendingDiscard | PendingAddedKong, candidates: tuple[SemanticAction, ...]
) -> SemanticAction | None:
    """Return one highest-priority response, with clockwise ties; None means no claim."""
    actors = tuple(candidate.actor for candidate in candidates)
    if len(set(actors)) != len(actors) or trigger.player in actors:
        raise InvalidActionError("reaction candidates require unique non-triggering actors")
    allowed = (
        {ActionKind.WIN, ActionKind.PASS} if isinstance(trigger, PendingAddedKong) else {*_PRIORITY, ActionKind.PASS}
    )
    if any(candidate.kind not in allowed for candidate in candidates):
        raise InvalidActionError("unsupported reaction category")
    claims = tuple(candidate for candidate in candidates if candidate.kind is not ActionKind.PASS)
    if not claims:
        return None
    seats = tuple(Seat)
    source = seats.index(trigger.player)
    return min(claims, key=lambda action: (_PRIORITY[action.kind], (seats.index(action.actor) - source) % 4))
