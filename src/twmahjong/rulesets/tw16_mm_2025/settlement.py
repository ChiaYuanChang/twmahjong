"""Pure canonical payer conversion; never changes player scores."""

from twmahjong.core.exceptions import InvalidActionError
from twmahjong.core.result import ScoringResult, SettlementResult, SettlementTransfer
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState
from twmahjong.rulesets.tw16_mm_2025.scoring import score_win


def scoring_contract(result: ScoringResult) -> tuple[object, ...]:
    """Fields settlement relies on: winner, selected win, pattern IDs/tai, and exclusion reasons.

    Pattern evidence is diagnostic text and is deliberately not part of the comparison.
    """
    return (
        result.winner,
        result.winning,
        tuple((p.pattern_id, p.tai) for p in result.patterns),
        result.exclusions,
    )


def settle_win(state: GameState, winners: tuple[Seat, ...], scoring: tuple[ScoringResult, ...]) -> SettlementResult:
    """Convert one win to conserved transfers after re-deriving its canonical scoring."""
    if len(winners) != 1 or len(scoring) != 1 or scoring[0].winner is not winners[0]:
        raise InvalidActionError("this ruleset requires exactly one matching winner and scoring result")
    winner, result = winners[0], scoring[0]
    if state.round.dealer_repeat_count < 0:
        raise InvalidActionError("settlement requires a nonnegative dealer repeat count")
    # score_win rejects an absent or illegal win; any contract difference means forged or stale scoring.
    canonical = score_win(state, winner)
    if scoring_contract(result) != scoring_contract(canonical):
        raise InvalidActionError("scoring result does not match canonical scoring of this winning context")
    payer = canonical.winning.payer
    payers = tuple(seat for seat in Seat if seat is not winner) if payer is None else (payer,)
    transfers = []
    for seat in payers:
        relation = 1 + 2 * state.round.dealer_repeat_count if state.round.dealer in (seat, winner) else 0
        transfers.append(
            SettlementTransfer(
                payer=seat,
                receiver=winner,
                points=1000 + 200 * (canonical.total_tai + relation),
                pattern_tai=canonical.total_tai,
                relation_tai=relation,
            )
        )
    return SettlementResult(transfers=tuple(transfers), dealer_continues=winner is state.round.dealer)
