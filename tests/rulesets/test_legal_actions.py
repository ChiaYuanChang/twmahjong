"""LEGAL-001 predicate matrix; transitions beyond discard remain separate tickets."""

import pytest
from pydantic import ValidationError

from twmahjong import TW16MM2025, Game
from twmahjong.core.action import (
    ActionKind,
    AddedKongAction,
    ChiAction,
    ConcealedKongAction,
    DiscardAction,
    ExposedKongAction,
    PassAction,
    PonAction,
    WinAction,
)
from twmahjong.core.event import DrawSource
from twmahjong.core.exceptions import InvalidActionError
from twmahjong.core.hand import Hand
from twmahjong.core.lifecycle import replace_player
from twmahjong.core.meld import Meld, MeldKind
from twmahjong.core.phase import Phase
from twmahjong.core.result import WinSource
from twmahjong.core.seat import Seat
from twmahjong.core.state import (
    GameState,
    LastDraw,
    PendingAddedKong,
    PendingDiscard,
    PlayerRuleState,
    ReactionWindow,
)
from twmahjong.rulesets.tw16_mm_2025.actions import generate_legal_actions

# Five triplets plus pair; reaction fixture omits the last pair tile.
WIN = (0, 1, 2, 12, 13, 14, 40, 41, 42, 80, 81, 82, 108, 109, 110, 120, 121)


@pytest.fixture
def state() -> GameState:
    game = Game(TW16MM2025(), seed=42)
    return game.start()


def hand(state: GameState, seat: Seat, ids: tuple[int, ...], melds: tuple[Meld, ...] = ()) -> GameState:
    return replace_player(
        state, state.player(seat).model_copy(update={"hand": Hand(concealed_tile_ids=ids, melds=melds)})
    )


def reaction(
    state: GameState, ids: tuple[int, ...], claimed: int, *, rob: bool = False, seat: Seat = Seat.SOUTH
) -> GameState:
    state = hand(state, seat, ids)
    trigger = (
        PendingAddedKong(player=Seat.EAST, tile_instance_id=claimed, meld_index=0, event_sequence=10)
        if rob
        else PendingDiscard(player=Seat.EAST, tile_instance_id=claimed, event_sequence=10)
    )
    return state.model_copy(
        update={
            "round": state.round.model_copy(
                update={
                    "phase": Phase.REACTION,
                    "pending_discard": None if rob else trigger,
                    "pending_added_kong": trigger if rob else None,
                    "reaction_window": ReactionWindow(trigger_event_sequence=10, eligible_actors=(seat,)),
                }
            )
        }
    )


@pytest.mark.parametrize("phase", tuple(Phase))
@pytest.mark.parametrize("seat", tuple(Seat))
def test_phase_and_owner_matrix(state: GameState, phase: Phase, seat: Seat) -> None:
    state = hand(state, Seat.EAST, (0, 4, 8, 136))
    state = state.model_copy(update={"round": state.round.model_copy(update={"phase": phase, "last_draw": None})})
    expected = tuple(DiscardAction(actor=Seat.EAST, tile_instance_id=i) for i in (0, 4, 8))
    assert generate_legal_actions(state, seat) == (expected if phase is Phase.SELF_ACTION and seat is Seat.EAST else ())


def test_self_kongs_and_canonical_order(state: GameState) -> None:
    pon = Meld(kind=MeldKind.PON, tile_instance_ids=(52, 53, 54), claimed_from=Seat.NORTH, claimed_tile_instance_id=54)
    state = hand(state, Seat.EAST, (55, 3, 0, 2, 1, 136), (pon,))
    before = state.model_dump_json()
    actions = generate_legal_actions(state, Seat.EAST)
    assert actions == (
        ConcealedKongAction(actor=Seat.EAST, tile_instance_ids=(0, 1, 2, 3)),
        AddedKongAction(actor=Seat.EAST, meld_index=0, tile_instance_id=55),
        *(DiscardAction(actor=Seat.EAST, tile_instance_id=i) for i in (0, 1, 2, 3, 55)),
    )
    reversed_state = hand(state, Seat.EAST, tuple(reversed(state.player(Seat.EAST).hand.concealed_tile_ids)), (pon,))
    assert generate_legal_actions(reversed_state, Seat.EAST) == actions
    assert state.model_dump_json() == before
    with pytest.raises(ValidationError):
        actions[0].actor = Seat.SOUTH


@pytest.mark.parametrize("rob,source", [(False, WinSource.DISCARD), (True, WinSource.ROB_KONG)])
def test_reaction_win_and_passed_win(state: GameState, rob: bool, source: WinSource) -> None:
    state = reaction(state, WIN[:-1], WIN[-1], rob=rob)
    actions = generate_legal_actions(state, Seat.SOUTH)
    assert actions[0] == WinAction(actor=Seat.SOUTH, source=source, winning_tile_instance_id=121)
    assert actions[-1] == PassAction(actor=Seat.SOUTH)
    actor = state.player(Seat.SOUTH)
    blocked = replace_player(state, actor.model_copy(update={"rule_state": PlayerRuleState(passed_win=True)}))
    assert not any(isinstance(a, WinAction) for a in generate_legal_actions(blocked, Seat.SOUTH))
    assert generate_legal_actions(state, Seat.EAST) == ()
    assert generate_legal_actions(state, Seat.NORTH) == ()


def test_self_win_requires_own_current_draw(state: GameState) -> None:
    state = hand(state, Seat.EAST, WIN)
    for last, expected in [
        (LastDraw(player=Seat.EAST, tile_instance_id=121, source=DrawSource.LIVE_WALL), True),
        (LastDraw(player=Seat.EAST, tile_instance_id=121, source=DrawSource.KONG_REPLACEMENT), True),
        (LastDraw(player=Seat.SOUTH, tile_instance_id=121, source=DrawSource.LIVE_WALL), False),
        (None, False),
    ]:
        current = state.model_copy(
            update={
                "round": state.round.model_copy(update={"last_draw": last, "initial_dealer_tile_instance_id": None})
            }
        )
        assert any(isinstance(a, WinAction) for a in generate_legal_actions(current, Seat.EAST)) is expected
    blocked = replace_player(
        state, state.player(Seat.EAST).model_copy(update={"rule_state": PlayerRuleState(passed_win=True)})
    )
    assert not any(isinstance(a, WinAction) for a in generate_legal_actions(blocked, Seat.EAST))


@pytest.mark.parametrize("ids", [WIN[:-2], (*WIN[:-1], 136), (*WIN[:-1], 125)])
def test_invalid_win_structures(state: GameState, ids: tuple[int, ...]) -> None:
    state = reaction(state, ids[:-1], ids[-1], rob=True)
    assert generate_legal_actions(state, Seat.SOUTH) == ()


def test_sequence_win_and_existing_meld(state: GameState) -> None:
    chi = Meld(kind=MeldKind.CHI, tile_instance_ids=(0, 4, 8), claimed_from=Seat.NORTH, claimed_tile_instance_id=8)
    ids = (12, 16, 20, 36, 40, 44, 72, 76, 80, 108, 109, 110, 120)
    state = reaction(state, ids, 121)
    state = hand(state, Seat.SOUTH, ids, (chi,))
    assert isinstance(generate_legal_actions(state, Seat.SOUTH)[0], WinAction)


def test_every_physical_chi_and_pon_choice(state: GameState) -> None:
    state = reaction(state, (8, 9, 12, 13, 16, 18, 19, 20, 24), 17)
    actions = generate_legal_actions(state, Seat.SOUTH)
    assert isinstance(actions[0], ExposedKongAction)
    assert sum(isinstance(a, PonAction) for a in actions) == 3
    pairs = {a.hand_tile_instance_ids for a in actions if isinstance(a, ChiAction)}
    assert pairs == {(8, 12), (8, 13), (9, 12), (9, 13), (12, 20), (13, 20), (20, 24)}
    assert isinstance(actions[-1], PassAction)
    west = reaction(state, state.player(Seat.SOUTH).hand.concealed_tile_ids, 17, seat=Seat.WEST)
    assert not any(isinstance(a, ChiAction) for a in generate_legal_actions(west, Seat.WEST))


@pytest.mark.parametrize("ids,claimed", [((108, 112), 116), ((136, 137), 138), ((0, 4), 36), ((0,), 1)])
def test_unsatisfied_reaction_has_no_pass(state: GameState, ids: tuple[int, ...], claimed: int) -> None:
    assert generate_legal_actions(reaction(state, ids, claimed), Seat.SOUTH) == ()


def test_rob_kong_never_offers_melds(state: GameState) -> None:
    assert generate_legal_actions(reaction(state, (0, 1, 2), 3, rob=True), Seat.SOUTH) == ()


def test_responded_seat_and_trigger_mismatch(state: GameState) -> None:
    state = reaction(state, (0, 1), 2)
    window = state.round.reaction_window
    for update in ({"responses": (PassAction(actor=Seat.SOUTH),)}, {"trigger_event_sequence": 11}):
        current = state.model_copy(
            update={"round": state.round.model_copy(update={"reaction_window": window.model_copy(update=update)})}
        )
        assert generate_legal_actions(current, Seat.SOUTH) == ()


def test_facade_unchanged_discard_and_absent_action(state: GameState) -> None:
    game = Game(TW16MM2025(), seed=42)
    game.start()
    assert game.legal_actions(Seat.EAST) == generate_legal_actions(game.state, Seat.EAST)
    before = game.state, game.events
    with pytest.raises(InvalidActionError):
        game.apply(DiscardAction(actor=Seat.NORTH, tile_instance_id=0))
    assert (game.state, game.events) == before
    action = next(a for a in game.legal_actions(Seat.EAST) if isinstance(a, DiscardAction))
    game.apply(action)
    assert action.tile_instance_id in game.state.player(Seat.EAST).discards


def test_legal_win_now_applies_scoring_and_settlement(state: GameState) -> None:
    game = Game(TW16MM2025(), seed=42)
    game.start()
    game._state = hand(state, Seat.EAST, WIN)
    game._state = game.state.model_copy(
        update={"round": game.state.round.model_copy(update={"initial_dealer_tile_instance_id": 121})}
    )
    action = game.legal_actions(Seat.EAST)[0]
    assert action.kind is ActionKind.WIN
    game.apply(action)
    assert game.is_round_terminal()
    assert game.round_result().winning.winner is Seat.EAST
    assert sum(p.score for p in game.state.players) == 120000


def test_kong_does_not_require_available_replacement(state: GameState) -> None:
    from twmahjong.core.state import WallState

    state = hand(state, Seat.EAST, (0, 1, 2, 3))
    state = state.model_copy(update={"round": state.round.model_copy(update={"wall": WallState()})})
    assert isinstance(generate_legal_actions(state, Seat.EAST)[0], ConcealedKongAction)


def test_pon_and_kong_require_matching_instances(state: GameState) -> None:
    pon = Meld(kind=MeldKind.PON, tile_instance_ids=(52, 53, 54), claimed_from=Seat.NORTH, claimed_tile_instance_id=54)
    state = hand(state, Seat.EAST, (0, 1, 2, 56), (pon,))
    assert all(isinstance(a, DiscardAction) for a in generate_legal_actions(state, Seat.EAST))
    actions = generate_legal_actions(reaction(state, (0, 1), 2), Seat.SOUTH)
    assert actions == (
        PonAction(actor=Seat.SOUTH, hand_tile_instance_ids=(0, 1), claimed_tile_instance_id=2),
        PassAction(actor=Seat.SOUTH),
    )


def test_reaction_generation_is_pure_and_order_independent(state: GameState) -> None:
    state = reaction(state, (8, 9, 12, 13, 16, 18, 19, 20, 24), 17)
    before = state.model_dump_json()
    actions = generate_legal_actions(state, Seat.SOUTH)
    reordered = hand(state, Seat.SOUTH, tuple(reversed(state.player(Seat.SOUTH).hand.concealed_tile_ids)))
    assert generate_legal_actions(reordered, Seat.SOUTH) == actions
    assert generate_legal_actions(state, Seat.SOUTH) == actions
    assert state.model_dump_json() == before


@pytest.mark.parametrize(
    "action",
    (
        DiscardAction(actor=Seat.NORTH, tile_instance_id=0),
        ChiAction(actor=Seat.NORTH, hand_tile_instance_ids=(0, 4), claimed_tile_instance_id=8),
        PonAction(actor=Seat.NORTH, hand_tile_instance_ids=(0, 1), claimed_tile_instance_id=2),
        ConcealedKongAction(actor=Seat.NORTH, tile_instance_ids=(0, 1, 2, 3)),
        AddedKongAction(actor=Seat.NORTH, meld_index=0, tile_instance_id=3),
        ExposedKongAction(actor=Seat.NORTH, hand_tile_instance_ids=(0, 1, 2), claimed_tile_instance_id=3),
        WinAction(actor=Seat.NORTH, source=WinSource.SELF_DRAW, winning_tile_instance_id=0),
        PassAction(actor=Seat.NORTH),
    ),
)
def test_every_absent_variant_preserves_state_and_events(action: object) -> None:
    game = Game(TW16MM2025(), seed=42)
    game.start()
    before = game.state, game.events
    with pytest.raises(InvalidActionError):
        game.apply(action)  # type: ignore[arg-type]
    assert (game.state, game.events) == before


@pytest.mark.parametrize("phase", tuple(Phase))
@pytest.mark.parametrize("seat", tuple(Seat))
@pytest.mark.parametrize("window", ("self_win", "self_kongs", "discard_claims", "discard_win", "rob_win"))
def test_all_action_categories_obey_phase_and_player(state: GameState, phase: Phase, seat: Seat, window: str) -> None:
    """Keep satisfiable action data in place when testing wrong phase/seat exclusions."""
    if window == "self_win":
        state = hand(state, Seat.EAST, WIN)
        state = state.model_copy(
            update={
                "round": state.round.model_copy(
                    update={
                        "last_draw": LastDraw(player=Seat.EAST, tile_instance_id=121, source=DrawSource.LIVE_WALL),
                        "initial_dealer_tile_instance_id": None,
                    }
                )
            }
        )
        owner, legal_phase = Seat.EAST, Phase.SELF_ACTION
        kinds = {ActionKind.WIN, ActionKind.DISCARD}
    elif window == "self_kongs":
        pon = Meld(
            kind=MeldKind.PON, tile_instance_ids=(52, 53, 54), claimed_from=Seat.NORTH, claimed_tile_instance_id=54
        )
        state = hand(state, Seat.EAST, (0, 1, 2, 3, 55), (pon,))
        owner, legal_phase = Seat.EAST, Phase.SELF_ACTION
        kinds = {ActionKind.DECLARE_CONCEALED_KONG, ActionKind.DECLARE_ADDED_KONG, ActionKind.DISCARD}
    else:
        ids, claimed = ((8, 12, 16, 18, 19), 17) if window == "discard_claims" else (WIN[:-1], 121)
        state = reaction(state, ids, claimed, rob=window == "rob_win")
        owner, legal_phase = Seat.SOUTH, Phase.REACTION
        # The discard owner remains East in both phases. Give East no concealed choices so that
        # moving a reaction fixture to SELF_ACTION cannot accidentally exercise unrelated actions.
        state = hand(state, Seat.EAST, ())
        kinds = (
            {ActionKind.DECLARE_EXPOSED_KONG, ActionKind.PON, ActionKind.CHI, ActionKind.PASS}
            if window == "discard_claims"
            else {ActionKind.WIN, ActionKind.PASS}
        )
    state = state.model_copy(update={"round": state.round.model_copy(update={"phase": phase})})
    actions = generate_legal_actions(state, seat)
    assert {action.kind for action in actions} == (kinds if phase is legal_phase and seat is owner else set())


@pytest.mark.parametrize("extra,other_dealer_flower", [(121, False), (136, False), (121, True)])
def test_initial_win_tracks_only_the_dealer_extra_chain(
    state: GameState, extra: int, other_dealer_flower: bool
) -> None:
    from twmahjong.core.lifecycle import deal
    from twmahjong.core.state import WallState

    dealer = list(WIN[:-1])
    if other_dealer_flower:
        dealer[0] = 136
    # Reserve the replacement chain, and force South to replace a flower after East is done.
    draws = ([0] if other_dealer_flower else []) + ([137, 121] if extra == 136 else []) + [135]
    reserved = {*dealer, extra, 138, *draws}
    fillers = iter(i for i in range(136) if i not in reserved)
    front = []
    for index in range(64):
        if index % 16 < 4:
            front.append(dealer[(index // 16) * 4 + index % 16])
        elif index == 4:
            front.append(138)
        else:
            front.append(next(fillers))
    front.append(extra)
    unused = tuple(i for i in range(144) if i not in {*front, *draws})
    wall = WallState(remaining_tile_ids=(*front, *unused, *reversed(draws)))
    state = state.model_copy(update={"round": state.round.model_copy(update={"wall": wall})})
    result = deal(state)
    assert result.state.round.last_draw.player is Seat.SOUTH
    assert result.state.round.initial_dealer_tile_instance_id == 121
    win = next(a for a in generate_legal_actions(result.state, Seat.EAST) if isinstance(a, WinAction))
    assert win == WinAction(actor=Seat.EAST, source=WinSource.SELF_DRAW, winning_tile_instance_id=121)
    assert set(result.state.player(Seat.EAST).hand.concealed_tile_ids) == set(WIN)
    assert state.round.wall == wall


def test_initial_dealer_provenance_closes_after_discard() -> None:
    game = Game(TW16MM2025(), seed=0)
    state = game.start()
    assert state.round.initial_dealer_tile_instance_id in state.player(Seat.EAST).hand.concealed_tile_ids
    action = next(a for a in game.legal_actions(Seat.EAST) if isinstance(a, DiscardAction))
    game.apply(action)
    assert game.state.round.initial_dealer_tile_instance_id is None
    game.advance()
    assert game.state.round.initial_dealer_tile_instance_id is None
