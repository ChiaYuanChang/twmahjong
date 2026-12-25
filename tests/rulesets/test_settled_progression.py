"""Real scoring/settlement through continuation, owned shuffle stream and terminal result."""

import pytest
from test_scoring import scoring_state

from twmahjong import TW16MM2025, Game
from twmahjong.core.action import WinAction
from twmahjong.core.event import EventKind
from twmahjong.core.exceptions import InvalidActionError
from twmahjong.core.phase import Phase
from twmahjong.core.result import GameEndReason, WinSource
from twmahjong.core.seat import Seat
from twmahjong.core.state import WallState
from twmahjong.rulesets.tw16_mm_2025.winning import winning_action


def install_win(game: Game, winner: Seat, source: WinSource = WinSource.SELF_DRAW) -> WinAction:
    fixture = scoring_state(winner=winner, dealer=game.state.round.dealer, source=source, winning_code="s7")
    game._state = game.state.model_copy(
        update={
            "players": tuple(
                p.model_copy(update={"hand": fixture.player(p.seat).hand, "discards": fixture.player(p.seat).discards})
                for p in game.state.players
            ),
            "round": fixture.round.model_copy(
                update={
                    "round_index": game.state.round.round_index,
                    "dealer_repeat_count": game.state.round.dealer_repeat_count,
                }
            ),
        }
    )
    return winning_action(game.state, winner)


def finish_win(game: Game, winner: Seat, source: WinSource = WinSource.SELF_DRAW) -> None:
    action = install_win(game, winner, source)
    old_scores = {p.seat: p.score for p in game.state.players}
    wall = game.state.round.wall
    transition = game.apply(action)
    if source is not WinSource.SELF_DRAW:
        assert not game.is_round_terminal()
        transition = game.advance()
    assert [e.kind for e in transition.events] == [
        EventKind.WIN_DECLARED,
        EventKind.HAND_SCORED,
        EventKind.SCORE_SETTLED,
        EventKind.ROUND_ENDED,
    ]
    result = game.round_result()
    for transfer in result.settlement.transfers:
        old_scores[transfer.payer] -= transfer.points
        old_scores[transfer.receiver] += transfer.points
    assert {p.seat: p.score for p in game.state.players} == old_scores
    assert sum(old_scores.values()) == 120000
    assert game.state.round.wall == wall
    assert result.winning.decomposition == result.scoring.decomposition
    located = [
        *game.state.round.wall.remaining_tile_ids,
        *(i for p in game.state.players for i in (*p.hand.concealed_tile_ids, *p.hand.flower_tile_ids, *p.discards)),
        *(i for p in game.state.players for m in p.hand.melds for i in m.tile_instance_ids),
    ]
    assert sorted(located) == list(range(144))


def match() -> Game:
    game = Game(TW16MM2025(), seed=42)
    game.start()
    # Draw retains East and increments repeat, with no settlement.
    game._state = game.state.model_copy(
        update={"round": game.state.round.model_copy(update={"phase": Phase.DRAW, "wall": WallState()})}
    )
    scores = tuple(p.score for p in game.state.players)
    game.advance()
    assert game.round_result().settlement is None
    assert tuple(p.score for p in game.state.players) == scores
    game.advance()
    assert (game.state.round.dealer, game.state.round.dealer_repeat_count) == (Seat.EAST, 1)
    finish_win(game, Seat.EAST)
    game.advance()
    assert (game.state.round.dealer, game.state.round.dealer_repeat_count) == (Seat.EAST, 2)
    for next_dealer in (Seat.SOUTH, Seat.WEST, Seat.NORTH):
        finish_win(game, next_dealer, WinSource.DISCARD)
        terminal_result = game.round_result()
        game.advance()
        assert (game.state.round.dealer, game.state.round.dealer_repeat_count) == (next_dealer, 0)
        assert terminal_result.settlement.dealer_continues is False
        assert all(not p.rule_state.passed_win for p in game.state.players)
    finish_win(game, Seat.EAST)
    game.advance()
    assert game.is_game_terminal()
    assert game.game_result().reason is GameEndReason.DEALER_CYCLE_COMPLETE
    assert game.game_result().rounds_played == 6
    assert game.game_result().ranking == tuple(
        sorted(Seat, key=lambda s: (-game.state.player(s).score, tuple(Seat).index(s)))
    )
    return game


def test_complete_match_deterministic_events_scores_and_new_walls() -> None:
    first, second = match(), match()
    assert first.state == second.state and first.events == second.events
    walls = [e.payload.wall_tile_ids for e in first.events if e.kind is EventKind.ROUND_STARTED]
    assert len(walls) == 6 and len(set(walls)) == 6
    assert [e.sequence for e in first.events] == list(range(len(first.events)))
    with pytest.raises(ValueError):
        first.game_result().rounds_played = 0


def test_negative_score_after_real_settlement_precedes_next_round() -> None:
    game = Game(TW16MM2025(), seed=42)
    game.start()
    game._state = game.state.model_copy(
        update={
            "players": tuple(
                p.model_copy(update={"score": 1 if p.seat is Seat.EAST else 59999 if p.seat is Seat.NORTH else 30000})
                for p in game.state.players
            )
        }
    )
    finish_win(game, Seat.SOUTH, WinSource.DISCARD)
    transition = game.advance()
    assert [e.kind for e in transition.events] == [EventKind.GAME_ENDED]
    assert game.game_result().reason is GameEndReason.NEGATIVE_SCORE
    assert game.game_result().rounds_played == 1


def test_failed_calculation_preserves_state_events_and_rng(monkeypatch: pytest.MonkeyPatch) -> None:
    game = Game(TW16MM2025(), seed=42)
    game.start()
    action = install_win(game, Seat.EAST)
    before = game.state, game.events, game._rng.__dict__.copy()

    def fail(*args: object) -> None:
        raise InvalidActionError("invalid settlement fixture")

    monkeypatch.setattr(game.ruleset, "settle_win", fail)
    with pytest.raises(InvalidActionError):
        game.apply(action)
    assert (game.state, game.events, game._rng.__dict__) == before


def test_mismatched_scoring_rejected_before_commit(monkeypatch: pytest.MonkeyPatch) -> None:
    game = Game(TW16MM2025(), seed=42)
    game.start()
    action = install_win(game, Seat.EAST)
    score = game.ruleset.score_win(game.state, Seat.EAST)
    score = score.model_copy(update={"winning": score.winning.model_copy(update={"winning_tile_instance_id": 0})})
    monkeypatch.setattr(game.ruleset, "score_win", lambda *args: score)
    before = game.state, game.events, game._rng.__dict__.copy()
    with pytest.raises(InvalidActionError, match="context"):
        game.apply(action)
    assert (game.state, game.events, game._rng.__dict__) == before
