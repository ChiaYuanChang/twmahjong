"""Lossless reconstruction of authoritative tw16-mm-2025@2 games."""

import builtins
import io
import os
import random
import socket
import time
from collections import Counter
from itertools import pairwise

import pytest

from twmahjong import TW16MM2025, Game
from twmahjong.core.action import AddedKongAction, DiscardAction, PassAction, PonAction, WinAction
from twmahjong.core.decision import DecisionKind
from twmahjong.core.event import Event, EventKind, KongDeclaredPayload, WinDeclaredPayload
from twmahjong.core.exceptions import InvalidActionError, ProtocolError
from twmahjong.core.meld import MeldKind
from twmahjong.core.result import GameEndReason, RoundEndReason, WinSource
from twmahjong.core.seat import Seat
from twmahjong.core.state import WallState
from twmahjong.protocol import PROTOCOL_VERSION, Replay, ReplayHeader, ReplayValidationError, dumps, loads, reconstruct

EAST_WINNING_HAND = (108, 109, 110, 112, 113, 114, 116, 117, 118, 120, 121, 122, 124, 125, 126, 128, 129)


def _record(game: Game) -> Replay:
    state = game.state
    assert (state.ruleset.ruleset_id, state.ruleset.ruleset_version) == ("tw16-mm-2025", 2)
    return Replay(
        header=ReplayHeader(
            game_id=state.game_id,
            engine_version=state.engine_version,
            protocol_version=PROTOCOL_VERSION,
            ruleset=state.ruleset,
            seed=state.seed,
            players=tuple(player.player_id for player in state.players),
        ),
        events=game.events,
        result=state.result,
    )


@pytest.fixture(scope="module")
def completed_game() -> Game:
    game = Game(TW16MM2025(), seed=42)
    codes = {tile.instance_id: tile.tile.code for tile in game.start().tiles}
    for _ in range(1500):
        decision = game.current_actor()
        match decision.kind:
            case DecisionKind.TERMINAL:
                return game
            case DecisionKind.AUTOMATIC:
                game.advance()
            case DecisionKind.REACTION:
                actor = decision.eligible_actors[0]
                game.apply(game.legal_actions(actor)[0])
            case DecisionKind.PLAYER:
                actor = game.current_player()
                actions = game.legal_actions(actor)
                if isinstance(actions[0], DiscardAction):
                    counts = Counter(codes[i] for i in game.state.player(actor).hand.concealed_tile_ids)
                    game.apply(
                        min(
                            actions,
                            key=lambda action: (counts[codes[action.tile_instance_id]], action.tile_instance_id),
                        )
                    )
                else:
                    game.apply(actions[0])
    pytest.fail("seed-42 game did not end within 1500 transitions")


@pytest.fixture(scope="module")
def replay(completed_game: Game) -> Replay:
    return _record(completed_game)


def test_seed_42_json_replay_reconstructs_full_state_and_settlement(completed_game: Game, replay: Replay) -> None:
    result = completed_game.game_result()
    assert result.reason is GameEndReason.DEALER_CYCLE_COMPLETE
    assert result.rounds_played > 1
    state = reconstruct(loads(dumps(replay)), TW16MM2025())
    assert state == completed_game.state
    assert state.result == result
    assert state.players == completed_game.state.players  # Hands, melds, flowers, discards, scores, and rule states.
    assert state.round == completed_game.state.round  # Includes the remaining wall and any settlement transfers.
    assert state.next_event_sequence == len(replay.events)


def test_seed_42_replays_calls_kongs_wins_and_automatic_transitions(replay: Replay, completed_game: Game) -> None:
    assert {event.kind for event in replay.events} >= {
        EventKind.CHI_CALLED,
        EventKind.PON_CALLED,
        EventKind.ADDED_KONG_PROPOSED,
        EventKind.ROUND_DRAWN,
        EventKind.GAME_ENDED,
    }
    assert {e.payload.meld.kind for e in replay.events if isinstance(e.payload, KongDeclaredPayload)} == {
        MeldKind.CONCEALED_KONG,
        MeldKind.EXPOSED_KONG,
        MeldKind.ADDED_KONG,
    }
    assert {e.payload.winning.source for e in replay.events if isinstance(e.payload, WinDeclaredPayload)} == {
        WinSource.DISCARD,
        WinSource.SELF_DRAW,
    }
    assert any(
        earlier.kind is later.kind is EventKind.REACTION_CLAIMED
        and earlier.payload.trigger_event_sequence == later.payload.trigger_event_sequence
        for earlier, later in pairwise(replay.events)
    )
    assert any(
        earlier.kind is EventKind.FLOWER_REPLACEMENT_DRAWN
        and later.kind is EventKind.FLOWER_REVEALED
        and earlier.payload.tile_instance_id == later.payload.tile_instance_id
        for earlier, later in pairwise(replay.events)
    )
    assert any(
        e.kind is EventKind.ROUND_ENDED and e.payload.result.reason is RoundEndReason.WALL_EXHAUSTED
        for e in replay.events
    )
    assert reconstruct(replay, TW16MM2025()) == completed_game.state


def _install_wall(
    monkeypatch: pytest.MonkeyPatch, fixed_hands: dict[Seat, tuple[int, ...]], live_draws: tuple[int, ...] = ()
) -> None:
    # Arrange a complete physical wall. Both games still deal, validate and settle through Game.
    reserved = {*live_draws, *(tile for hand in fixed_hands.values() for tile in hand)}
    filler = iter(i for i in range(136) if i not in reserved)
    hands = {}
    for seat in Seat:
        fixed = fixed_hands.get(seat, ())
        size = 17 if seat is Seat.EAST else 16
        hands[seat] = fixed + tuple(next(filler) for _ in range(size - len(fixed)))
    dealt = tuple(tile for start in range(0, 16, 4) for seat in Seat for tile in hands[seat][start : start + 4])
    dealt += (hands[Seat.EAST][-1],)
    used = {*dealt, *live_draws}
    ids = dealt + live_draws + tuple(i for i in range(144) if i not in used)
    assert sorted(ids) == list(range(144))
    monkeypatch.setattr("twmahjong.core.game.build_wall", lambda catalog, rng: WallState(remaining_tile_ids=ids))


def _pass_reactions(game: Game) -> None:
    decision = game.current_actor()
    assert decision.kind in {DecisionKind.REACTION, DecisionKind.AUTOMATIC}
    for actor in decision.eligible_actors:
        game.apply(PassAction(actor=actor))


def test_replay_rob_kong_and_passed_win_until_discard(monkeypatch: pytest.MonkeyPatch) -> None:
    # West waits on m1. After passing on East's m1 discard, West must discard before robbing South's m1 kong.
    _install_wall(
        monkeypatch,
        {
            Seat.EAST: (2,),
            Seat.SOUTH: (0, 1, 3, 126),
            Seat.WEST: (4, 8, 12, 13, 14, 40, 41, 42, 80, 81, 82, 108, 109, 110, 120, 121),
        },
        live_draws=(124, 128, 132, 135),
    )
    game = Game(TW16MM2025(), seed=42)
    game.start()
    game.apply(DiscardAction(actor=Seat.EAST, tile_instance_id=2))
    assert any(isinstance(action, WinAction) for action in game.legal_actions(Seat.WEST))
    game.apply(PonAction(actor=Seat.SOUTH, hand_tile_instance_ids=(0, 1), claimed_tile_instance_id=2))
    _pass_reactions(game)
    assert game.state.player(Seat.WEST).rule_state.passed_win
    assert [event.kind for event in game.events[-2:]] == [EventKind.PASSED_WIN_CHANGED, EventKind.REACTION_PASSED]
    assert reconstruct(_record(game), TW16MM2025()) == game.state
    game.advance()
    game.apply(DiscardAction(actor=Seat.SOUTH, tile_instance_id=126))
    _pass_reactions(game)
    game.advance()
    reset = game.apply(DiscardAction(actor=Seat.WEST, tile_instance_id=124))
    assert [event.kind for event in reset.events] == [EventKind.TILE_DISCARDED, EventKind.PASSED_WIN_CHANGED]
    assert not reset.state.player(Seat.WEST).rule_state.passed_win
    for actor, tile_id in ((Seat.NORTH, 128), (Seat.EAST, 132)):
        _pass_reactions(game)
        game.advance()
        game.apply(DiscardAction(actor=actor, tile_instance_id=tile_id))
    _pass_reactions(game)
    game.advance()
    game.apply(AddedKongAction(actor=Seat.SOUTH, meld_index=0, tile_instance_id=3))
    assert reconstruct(_record(game), TW16MM2025()) == game.state
    game.apply(WinAction(actor=Seat.WEST, source=WinSource.ROB_KONG, winning_tile_instance_id=3))
    game.advance()
    assert game.round_result().winning.source is WinSource.ROB_KONG
    assert game.state.player(Seat.SOUTH).hand.melds[0].kind is MeldKind.PON
    assert reconstruct(loads(dumps(_record(game))), TW16MM2025()) == game.state


def test_replay_game_ending_on_negative_score(monkeypatch: pytest.MonkeyPatch) -> None:
    # Dealer completes four wind triplets, a dragon triplet and a dragon pair on the extra dealt tile.
    _install_wall(monkeypatch, {Seat.EAST: EAST_WINNING_HAND})
    game = Game(TW16MM2025(), seed=42)
    game.start()
    for _ in range(10):
        game.apply(WinAction(actor=Seat.EAST, source=WinSource.SELF_DRAW, winning_tile_instance_id=129))
        game.advance()
        if game.is_game_terminal():
            break
    assert game.game_result().reason is GameEndReason.NEGATIVE_SCORE
    assert any(score < 0 for _, score in game.game_result().final_scores)
    assert reconstruct(loads(dumps(_record(game))), TW16MM2025()) == game.state


def test_replay_requires_both_passed_win_changes_around_a_declined_self_win_discard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_wall(monkeypatch, {Seat.EAST: EAST_WINNING_HAND})
    game = Game(TW16MM2025(), seed=42)
    game.start()
    transition = game.apply(DiscardAction(actor=Seat.EAST, tile_instance_id=129))
    assert [event.kind for event in transition.events] == [
        EventKind.PASSED_WIN_CHANGED,
        EventKind.TILE_DISCARDED,
        EventKind.PASSED_WIN_CHANGED,
    ]
    replay = _record(game)
    assert reconstruct(replay, TW16MM2025()) == game.state
    for missing in transition.events[1:]:
        damaged = replay.model_copy(update={"events": replay.events[: missing.sequence]})
        with pytest.raises(ReplayValidationError) as failure:
            reconstruct(damaged, TW16MM2025())
        assert failure.value.sequence == missing.sequence


def _event_index(replay: Replay, kind: EventKind) -> int:
    return next(event.sequence for event in replay.events if event.kind is kind)


def _replace_event(replay: Replay, event: Event) -> Replay:
    index = event.sequence
    return replay.model_copy(update={"events": (*replay.events[:index], event, *replay.events[index + 1 :])})


@pytest.mark.parametrize("edit", ["delete", "duplicate", "reorder"])
def test_replay_rejects_noncontiguous_events(replay: Replay, edit: str) -> None:
    # model_copy bypasses schema ordering checks so reconstruction receives the corrupt stream.
    events = list(replay.events)
    match edit:
        case "delete":
            del events[81]
        case "duplicate":
            events.insert(81, events[81])
        case "reorder":
            events[81], events[82] = events[82], events[81]
    with pytest.raises(ReplayValidationError):
        reconstruct(replay.model_copy(update={"events": tuple(events)}), TW16MM2025())


@pytest.mark.parametrize(
    "kind", [EventKind.TILES_DEALT, EventKind.HAND_SCORED, EventKind.ROUND_ENDED, EventKind.GAME_ENDED]
)
def test_replay_rejects_truncated_transitions_or_missing_game_end(replay: Replay, kind: EventKind) -> None:
    if kind is EventKind.ROUND_ENDED:
        index = _event_index(replay, EventKind.HAND_SCORED) + 2
        assert replay.events[index].kind is kind
    else:
        index = _event_index(replay, kind)
    damaged = replay.model_copy(update={"events": replay.events[:index]})
    with pytest.raises(ReplayValidationError) as failure:
        reconstruct(damaged, TW16MM2025())
    assert failure.value.sequence == index


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("protocol_version", "9.9"),
        ("ruleset_version", 1),
        ("ruleset_id", "different-ruleset"),
        ("engine_version", "0.0.0"),
        ("game_id", "different-game"),
        ("players", ("south", "east", "west", "north")),
        ("seed", "42"),
    ],
)
def test_replay_rejects_invalid_header_before_start(
    replay: Replay, field: str, value: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_start(game: Game) -> None:
        pytest.fail("invalid header reached Game.start")

    monkeypatch.setattr(Game, "start", fail_start)
    if field in {"ruleset_version", "ruleset_id"}:
        update = {"ruleset": replay.header.ruleset.model_copy(update={field: value})}
        field = "ruleset"
    else:
        update = {field: value}
    damaged = replay.model_copy(update={"header": replay.header.model_copy(update=update)})
    with pytest.raises(ReplayValidationError, match=field) as failure:
        reconstruct(damaged, TW16MM2025())
    assert isinstance(failure.value, ProtocolError)
    assert isinstance(failure.value, ValueError)
    assert failure.value.sequence is None


def test_replay_rejects_non_replay_input_and_empty_replay(replay: Replay) -> None:
    with pytest.raises(ReplayValidationError, match="Replay instance"):
        reconstruct(replay.model_dump(), TW16MM2025())
    with pytest.raises(ReplayValidationError, match="must contain events"):
        reconstruct(replay.model_copy(update={"events": (), "result": None}), TW16MM2025())


def test_replay_rejects_illegal_discard_tile(replay: Replay) -> None:
    index = _event_index(replay, EventKind.TILE_DISCARDED)
    event = replay.events[index]
    damaged = _replace_event(
        replay, event.model_copy(update={"payload": event.payload.model_copy(update={"tile_instance_id": 136})})
    )
    with pytest.raises(ReplayValidationError) as failure:
        reconstruct(damaged, TW16MM2025())
    assert failure.value.sequence == index
    assert isinstance(failure.value.__cause__, InvalidActionError)


@pytest.mark.parametrize("kind", [EventKind.TILE_DRAWN, EventKind.REACTION_CLAIMED])
def test_replay_rejects_mismatched_transition_payload(replay: Replay, kind: EventKind) -> None:
    index = _event_index(replay, kind)
    event = replay.events[index]
    field = "tile_instance_id" if kind is EventKind.TILE_DRAWN else "trigger_event_sequence"
    payload = event.payload.model_copy(update={field: -1})
    with pytest.raises(ReplayValidationError, match="does not match generated") as failure:
        reconstruct(_replace_event(replay, event.model_copy(update={"payload": payload})), TW16MM2025())
    assert failure.value.sequence == index


@pytest.mark.parametrize("field", ["final_scores", "ranking", "rounds_played"])
def test_replay_rejects_tampered_terminal_result(replay: Replay, field: str) -> None:
    result = replay.result
    assert result is not None
    first_seat, first_score = result.final_scores[0]
    changes = {
        "final_scores": ((first_seat, first_score + 1), *result.final_scores[1:]),
        "ranking": result.ranking[::-1],
        "rounds_played": result.rounds_played + 1,
    }
    damaged = replay.model_copy(update={"result": result.model_copy(update={field: changes[field]})})
    with pytest.raises(ReplayValidationError, match="recorded result does not match") as failure:
        reconstruct(damaged, TW16MM2025())
    assert failure.value.sequence == replay.events[-1].sequence


def test_replay_rejects_trailing_event_after_game_end(replay: Replay) -> None:
    trailing = replay.events[-1].model_copy(update={"sequence": len(replay.events)})
    with pytest.raises(ReplayValidationError, match="after game end") as failure:
        reconstruct(replay.model_copy(update={"events": (*replay.events, trailing)}), TW16MM2025())
    assert failure.value.sequence == trailing.sequence


@pytest.mark.parametrize("method", ["start", "advance"])
def test_replay_wraps_engine_transition_errors(replay: Replay, method: str, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: object) -> None:
        raise ValueError("forced engine error")

    monkeypatch.setattr(Game, method, fail)
    with pytest.raises(ReplayValidationError, match="forced engine error") as failure:
        reconstruct(replay, TW16MM2025())
    assert isinstance(failure.value.__cause__, ValueError)
    assert failure.value.sequence == (0 if method == "start" else _event_index(replay, EventKind.TILE_DRAWN))


def test_replay_terminal_result_is_optional(replay: Replay, completed_game: Game) -> None:
    assert reconstruct(replay.model_copy(update={"result": None}), TW16MM2025()) == completed_game.state


def test_replay_is_repeatable_without_global_randomness_clock_or_external_io(
    replay: Replay, completed_game: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("reconstruction accessed global randomness, the clock or external I/O")

    with monkeypatch.context() as patch:
        for name in ("Random", "SystemRandom", "random", "seed", "getrandbits", "randrange", "choice", "shuffle"):
            patch.setattr(random, name, forbidden)
        for module, name in (
            (os, "urandom"),
            (os, "open"),
            (builtins, "open"),
            (io, "open"),
            (socket, "socket"),
            (time, "time"),
            (time, "monotonic"),
        ):
            patch.setattr(module, name, forbidden)
        first = reconstruct(replay, TW16MM2025())
        second = reconstruct(replay, TW16MM2025())
    assert first == second == completed_game.state
