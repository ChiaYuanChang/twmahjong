"""Exact payer ledger, invalid inputs and pure calculation against validated hands."""

import pytest
from test_scoring import candidate, scoring_state

from twmahjong.core.exceptions import InvalidActionError
from twmahjong.core.result import PatternExclusion, WinSource
from twmahjong.core.seat import Seat
from twmahjong.rulesets.tw16_mm_2025.scoring import score_win
from twmahjong.rulesets.tw16_mm_2025.settlement import settle_win


@pytest.mark.parametrize("winner", tuple(Seat))
@pytest.mark.parametrize("dealer", tuple(Seat))
@pytest.mark.parametrize("source", tuple(WinSource))
@pytest.mark.parametrize("repeat", (0, 2))
def test_exact_payer_relation_matrix(winner: Seat, dealer: Seat, source: WinSource, repeat: int) -> None:
    state = scoring_state(winner=winner, dealer=dealer, source=source, winning_code="s7")
    state = state.model_copy(update={"round": state.round.model_copy(update={"dealer_repeat_count": repeat})})
    scoring = score_win(state, winner)
    before = state.model_dump_json()
    result = settle_win(state, (winner,), (scoring,))
    trigger = state.round.pending_discard or state.round.pending_added_kong
    payers = tuple(s for s in Seat if s is not winner) if source is WinSource.SELF_DRAW else (trigger.player,)
    assert tuple(t.payer for t in result.transfers) == payers
    for t in result.transfers:
        relation = 1 + 2 * repeat if dealer in (winner, t.payer) else 0
        assert (t.receiver, t.pattern_tai, t.relation_tai) == (winner, scoring.total_tai, relation)
        assert t.points == 1000 + 200 * (scoring.total_tai + relation)
    assert result.dealer_continues == (winner is dealer)
    assert state.model_dump_json() == before


def test_canonical_payment_examples_and_zero_floor() -> None:
    # Section 10 edge example: dealer at repeat two self-draws the ordinary 3-tai concealed hand.
    state = scoring_state(winner=Seat.EAST)
    state = state.model_copy(update={"round": state.round.model_copy(update={"dealer_repeat_count": 2})})
    score = score_win(state, Seat.EAST)
    assert score.total_tai == 3
    result = settle_win(state, (Seat.EAST,), (score,))
    assert [t.points for t in result.transfers] == [2600] * 3
    assert sum(t.points for t in result.transfers) == 7800
    # A called discard win with no pattern between two nondealers pays only the base.
    zero = scoring_state(source=WinSource.DISCARD, exposed=(0,), dealer=Seat.WEST)
    score = score_win(zero, Seat.SOUTH)
    assert score.patterns == ()
    assert [(t.payer, t.points) for t in settle_win(zero, (Seat.SOUTH,), (score,)).transfers] == [(Seat.EAST, 1000)]


def test_forged_pattern_rejected_and_evidence_is_not_contract() -> None:
    state = scoring_state()
    score = score_win(state, Seat.SOUTH)
    forged = score.model_copy(update={"patterns": (*score.patterns, candidate("all_triplets"))})
    with pytest.raises(InvalidActionError, match="canonical scoring"):
        settle_win(state, (Seat.SOUTH,), (forged,))
    reworded = score.model_copy(
        update={"patterns": tuple(p.model_copy(update={"evidence": ("reworded",)}) for p in score.patterns)}
    )
    assert settle_win(state, (Seat.SOUTH,), (reworded,)) == settle_win(state, (Seat.SOUTH,), (score,))


def test_reject_mismatched_or_uncombined_scoring_without_state_changes() -> None:
    state = scoring_state()
    score = score_win(state, Seat.SOUTH)
    before = state.model_dump_json()
    for winners, scores in (
        ((), ()),
        ((Seat.SOUTH, Seat.WEST), (score,)),
        ((Seat.WEST,), (score,)),
        ((Seat.SOUTH,), (score, score)),
        ((Seat.SOUTH,), (score.model_copy(update={"winning": None}),)),
        (
            (Seat.SOUTH,),
            (score.model_copy(update={"patterns": (candidate("five_concealed_triplets"), candidate("all_triplets"))}),),
        ),
        (
            (Seat.SOUTH,),
            (score.model_copy(update={"patterns": (candidate("self_draw").model_copy(update={"tai": -1}),)}),),
        ),
    ):
        with pytest.raises(InvalidActionError):
            settle_win(state, winners, scores)
        assert state.model_dump_json() == before


@pytest.mark.parametrize("tamper", ("exclusion", "decomposition"))
def test_reject_forged_scoring_contract_without_state_changes(tamper: str) -> None:
    state = scoring_state()
    score = score_win(state, Seat.SOUTH)
    before = state.model_dump_json()
    if tamper == "exclusion":
        forged = score.model_copy(
            update={"exclusions": (PatternExclusion(pattern_id="self_draw", excluded_by="earthly_win"),)}
        )
    else:
        decomposition = score.decomposition.model_copy(update={"pair_tile_instance_ids": (0, 1)})
        forged = score.model_copy(update={"winning": score.winning.model_copy(update={"decomposition": decomposition})})
    with pytest.raises(InvalidActionError, match="canonical scoring"):
        settle_win(state, (Seat.SOUTH,), (forged,))
    assert state.model_dump_json() == before


@pytest.mark.parametrize(
    "change",
    [
        {"source": WinSource.DISCARD, "payer": Seat.EAST},
        {"winning_tile_instance_id": 0},
        {"payer": Seat.EAST},
    ],
)
def test_reject_source_tile_and_payer_mismatch(change: dict[str, object]) -> None:
    state = scoring_state()
    score = score_win(state, Seat.SOUTH)
    mismatched = score.model_copy(update={"winning": score.winning.model_copy(update=change)})
    with pytest.raises(InvalidActionError, match="context"):
        settle_win(state, (Seat.SOUTH,), (mismatched,))
