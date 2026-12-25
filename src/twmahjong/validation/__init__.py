"""Invariant and simulation validation boundaries."""

from twmahjong.validation.invariants import (
    InvariantViolation,
    validate_decision_eligibility,
    validate_event_sequence,
    validate_game_invariants,
    validate_invalid_action_atomicity,
    validate_invariants,
    validate_non_deadlock,
    validate_observation_privacy,
    validate_purity,
    validate_replay_equivalence,
    validate_terminal_rejection,
)
from twmahjong.validation.simulator import (
    SeedDigest,
    SimulationFailure,
    SimulationReport,
    reference_agents_for_seed,
    run_reference_simulation,
    simulate,
)

__all__ = [
    "InvariantViolation",
    "SeedDigest",
    "SimulationFailure",
    "SimulationReport",
    "reference_agents_for_seed",
    "run_reference_simulation",
    "simulate",
    "validate_decision_eligibility",
    "validate_event_sequence",
    "validate_game_invariants",
    "validate_invalid_action_atomicity",
    "validate_invariants",
    "validate_non_deadlock",
    "validate_observation_privacy",
    "validate_purity",
    "validate_replay_equivalence",
    "validate_terminal_rejection",
]
