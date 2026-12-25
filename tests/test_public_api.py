"""Smoke tests for the installable library contract."""

import twmahjong
from twmahjong import Game, Taiwanese16
from twmahjong.agents import ReferenceAgent
from twmahjong.core.action import SemanticAction
from twmahjong.core.seat import Seat
from twmahjong.observation import Observation
from twmahjong.validation import SimulationReport, reference_agents_for_seed, simulate, validate_invariants


def test_public_package_exports_library_facade() -> None:
    game = Game.create(ruleset=Taiwanese16(), seed=42)
    assert twmahjong.TW16MM2025 is Taiwanese16

    assert twmahjong.__version__ == "0.1.0"
    assert game.seed == 42
    assert game.ruleset.descriptor.ruleset_id == "tw16-mm-2025"
    assert game.ruleset.descriptor.ruleset_version == 2


def test_started_game_exposes_player_observation() -> None:
    game = twmahjong.Game(ruleset=twmahjong.TW16MM2025(), seed=42)
    game.start()

    obs = game.observe(Seat.EAST)

    assert isinstance(obs, Observation)
    assert obs.player is Seat.EAST
    assert obs.own_concealed_tiles
    assert obs.legal_actions == game.legal_actions(Seat.EAST)


def test_public_validation_api_runs_simulation_with_an_agent_tuple() -> None:
    class FirstLegalAction:
        def choose_action(self, observation: Observation) -> SemanticAction:
            return observation.legal_actions[0]

    game = twmahjong.Game(ruleset=twmahjong.TW16MM2025(), seed=42)
    agents = (FirstLegalAction(), FirstLegalAction(), FirstLegalAction(), FirstLegalAction())

    assert validate_invariants(game.start()) == ()
    assert all(isinstance(agent, ReferenceAgent) for agent in reference_agents_for_seed(42))
    report = simulate(game.ruleset, agents, (42,), max_transitions=1)

    assert isinstance(report, SimulationReport)
    assert (report.games_requested, report.games_completed, report.transitions) == (1, 0, 1)
    assert (report.invariant_failures, report.deadlocks, report.unhandled_exceptions) == (0, 1, 0)
