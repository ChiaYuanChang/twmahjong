"""Round, game, action, event, transition, and result contract tests."""

from typing import get_type_hints

import pytest
from pydantic import TypeAdapter, ValidationError

from twmahjong.core.action import (
    Action,
    ActionKind,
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
from twmahjong.core.decision import DecisionContext, DecisionKind
from twmahjong.core.event import (
    AddedKongProposedPayload,
    ChiCalledPayload,
    DrawSource,
    Event,
    EventKind,
    FlowerReplacementDrawnPayload,
    FlowerRevealedPayload,
    GameEndedPayload,
    GameStartedPayload,
    HandScoredPayload,
    KongDeclaredPayload,
    PassedWinChangedPayload,
    PonCalledPayload,
    ReactionClaimedPayload,
    ReactionPassedPayload,
    RoundDrawnPayload,
    RoundEndedPayload,
    RoundStartedPayload,
    ScoreSettledPayload,
    SeatTileAllocation,
    TileDiscardedPayload,
    TileDrawnPayload,
    TilesDealtPayload,
    WinDeclaredPayload,
)
from twmahjong.core.game import Game
from twmahjong.core.hand import Hand
from twmahjong.core.meld import Meld, MeldKind
from twmahjong.core.phase import Phase
from twmahjong.core.result import (
    GameEndReason,
    GameResult,
    PatternResult,
    RoundEndReason,
    RoundResult,
    ScoringResult,
    SettlementResult,
    SettlementTransfer,
    WinningDecomposition,
    WinningGroup,
    WinningGroupKind,
    WinningResult,
    WinSource,
)
from twmahjong.core.seat import Seat
from twmahjong.core.state import (
    GameState,
    LastDraw,
    PendingAddedKong,
    PendingDiscard,
    PlayerState,
    ReactionWindow,
    RoundState,
    WallState,
)
from twmahjong.core.tile import Wind
from twmahjong.core.transition import Transition
from twmahjong.rulesets.tw16_mm_2025 import TW16MM2025


def _winning_result() -> WinningResult:
    groups = tuple(
        WinningGroup(
            kind=WinningGroupKind.SEQUENCE,
            tile_instance_ids=(offset, offset + 4, offset + 8),
            concealed=True,
        )
        for offset in (0, 12, 36, 48, 72)
    )
    return WinningResult(
        winner=Seat.SOUTH,
        source=WinSource.DISCARD,
        winning_tile_instance_id=80,
        decomposition=WinningDecomposition(
            groups=groups,
            pair_tile_instance_ids=(68, 69),
        ),
        payer=Seat.WEST,
    )


def _settlement_result() -> SettlementResult:
    return SettlementResult(
        transfers=(
            SettlementTransfer(
                payer=Seat.WEST,
                receiver=Seat.SOUTH,
                points=1_800,
                pattern_tai=4,
                relation_tai=0,
            ),
        ),
        dealer_continues=False,
    )


def _round_result() -> RoundResult:
    winning = _winning_result()
    return RoundResult(
        reason=RoundEndReason.WIN,
        winning=winning,
        scoring=ScoringResult(
            winner=winning.winner,
            patterns=(PatternResult(pattern_id="all_triplets", tai=4),),
        ),
        settlement=_settlement_result(),
    )


def _game_result() -> GameResult:
    return GameResult(
        reason=GameEndReason.DEALER_CYCLE_COMPLETE,
        final_scores=(
            (Seat.EAST, 30_000),
            (Seat.SOUTH, 31_800),
            (Seat.WEST, 28_200),
            (Seat.NORTH, 30_000),
        ),
        ranking=(Seat.SOUTH, Seat.EAST, Seat.NORTH, Seat.WEST),
        rounds_played=4,
    )


def _exposed_pon() -> Meld:
    return Meld(
        kind=MeldKind.PON,
        tile_instance_ids=(52, 53, 55),
        claimed_from=Seat.EAST,
        claimed_tile_instance_id=55,
    )


def test_every_phase_derives_its_decision_context_and_terminal_flag() -> None:
    expected = {
        Phase.SELF_ACTION: DecisionContext.player(Seat.EAST),
        Phase.REACTION: DecisionContext.reaction((Seat.SOUTH, Seat.WEST)),
        Phase.GAME_END: DecisionContext.terminal(),
    }
    for phase in Phase:
        reaction = phase is Phase.REACTION
        terminal = phase in {Phase.ROUND_END, Phase.GAME_END}
        state = RoundState(
            round_index=0,
            dealer=Seat.EAST,
            turn=Seat.EAST,
            dealer_repeat_count=0,
            round_wind=Wind.EAST,
            phase=phase,
            wall=WallState(remaining_tile_ids=(10, 11, 12)),
            pending_discard=PendingDiscard(player=Seat.EAST, tile_instance_id=8, event_sequence=4)
            if reaction
            else None,
            reaction_window=ReactionWindow(trigger_event_sequence=4, eligible_actors=(Seat.SOUTH, Seat.WEST))
            if reaction
            else None,
            result=RoundResult(reason=RoundEndReason.WALL_EXHAUSTED) if terminal else None,
        )

        assert state.decision == expected.get(phase, DecisionContext.automatic())
        assert state.is_terminal is terminal


def test_decision_context_enforces_actor_cardinality() -> None:
    assert DecisionContext.player(Seat.SOUTH).sole_actor is Seat.SOUTH
    assert DecisionContext.reaction((Seat.SOUTH, Seat.WEST)).sole_actor is None

    with pytest.raises(ValueError, match="exactly one"):
        DecisionContext(kind=DecisionKind.PLAYER)
    with pytest.raises(ValueError, match="at least one"):
        DecisionContext(kind=DecisionKind.REACTION)
    with pytest.raises(ValueError, match="cannot have"):
        DecisionContext(kind=DecisionKind.AUTOMATIC, eligible_actors=(Seat.EAST,))


def test_reaction_decision_fails_loudly_without_a_window() -> None:
    state = RoundState(
        round_index=0,
        dealer=Seat.EAST,
        turn=Seat.EAST,
        dealer_repeat_count=0,
        round_wind=Wind.EAST,
        phase=Phase.REACTION,
        wall=WallState(),
    )

    with pytest.raises(ValueError, match="no reaction window"):
        _ = state.decision


def test_all_canonical_semantic_action_kinds_have_typed_values() -> None:
    actions: tuple[SemanticAction, ...] = (
        DiscardAction(actor=Seat.EAST, tile_instance_id=1),
        ChiAction(
            actor=Seat.SOUTH,
            hand_tile_instance_ids=(8, 12),
            claimed_tile_instance_id=17,
        ),
        PonAction(
            actor=Seat.WEST,
            hand_tile_instance_ids=(52, 53),
            claimed_tile_instance_id=55,
        ),
        ConcealedKongAction(actor=Seat.SOUTH, tile_instance_ids=(28, 29, 30, 31)),
        ExposedKongAction(
            actor=Seat.WEST,
            hand_tile_instance_ids=(124, 125, 126),
            claimed_tile_instance_id=127,
        ),
        AddedKongAction(actor=Seat.NORTH, meld_index=0, tile_instance_id=103),
        WinAction(actor=Seat.EAST, source=WinSource.SELF_DRAW, winning_tile_instance_id=17),
        WinAction(actor=Seat.SOUTH, source=WinSource.DISCARD, winning_tile_instance_id=17),
        WinAction(actor=Seat.WEST, source=WinSource.ROB_KONG, winning_tile_instance_id=103),
        PassAction(actor=Seat.NORTH),
    )

    adapter = TypeAdapter(SemanticAction)
    assert {action.kind for action in actions} == set(ActionKind)
    for action in actions:
        for restored in (
            adapter.validate_python(adapter.dump_python(action)),
            adapter.validate_json(adapter.dump_json(action)),
        ):
            assert type(restored) is type(action)
            assert restored == action
    with pytest.raises(ValidationError):
        Action(actor=Seat.EAST)


def test_every_event_kind_requires_its_typed_payload() -> None:
    ruleset = TW16MM2025()
    winning = _winning_result()
    round_result = _round_result()
    game_result = _game_result()
    pon = _exposed_pon()
    concealed_kong = Meld(
        kind=MeldKind.CONCEALED_KONG,
        tile_instance_ids=(28, 29, 30, 31),
    )
    payloads = {
        EventKind.GAME_STARTED: GameStartedPayload(
            game_id="game-42",
            ruleset=ruleset.descriptor,
            seed=42,
            players=("east", "south", "west", "north"),
        ),
        EventKind.ROUND_STARTED: RoundStartedPayload(
            round_index=0,
            dealer=Seat.EAST,
            dealer_repeat_count=0,
            wall_tile_ids=tuple(range(144)),
        ),
        EventKind.TILES_DEALT: TilesDealtPayload(
            allocations=(SeatTileAllocation(seat=Seat.EAST, tile_instance_ids=tuple(range(17))),),
        ),
        EventKind.FLOWER_REVEALED: FlowerRevealedPayload(
            tile_instance_id=136,
            source=DrawSource.LIVE_WALL,
        ),
        EventKind.FLOWER_REPLACEMENT_DRAWN: FlowerReplacementDrawnPayload(
            replaced_flower_tile_instance_id=136,
            tile_instance_id=35,
        ),
        EventKind.TILE_DRAWN: TileDrawnPayload(
            tile_instance_id=17,
            source=DrawSource.LIVE_WALL,
        ),
        EventKind.TILE_DISCARDED: TileDiscardedPayload(tile_instance_id=17),
        EventKind.CHI_CALLED: ChiCalledPayload(
            meld=Meld(
                kind=MeldKind.CHI,
                tile_instance_ids=(8, 12, 17),
                claimed_from=Seat.EAST,
                claimed_tile_instance_id=17,
            ),
        ),
        EventKind.PON_CALLED: PonCalledPayload(meld=pon),
        EventKind.KONG_DECLARED: KongDeclaredPayload(meld=concealed_kong),
        EventKind.ADDED_KONG_PROPOSED: AddedKongProposedPayload(meld_index=0, tile_instance_id=103),
        EventKind.HAND_SCORED: HandScoredPayload(scoring=round_result.scoring),
        EventKind.REACTION_PASSED: ReactionPassedPayload(trigger_event_sequence=6),
        EventKind.REACTION_CLAIMED: ReactionClaimedPayload(
            trigger_event_sequence=6,
            response=PonAction(actor=winning.winner, hand_tile_instance_ids=(0, 1), claimed_tile_instance_id=2),
        ),
        EventKind.PASSED_WIN_CHANGED: PassedWinChangedPayload(passed_win=True),
        EventKind.WIN_DECLARED: WinDeclaredPayload(winning=winning),
        EventKind.ROUND_DRAWN: RoundDrawnPayload(),
        EventKind.SCORE_SETTLED: ScoreSettledPayload(settlement=_settlement_result()),
        EventKind.ROUND_ENDED: RoundEndedPayload(result=round_result),
        EventKind.GAME_ENDED: GameEndedPayload(result=game_result),
    }

    actor_kinds = {
        EventKind.FLOWER_REVEALED,
        EventKind.FLOWER_REPLACEMENT_DRAWN,
        EventKind.TILE_DRAWN,
        EventKind.TILE_DISCARDED,
        EventKind.CHI_CALLED,
        EventKind.PON_CALLED,
        EventKind.KONG_DECLARED,
        EventKind.ADDED_KONG_PROPOSED,
        EventKind.REACTION_PASSED,
        EventKind.REACTION_CLAIMED,
        EventKind.PASSED_WIN_CHANGED,
        EventKind.WIN_DECLARED,
    }
    events = tuple(
        Event(
            protocol_version="0.1",
            sequence=sequence,
            kind=kind,
            actor=winning.winner if kind in actor_kinds else None,
            payload=payloads[kind],
        )
        for sequence, kind in enumerate(EventKind)
    )

    assert tuple(event.kind for event in events) == tuple(EventKind)
    for event in events:
        assert Event.model_validate(event.model_dump()) == event
        assert Event.model_validate_json(event.model_dump_json()) == event
    assert tuple(event.sequence for event in events) == tuple(range(len(EventKind)))

    with pytest.raises(ValidationError, match="requires TileDrawnPayload"):
        Event(
            protocol_version="0.1",
            sequence=99,
            kind=EventKind.TILE_DRAWN,
            actor=Seat.SOUTH,
            payload=TileDiscardedPayload(tile_instance_id=17),
        )

    with pytest.raises(ValueError, match="chi meld"):
        ChiCalledPayload(meld=pon)
    with pytest.raises(ValueError, match="kong meld"):
        KongDeclaredPayload(meld=pon)


def test_round_results_keep_winning_scoring_and_settlement_separate() -> None:
    win = _round_result()
    draw = RoundResult(
        reason=RoundEndReason.WALL_EXHAUSTED,
        winning=None,
        scoring=None,
        settlement=None,
    )

    assert win.winning is not None
    assert win.scoring is not None
    assert win.settlement is not None
    assert win.scoring.total_tai == 4
    assert draw.winning is None

    with pytest.raises(ValueError, match="requires winning"):
        RoundResult(reason=RoundEndReason.WIN)
    with pytest.raises(ValueError, match="cannot contain"):
        RoundResult(
            reason=RoundEndReason.WALL_EXHAUSTED,
            settlement=_settlement_result(),
        )


def test_winning_and_scoring_results_reject_inconsistent_contracts() -> None:
    decomposition = _winning_result().decomposition

    with pytest.raises(ValueError, match="cannot have a single payer"):
        WinningResult(
            winner=Seat.EAST,
            source=WinSource.SELF_DRAW,
            winning_tile_instance_id=17,
            decomposition=decomposition,
            payer=Seat.SOUTH,
        )
    with pytest.raises(ValueError, match="require a payer"):
        WinningResult(
            winner=Seat.EAST,
            source=WinSource.DISCARD,
            winning_tile_instance_id=17,
            decomposition=decomposition,
        )
    with pytest.raises(ValueError, match="pattern IDs"):
        ScoringResult(
            winner=Seat.EAST,
            patterns=(
                PatternResult(pattern_id="self_draw", tai=1),
                PatternResult(pattern_id="self_draw", tai=1),
            ),
        )


def test_authoritative_game_state_retains_transition_and_replay_inputs() -> None:
    ruleset = TW16MM2025()
    round_state = RoundState(
        round_index=0,
        dealer=Seat.EAST,
        turn=Seat.EAST,
        dealer_repeat_count=1,
        round_wind=Wind.EAST,
        phase=Phase.REACTION,
        wall=WallState(remaining_tile_ids=(10, 11, 12)),
        last_draw=LastDraw(
            player=Seat.EAST,
            tile_instance_id=9,
            source=DrawSource.LIVE_WALL,
        ),
        pending_discard=PendingDiscard(
            player=Seat.EAST,
            tile_instance_id=8,
            event_sequence=4,
        ),
        reaction_window=ReactionWindow(
            trigger_event_sequence=4,
            eligible_actors=(Seat.SOUTH, Seat.WEST, Seat.NORTH),
            responses=(PassAction(actor=Seat.SOUTH),),
        ),
    )
    players = tuple(
        PlayerState(
            player_id=f"{seat.value}-player",
            seat=seat,
            hand=Hand(),
            score=30_000,
        )
        for seat in Seat
    )
    state = GameState(
        game_id="game-42",
        engine_version="0.1.0",
        ruleset=ruleset.descriptor,
        seed=42,
        tiles=ruleset.tile_catalog.physical_tiles,
        players=players,
        round=round_state,
    )
    transition = Transition(state=state, events=())

    assert state.ruleset == ruleset.descriptor
    assert state.seed == 42
    assert state.round.wall.live_front_tile_id == 10
    assert state.round.wall.replacement_back_tile_id == 12
    assert state.round.reaction_window is not None
    assert state.round.reaction_window.responses[0].actor is Seat.SOUTH
    assert state.round.decision == DecisionContext.reaction((Seat.WEST, Seat.NORTH))
    assert transition.state == state
    assert Transition.model_validate_json(transition.model_dump_json()) == transition
    event_list = [
        Event(
            protocol_version="1",
            sequence=0,
            kind=EventKind.TILE_DISCARDED,
            actor=Seat.EAST,
            payload=TileDiscardedPayload(tile_instance_id=8),
        )
    ]
    from_list = Transition(state=state, events=event_list)
    event_list.clear()
    assert len(from_list.events) == 1
    assert isinstance(from_list.events, tuple)
    with pytest.raises(ValidationError):
        from_list.events = ()

    game_result = GameResult(
        reason=GameEndReason.DEALER_CYCLE_COMPLETE,
        final_scores=tuple((seat, 30000) for seat in Seat),
        ranking=tuple(Seat),
        rounds_played=1,
    )
    for phase in (Phase.ROUND_END, Phase.GAME_END):
        terminal_round = RoundState(
            round_index=0,
            dealer=Seat.EAST,
            turn=Seat.EAST,
            dealer_repeat_count=0,
            round_wind=Wind.EAST,
            phase=phase,
            wall=WallState(),
            result=RoundResult(reason=RoundEndReason.WALL_EXHAUSTED),
        )
        result = game_result if phase is Phase.GAME_END else None
        restored = GameState.model_validate({**state.model_dump(), "round": terminal_round, "result": result})
        assert restored.round.is_terminal is True
        assert restored.is_terminal is (phase is Phase.GAME_END)
        assert GameState.model_validate_json(restored.model_dump_json()) == restored

    with pytest.raises(ValidationError):
        state.seed = 0  # type: ignore[misc]


def test_added_kong_reaction_has_an_explicit_transient_tile_slot() -> None:
    pending_kong = PendingAddedKong(
        player=Seat.NORTH,
        meld_index=0,
        tile_instance_id=103,
        event_sequence=7,
    )
    state = RoundState(
        round_index=0,
        dealer=Seat.EAST,
        turn=Seat.NORTH,
        dealer_repeat_count=0,
        round_wind=Wind.EAST,
        phase=Phase.REACTION,
        wall=WallState(remaining_tile_ids=(10, 11, 12)),
        pending_added_kong=pending_kong,
        reaction_window=ReactionWindow(
            trigger_event_sequence=7,
            eligible_actors=(Seat.EAST, Seat.SOUTH, Seat.WEST),
        ),
    )

    assert state.pending_added_kong == pending_kong


def test_game_facade_annotations_use_domain_contracts() -> None:
    assert get_type_hints(Game.current_actor)["return"] is DecisionContext
    assert get_type_hints(Game.apply)["action"] is SemanticAction
    assert get_type_hints(Game.apply)["return"] is Transition


def test_reaction_window_rejects_duplicate_or_ineligible_responses() -> None:
    response = PassAction(actor=Seat.SOUTH)

    with pytest.raises(ValueError, match="at most once"):
        ReactionWindow(
            trigger_event_sequence=4,
            eligible_actors=(Seat.SOUTH, Seat.WEST),
            responses=(response, response),
        )
    with pytest.raises(ValueError, match="eligible actors"):
        ReactionWindow(
            trigger_event_sequence=4,
            eligible_actors=(Seat.WEST,),
            responses=(response,),
        )


def test_action_discriminator_rejects_missing_and_unknown_kinds() -> None:
    adapter = TypeAdapter(SemanticAction)
    data = {"actor": "east", "hand_tile_instance_ids": [1, 2], "claimed_tile_instance_id": 3}
    for kind in (None, "unknown"):
        action = data if kind is None else {**data, "kind": kind}
        with pytest.raises(ValidationError):
            adapter.validate_python(action)
    win = {"actor": "east", "kind": "win", "source": "rob_kong", "winning_tile_instance_id": 1}
    assert adapter.validate_python(win) == WinAction(
        actor=Seat.EAST, source=WinSource.ROB_KONG, winning_tile_instance_id=1
    )


@pytest.mark.parametrize("phase", [Phase.DRAW, Phase.KONG_REPLACEMENT, Phase.FLOWER_REPLACEMENT])
@pytest.mark.parametrize("turn", list(Seat))
def test_automatic_tile_phases_retain_the_active_seat(phase: Phase, turn: Seat) -> None:
    state = RoundState(
        round_index=0,
        dealer=Seat.EAST,
        turn=turn,
        dealer_repeat_count=0,
        round_wind=Wind.EAST,
        phase=phase,
        wall=WallState(remaining_tile_ids=(1, 2)),
    )
    assert state.turn is turn
    assert state.decision.sole_actor is None
    assert RoundState.model_validate_json(state.model_dump_json()) == state


def test_self_action_decision_belongs_to_the_turn_owner() -> None:
    state = RoundState(
        round_index=0,
        dealer=Seat.EAST,
        turn=Seat.SOUTH,
        dealer_repeat_count=0,
        round_wind=Wind.EAST,
        phase=Phase.SELF_ACTION,
        wall=WallState(),
    )
    assert state.decision.sole_actor is Seat.SOUTH


@pytest.mark.parametrize(
    "payload",
    [
        {"tile_instance_id": 1},
        {"tile_instance_id": 1, "source": "invalid"},
    ],
)
def test_invalid_draw_payloads_raise_validation_error(payload: dict[str, object]) -> None:
    import json

    data = {"protocol_version": "0.1", "sequence": 0, "kind": "tile_drawn", "actor": "south", "payload": payload}
    for parse in (lambda: Event.model_validate(data), lambda: Event.model_validate_json(json.dumps(data))):
        with pytest.raises(ValidationError) as error:
            parse()
        assert [line["loc"] for line in error.value.errors()] == [("payload", "source")]


def test_event_envelope_owns_actor_and_metadata_constraints() -> None:
    discard = TileDiscardedPayload(tile_instance_id=1)
    with pytest.raises(ValidationError, match="requires an actor"):
        Event(protocol_version="0.1", sequence=0, kind=EventKind.TILE_DISCARDED, payload=discard)
    with pytest.raises(ValidationError, match="cannot have an actor"):
        Event(
            protocol_version="0.1", sequence=0, kind=EventKind.ROUND_DRAWN, actor=Seat.EAST, payload=RoundDrawnPayload()
        )
    with pytest.raises(ValidationError, match="must be the winner"):
        Event(
            protocol_version="0.1",
            sequence=0,
            kind=EventKind.WIN_DECLARED,
            actor=Seat.EAST,
            payload=WinDeclaredPayload(winning=_winning_result()),
        )
    with pytest.raises(ValidationError, match="must be the responding seat"):
        Event(
            protocol_version="0.1",
            sequence=0,
            kind=EventKind.REACTION_CLAIMED,
            actor=Seat.EAST,
            payload=ReactionClaimedPayload(
                trigger_event_sequence=0,
                response=PonAction(actor=Seat.SOUTH, hand_tile_instance_ids=(0, 1), claimed_tile_instance_id=2),
            ),
        )
    for metadata in ({"protocol_version": "", "sequence": 0}, {"protocol_version": "0.1", "sequence": -1}):
        with pytest.raises(ValidationError):
            Event(**metadata, kind=EventKind.TILE_DISCARDED, actor=Seat.EAST, payload=discard)


@pytest.mark.parametrize(
    "kind, meld",
    [
        (
            EventKind.CHI_CALLED,
            Meld(kind=MeldKind.CHI, tile_instance_ids=(1, 2, 3), claimed_from=Seat.EAST, claimed_tile_instance_id=3),
        ),
        (EventKind.PON_CALLED, _exposed_pon()),
        (
            EventKind.KONG_DECLARED,
            Meld(
                kind=MeldKind.EXPOSED_KONG,
                tile_instance_ids=(0, 1, 2, 3),
                claimed_from=Seat.EAST,
                claimed_tile_instance_id=3,
            ),
        ),
        (
            EventKind.KONG_DECLARED,
            Meld(
                kind=MeldKind.ADDED_KONG,
                tile_instance_ids=(0, 1, 2, 3),
                claimed_from=Seat.EAST,
                claimed_tile_instance_id=2,
            ),
        ),
        (EventKind.KONG_DECLARED, Meld(kind=MeldKind.CONCEALED_KONG, tile_instance_ids=(0, 1, 2, 3))),
    ],
)
def test_meld_events_record_a_distinct_claimant(kind: EventKind, meld: Meld) -> None:
    payload = {
        EventKind.CHI_CALLED: ChiCalledPayload,
        EventKind.PON_CALLED: PonCalledPayload,
        EventKind.KONG_DECLARED: KongDeclaredPayload,
    }[kind](meld=meld)
    with pytest.raises(ValidationError, match="requires an actor"):
        Event(protocol_version="0.1", sequence=0, kind=kind, payload=payload)
    if meld.claimed_from is not None:
        with pytest.raises(ValidationError, match="claimed tile source"):
            Event(protocol_version="0.1", sequence=0, kind=kind, actor=meld.claimed_from, payload=payload)
    event = Event(protocol_version="0.1", sequence=0, kind=kind, actor=Seat.SOUTH, payload=payload)
    assert Event.model_validate_json(event.model_dump_json()) == event


@pytest.mark.parametrize(
    "model, fields",
    [
        (AddedKongAction, {"actor": Seat.EAST}),
        (PendingAddedKong, {"player": Seat.EAST, "event_sequence": 0}),
        (AddedKongProposedPayload, {}),
    ],
)
def test_added_kong_indexes_are_nonnegative(
    model: type[AddedKongAction] | type[PendingAddedKong] | type[AddedKongProposedPayload],
    fields: dict[str, object],
) -> None:
    data = {**fields, "tile_instance_id": 3}
    with pytest.raises(ValidationError):
        model(**data, meld_index=-1)
    assert model(**data, meld_index=0).meld_index == 0
