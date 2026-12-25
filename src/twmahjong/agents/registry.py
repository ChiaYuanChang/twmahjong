"""Four-seat configuration and construction of observation-only agents."""

import os
from collections.abc import Callable, Mapping, Sequence
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from pydantic import Field

from twmahjong.agents.clients import LLMClient, LLMConfig, LLMSettings, make_llm_client, redact_secret
from twmahjong.agents.goal import GoalMode
from twmahjong.agents.heuristic import HeuristicAgent, PersonalityKind
from twmahjong.agents.llm import LLMAgent
from twmahjong.agents.reference import ReferenceAgent
from twmahjong.arena import Agent, Participant
from twmahjong.core.exceptions import FeatureNotImplementedError
from twmahjong.core.model import DomainModel
from twmahjong.core.seat import Seat
from twmahjong.core.tile import TileCatalog


class SeatActorKind(StrEnum):
    HUMAN = "human"
    LLM = "llm"
    ALGORITHM = "algorithm"
    RL = "rl"


class HumanSeatConfig(DomainModel):
    kind: Literal[SeatActorKind.HUMAN] = SeatActorKind.HUMAN
    label: str = "human"


class AlgorithmSeatConfig(DomainModel):
    kind: Literal[SeatActorKind.ALGORITHM] = SeatActorKind.ALGORITHM
    algorithm: Literal["reference", "heuristic"] = "reference"
    goal_mode: GoalMode = GoalMode.BALANCED
    personality: PersonalityKind | Literal["random"] = PersonalityKind.BALANCED
    defense: float | None = Field(default=None, ge=0.0, le=1.0)


class LLMSeatConfig(LLMSettings):
    kind: Literal[SeatActorKind.LLM] = SeatActorKind.LLM
    api_key_env: str | None = None
    skill_file: str | None = None


class RLSeatConfig(DomainModel):
    kind: Literal[SeatActorKind.RL] = SeatActorKind.RL
    model_id: str = "reserved"
    checkpoint_path: str | None = None


SeatConfig = Annotated[
    HumanSeatConfig | AlgorithmSeatConfig | LLMSeatConfig | RLSeatConfig, Field(discriminator="kind")
]


class TableSeatsConfig(DomainModel):
    east: SeatConfig
    south: SeatConfig
    west: SeatConfig
    north: SeatConfig

    def as_tuple(self) -> tuple[SeatConfig, SeatConfig, SeatConfig, SeatConfig]:
        return self.east, self.south, self.west, self.north

    def as_dict(self) -> dict[Seat, SeatConfig]:
        return dict(zip(Seat, self.as_tuple(), strict=True))

    @classmethod
    def from_tuple(cls, seats: Sequence[SeatConfig]) -> Self:
        if len(seats) != len(Seat):
            raise ValueError("A table requires exactly four seats")
        east, south, west, north = seats
        return cls(east=east, south=south, west=west, north=north)


def parse_seat_spec(spec: str, *, llm_defaults: LLMSeatConfig | None = None) -> SeatConfig:
    name = spec.strip().lower()
    match name:
        case "human":
            return HumanSeatConfig()
        case "reference" | "ref":
            return AlgorithmSeatConfig()
        case "heuristic":
            return AlgorithmSeatConfig(algorithm="heuristic")
        case "qwen" | "llm":
            return llm_defaults if llm_defaults is not None else LLMSeatConfig()
        case "rl":
            return RLSeatConfig()
        case _ if name.startswith("heuristic:"):
            value = name.removeprefix("heuristic:")
            personality = "random" if value == "random" else PersonalityKind(value)
            return AlgorithmSeatConfig(algorithm="heuristic", personality=personality)
        case _:
            raise ValueError(f"Unknown seat spec: {spec}")


def resolve_llm_config(seat: LLMSeatConfig, api_key: str | None = None, skill_text: str | None = None) -> LLMConfig:
    if api_key is None and seat.api_key_env is not None:
        api_key = os.environ.get(seat.api_key_env)
        if not api_key:
            raise ValueError(f"environment variable {seat.api_key_env} is not set")

    skill_version = seat.skill_version
    if seat.skill_file is not None:
        if api_key and api_key in seat.skill_file:
            raise ValueError("API key must not appear in skill file paths")
        path = Path(seat.skill_file)
        if skill_text is None:
            skill_text = path.read_text(encoding="utf-8")
            if not skill_text.strip():
                raise ValueError(f"skill file {path} is empty")
        if skill_version == "none":
            skill_version = path.stem

    settings = seat.model_dump(exclude={"kind", "api_key_env", "skill_file", "skill_version"})
    return LLMConfig(**settings, api_key=api_key, skill_version=skill_version, skill_text=skill_text)


type PolicyFactories = Mapping[str, Callable[[], Agent]]
type PlayerSpec = SeatConfig | Participant


def build_seat_agent(
    seat_config: PlayerSpec,
    *,
    seed: int,
    policy_factories: PolicyFactories | None = None,
    tile_catalog: TileCatalog | None = None,
    llm_clients: dict[tuple[str, str], LLMClient] | None = None,
    api_key: str | None = None,
    skill_text: str | None = None,
) -> Agent | None:
    """Return None for a human seat so the caller can request external input."""
    if isinstance(seat_config, Participant):
        return seat_config.factory()
    if isinstance(seat_config, HumanSeatConfig):
        return None
    if isinstance(seat_config, RLSeatConfig):
        if policy_factories and seat_config.model_id in policy_factories:
            return policy_factories[seat_config.model_id]()
        raise FeatureNotImplementedError("RL agent slot", "TWCORE-AGENT-RL-001")
    if isinstance(seat_config, AlgorithmSeatConfig):
        if seat_config.algorithm == "reference":
            return ReferenceAgent(seed)
        return HeuristicAgent(
            seed,
            personality=seat_config.personality,
            defense=seat_config.defense,
            goal_mode=seat_config.goal_mode,
            tile_catalog=tile_catalog,
        )

    config = resolve_llm_config(seat_config, api_key, skill_text)
    key = (config.provider, config.endpoint)
    client = llm_clients.get(key) if llm_clients is not None else None
    if client is None:
        client = make_llm_client(config.provider)
        if llm_clients is not None:
            llm_clients[key] = client
    return LLMAgent(client, config, fallback_seed=seed, tile_catalog=tile_catalog)


def build_table_agents(
    table: TableSeatsConfig | Sequence[SeatConfig],
    *,
    seed: int,
    policy_factories: PolicyFactories | None = None,
    tile_catalog: TileCatalog | None = None,
    llm_clients: dict[tuple[str, str], LLMClient] | None = None,
) -> dict[Seat, Agent | None]:
    if not isinstance(table, TableSeatsConfig):
        table = TableSeatsConfig.from_tuple(table)
    return build_players(
        table.as_dict(),
        seed=seed,
        tile_catalog=tile_catalog,
        llm_clients=llm_clients,
        policy_factories=policy_factories,
    )


def build_players(
    seats: Mapping[Seat, PlayerSpec],
    *,
    seed: int,
    tile_catalog: TileCatalog | None = None,
    llm_clients: dict[tuple[str, str], LLMClient] | None = None,
    policy_factories: PolicyFactories | None = None,
) -> dict[Seat, Agent | None]:
    """Materialize only requested seats. The seat stream is independent of mapping order."""
    clients = {} if llm_clients is None else llm_clients
    return {
        seat: build_seat_agent(
            config,
            seed=4 * seed + index,
            tile_catalog=tile_catalog,
            llm_clients=clients,
            policy_factories=policy_factories,
        )
        for index, seat in enumerate(Seat)
        if (config := seats.get(seat)) is not None
    }


def describe_seat(seat_config: SeatConfig) -> dict[str, Any]:
    """Expose actor settings without credentials, endpoints or local file paths."""
    if isinstance(seat_config, LLMSeatConfig):
        key = os.environ.get(seat_config.api_key_env) if seat_config.api_key_env else None
        return {
            "kind": seat_config.kind.value,
            "provider": seat_config.provider,
            "model": redact_secret(seat_config.model, key),
            "thinking": str(seat_config.resolved_thinking or "default"),
            "goal_mode": seat_config.goal_mode.value,
            "skill_version": redact_secret(seat_config.skill_version, key),
        }
    return seat_config.model_dump(mode="json", exclude={"checkpoint_path"})
