"""Shared Pydantic contract guarantees for the uncommitted domain models."""

import inspect
from types import ModuleType

from pydantic import BaseModel

import twmahjong.core.action as action_module
import twmahjong.core.decision as decision_module
import twmahjong.core.event as event_module
import twmahjong.core.hand as hand_module
import twmahjong.core.meld as meld_module
import twmahjong.core.result as result_module
import twmahjong.core.ruleset as ruleset_module
import twmahjong.core.state as state_module
import twmahjong.core.tile as tile_module
import twmahjong.core.transition as transition_module
import twmahjong.observation.semantic as observation_module


def _domain_models(module: ModuleType) -> tuple[type[BaseModel], ...]:
    return tuple(
        model
        for _name, model in inspect.getmembers(module, inspect.isclass)
        if issubclass(model, BaseModel) and model.__module__ == module.__name__
    )


def test_domain_contract_fields_have_descriptions() -> None:
    modules = (
        action_module,
        hand_module,
        transition_module,
        decision_module,
        event_module,
        meld_module,
        result_module,
        state_module,
        tile_module,
        observation_module,
        ruleset_module,
    )

    for module in modules:
        for model in _domain_models(module):
            assert model.model_config["frozen"] is True
            assert model.model_config["extra"] == "forbid"
            for field_name, field in model.model_fields.items():
                assert field.description, f"{model.__name__}.{field_name} lacks a description"


def test_optional_domain_defaults_are_stable() -> None:
    assert decision_module.DecisionContext.automatic().eligible_actors == ()
    assert state_module.WallState().remaining_tile_ids == ()
    assert state_module.PlayerRuleState().passed_win is False
    assert state_module.PlayerState.model_fields["score"].default == 0
    assert state_module.PlayerState.model_fields["discards"].default == ()
    assert state_module.GameState.model_fields["next_event_sequence"].default == 0
    assert "events" not in state_module.GameState.model_fields
