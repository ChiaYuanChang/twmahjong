"""Hand, meld, player, and temporary-state contract tests."""

import pytest
from pydantic import ValidationError

from twmahjong.core.hand import Hand
from twmahjong.core.meld import Meld, MeldKind
from twmahjong.core.seat import Seat
from twmahjong.core.state import PlayerRuleState, PlayerState


def _meld_fixtures() -> tuple[Meld, ...]:
    return (
        Meld(
            kind=MeldKind.CHI,
            tile_instance_ids=(8, 12, 17),
            claimed_from=Seat.EAST,
            claimed_tile_instance_id=17,
        ),
        Meld(
            kind=MeldKind.PON,
            tile_instance_ids=(52, 53, 55),
            claimed_from=Seat.EAST,
            claimed_tile_instance_id=55,
        ),
        Meld(kind=MeldKind.CONCEALED_KONG, tile_instance_ids=(28, 29, 30, 31)),
        Meld(
            kind=MeldKind.EXPOSED_KONG,
            tile_instance_ids=(124, 125, 126, 127),
            claimed_from=Seat.EAST,
            claimed_tile_instance_id=127,
        ),
        Meld(
            kind=MeldKind.ADDED_KONG,
            tile_instance_ids=(100, 101, 102, 103),
            claimed_from=Seat.WEST,
            claimed_tile_instance_id=102,
        ),
    )


def test_hand_represents_every_player_owned_tile_location() -> None:
    melds = _meld_fixtures()
    hand = Hand(
        concealed_tile_ids=(0, 1, 2, 3),
        melds=melds,
        flower_tile_ids=(136, 140),
    )
    player = PlayerState(
        player_id="south-player",
        seat=Seat.SOUTH,
        hand=hand,
        discards=(71, 72),
        score=30_000,
        rule_state=PlayerRuleState(passed_win=True),
    )

    assert player.hand.concealed_tile_ids == (0, 1, 2, 3)
    assert player.hand.melds == melds
    assert player.hand.flower_tile_ids == (136, 140)
    assert player.discards == (71, 72)
    assert player.rule_state.passed_win is True


def test_meld_variants_retain_exact_physical_provenance() -> None:
    chi, pon, concealed_kong, exposed_kong, added_kong = _meld_fixtures()

    assert chi.claimed_from is Seat.EAST
    assert chi.claimed_tile_instance_id == 17
    assert pon.claimed_tile_instance_id == 55
    assert concealed_kong.claimed_from is None
    assert concealed_kong.claimed_tile_instance_id is None
    assert exposed_kong.claimed_tile_instance_id == 127
    assert added_kong.claimed_from is Seat.WEST
    assert added_kong.claimed_tile_instance_id == 102


@pytest.mark.parametrize(
    ("meld", "message"),
    [
        (MeldKind.PON, "both be set"),
        (MeldKind.CONCEALED_KONG, "claimed-tile provenance"),
    ],
)
def test_meld_rejects_incomplete_or_impossible_provenance(
    meld: MeldKind,
    message: str,
) -> None:
    if meld is MeldKind.PON:
        with pytest.raises(ValueError, match=message):
            Meld(
                kind=meld,
                tile_instance_ids=(52, 53, 55),
                claimed_from=Seat.EAST,
            )
    else:
        with pytest.raises(ValueError, match=message):
            Meld(
                kind=meld,
                tile_instance_ids=(28, 29, 30, 31),
                claimed_from=Seat.EAST,
                claimed_tile_instance_id=31,
            )


def test_meld_rejects_claimed_tile_outside_physical_ids() -> None:
    with pytest.raises(ValueError, match="present in the meld"):
        Meld(
            kind=MeldKind.CHI,
            tile_instance_ids=(8, 12, 17),
            claimed_from=Seat.EAST,
            claimed_tile_instance_id=20,
        )


def test_player_contracts_are_immutable_and_equality_safe() -> None:
    first = PlayerState(
        player_id="east-player",
        seat=Seat.EAST,
        hand=Hand(concealed_tile_ids=(0, 1)),
        score=30_000,
    )
    second = PlayerState(
        player_id="east-player",
        seat=Seat.EAST,
        hand=Hand(concealed_tile_ids=(0, 1)),
        score=30_000,
    )

    assert first == second
    with pytest.raises(ValidationError):
        first.score = 0  # type: ignore[misc]


def test_hand_copies_mutable_inputs_and_validates_nested_values() -> None:
    concealed = [0, 1]
    flowers = [136]
    melds = list(_meld_fixtures())
    hand = Hand(concealed_tile_ids=concealed, flower_tile_ids=flowers, melds=melds)
    player = PlayerState(player_id="east", seat=Seat.EAST, hand=hand)
    concealed.append(2)
    flowers.clear()
    melds.clear()
    assert player.hand.concealed_tile_ids == (0, 1)
    assert player.hand.flower_tile_ids == (136,)
    assert player.hand.melds == _meld_fixtures()
    assert PlayerState.model_validate_json(player.model_dump_json()) == player
    with pytest.raises(ValidationError):
        hand.concealed_tile_ids = ()
    with pytest.raises(ValidationError):
        Hand(concealed_tile_ids=["invalid"])
    with pytest.raises(ValidationError):
        Hand(melds=[{"kind": "pon", "tile_instance_ids": [1, 2, 3]}])
