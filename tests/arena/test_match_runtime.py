"""Shared session boundaries and authoritative trajectory checks for tw16-mm-2025@2."""

import pytest

from twmahjong import TW16MM2025, Game
from twmahjong.agents.reference import reference_agents_for_seed
from twmahjong.arena import DecisionResponse, MatchRunner, MatchSession, StopReason
from twmahjong.core.action import DiscardAction, SemanticAction
from twmahjong.core.decision import DecisionKind
from twmahjong.core.exceptions import InvalidActionError
from twmahjong.core.seat import Seat
from twmahjong.observation import Observation


def new_game(seed: int = 0) -> Game:
    game = Game(TW16MM2025(), seed)
    game.start()
    return game


def test_match_runner_matches_engine_across_rounds_and_multi_actor_reactions() -> None:
    game = new_game()
    direct = new_game()
    agents = dict(zip(Seat, reference_agents_for_seed(0), strict=True))
    runner = MatchRunner(MatchSession(game), dict(zip(Seat, reference_agents_for_seed(0), strict=True)))
    multi = 0
    while not direct.is_game_terminal():
        decision = direct.current_actor()
        if decision.kind == DecisionKind.AUTOMATIC:
            direct.advance()
        else:
            multi += len(decision.eligible_actors) > 1
            actor = decision.eligible_actors[0]
            direct.apply(agents[actor].choose_action(direct.observe(actor)))
        reason = runner.run(max_transitions=runner.session.transitions + 1)
        assert reason == (StopReason.GAME_END if direct.is_game_terminal() else StopReason.LIMIT)
        assert (game.state, game.events) == (direct.state, direct.events)
    assert multi and runner.session.rounds_ended > 1


def test_external_seat_and_rejected_actions_preserve_observation_state_and_events() -> None:
    game = new_game()
    session = MatchSession(game)
    players = dict.fromkeys(Seat)
    assert MatchRunner(session, players).run() is StopReason.INPUT
    request = session.request()
    assert set(request.model_dump()) == {"decision_id", "observation"}
    assert request.observation == game.observe(Seat.EAST)
    state, events = game.state, game.events
    action = request.observation.legal_actions[0]
    for response in [
        DecisionResponse(decision_id=request.decision_id, action=DiscardAction(actor=Seat.EAST, tile_instance_id=-1)),
        DecisionResponse(decision_id=request.decision_id, action=action.model_copy(update={"actor": Seat.SOUTH})),
        DecisionResponse(decision_id="old", action=action),
    ]:
        with pytest.raises(InvalidActionError):
            session.submit(response)
        assert game.state is state and game.events is events and session.transitions == 0
        assert session.request() is request
    accepted = DecisionResponse(decision_id=request.decision_id, action=action)
    session.submit(accepted)
    with pytest.raises(InvalidActionError):
        session.submit(accepted)
    assert session.transitions == 1


def test_agent_cannot_play_for_another_eligible_responder() -> None:
    game = new_game()
    agents = dict(zip(Seat, reference_agents_for_seed(0), strict=True))
    session = MatchSession(game)
    runner = MatchRunner(session, agents)
    while len(game.current_actor().eligible_actors) < 2:
        assert runner.run(max_transitions=session.transitions + 1) == StopReason.LIMIT
    seat, other = game.current_actor().eligible_actors[:2]
    other_action = game.legal_actions(other)[0]
    state, events = game.state, game.events

    class WrongSeat:
        def choose_action(self, observation: Observation) -> SemanticAction:
            return other_action

    runner.players[seat] = WrongSeat()
    with pytest.raises(InvalidActionError):
        runner.run()
    assert game.state is state and game.events is events


def test_concurrent_reaction_requests_remain_valid_until_their_own_submit() -> None:
    game = new_game()
    session = MatchSession(game)
    agents = dict(zip(Seat, reference_agents_for_seed(0), strict=True))
    runner = MatchRunner(session, agents)
    while len(game.current_actor().eligible_actors) < 2:
        assert runner.run(max_transitions=session.transitions + 1) == StopReason.LIMIT
    requests = [session.request(seat) for seat in game.current_actor().eligible_actors]
    for request in reversed(requests):
        seat = request.observation.player
        assert session.request(seat) is request
        assert game.observe(seat) == request.observation
        response = DecisionResponse(
            decision_id=request.decision_id, action=agents[seat].choose_action(request.observation)
        )
        session.submit(response)
        with pytest.raises(InvalidActionError):
            session.submit(response)
    assert game.current_actor().kind == DecisionKind.AUTOMATIC
    session.advance()
