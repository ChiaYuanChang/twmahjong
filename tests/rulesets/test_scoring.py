"""DEC-011 catalog coverage, counterexamples, resolution matrix and canonical workflows."""

from itertools import permutations

import pytest

from twmahjong import TW16MM2025, Game
from twmahjong.core.event import DrawSource
from twmahjong.core.hand import Hand
from twmahjong.core.meld import Meld, MeldKind
from twmahjong.core.phase import Phase
from twmahjong.core.result import WinningResult, WinSource
from twmahjong.core.seat import Seat
from twmahjong.core.state import (
    GameState,
    LastDraw,
    PendingAddedKong,
    PendingDiscard,
    PlayerRuleState,
    ReactionWindow,
    WallState,
)
from twmahjong.rulesets.tw16_mm_2025.patterns import (
    DETECTORS,
    PATTERN_TAI,
    PatternCandidate,
    PatternContext,
    detect_patterns,
)
from twmahjong.rulesets.tw16_mm_2025.scoring import (
    EXCLUSIONS,
    INCOMPATIBLE,
    combine_patterns,
    excludes,
    score_win,
    wait_codes,
)
from twmahjong.rulesets.tw16_mm_2025.winning import validate_structure, validate_win, winning_action

BASE = ("m1 m2 m3", "m4 m5 m6", "p2 p3 p4", "p7 p7 p7", "s5 s6 s7", "p9 p9")
TRIPLETS = ("m1 m1 m1", "m4 m4 m4", "p2 p2 p2", "s3 s3 s3", "east east east", "north north")


def scoring_state(
    groups: tuple[str, ...] = BASE,
    *,
    source: WinSource = WinSource.SELF_DRAW,
    winner: Seat = Seat.SOUTH,
    dealer: Seat = Seat.EAST,
    exposed: tuple[int, ...] = (),
    flowers: tuple[str, ...] = (),
    winning_code: str | None = None,
    timing: str = "ordinary",
) -> GameState:
    """Allocate each physical instance exactly once and retain real winning validation."""
    state = Game(TW16MM2025(), seed=42).start()
    used: set[int] = set()

    def take(code: str) -> int:
        tile = next(t.instance_id for t in state.tiles if t.tile.code == code and t.instance_id not in used)
        used.add(tile)
        return tile

    physical = tuple(tuple(take(code) for code in group.split()) for group in groups)
    flower_ids = tuple(take(code) for code in flowers)
    winning = next(
        (i for group in physical for i in group if state.tile(i).tile.code == winning_code), physical[-1][-1]
    )
    melds = tuple(
        Meld(
            kind=MeldKind.CHI if len({state.tile(i).tile.code for i in physical[index]}) > 1 else MeldKind.PON,
            tile_instance_ids=physical[index],
            claimed_from=Seat.NORTH,
            claimed_tile_instance_id=physical[index][-1],
        )
        for index in exposed
    )
    concealed = tuple(
        i
        for index, group in enumerate(physical)
        if index not in exposed
        for i in group
        if source is WinSource.SELF_DRAW or i != winning
    )
    assert winning in concealed or source is not WinSource.SELF_DRAW
    payer = next(s for s in Seat if s is not winner)
    if timing == "human":
        payer = dealer
    discards = {s: () for s in Seat}
    if timing == "ordinary":
        discards[winner] = (next(i for i in range(136) if i not in used),)
        used.update(discards[winner])
    if source is WinSource.DISCARD:
        discards[payer] += (winning,)
    players = tuple(
        p.model_copy(
            update={
                "hand": Hand(
                    concealed_tile_ids=concealed if p.seat is winner else (),
                    melds=melds if p.seat is winner else (),
                    flower_tile_ids=flower_ids if p.seat is winner else (),
                ),
                "discards": discards[p.seat],
            }
        )
        for p in state.players
    )
    if source is WinSource.ROB_KONG:
        # The declarer's pon remains physical; only the proposed fourth tile will move.
        code = state.tile(winning).tile.code
        pon_ids = tuple(t.instance_id for t in state.tiles if t.tile.code == code and t.instance_id not in used)
        assert len(pon_ids) == 3
        used.update(pon_ids)
        pon = Meld(
            kind=MeldKind.PON, tile_instance_ids=pon_ids, claimed_from=Seat.NORTH, claimed_tile_instance_id=pon_ids[-1]
        )
        players = tuple(
            p.model_copy(update={"hand": Hand(concealed_tile_ids=(winning,), melds=(pon,))}) if p.seat is payer else p
            for p in players
        )
    pending = (
        PendingDiscard(player=payer, tile_instance_id=winning, event_sequence=10)
        if source is WinSource.DISCARD
        else None
    )
    added = (
        PendingAddedKong(player=payer, tile_instance_id=winning, meld_index=0, event_sequence=10)
        if source is WinSource.ROB_KONG
        else None
    )
    draw_source = DrawSource.FLOWER_REPLACEMENT if timing == "supplement" else DrawSource.LIVE_WALL
    wall = () if timing == "last" else tuple(i for i in range(144) if i not in used)
    return state.model_copy(
        update={
            "players": players,
            "round": state.round.model_copy(
                update={
                    "dealer": dealer,
                    "turn": winner if source is WinSource.SELF_DRAW else payer,
                    "phase": Phase.SELF_ACTION if source is WinSource.SELF_DRAW else Phase.REACTION,
                    "initial_dealer_tile_instance_id": winning if timing == "heavenly" else None,
                    "last_draw": LastDraw(
                        player=winner if source is WinSource.SELF_DRAW else payer,
                        tile_instance_id=winning,
                        source=draw_source,
                    ),
                    "wall": WallState(remaining_tile_ids=wall),
                    "pending_discard": pending,
                    "pending_added_kong": added,
                    "reaction_window": None
                    if source is WinSource.SELF_DRAW
                    else ReactionWindow(trigger_event_sequence=10, eligible_actors=(winner,)),
                }
            ),
        }
    )


def context(state: GameState, winner: Seat = Seat.SOUTH) -> PatternContext:
    action = winning_action(state, winner)
    validation = validate_win(state, action)
    assert validation.legal
    trigger = state.round.pending_discard or state.round.pending_added_kong
    return PatternContext(
        state=state,
        winning=WinningResult(
            winner=winner,
            source=action.source,
            winning_tile_instance_id=action.winning_tile_instance_id,
            decomposition=validation.decompositions[0],
            payer=None if action.source is WinSource.SELF_DRAW else trigger.player,
        ),
        wait_codes=wait_codes(state, action),
    )


def ids(context: PatternContext) -> set[str]:
    return {p.pattern_id for p in detect_patterns(context)}


def catalog_contexts() -> tuple[PatternContext, ...]:
    cases = [
        scoring_state(),
        scoring_state(source=WinSource.DISCARD),
        scoring_state(TRIPLETS),
        scoring_state(TRIPLETS, source=WinSource.DISCARD),
        scoring_state(TRIPLETS, exposed=(0, 1, 2, 3, 4)),
        scoring_state(TRIPLETS, exposed=(0, 1, 2, 3, 4), source=WinSource.DISCARD),
        scoring_state(
            flowers=("spring", "summer", "autumn", "winter", "plum", "orchid", "chrysanthemum", "bamboo_flower")
        ),
        scoring_state(("red red red", "green green green", "m1 m2 m3", "p4 p5 p6", "s1 s2 s3", "white white")),
        scoring_state(("red red red", "green green green", "white white white", "m1 m2 m3", "p4 p5 p6", "s9 s9")),
        scoring_state(("east east east", "south south south", "west west west", "m1 m2 m3", "p4 p5 p6", "north north")),
        scoring_state(
            ("east east east", "south south south", "west west west", "north north north", "red red red", "white white")
        ),
        scoring_state(("m1 m2 m3", "m4 m5 m6", "m7 m8 m9", "m1 m1 m1", "east east east", "m9 m9")),
        scoring_state(("m1 m2 m3", "m4 m5 m6", "m7 m8 m9", "m1 m1 m1", "m4 m4 m4", "m9 m9")),
        scoring_state(source=WinSource.ROB_KONG, winning_code="s7"),
        scoring_state(timing="supplement"),
        scoring_state(timing="last"),
        scoring_state(timing="last", source=WinSource.DISCARD),
        scoring_state(timing="heavenly", winner=Seat.EAST),
        scoring_state(timing="earthly"),
        scoring_state(timing="human", source=WinSource.DISCARD),
        scoring_state(
            ("m1 m2 m3", "m4 m5 m6", "p2 p3 p4", "p6 p7 p8", "s5 s6 s7", "s9 s9"),
            source=WinSource.DISCARD,
            exposed=(0,),
            winning_code="s7",
        ),
    ]
    return tuple(context(s, s.round.turn if s.round.phase is Phase.SELF_ACTION else Seat.SOUTH) for s in cases)


@pytest.fixture(scope="module")
def catalog() -> tuple[PatternContext, ...]:
    return catalog_contexts()


@pytest.mark.parametrize("pattern", sorted(PATTERN_TAI))
def test_every_canonical_pattern_has_positive_negative_evidence(
    pattern: str, catalog: tuple[PatternContext, ...]
) -> None:
    hits = [c for c in catalog if any(p.split(":")[0] == pattern for p in ids(c))]
    misses = [c for c in catalog if all(p.split(":")[0] != pattern for p in ids(c))]
    assert hits, f"missing positive fixture: {pattern}"
    assert misses, f"missing counterexample: {pattern}"
    for c in hits:
        before = c.model_dump_json()
        detected = detect_patterns(c)
        assert all(p.evidence and p.tai == PATTERN_TAI[p.pattern_id.split(":")[0]] for p in detected)
        for order in permutations(DETECTORS):
            assert sorted((p for detector in order for p in detector(c)), key=lambda p: p.pattern_id) == list(detected)
        assert c.model_dump_json() == before


def candidate(pattern: str) -> PatternCandidate:
    return PatternCandidate(pattern_id=pattern, tai=PATTERN_TAI[pattern.split(":")[0]], evidence=("matrix fixture",))


@pytest.mark.parametrize(
    "patterns,expected,total",
    [
        (
            ("concealed_hand", "self_draw", "concealed_self_draw_bonus"),
            ("concealed_hand", "concealed_self_draw_bonus", "self_draw"),
            3,
        ),
        (("three_concealed_triplets", "four_concealed_triplets"), ("four_concealed_triplets",), 5),
        (
            ("five_concealed_triplets", "all_triplets", "concealed_hand", "concealed_self_draw_bonus", "self_draw"),
            ("five_concealed_triplets", "self_draw"),
            9,
        ),
        (("big_three_dragons", "dragon_triplet:red", "dragon_triplet:white"), ("big_three_dragons",), 8),
        (("little_three_dragons", "dragon_triplet:red"), ("little_three_dragons",), 4),
        (("big_four_winds", "seat_wind", "round_wind"), ("big_four_winds",), 16),
        (("little_four_winds", "seat_wind", "round_wind"), ("little_four_winds", "round_wind", "seat_wind"), 10),
        (("all_honors", "all_triplets"), ("all_honors",), 16),
        (
            ("all_flowers", "season_set", "plant_set", "matching_flower:spring", "matching_flower:plum"),
            ("all_flowers",),
            8,
        ),
        (("season_set", "matching_flower:spring", "matching_flower:plum"), ("matching_flower:plum", "season_set"), 3),
        (("plant_set", "matching_flower:plum", "matching_flower:spring"), ("matching_flower:spring", "plant_set"), 3),
        (("fully_exposed_discard", "concealed_hand"), ("fully_exposed_discard",), 2),
        (("half_exposed_self_draw", "concealed_hand"), ("half_exposed_self_draw",), 1),
        (("heavenly_win", "concealed_hand", "self_draw", "supplement_win"), ("heavenly_win",), 16),
        (("earthly_win", "concealed_self_draw_bonus", "last_live_draw"), ("earthly_win",), 16),
        (("human_win", "last_discard", "concealed_hand"), ("human_win",), 16),
        ((), (), 0),
    ],
)
def test_exclusion_matrix_and_all_input_permutations(
    patterns: tuple[str, ...], expected: tuple[str, ...], total: int
) -> None:
    baseline = combine_patterns(Seat.SOUTH, tuple(candidate(p) for p in patterns))
    assert tuple(p.pattern_id for p in baseline.patterns) == expected
    assert baseline.total_tai == total
    assert {p.pattern_id for p in baseline.exclusions} == set(patterns) - set(expected)
    for order in permutations(patterns):
        assert combine_patterns(Seat.SOUTH, tuple(candidate(p) for p in order)) == baseline


def test_no_cap_and_invalid_candidates() -> None:
    assert (
        combine_patterns(
            Seat.EAST, tuple(candidate(p) for p in ("heavenly_win", "all_honors", "big_four_winds"))
        ).total_tai
        == 48
    )
    for values in (
        (candidate("self_draw"),) * 2,
        (candidate("rob_kong"), candidate("last_discard")),
        (candidate("big_three_dragons"), candidate("little_three_dragons")),
        (candidate("pure_flush"), candidate("half_flush")),
        (PatternCandidate(pattern_id="invented", tai=1, evidence=("x",)),),
        (candidate("self_draw").model_copy(update={"tai": -1}),),
    ):
        with pytest.raises(ValueError):
            combine_patterns(Seat.SOUTH, values)


def test_exclusion_graph_is_closed_acyclic_and_disjoint_from_invalid_pairs() -> None:
    # Closure makes the single-pass resolution in combine_patterns exact.
    ids = [p for p in PATTERN_TAI if p not in ("dragon_triplet", "matching_flower")]
    ids += [f"dragon_triplet:{c}" for c in ("red", "green", "white")]
    ids += [f"matching_flower:{c}" for c in ("spring", "summer", "autumn", "winter")]
    ids += [f"matching_flower:{c}" for c in ("plum", "orchid", "chrysanthemum", "bamboo_flower")]
    for dominator in EXCLUSIONS:
        assert not excludes(dominator, dominator)
        for middle in (p for p in ids if excludes(dominator, p)):
            assert all(excludes(dominator, t) for t in ids if excludes(middle, t)), (dominator, middle)
            assert not excludes(middle, dominator)
            # Mutually exclusive pairs are rejected, so an edge between them could never apply.
            assert not any({dominator, middle} <= group for group in INCOMPATIBLE)


def test_excluded_by_is_highest_tai_retained_dominator() -> None:
    patterns = (
        "earthly_win",
        "five_concealed_triplets",
        "four_concealed_triplets",
        "three_concealed_triplets",
        "all_triplets",
        "concealed_hand",
        "concealed_self_draw_bonus",
        "self_draw",
    )
    result = combine_patterns(Seat.EAST, tuple(candidate(p) for p in patterns))
    assert {e.pattern_id: e.excluded_by for e in result.exclusions} == {
        "all_triplets": "five_concealed_triplets",
        # Version 1 picked five_concealed_triplets here (last ID); version 2 picks the 16-tai dominator.
        "concealed_hand": "earthly_win",
        "concealed_self_draw_bonus": "earthly_win",
        "four_concealed_triplets": "five_concealed_triplets",
        "self_draw": "earthly_win",
        # four_concealed_triplets also excludes it but is itself excluded, so it never names a reason.
        "three_concealed_triplets": "five_concealed_triplets",
    }


@pytest.mark.parametrize("draw", (DrawSource.FLOWER_REPLACEMENT, DrawSource.KONG_REPLACEMENT))
def test_replacement_that_empties_wall_does_not_qualify_last_discard(draw: DrawSource) -> None:
    state = scoring_state(timing="last", source=WinSource.DISCARD)
    assert "last_discard" in ids(context(state))
    replaced = state.round.last_draw.model_copy(update={"source": draw})
    state = state.model_copy(update={"round": state.round.model_copy(update={"last_draw": replaced})})
    assert "last_discard" not in ids(context(state))


def test_structure_search_matches_validate_win_and_ignores_context(catalog: tuple[PatternContext, ...]) -> None:
    for c in catalog:
        action = winning_action(c.state, c.winning.winner)
        hand = c.state.player(action.actor).hand
        assert validate_structure(c.state.tiles, hand, action) == validate_win(c.state, action)
    state = scoring_state(TRIPLETS)
    action = winning_action(state, Seat.SOUTH)
    blocked = state.model_copy(
        update={
            "players": tuple(
                p.model_copy(update={"rule_state": PlayerRuleState(passed_win=True)}) for p in state.players
            ),
            "round": state.round.model_copy(update={"phase": Phase.REACTION, "turn": Seat.WEST, "last_draw": None}),
        }
    )
    assert winning_action(blocked, Seat.SOUTH) is None
    assert wait_codes(blocked, action) == wait_codes(state, action) == ("north",)


def test_ordinary_three_tai_and_called_sequences_workflows() -> None:
    state = scoring_state(winning_code="s7")
    assert wait_codes(state, winning_action(state, Seat.SOUTH)) == ("s4", "s7")
    before = state.model_dump_json()
    score = score_win(state, Seat.SOUTH)
    assert score.total_tai == 3
    assert {p.pattern_id for p in score.patterns} == {"concealed_hand", "self_draw", "concealed_self_draw_bonus"}
    assert state.model_dump_json() == before
    state = scoring_state(
        ("m1 m2 m3", "m4 m5 m6", "p2 p3 p4", "p6 p7 p8", "s5 s6 s7", "s9 s9"),
        source=WinSource.DISCARD,
        exposed=(0,),
        winning_code="s7",
    )
    assert [(p.pattern_id, p.tai) for p in score_win(state, Seat.SOUTH).patterns] == [("all_sequences", 2)]


def test_maximum_decomposition_and_physical_order_stability() -> None:
    state = scoring_state(("m1 m1 m1", "m2 m2 m2", "m3 m3 m3", "s3 s3 s3", "east east east", "north north"))
    score = score_win(state, Seat.SOUTH)
    assert "five_concealed_triplets" in {p.pattern_id for p in score.patterns}
    player = state.player(Seat.SOUTH)
    reversed_state = state.model_copy(
        update={
            "players": tuple(
                p.model_copy(
                    update={
                        "hand": p.hand.model_copy(
                            update={"concealed_tile_ids": tuple(reversed(player.hand.concealed_tile_ids))}
                        )
                    }
                )
                if p.seat is Seat.SOUTH
                else p
                for p in state.players
            )
        }
    )
    assert score_win(reversed_state, Seat.SOUTH) == score


def test_catalog_ids_and_tai_match_normative_table() -> None:
    import re
    from pathlib import Path

    spec = Path(__file__).resolve().parents[2] / "documents/specs/rulesets/tw16-mm-2025.md"
    table = spec.read_text().split("### Pattern table\n")[1].split("A row whose tai")[0]
    expected = {
        pattern: int(tai) for pattern, tai in re.findall(r"\| `([a-z_]+)` \| [^|]+\| (\d+)(?: each)? \|", table)
    }
    assert expected and PATTERN_TAI == expected


@pytest.mark.parametrize("dealer", tuple(Seat))
@pytest.mark.parametrize("winner", tuple(Seat))
def test_relative_winds_and_every_qualified_flower(dealer: Seat, winner: Seat) -> None:
    flowers = ("spring", "summer", "autumn", "winter", "plum", "orchid", "chrysanthemum", "bamboo_flower")
    state = scoring_state(
        ("east east east", "south south south", "west west west", "north north north", "red red red", "white white"),
        dealer=dealer,
        winner=winner,
        flowers=flowers,
    )
    detected = ids(context(state, winner))
    offset = (tuple(Seat).index(winner) - tuple(Seat).index(dealer)) % 4
    assert {p for p in detected if p.startswith("matching_flower:")} == {
        f"matching_flower:{flowers[offset]}",
        f"matching_flower:{flowers[4 + offset]}",
    }
    assert {"seat_wind", "round_wind", "dragon_triplet:red"} <= detected


@pytest.mark.parametrize("source", (WinSource.SELF_DRAW, WinSource.DISCARD))
def test_concealed_kong_counts_once_and_claimed_triplet_is_exposed(source: WinSource) -> None:
    state = scoring_state(TRIPLETS, source=source, winning_code="m1")
    player = state.player(Seat.SOUTH)
    kong_ids = (12, 13, 14, 15)  # m4, one of the four complete triplets before winning m1
    kong = Meld(kind=MeldKind.CONCEALED_KONG, tile_instance_ids=kong_ids)
    hand = player.hand.model_copy(
        update={
            "concealed_tile_ids": tuple(i for i in player.hand.concealed_tile_ids if i not in kong_ids),
            "melds": (kong,),
        }
    )
    state = state.model_copy(
        update={
            "players": tuple(p.model_copy(update={"hand": hand}) if p.seat is Seat.SOUTH else p for p in state.players)
        }
    )
    c = context(state)
    detected = ids(c)
    assert "concealed_hand" in detected
    assert sum(g.concealed and g.kind.value != "sequence" for g in c.winning.decomposition.groups) == (
        5 if source is WinSource.SELF_DRAW else 4
    )
    assert ("five_concealed_triplets" in detected) == (source is WinSource.SELF_DRAW)


def test_single_wait_counts_semantic_codes_across_all_decompositions() -> None:
    state = scoring_state(TRIPLETS)
    action = winning_action(state, Seat.SOUTH)
    assert wait_codes(state, action) == ("north",)
    # An empty wall does not erase hypothetical semantic waits.
    state = state.model_copy(update={"round": state.round.model_copy(update={"wall": WallState()})})
    assert wait_codes(state, action) == ("north",)


def test_earthly_win_follows_first_draw_flower_replacement() -> None:
    # The fixture's nondealer has no discards: their first live draw was a flower, replaced from the back.
    first_turn = {p.pattern_id for p in score_win(scoring_state(timing="supplement"), Seat.SOUTH).patterns}
    assert "earthly_win" in first_turn and "supplement_win" not in first_turn
    # The same replacement after the winner has already discarded is an ordinary supplement win.
    later = scoring_state()
    replaced = later.round.last_draw.model_copy(update={"source": DrawSource.FLOWER_REPLACEMENT})
    later = later.model_copy(update={"round": later.round.model_copy(update={"last_draw": replaced})})
    later_ids = {p.pattern_id for p in score_win(later, Seat.SOUTH).patterns}
    assert "supplement_win" in later_ids and "earthly_win" not in later_ids


@pytest.mark.parametrize(
    "pattern",
    ("self_draw:", "dragon_triplet", "dragon_triplet:east", "matching_flower:m1", "matching_flower:spring:extra"),
)
def test_reject_noncanonical_qualified_ids(pattern: str) -> None:
    with pytest.raises(ValueError):
        combine_patterns(Seat.SOUTH, (PatternCandidate(pattern_id=pattern, tai=1, evidence=("invalid qualifier",)),))


def test_scoring_result_serializes_without_losing_evidence_or_contract_identity() -> None:
    from twmahjong.core.result import ScoringResult

    score = score_win(scoring_state(), Seat.SOUTH)
    assert all(pattern.evidence for pattern in score.patterns)
    assert ScoringResult.model_validate_json(score.model_dump_json()) == score
