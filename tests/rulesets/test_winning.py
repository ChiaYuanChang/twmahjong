"""Normal structure matrix, stable evidence and context rejection."""

from functools import cache
from itertools import combinations
from random import Random

import pytest

from twmahjong import TW16MM2025, Game
from twmahjong.core.action import WinAction
from twmahjong.core.event import DrawSource
from twmahjong.core.hand import Hand
from twmahjong.core.lifecycle import replace_player
from twmahjong.core.meld import Meld, MeldKind
from twmahjong.core.phase import Phase
from twmahjong.core.result import WinningGroupKind, WinSource
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState, LastDraw, PendingAddedKong, PendingDiscard, PlayerRuleState, ReactionWindow
from twmahjong.rulesets.tw16_mm_2025 import winning
from twmahjong.rulesets.tw16_mm_2025.catalog import CANONICAL_TILE_CATALOG
from twmahjong.rulesets.tw16_mm_2025.scoring import wait_codes
from twmahjong.rulesets.tw16_mm_2025.winning import WinValidationReason, validate_structure, validate_win

GROUPS = ((0, 1, 2), (12, 13, 14), (40, 41, 42), (80, 81, 82), (108, 109, 110))
PAIR = (120, 121)


def fixture(
    ids: tuple[int, ...],
    melds: tuple[Meld, ...] = (),
    source: WinSource = WinSource.SELF_DRAW,
    flowers: tuple[int, ...] = (),
) -> tuple[GameState, WinAction]:
    state = Game(TW16MM2025(), seed=42).start()
    hand = Hand(concealed_tile_ids=ids, melds=melds, flower_tile_ids=flowers)
    state = replace_player(state, state.player(Seat.SOUTH).model_copy(update={"hand": hand}))
    rob = source is WinSource.ROB_KONG
    trigger = (
        PendingAddedKong(player=Seat.EAST, meld_index=0, tile_instance_id=121, event_sequence=10)
        if rob
        else PendingDiscard(player=Seat.EAST, tile_instance_id=121, event_sequence=10)
    )
    state = state.model_copy(
        update={
            "round": state.round.model_copy(
                update={
                    "phase": Phase.SELF_ACTION if source is WinSource.SELF_DRAW else Phase.REACTION,
                    "turn": Seat.SOUTH,
                    "initial_dealer_tile_instance_id": None,
                    "last_draw": LastDraw(player=Seat.SOUTH, tile_instance_id=121, source=DrawSource.LIVE_WALL),
                    "pending_discard": None if rob else trigger,
                    "pending_added_kong": trigger if rob else None,
                    "reaction_window": ReactionWindow(trigger_event_sequence=10, eligible_actors=(Seat.SOUTH,)),
                }
            )
        }
    )
    return state, WinAction(actor=Seat.SOUTH, source=source, winning_tile_instance_id=121)


@pytest.mark.parametrize("count", range(6))
@pytest.mark.parametrize("source", tuple(WinSource))
@pytest.mark.parametrize("kind", [MeldKind.PON, MeldKind.CONCEALED_KONG, MeldKind.EXPOSED_KONG, MeldKind.ADDED_KONG])
def test_meld_count_source_and_flower_matrix(count: int, source: WinSource, kind: MeldKind) -> None:
    melds = tuple(
        Meld(
            kind=kind,
            tile_instance_ids=(*group, group[-1] + 1) if kind is not MeldKind.PON else group,
            claimed_from=None if kind is MeldKind.CONCEALED_KONG else Seat.NORTH,
            claimed_tile_instance_id=None if kind is MeldKind.CONCEALED_KONG else group[-1],
        )
        for group in GROUPS[:count]
    )
    ids = (*tuple(i for group in GROUPS[count:] for i in group), *(PAIR if source is WinSource.SELF_DRAW else PAIR[:1]))
    state, action = fixture(ids, melds, source, tuple(range(136, 144)))
    before = state.model_dump_json()
    result = validate_win(state, action)
    assert result.legal
    assert result.decompositions
    for decomposition in result.decompositions:
        assert len(decomposition.groups) == 5
        assert decomposition.pair_tile_instance_ids == PAIR
        all_ids = (
            *decomposition.pair_tile_instance_ids,
            *(i for g in decomposition.groups for i in g.tile_instance_ids),
        )
        assert set(all_ids) == {*ids, 121, *(i for m in melds for i in m.tile_instance_ids)}
        assert len(all_ids) == len(set(all_ids))
    assert state.model_dump_json() == before
    reversed_state = replace_player(
        state,
        state.player(Seat.SOUTH).model_copy(
            update={
                "hand": state.player(Seat.SOUTH).hand.model_copy(update={"concealed_tile_ids": tuple(reversed(ids))})
            }
        ),
    )
    assert validate_win(reversed_state, action) == result


@pytest.mark.parametrize("source", tuple(WinSource))
def test_sequence_triplet_ambiguity_retains_all_evidence(source: WinSource) -> None:
    # m111222333 can be three triplets or three sequences, plus two other triplets and a pair.
    ids = (0, 1, 2, 4, 5, 6, 8, 9, 10, 80, 81, 82, 108, 109, 110, 120)
    state, action = fixture((*ids, 121) if source is WinSource.SELF_DRAW else ids, source=source)
    result = validate_win(state, action)
    assert result.legal
    assert {sum(g.kind is WinningGroupKind.SEQUENCE for g in d.groups) for d in result.decompositions} == {0, 3}
    assert validate_win(state, action) == result


@pytest.mark.parametrize(
    "ids,reason",
    [
        ((0, 1, 2), WinValidationReason.INVALID_CONTEXT),
        ((*tuple(i for g in GROUPS for i in g), 121), WinValidationReason.INVALID_TILE_COUNT),
        ((*tuple(i for g in GROUPS for i in g), 136, 121), WinValidationReason.INVALID_TILES),
        ((*tuple(i for g in GROUPS for i in g), 121, 121), WinValidationReason.INVALID_TILES),
        ((0, 1, 4, 5, 8, 9, 36, 37, 48, 49, 60, 61, 72, 73, 84, 85, 121), WinValidationReason.NO_STRUCTURE),
    ],
)
def test_near_misses_and_unratified_special_hands(ids: tuple[int, ...], reason: WinValidationReason) -> None:
    state, action = fixture(ids)
    result = validate_win(state, action)
    assert not result.legal and result.reason is reason and not result.decompositions


def test_restriction_and_wrong_context_reasons() -> None:
    ids = (*tuple(i for g in GROUPS for i in g), *PAIR)
    state, action = fixture(ids)
    blocked = replace_player(
        state, state.player(Seat.SOUTH).model_copy(update={"rule_state": PlayerRuleState(passed_win=True)})
    )
    assert validate_win(blocked, action).reason is WinValidationReason.PASSED_WIN
    for phase in (Phase.DRAW, Phase.ROUND_END, Phase.GAME_END):
        wrong = state.model_copy(update={"round": state.round.model_copy(update={"phase": phase})})
        assert validate_win(wrong, action).reason is WinValidationReason.INVALID_CONTEXT
    assert (
        validate_win(state, action.model_copy(update={"source": WinSource.ROB_KONG})).reason
        is WinValidationReason.INVALID_CONTEXT
    )


def test_malformed_existing_meld_rejected() -> None:
    meld = Meld(kind=MeldKind.CHI, tile_instance_ids=(0, 4, 16), claimed_from=Seat.NORTH, claimed_tile_instance_id=16)
    state, action = fixture((*tuple(i for g in GROUPS[1:] for i in g), *PAIR), (meld,))
    assert validate_win(state, action).reason is WinValidationReason.INVALID_MELD


def test_claimed_triplet_is_exposed_for_future_scoring() -> None:
    # Win on the third north; pair is east. No source-based classification is lost.
    ids = (0, 1, 2, 12, 13, 14, 40, 41, 42, 80, 81, 82, 108, 109, 120, 122)
    state, action = fixture(ids, source=WinSource.DISCARD)
    result = validate_win(state, action)
    assert result.legal
    for d in result.decompositions:
        north = next(g for g in d.groups if 121 in g.tile_instance_ids)
        assert north.kind is WinningGroupKind.TRIPLET and not north.concealed
        assert all(g.concealed for g in d.groups if g is not north)


def test_identical_copies_do_not_multiply_evidence() -> None:
    # m2/m3/m4 x4 plus m5 x3 has a few semantic splits but thousands of physical permutations.
    ids = (*range(4, 16), 16, 17, 18, *PAIR)
    state, action = fixture(ids)
    result = validate_win(state, action)
    semantic = {
        tuple((g.kind, tuple(state.tile(i).tile.code for i in g.tile_instance_ids)) for g in d.groups)
        for d in result.decompositions
    }
    assert result.legal and len(result.decompositions) == len(semantic)


def _exhaustive_structure(ids: tuple[int, ...]) -> bool:
    """Try every physical pair and every triple that covers the first remaining tile."""
    catalog = CANONICAL_TILE_CATALOG.physical_tiles
    codes = tuple(catalog[tile_id].tile.code for tile_id in ids)

    @cache
    def melds(remaining: tuple[str, ...]) -> bool:
        if not remaining:
            return True
        for left, right in combinations(range(1, len(remaining)), 2):
            first, second, third = sorted((remaining[0], remaining[left], remaining[right]))
            sequence = (
                first[0] in "mps"
                and len(first) == len(second) == len(third) == 2
                and first[0] == second[0] == third[0]
                and int(first[1]) + 1 == int(second[1]) == int(third[1]) - 1
            )
            if (sequence or first == second == third) and melds(
                tuple(code for index, code in enumerate(remaining) if index not in (0, left, right))
            ):
                return True
        return False

    return any(
        codes[left] == codes[right]
        and melds(tuple(code for index, code in enumerate(codes) if index not in (left, right)))
        for left, right in combinations(range(len(codes)), 2)
    )


def test_tw16_mm_2025_v2_structure_and_waits_match_exhaustive_search(monkeypatch: pytest.MonkeyPatch) -> None:
    state = Game(TW16MM2025(), seed=0).start()
    catalog = CANONICAL_TILE_CATALOG.physical_tiles
    open_melds = tuple(
        Meld(kind=MeldKind.PON, tile_instance_ids=group, claimed_from=Seat.NORTH, claimed_tile_instance_id=group[-1])
        for group in GROUPS
    )
    cases = [
        ((0, 1, 2, 4, 5, 6, 8, 9, 10, 80, 81, 82, 108, 109, 110, *PAIR), ()),
        ((*range(4, 16), 16, 17, 18, *PAIR), ()),
        ((*tuple(i for group in GROUPS[:4] for i in group), 120, 121, 122, 123, 128), ()),
        ((0, 28, 32, *tuple(i for group in GROUPS[1:] for i in group), *PAIR), ()),
        (PAIR, open_melds),
        ((120, 124), open_melds),
    ]
    rng = Random(42)
    for _ in range(24):
        # Generate wins with a suited pair, near misses one tile away, and arbitrary concealed hands.
        triplets = [(code * 4, code * 4 + 1, code * 4 + 2) for code in rng.sample(range(9, 34), 3)]
        start = rng.randrange(7)
        sequence = tuple(rank * 4 for rank in range(start, start + 3))
        pair_rank = rng.randrange(9)
        ids = (*triplets[0], *triplets[1], *triplets[2], *sequence, *(tile + 1 for tile in sequence))
        complete = (*ids, pair_rank * 4 + 2, pair_rank * 4 + 3)
        replacement = rng.choice([tile for tile in range(136) if tile not in complete])
        cases.extend(((complete, ()), ((*complete[:-1], replacement), ()), (tuple(rng.sample(range(136), 17)), ())))

    def expected_structure(ids: tuple[int, ...]) -> bool:
        counts = [0] * 34
        for tile_id in ids:
            counts[tile_id // 4] += 1
        expected = _exhaustive_structure(ids)
        assert winning._has_valid_structure_counts(counts) is expected
        return expected

    for index, (ids, melds) in enumerate(cases):
        source = tuple(WinSource)[index % len(WinSource)]
        before = ids[:-1]
        hand = Hand(concealed_tile_ids=ids if source is WinSource.SELF_DRAW else before, melds=melds)
        action = WinAction(actor=Seat.SOUTH, source=source, winning_tile_instance_id=ids[-1])
        result = validate_structure(catalog, hand, action)
        assert result.legal is expected_structure(ids)
        with monkeypatch.context() as original_search:
            original_search.setattr(winning, "_has_valid_structure_counts", lambda counts: True)
            assert validate_structure(catalog, hand, action) == result

        occupied = {*before, *(tile_id for meld in melds for tile_id in meld.tile_instance_ids)}
        options: dict[str, int] = {}
        for tile in catalog:
            if not tile.tile.is_flower and tile.instance_id not in occupied:
                options.setdefault(tile.tile.code, tile.instance_id)
        expected_waits = tuple(
            code for code, tile_id in sorted(options.items()) if expected_structure((*before, tile_id))
        )
        hand_state = replace_player(state, state.player(action.actor).model_copy(update={"hand": hand}))
        assert wait_codes(hand_state, action) == expected_waits
