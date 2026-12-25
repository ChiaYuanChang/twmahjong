"""Independent DEC-011 pattern families over validated winning evidence."""

from pydantic import Field

from twmahjong.core.event import DrawSource
from twmahjong.core.meld import MeldKind
from twmahjong.core.model import DomainModel
from twmahjong.core.result import PatternResult, WinningGroupKind, WinningResult, WinSource
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState
from twmahjong.core.tile import TileFamily

PATTERN_TAI = {
    "concealed_hand": 1,
    "self_draw": 1,
    "concealed_self_draw_bonus": 1,
    "seat_wind": 1,
    "round_wind": 1,
    "dragon_triplet": 1,
    "matching_flower": 1,
    "single_wait": 1,
    "rob_kong": 1,
    "supplement_win": 1,
    "last_live_draw": 1,
    "last_discard": 1,
    "half_exposed_self_draw": 1,
    "fully_exposed_discard": 2,
    "all_sequences": 2,
    "season_set": 2,
    "plant_set": 2,
    "three_concealed_triplets": 2,
    "all_triplets": 4,
    "little_three_dragons": 4,
    "half_flush": 4,
    "four_concealed_triplets": 5,
    "five_concealed_triplets": 8,
    "big_three_dragons": 8,
    "little_four_winds": 8,
    "pure_flush": 8,
    "all_flowers": 8,
    "heavenly_win": 16,
    "earthly_win": 16,
    "human_win": 16,
    "all_honors": 16,
    "big_four_winds": 16,
}
SEASONS = ("spring", "summer", "autumn", "winter")
PLANTS = ("plum", "orchid", "chrysanthemum", "bamboo_flower")


class PatternContext(DomainModel):
    """Validated decomposition plus the complete semantic wait set before winning."""

    state: GameState = Field(description="Unmodified pre-win state.")
    winning: WinningResult = Field(description="Validated winning decomposition and source.")
    wait_codes: tuple[str, ...] = Field(description="All possible normal-win tile codes before winning.")


class PatternCandidate(PatternResult):
    """One independently satisfied predicate, before exclusions."""

    evidence: tuple[str, ...] = Field(min_length=1, description="Semantic facts supporting the predicate.")


def _candidate(pattern_id: str, *evidence: str) -> PatternCandidate:
    return PatternCandidate(pattern_id=pattern_id, tai=PATTERN_TAI[pattern_id.split(":")[0]], evidence=evidence)


def detect_access(context: PatternContext) -> tuple[PatternCandidate, ...]:
    """Concealment, winning source, exposure, and semantic wait predicates."""
    state, win = context.state, context.winning
    melds = state.player(win.winner).hand.melds
    concealed = all(m.kind is MeldKind.CONCEALED_KONG for m in melds)
    self_draw = win.source is WinSource.SELF_DRAW
    result = []
    if concealed:
        result.append(_candidate("concealed_hand", "no exposed melds"))
    if self_draw:
        result.append(_candidate("self_draw", win.source.value))
    if concealed and self_draw:
        result.append(_candidate("concealed_self_draw_bonus", "concealed hand and self draw"))
    if len(context.wait_codes) == 1:
        result.append(_candidate("single_wait", *context.wait_codes))
    if win.source is WinSource.ROB_KONG:
        result.append(_candidate("rob_kong", "added-kong winning tile"))
    if len(melds) == 5 and all(m.kind is not MeldKind.CONCEALED_KONG for m in melds):
        result.append(
            _candidate("half_exposed_self_draw" if self_draw else "fully_exposed_discard", "five exposed melds")
        )
    return tuple(result)


def detect_timing(context: PatternContext) -> tuple[PatternCandidate, ...]:
    """First-turn and final/replacement draw predicates; no exclusions here."""
    state, win = context.state, context.winning
    last = state.round.last_draw
    self_draw = win.source is WinSource.SELF_DRAW
    no_melds = not any(p.hand.melds for p in state.players)
    result = []
    if self_draw and last is not None and last.player is win.winner:
        if last.source is not DrawSource.LIVE_WALL:
            result.append(_candidate("supplement_win", last.source.value))
        elif not state.round.wall.remaining_tile_ids and state.round.initial_dealer_tile_instance_id is None:
            result.append(_candidate("last_live_draw", "empty wall after live draw"))
    pending = state.round.pending_discard
    if (
        win.source is WinSource.DISCARD
        and pending is not None
        and last is not None
        and last.player is pending.player
        and last.source is DrawSource.LIVE_WALL
        and not state.round.wall.remaining_tile_ids
    ):
        result.append(_candidate("last_discard", "discard after final live draw"))
    if no_melds:
        if (
            self_draw
            and win.winner is state.round.dealer
            and state.round.initial_dealer_tile_instance_id == win.winning_tile_instance_id
        ):
            result.append(_candidate("heavenly_win", "dealer extra dealt tile before any action"))
        # The first live draw includes its flower-replacement chain; no melds rules out a kong replacement.
        if (
            self_draw
            and win.winner is not state.round.dealer
            and last is not None
            and last.player is win.winner
            and not state.player(win.winner).discards
        ):
            result.append(_candidate("earthly_win", f"first nondealer draw before calls ({last.source.value})"))
        if (
            win.source is WinSource.DISCARD
            and win.winner is not state.round.dealer
            and pending is not None
            and pending.player is state.round.dealer
            and sum(len(p.discards) for p in state.players) == 1
        ):
            result.append(_candidate("human_win", "dealer first discard before calls"))
    return tuple(result)


def detect_flowers(context: PatternContext) -> tuple[PatternCandidate, ...]:
    """Flower ownership independently satisfies matching, set, and eight-flower predicates."""
    state, win = context.state, context.winning
    codes = {state.tile(i).tile.code for i in state.player(win.winner).hand.flower_tile_ids}
    offset = (tuple(Seat).index(win.winner) - tuple(Seat).index(state.round.dealer)) % 4
    result = [
        _candidate(f"matching_flower:{code}", code) for code in (SEASONS[offset], PLANTS[offset]) if code in codes
    ]
    for pattern_id, required in (("season_set", SEASONS), ("plant_set", PLANTS), ("all_flowers", (*SEASONS, *PLANTS))):
        if set(required) <= codes:
            result.append(_candidate(pattern_id, *required))
    return tuple(result)


def detect_structure(context: PatternContext) -> tuple[PatternCandidate, ...]:
    """Decomposition predicates, including independent overlapping concealed-triplet counts."""
    state, win = context.state, context.winning
    groups = win.decomposition.groups
    pair = state.tile(win.decomposition.pair_tile_instance_ids[0]).tile
    triplets = tuple(g for g in groups if g.kind is not WinningGroupKind.SEQUENCE)
    codes = {state.tile(g.tile_instance_ids[0]).tile.code for g in triplets}
    ids = (*win.decomposition.pair_tile_instance_ids, *(i for g in groups for i in g.tile_instance_ids))
    tiles = tuple(state.tile(i).tile for i in ids)
    suits = {tile.family for tile in tiles if tile.is_suited}
    honors = any(not tile.is_suited for tile in tiles)
    result = []

    def add(pattern_id: str, satisfied: bool, *evidence: str) -> None:
        if satisfied:
            result.append(_candidate(pattern_id, *evidence))

    seat_wind = tuple(Seat)[(tuple(Seat).index(win.winner) - tuple(Seat).index(state.round.dealer)) % 4].value
    add("seat_wind", seat_wind in codes, seat_wind)
    add("round_wind", state.round.round_wind.value in codes, state.round.round_wind.value)
    dragons = codes & {"red", "green", "white"}
    winds = codes & {s.value for s in Seat}
    result.extend(_candidate(f"dragon_triplet:{code}", code) for code in sorted(dragons))
    concealed = sum(g.concealed for g in triplets)
    for pattern_id, count in (
        ("three_concealed_triplets", 3),
        ("four_concealed_triplets", 4),
        ("five_concealed_triplets", 5),
    ):
        add(pattern_id, concealed >= count, f"{concealed} concealed triplets/kongs")
    add("all_triplets", len(triplets) == 5, "five triplets/kongs")
    add("little_three_dragons", len(dragons) == 2 and pair.family is TileFamily.DRAGON, *sorted(dragons), pair.code)
    add("big_three_dragons", len(dragons) == 3, *sorted(dragons))
    add("little_four_winds", len(winds) == 3 and pair.family is TileFamily.WIND, *sorted(winds), pair.code)
    add("big_four_winds", len(winds) == 4, *sorted(winds))
    add("half_flush", len(suits) == 1 and honors, "one suit and honors")
    add("pure_flush", len(suits) == 1 and not honors, "one suit without honors")
    add("all_honors", not suits, "only honors")
    add(
        "all_sequences",
        not triplets
        and pair.is_suited
        and not honors
        and not state.player(win.winner).hand.flower_tile_ids
        and win.source is not WinSource.SELF_DRAW
        and len(context.wait_codes) != 1,
        "five sequences, suited pair, no flowers, multiple waits, external win",
    )
    return tuple(result)


DETECTORS = (detect_access, detect_timing, detect_flowers, detect_structure)


def detect_patterns(context: PatternContext) -> tuple[PatternCandidate, ...]:
    """Return the complete unordered-policy candidate catalog in stable ID order."""
    return tuple(sorted((p for detector in DETECTORS for p in detector(context)), key=lambda p: p.pattern_id))
