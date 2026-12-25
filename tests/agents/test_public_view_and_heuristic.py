"""Public information and observation-only decisions for tw16-mm-2025@2."""

import json
from collections import Counter

import pytest

from twmahjong import TW16MM2025, Game
from twmahjong.agents.heuristic import (
    HeuristicAgent,
    PersonalityKind,
    StartingHandEvaluation,
    _claim_improvement,
    big_hand_keep_bonus,
    danger_score,
    evaluate_starting_hand,
    is_dragon_code,
    is_honor_code,
    is_suited_code,
    is_terminal_code,
    structure_score,
)
from twmahjong.agents.public_view import (
    RELATIVE_SEAT_LABELS,
    RelativeSeat,
    build_public_view,
    build_tile_lookup,
    public_view_to_dict,
    relative_seat_for,
)
from twmahjong.agents.qwen import build_visible_info
from twmahjong.core.action import (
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
from twmahjong.core.phase import Phase
from twmahjong.core.result import WinSource
from twmahjong.core.seat import Seat
from twmahjong.observation.events import VisibleTileDrawnPayload
from twmahjong.observation.semantic import Observation
from twmahjong.validation import validate_invariants


def _started_game(seed: int) -> Game:
    game = Game.create(TW16MM2025(), seed=seed)
    game.start()
    return game


@pytest.mark.parametrize("viewer", Seat)
def test_relative_seats_follow_table_order(viewer: Seat) -> None:
    targets = viewer, viewer.next, viewer.next.next, viewer.next.next.next
    relative = tuple(relative_seat_for(viewer, target) for target in targets)
    assert relative == (RelativeSeat.SELF, RelativeSeat.DOWNSTREAM, RelativeSeat.ACROSS, RelativeSeat.UPSTREAM)
    assert tuple(RELATIVE_SEAT_LABELS[position] for position in relative) == ("自家", "下家", "對家", "上家")


@pytest.mark.parametrize("viewer", Seat)
def test_public_view_counts_each_claimed_tile_once_and_preserves_visible_info(viewer: Seat) -> None:
    game = _started_game(9_876_543_210)
    game.apply(DiscardAction(actor=Seat.EAST, tile_instance_id=76))
    pending = build_public_view(game.observe(viewer))
    assert pending.public_visible_counts["s2"] == 1
    assert pending.active_claim_tile == {"kind": "tile_discarded", "actor": "east", "tile_code": "s2"}
    assert pending.estimated_wall_remaining == len(game.state.round.wall.remaining_tile_ids)

    game.apply(next(action for action in game.legal_actions(Seat.SOUTH) if isinstance(action, PonAction)))
    game.advance()
    observation = game.observe(viewer)
    view = build_public_view(observation)
    assert view.public_visible_counts == {"summer": 1, "spring": 1, "winter": 1, "plum": 1, "autumn": 1, "s2": 3}
    assert view.estimated_wall_remaining == len(game.state.round.wall.remaining_tile_ids)
    assert view.active_claim_tile is None
    assert len(view.recent_events) == 12
    assert view.own_concealed_tiles == tuple(sorted(t.tile.code for t in observation.own_concealed_tiles))
    assert view.own_tile_counts == Counter(view.own_concealed_tiles)

    data = public_view_to_dict(view)
    serialized = json.dumps(data)
    assert json.loads(serialized) == data
    for forbidden in ("seed", str(game.state.seed), "game_id", game.state.game_id, "tile_instance_id", "legal_actions"):
        assert forbidden not in serialized
    legacy = build_visible_info(observation)
    for player, old in zip(data["public_players"], legacy.pop("public_players"), strict=True):
        assert set(player) == {
            "seat",
            "score",
            "concealed_tile_count",
            "melds",
            "discard_tiles",
            "flower_tiles",
            "relative_seat",
            "relative_label",
        }
        relative = relative_seat_for(viewer, Seat(player["seat"]))
        assert player == {**old, "relative_seat": relative.value, "relative_label": RELATIVE_SEAT_LABELS[relative]}
    assert {key: data[key] for key in legacy} == legacy


@pytest.mark.parametrize("viewer", Seat)
def test_concealed_kong_and_replacement_are_counted_without_exposing_opponent_draw(viewer: Seat) -> None:
    game = _started_game(26)
    game.apply(next(action for action in game.legal_actions(Seat.EAST) if isinstance(action, ConcealedKongAction)))
    observation = game.observe(viewer)
    view = build_public_view(observation)
    assert view.estimated_wall_remaining == len(game.state.round.wall.remaining_tile_ids)
    assert view.public_visible_counts == {"white": 4, "summer": 1, "orchid": 1}
    if viewer is Seat.EAST:
        assert view.public_players[0].melds == ("concealed_kong white white white white",)
    else:
        assert view.public_players[0].melds == ("concealed_kong white x4",)
        assert view.recent_events[-1].endswith("east tile_drawn")


def test_unknown_catalog_never_uses_opponent_draw_codes() -> None:
    game = _started_game(26)
    game.apply(next(action for action in game.legal_actions(Seat.EAST) if isinstance(action, ConcealedKongAction)))
    observation = game.observe(Seat.WEST)
    event = observation.visible_events[-1]
    assert isinstance(event.payload, VisibleTileDrawnPayload)
    payload = event.payload.model_copy(update={"tile_instance_id": 9999, "tile_code": "hidden"})
    redacted = observation.model_copy(update={"visible_events": (event.model_copy(update={"payload": payload}),)})
    assert 9999 not in build_tile_lookup(None, redacted)
    assert "hidden" not in build_public_view(redacted).model_dump_json()


def test_tile_codes_match_canonical_catalog() -> None:
    for tile in TW16MM2025().tile_catalog.semantic_tiles:
        assert is_suited_code(tile.code) == tile.is_suited
        assert is_honor_code(tile.code) == (not tile.is_suited and not tile.is_flower)
        assert is_dragon_code(tile.code) == (tile.family.value == "dragon")
        assert is_terminal_code(tile.code) == (tile.is_suited and tile.value in ("1", "9"))
    assert not any(is_suited_code(code) for code in ("", "m0", "s10", "pA", "b1"))


@pytest.mark.parametrize(
    ("codes", "expected"),
    [
        ("", 0.0),
        ("m4", 1.0),
        ("m4 m4", 4.0),
        ("m4 m4 m4", 10.0),
        ("east", -0.5),
        ("red red", 4.0),
        ("m4 p5", 2.0),
        ("m4 m5", 5.2),
        ("m4 m6", 3.4),
        ("m4 m5 m6", 10.8),
    ],
)
def test_structure_score(codes: str, expected: float) -> None:
    assert structure_score(codes.split()) == expected


@pytest.mark.parametrize(
    ("codes", "target", "suit"),
    [
        ("m1 m2 m3 m4 m5 m6 m7 m8 m9 m1 m2 m3 p4 p5 s4 s7", "清一色", "m"),
        ("p1 p2 p3 p4 p5 p6 p7 p8 p9 east east west north north s2 s3", "混一色", "p"),
        ("m1 m1 m3 m3 p5 p5 s7 s7 red red m4 m5 p1 s3 s5 west", "碰碰胡", None),
        ("red red green green white white m1 m4 m5 p1 p3 p7 s4 s6 s7 s8", "大三元", None),
        ("red red green green white m1 m4 m5 p1 p3 p7 s4 s6 s7 s8 s9", "小三元", None),
        ("m1 m2 m3 m6 m8 p1 p2 p5 p7 p7 s1 s2 s3 s4 east west", None, None),
    ],
)
def test_opening_strategy(codes: str, target: str | None, suit: str | None) -> None:
    assert evaluate_starting_hand(codes.split()) == StartingHandEvaluation(target=target, target_suit=suit)


def test_target_keep_bonuses() -> None:
    hand = "m2 m2 p3 green".split()
    for target in ("清一色", "混一色"):
        assert big_hand_keep_bonus("m2", hand, target, "m") == 3.0
        assert big_hand_keep_bonus("p3", hand, target, "m") == -2.0
    assert big_hand_keep_bonus("green", hand, "混一色", "m") == 2.0
    assert big_hand_keep_bonus("m2", hand, "碰碰胡", None) == 2.0
    assert big_hand_keep_bonus("p3", hand, "碰碰胡", None) == -1.0
    for target in ("大三元", "小三元"):
        assert big_hand_keep_bonus("green", hand, target, None) == 4.0
        assert big_hand_keep_bonus("m2", hand, target, None) == 0.0


def test_danger_counts_only_public_copies_and_late_live_honors() -> None:
    view = build_public_view(_started_game(42).observe(Seat.EAST)).model_copy(
        update={"public_visible_counts": {"m2": 3, "m3": 4, "east": 1}, "estimated_wall_remaining": 40}
    )
    assert danger_score("m2", view) == danger_score("m3", view) == 0.0
    assert danger_score("red", view) == 4.5
    late = view.model_copy(update={"estimated_wall_remaining": 39})
    assert danger_score("red", late) == 6.5
    assert danger_score("east", late) == 3.0
    assert danger_score("p5", late) == 4.5


def _discard_window(*ids: int) -> Observation:
    observation = _started_game(42).observe(Seat.EAST)
    tiles = TW16MM2025().tile_catalog.physical_tiles
    return observation.model_copy(
        update={
            "own_concealed_tiles": tuple(tiles[i] for i in ids),
            "legal_actions": tuple(DiscardAction(actor=Seat.EAST, tile_instance_id=i) for i in reversed(ids)),
        }
    )


def test_maximizes_structure_discarding_isolated_honor_and_preserving_triplet_and_sequence() -> None:
    observation = _discard_window(0, 1, 2, 44, 48, 52, 108)
    action = HeuristicAgent().choose_action(observation)
    assert action == DiscardAction(actor=Seat.EAST, tile_instance_id=108)


def test_high_defense_prefers_safe_tile_over_canonical_tie() -> None:
    observation = _discard_window(4, 40)
    east, south, west, north = observation.public_players
    south = south.model_copy(update={"discard_tile_ids": (41, 42, 43)})
    observation = observation.model_copy(update={"public_players": (east, south, west, north)})
    assert HeuristicAgent(defense=0.3).choose_action(observation) == DiscardAction(actor=Seat.EAST, tile_instance_id=4)
    assert HeuristicAgent(defense=1.0).choose_action(observation) == DiscardAction(actor=Seat.EAST, tile_instance_id=40)


def test_always_takes_win_and_handles_empty_or_single_action_windows() -> None:
    agent = HeuristicAgent()
    observation = _discard_window(4)
    assert agent.choose_action(observation) == observation.legal_actions[0]
    win = WinAction(actor=Seat.EAST, winning_tile_instance_id=4, source=WinSource.SELF_DRAW)
    assert (
        agent.choose_action(observation.model_copy(update={"legal_actions": (*observation.legal_actions, win)})) == win
    )
    with pytest.raises(ValueError, match="legal action"):
        agent.choose_action(observation.model_copy(update={"legal_actions": ()}))


def test_chi_removes_both_hand_tiles_and_all_triplets_skips_chi() -> None:
    game = _started_game(42)
    game.apply(DiscardAction(actor=Seat.EAST, tile_instance_id=86))
    observation = game.observe(Seat.SOUTH)
    chi = next(
        a for a in observation.legal_actions if isinstance(a, ChiAction) and a.hand_tile_instance_ids == (80, 90)
    )
    hand = {tile.instance_id: tile.tile.code for tile in observation.own_concealed_tiles}
    before = structure_score(tuple(hand.values()))
    # s3 and one s5 are consumed. The second s5 stays in the hand.
    remaining = [code for tile_id, code in hand.items() if tile_id not in (80, 90)]
    expected = structure_score(remaining) - before + 0.5
    assert _claim_improvement(chi, hand, StartingHandEvaluation(), before, 0) == pytest.approx(expected)
    assert _claim_improvement(chi, hand, StartingHandEvaluation(target="碰碰胡"), before, 0) is None
    assert HeuristicAgent(personality=PersonalityKind.AGGRESSIVE).choose_action(observation) == PassAction(
        actor=Seat.SOUTH
    )


def test_pon_kong_scoring_and_suit_exclusions() -> None:
    pon = PonAction(actor=Seat.EAST, hand_tile_instance_ids=(0, 1), claimed_tile_instance_id=3)
    exposed = ExposedKongAction(actor=Seat.EAST, hand_tile_instance_ids=(0, 1, 2), claimed_tile_instance_id=3)
    concealed = ConcealedKongAction(actor=Seat.EAST, tile_instance_ids=(0, 1, 2, 3))
    added = AddedKongAction(actor=Seat.EAST, tile_instance_id=0, meld_index=0)
    strategy = StartingHandEvaluation()
    for action, size, bonus in ((pon, 2, 0), (exposed, 3, 2), (concealed, 4, 2), (added, 1, 2)):
        hand = {i: "m1" for i in range(size)}
        before = structure_score(tuple(hand.values()))
        assert _claim_improvement(action, hand, strategy, before, 1) == bonus - before + 1.0
        for target in ("清一色", "混一色"):
            off_suit = StartingHandEvaluation(target=target, target_suit="p")
            assert _claim_improvement(action, hand, off_suit, before, 1) is None
    pure = StartingHandEvaluation(target="清一色", target_suit="p")
    assert _claim_improvement(pon, {0: "east", 1: "east"}, pure, 4, 0) is None


def test_added_kong_meets_threshold_or_falls_back_to_discard() -> None:
    game = _started_game(41)
    game.apply(DiscardAction(actor=Seat.EAST, tile_instance_id=3))
    game.apply(next(a for a in game.legal_actions(Seat.SOUTH) if isinstance(a, PonAction)))
    game.advance()
    observation = game.observe(Seat.SOUTH)
    kong = next(a for a in observation.legal_actions if isinstance(a, AddedKongAction))
    # Removing the isolated m1 costs 1, the kong adds 2, and one existing meld adds 1.
    assert HeuristicAgent(personality=PersonalityKind.BALANCED).choose_action(observation) == kong
    assert isinstance(HeuristicAgent(personality=PersonalityKind.BIG_HAND).choose_action(observation), DiscardAction)
    game.apply(kong)
    pending = build_public_view(game.observe(Seat.WEST))
    assert pending.active_claim_tile == {"kind": "added_kong_proposed", "actor": "south", "tile_code": "m1"}
    assert pending.public_visible_counts["m1"] == 3
    assert pending.estimated_wall_remaining == len(game.state.round.wall.remaining_tile_ids)
    game.advance()
    committed = build_public_view(game.observe(Seat.WEST))
    assert committed.public_visible_counts["m1"] == 4
    assert committed.estimated_wall_remaining == len(game.state.round.wall.remaining_tile_ids)


def test_abandoned_strategy_resets_only_on_a_new_round() -> None:
    agent = HeuristicAgent()
    opening = build_public_view(_discard_window(0, 1, 4, 5, 8, 9, 12, 16, 20, 24, 28, 32, 40, 52, 72, 80))
    agent._update_strategy(opening)
    assert agent._strategy.target == "清一色"
    agent._update_strategy(opening.model_copy(update={"estimated_wall_remaining": 39}))
    assert agent._strategy.target is None
    agent._update_strategy(opening)
    assert agent._strategy.target is None
    agent._update_strategy(opening.model_copy(update={"round_index": 1}))
    assert agent._strategy.target == "清一色"


def test_dragon_strategy_drops_when_a_required_triplet_is_unavailable() -> None:
    agent = HeuristicAgent()
    opening = build_public_view(_discard_window(124, 125, 128, 129, 132, 133))
    agent._update_strategy(opening)
    assert agent._strategy.target == "大三元"
    agent._update_strategy(opening.model_copy(update={"public_visible_counts": {"red": 2}}))
    assert agent._strategy.target is None


def test_personality_and_defense_are_repeatable() -> None:
    first = HeuristicAgent(835, personality="random")
    second = HeuristicAgent(835, personality="random")
    assert first.personality == second.personality
    assert first.defense == second.defense
    assert 0.0 <= first.defense < 1.0
    assert HeuristicAgent().defense == 0.5
    assert HeuristicAgent(835, personality="random", defense=0.0).defense == 0.0


def _play_game(seed: int) -> tuple[Game, list[SemanticAction]]:
    game = _started_game(seed)
    agents = {
        seat: HeuristicAgent(seed + index, personality=kind, tile_catalog=game.ruleset.tile_catalog)
        for index, (seat, kind) in enumerate(zip(Seat, PersonalityKind, strict=True))
    }
    actions = []
    for _ in range(10_000):
        if game.state.is_terminal:
            return game, actions
        actors = game.current_actor().eligible_actors
        if not actors:
            game.advance()
            continue
        for seat in actors:
            observation = game.observe(seat)
            action = agents[seat].choose_action(observation)
            assert action in observation.legal_actions
            game.apply(action)
            actions.append(action)
    pytest.fail("Game did not reach its terminal phase")


def test_full_four_personality_game_is_deterministic_and_preserves_invariants() -> None:
    first, actions = _play_game(42)
    second, repeated = _play_game(42)
    assert first.state.round.phase is Phase.GAME_END
    assert {action.actor for action in actions} == set(Seat)
    assert validate_invariants(first.state, ruleset=first.ruleset, events=first.events) == ()
    assert repeated == actions
    assert second.state == first.state
    assert second.events == first.events
