"""Acceptance fixtures for ENGINE-001 through ENGINE-004."""

import json
import os
import random
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import pytest

from twmahjong import TW16MM2025, Game
from twmahjong.core.action import DiscardAction, PassAction
from twmahjong.core.decision import DecisionKind
from twmahjong.core.event import DrawSource, EventKind
from twmahjong.core.exceptions import InvalidActionError, TerminalStateError
from twmahjong.core.hand import Hand
from twmahjong.core.lifecycle import deal, draw, end_exhaustive_draw, end_game, start_round
from twmahjong.core.phase import Phase
from twmahjong.core.result import GameEndReason, RoundEndReason
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState, WallState
from twmahjong.core.wall import WallRNG, build_wall

SEED_42_WALL = (
    117,
    125,
    12,
    62,
    3,
    50,
    48,
    80,
    16,
    97,
    57,
    58,
    130,
    38,
    44,
    64,
    107,
    40,
    135,
    94,
    2,
    75,
    70,
    91,
    142,
    4,
    84,
    109,
    112,
    126,
    7,
    36,
    66,
    55,
    128,
    71,
    21,
    90,
    104,
    108,
    19,
    51,
    52,
    106,
    9,
    113,
    127,
    95,
    92,
    73,
    115,
    86,
    43,
    26,
    116,
    14,
    122,
    8,
    89,
    61,
    85,
    72,
    23,
    118,
    33,
    76,
    121,
    34,
    82,
    101,
    25,
    17,
    39,
    110,
    99,
    29,
    143,
    45,
    18,
    10,
    30,
    123,
    111,
    1,
    140,
    69,
    129,
    15,
    137,
    81,
    59,
    6,
    88,
    79,
    27,
    136,
    78,
    13,
    20,
    139,
    41,
    49,
    96,
    133,
    53,
    42,
    31,
    105,
    100,
    114,
    124,
    46,
    120,
    87,
    131,
    119,
    24,
    63,
    11,
    0,
    47,
    22,
    98,
    93,
    132,
    83,
    28,
    67,
    60,
    68,
    138,
    5,
    56,
    65,
    77,
    74,
    134,
    32,
    102,
    141,
    103,
    37,
    54,
    35,
)


def pass_reactions(game: Game) -> None:
    if game.state.round.phase is Phase.REACTION:
        for seat in game.state.round.reaction_window.pending_actors:
            game.apply(PassAction(actor=seat))


def started(seed: int = 42) -> Game:
    game = Game(TW16MM2025(), seed)
    game.start()
    return game


def assert_conserved(state: GameState) -> None:
    locations = list(state.round.wall.remaining_tile_ids)
    for player in state.players:
        locations.extend(player.hand.concealed_tile_ids)
        locations.extend(player.hand.flower_tile_ids)
        locations.extend(player.discards)
        for meld in player.hand.melds:
            locations.extend(meld.tile_instance_ids)
    # PendingDiscard references a tile already in the discard area, not another location.
    assert sorted(locations) == sorted(tile.instance_id for tile in state.tiles)


def deal_fixture(ids: tuple[int, ...]) -> GameState:
    state = started().state
    players = tuple(p.model_copy(update={"hand": Hand(), "discards": ()}) for p in state.players)
    return state.model_copy(
        update={
            "players": players,
            "next_event_sequence": 0,
            "tiles": tuple(tile for tile in state.tiles if tile.instance_id in ids),
            "round": state.round.model_copy(update={"phase": Phase.DEALING, "wall": WallState(remaining_tile_ids=ids)}),
        }
    )


def test_approved_complete_wall_and_global_rng_isolation() -> None:
    before = random.getstate()
    for _ in range(2):
        wall = build_wall(TW16MM2025().tile_catalog, WallRNG(42))
        assert wall.remaining_tile_ids == SEED_42_WALL
        assert wall.live_front_tile_id == 117
        assert wall.replacement_back_tile_id == 35
        assert sha256(bytes(wall.remaining_tile_ids)).hexdigest() == (
            "2ba38f2845eeed8c3231593c0614030965f4ea30cba6fcdbeb5d29bb7bed0b31"
        )
    game = started()
    game.reset()
    assert random.getstate() == before
    assert build_wall(TW16MM2025().tile_catalog, WallRNG(0)) != wall
    assert build_wall(TW16MM2025().tile_catalog, WallRNG(2**64 - 1)) != wall


def test_fresh_process_full_order() -> None:
    code = (
        "import json; from twmahjong import TW16MM2025; "
        "from twmahjong.core.wall import WallRNG,build_wall; "
        "print(json.dumps(build_wall(TW16MM2025().tile_catalog,WallRNG(42)).remaining_tile_ids))"
    )
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src")}
    for _ in range(2):
        output = subprocess.check_output([sys.executable, "-c", code], env=env, text=True)
        assert tuple(json.loads(output)) == SEED_42_WALL


def test_rejection_sampling_consumes_another_value() -> None:
    rng = WallRNG(42)
    rng._values = (2**64 - 1, 8)
    assert rng.below(3) == 2
    assert rng._values == ()


@pytest.mark.parametrize("seed", [-1, 2**64, True, 1.5, "42", None])
def test_invalid_seed_is_rejected_without_reset_mutation(seed: object) -> None:
    game = started()
    state, events = game.state, game.events
    if seed is None:
        unseeded = Game(TW16MM2025())
        with pytest.raises(ValueError, match="seed"):
            unseeded.start()
    else:
        with pytest.raises(ValueError, match="seed"):
            game.reset(seed)  # type: ignore[arg-type]
        assert game.state is state and game.events is events and game.seed == 42


def test_second_start_is_rejected_without_mutation() -> None:
    game = started()
    state, events = game.state, game.events
    with pytest.raises(ValueError, match="already started"):
        game.start()
    assert game.state is state and game.events is events


def test_exact_packet_deal() -> None:
    transition = deal(deal_fixture(tuple(range(136))))
    for offset, player in enumerate(transition.state.players):
        expected = tuple(
            tile for cycle in range(4) for tile in range(cycle * 16 + offset * 4, cycle * 16 + offset * 4 + 4)
        )
        if offset == 0:
            expected += (64,)
        assert player.hand.concealed_tile_ids == expected
        assert player.hand.flower_tile_ids == ()
    assert transition.state.round.wall.remaining_tile_ids == tuple(range(65, 136))
    assert [event.kind for event in transition.events] == [EventKind.TILES_DEALT]
    assert_conserved(transition.state)


def test_dealer_first_packet_order() -> None:
    state = deal_fixture(tuple(range(136)))
    state = state.model_copy(update={"round": state.round.model_copy(update={"dealer": Seat.WEST, "turn": Seat.WEST})})
    transition = deal(state)
    assert tuple(a.seat for a in transition.events[0].payload.allocations) == (
        Seat.WEST,
        Seat.NORTH,
        Seat.EAST,
        Seat.SOUTH,
    )
    assert next(p for p in transition.state.players if p.seat is Seat.WEST).hand.concealed_tile_ids[-1] == 64
    assert transition.state.round.turn is Seat.WEST


def test_seat_order_chained_flower_fixture() -> None:
    front = list(range(65))
    front[0], front[4] = 136, 140
    # ID 35 must be removed from the front to be available as a replacement.
    front[35] = 65
    remainder = [tile for tile in range(144) if tile not in front and tile not in (139, 35, 71)]
    ids = tuple(front + remainder + [71, 35, 139])
    transition = deal(deal_fixture(ids))
    east, south = transition.state.players[:2]
    assert east.hand.flower_tile_ids == (136, 139)
    assert east.hand.concealed_tile_ids[-1] == 35
    assert south.hand.flower_tile_ids == (140,)
    assert south.hand.concealed_tile_ids[-1] == 71
    assert [e.actor for e in transition.events[1:7]] == [Seat.EAST] * 4 + [Seat.SOUTH] * 2
    assert [e.kind for e in transition.events[1:7]] == [
        EventKind.FLOWER_REVEALED,
        EventKind.FLOWER_REPLACEMENT_DRAWN,
    ] * 3
    assert [e.payload.tile_instance_id for e in transition.events[1:7]] == [136, 139, 139, 35, 140, 71]
    assert_conserved(transition.state)


def test_one_flower_and_replacement_exhaustion() -> None:
    ids = (136,) + tuple(range(1, 65)) + (0,)
    transition = deal(deal_fixture(ids))
    assert transition.state.players[0].hand.flower_tile_ids == (136,)
    assert len(transition.state.players[0].hand.concealed_tile_ids) == 17
    assert transition.state.round.wall.remaining_tile_ids == ()
    assert not transition.state.round.is_terminal  # Empty wall ends on a required draw, not proactively.
    exhausted = deal(deal_fixture((136,) + tuple(range(1, 65)) + (139,)))
    assert exhausted.state.round.phase is Phase.ROUND_END
    assert exhausted.state.round.result.reason is RoundEndReason.WALL_EXHAUSTED
    assert exhausted.state.round.result.settlement is None
    assert exhausted.state.players[0].hand.flower_tile_ids == (136, 139)
    assert [e.kind for e in exhausted.events][-2:] == [EventKind.ROUND_DRAWN, EventKind.ROUND_ENDED]
    assert_conserved(exhausted.state)


def test_conservation_at_every_emitted_automatic_transition(monkeypatch: pytest.MonkeyPatch) -> None:
    from twmahjong.core import lifecycle

    original = lifecycle.emit

    def checked_emit(
        state: GameState, kind: lifecycle.EventKind, payload: lifecycle.EventPayload, actor: Seat | None = None
    ) -> lifecycle.Transition:
        assert_conserved(state)
        return original(state, kind, payload, actor)

    monkeypatch.setattr(lifecycle, "emit", checked_emit)
    game = started(0)
    while not game.is_round_terminal():
        game.apply(next(a for a in game.legal_actions(game.current_player()) if isinstance(a, DiscardAction)))
        assert_conserved(game.state)
        pass_reactions(game)
        game.advance()
    assert_conserved(game.state)


def test_lifecycle_replay_reset_and_explicit_reaction() -> None:
    left, right = started(), started()
    assert left.state == right.state and left.events == right.events
    initial, initial_events = left.state, left.events
    for seat in (Seat.EAST, Seat.SOUTH, Seat.WEST, Seat.NORTH):
        assert left.current_player() is seat
        action = left.legal_actions(seat)[0]
        transition = left.apply(action)
        right.apply(action)
        assert transition.state.round.phase is Phase.REACTION
        assert (
            transition.state.round.pending_discard.tile_instance_id
            in next(p for p in left.state.players if p.seat is seat).discards
        )
        pass_reactions(left)
        pass_reactions(right)
        assert left.current_actor().kind is DecisionKind.AUTOMATIC
        assert left.legal_actions(seat) == ()
        with pytest.raises(InvalidActionError, match="sole player"):
            left.current_player()
        left.advance()
        right.advance()
        assert left.state == right.state and left.events == right.events
        assert_conserved(left.state)
    assert left.reset() == initial
    assert left.events == initial_events
    assert left.reset(7) != initial


@pytest.mark.parametrize(
    "action",
    [
        DiscardAction(actor=Seat.SOUTH, tile_instance_id=3),
        DiscardAction(actor=Seat.EAST, tile_instance_id=143),
        PassAction(actor=Seat.EAST),
        0,
    ],
)
def test_invalid_actions_are_atomic(action: object) -> None:
    game = started()
    state, events = game.state, game.events
    with pytest.raises(InvalidActionError):
        game.apply(action)  # type: ignore[arg-type]
    assert game.state is state and game.events is events
    with pytest.raises(InvalidActionError):
        game.advance()
    assert game.state is state and game.events is events


def test_out_of_window_and_failed_executor_are_atomic(monkeypatch: pytest.MonkeyPatch) -> None:
    game = started()
    action = game.legal_actions(Seat.EAST)[0]
    game.apply(action)
    state, events = game.state, game.events
    with pytest.raises(InvalidActionError):
        game.apply(action)
    assert game.state is state and game.events is events
    from twmahjong.core import game as game_module

    def fail_draw(state: GameState) -> None:
        raise RuntimeError("transition failed")

    monkeypatch.setattr(game_module, "draw", fail_draw)
    with pytest.raises(RuntimeError):
        game.advance()
    assert game.state is state and game.events is events


def test_nonempty_reaction_window_blocks_advance() -> None:
    game = started()
    game.apply(game.legal_actions(Seat.EAST)[0])
    window = game.state.round.reaction_window.model_copy(update={"eligible_actors": (Seat.SOUTH,)})
    game._state = game.state.model_copy(
        update={"round": game.state.round.model_copy(update={"reaction_window": window})}
    )
    state, events = game.state, game.events
    assert game.current_actor().kind is DecisionKind.REACTION
    with pytest.raises(InvalidActionError, match="player responses"):
        game.advance()
    assert game.state is state and game.events is events


def test_full_exhaustion_terminal_guard_and_explicit_next_round() -> None:
    game = started()
    with pytest.raises(ValueError):
        game.round_result()
    with pytest.raises(ValueError):
        game.game_result()
    turns = 0
    while not game.is_round_terminal():
        game.apply(next(a for a in game.legal_actions(game.current_player()) if isinstance(a, DiscardAction)))
        pass_reactions(game)
        game.advance()
        assert_conserved(game.state)
        turns += 1
        assert turns < 144
    assert not game.is_game_terminal()
    assert game.round_result().reason is RoundEndReason.WALL_EXHAUSTED
    assert game.state.round.dealer is Seat.EAST
    assert game.state.round.dealer_repeat_count == 0
    state, events = game.state, game.events
    with pytest.raises(TerminalStateError):
        game.apply(DiscardAction(actor=Seat.EAST, tile_instance_id=0))
    assert game.state is state and game.events is events
    transition = game.advance()
    assert transition.state.round.round_index == 1
    assert transition.state.round.dealer is Seat.EAST
    assert transition.state.round.dealer_repeat_count == 1
    assert transition.events[0].kind is EventKind.ROUND_STARTED
    assert not game.is_round_terminal()
    assert tuple(e.sequence for e in game.events) == tuple(range(len(game.events)))
    assert game.state.next_event_sequence == len(game.events)
    assert_conserved(game.state)


def test_front_flower_chains_back_without_changing_owner() -> None:
    state = deal_fixture((136, 139, 0))
    # Normal flower is front 136, replacement back is 139, then back 0.
    state = state.model_copy(
        update={
            "round": state.round.model_copy(
                update={
                    "phase": Phase.DRAW,
                    "turn": Seat.SOUTH,
                    "wall": WallState(remaining_tile_ids=(136, 0, 139)),
                }
            )
        }
    )
    transition = draw(state)
    assert transition.state.round.turn is Seat.SOUTH
    assert transition.state.round.phase is Phase.SELF_ACTION
    south = transition.state.players[1]
    assert south.hand.flower_tile_ids == (136, 139)
    assert south.hand.concealed_tile_ids == (0,)
    assert transition.state.round.last_draw.source is DrawSource.FLOWER_REPLACEMENT
    assert transition.events[0].kind is EventKind.TILE_DRAWN
    assert_conserved(transition.state)


def test_negative_score_game_end_accepts_existing_state_and_guards_actions() -> None:
    game = started()
    ended = end_exhaustive_draw(game.state)
    players = tuple(p.model_copy(update={"score": -1 if p.seat is Seat.SOUTH else 30000}) for p in ended.state.players)
    state = ended.state.model_copy(update={"players": players})
    transition = end_game(state)
    assert transition.state.is_terminal
    assert transition.state.round.is_terminal
    assert transition.state.result.reason is GameEndReason.NEGATIVE_SCORE
    assert transition.state.result.ranking == (Seat.EAST, Seat.WEST, Seat.NORTH, Seat.SOUTH)
    assert transition.state.round.result == ended.state.round.result
    game._state = transition.state
    assert game.game_result() == transition.state.result
    assert game.current_actor().kind is DecisionKind.TERMINAL
    state, events = game.state, game.events
    for call in (lambda: game.apply(DiscardAction(actor=Seat.EAST, tile_instance_id=0)), game.advance):
        with pytest.raises(TerminalStateError):
            call()
        assert game.state is state and game.events is events


def test_game_end_does_not_shuffle_another_wall(monkeypatch: pytest.MonkeyPatch) -> None:
    from twmahjong.core import game as game_module

    game = started()
    ended = end_exhaustive_draw(game.state)
    players = tuple(p.model_copy(update={"score": -1 if p.seat is Seat.SOUTH else 30000}) for p in ended.state.players)
    game._state = ended.state.model_copy(update={"players": players})
    rng = game._rng
    monkeypatch.setattr(game_module, "build_wall", lambda catalog, rng: pytest.fail("game end shuffled a wall"))
    assert game.advance().state.is_terminal
    assert game._rng is rng


def test_seed_to_initial_hands_flowers_and_remainder() -> None:
    game = started()
    expected = (
        (117, 125, 12, 62, 107, 40, 135, 94, 66, 55, 128, 71, 92, 73, 115, 86, 33),
        (3, 50, 48, 80, 2, 75, 70, 91, 21, 90, 104, 108, 43, 26, 116, 14),
        (16, 97, 57, 58, 4, 84, 109, 19, 51, 52, 106, 122, 8, 89, 61, 35),
        (130, 38, 44, 64, 112, 126, 7, 36, 9, 113, 127, 95, 85, 72, 23, 118),
    )
    assert tuple(p.hand.concealed_tile_ids for p in game.state.players) == expected
    assert tuple(p.hand.flower_tile_ids for p in game.state.players) == ((), (), (142,), ())
    assert game.state.round.wall.remaining_tile_ids == SEED_42_WALL[65:-1]
    assert tuple(e.kind for e in game.events) == (
        EventKind.GAME_STARTED,
        EventKind.ROUND_STARTED,
        EventKind.TILES_DEALT,
        EventKind.FLOWER_REVEALED,
        EventKind.FLOWER_REPLACEMENT_DRAWN,
    )
    assert game.events[-2].actor is Seat.WEST and game.events[-1].actor is Seat.WEST
    assert tuple(e.sequence for e in game.events) == (0, 1, 2, 3, 4)


def test_apply_obeys_authoritative_generator(monkeypatch: pytest.MonkeyPatch) -> None:
    game = started()
    action = game.legal_actions(Seat.EAST)[0]
    state, events = game.state, game.events
    monkeypatch.setattr(game.ruleset, "legal_actions", lambda state, seat: ())
    with pytest.raises(InvalidActionError):
        game.apply(action)
    assert game.state is state and game.events is events


def test_next_round_failure_keeps_rng_and_history(monkeypatch: pytest.MonkeyPatch) -> None:
    from twmahjong.core import game as game_module

    game = started()
    while not game.is_round_terminal():
        game.apply(next(a for a in game.legal_actions(game.current_player()) if isinstance(a, DiscardAction)))
        pass_reactions(game)
        game.advance()
    state, events, rng = game.state, game.events, game._rng
    counter, values = rng.counter, rng._values

    def fail_start_round(state: GameState, wall: WallState) -> None:
        raise RuntimeError("next-round initialization failed")

    monkeypatch.setattr(game_module, "start_round", fail_start_round)
    with pytest.raises(RuntimeError):
        game.advance()
    assert game.state is state and game.events is events and game._rng is rng
    assert (rng.counter, rng._values) == (counter, values)


@pytest.mark.parametrize(
    "dealer,continues,expected",
    [
        (Seat.NORTH, False, None),
        (Seat.NORTH, True, Seat.NORTH),
        (Seat.EAST, False, Seat.SOUTH),
    ],
)
def test_settled_win_contract_controls_next_boundary(dealer: Seat, continues: bool, expected: Seat | None) -> None:
    from twmahjong.core.result import (
        PatternResult,
        RoundResult,
        ScoringResult,
        SettlementResult,
        WinningDecomposition,
        WinningGroup,
        WinningGroupKind,
        WinningResult,
        WinSource,
    )

    winning = WinningResult(
        winner=dealer if continues else Seat.SOUTH if dealer is Seat.EAST else Seat.EAST,
        source=WinSource.SELF_DRAW,
        winning_tile_instance_id=80,
        decomposition=WinningDecomposition(
            groups=tuple(
                WinningGroup(
                    kind=WinningGroupKind.SEQUENCE, tile_instance_ids=(offset, offset + 4, offset + 8), concealed=True
                )
                for offset in (0, 12, 36, 48, 72)
            ),
            pair_tile_instance_ids=(68, 69),
        ),
    )
    result = RoundResult(
        reason=RoundEndReason.WIN,
        winning=winning,
        scoring=ScoringResult(winner=winning.winner, patterns=(PatternResult(pattern_id="self_draw", tai=1),)),
        settlement=SettlementResult(transfers=(), dealer_continues=continues),
    )
    state = started().state
    state = state.model_copy(
        update={
            "round": state.round.model_copy(
                update={
                    "phase": Phase.ROUND_END,
                    "result": result,
                    "dealer": dealer,
                    "round_index": 3,
                }
            )
        }
    )
    transition = end_game(state) or start_round(state, build_wall(TW16MM2025().tile_catalog, WallRNG(42)))
    if expected is None:
        assert transition.state.round.phase is Phase.GAME_END
        assert transition.state.result.reason is GameEndReason.DEALER_CYCLE_COMPLETE
        assert transition.state.result.ranking == tuple(Seat)
        assert transition.state.result.rounds_played == 4
        assert transition.state.round.result == result
        assert tuple(e.kind for e in transition.events) == (EventKind.GAME_ENDED,)
    else:
        assert transition.state.round.dealer is expected
        assert transition.state.round.dealer_repeat_count == (1 if continues else 0)
        assert transition.state.round.result is None
        assert transition.state.round.round_index == 4
        assert tuple(p.score for p in transition.state.players) == (30000,) * 4
        assert_conserved(transition.state)
