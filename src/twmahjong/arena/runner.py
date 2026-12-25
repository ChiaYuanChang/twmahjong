"""Run automatic operations and agent turns, yielding at caller-selected boundaries."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from time import perf_counter
from typing import Literal

from twmahjong.arena.base import Agent
from twmahjong.arena.session import DecisionDiagnostics, DecisionRequest, DecisionResponse, MatchSession
from twmahjong.core.decision import DecisionKind
from twmahjong.core.exceptions import InvalidActionError
from twmahjong.core.seat import Seat


@dataclass(frozen=True, slots=True)
class Participant:
    """A stable experiment identity and a fresh, isolated player factory for each episode."""

    participant_id: str
    factory: Callable[[], Agent]
    version: str = "unspecified"

    def __post_init__(self) -> None:
        if not self.participant_id.strip():
            raise ValueError("participant_id cannot be empty")


class StopReason(StrEnum):
    INPUT = "input"
    ROUND_END = "round_end"
    GAME_END = "game_end"
    LIMIT = "limit"
    INTERRUPTED = "interrupted"


type Recorder = Callable[[DecisionRequest, DecisionResponse], None]
type Choose = Callable[[Agent, DecisionRequest], DecisionResponse | None]


def choose(agent: Agent, request: DecisionRequest) -> DecisionResponse:
    """Keep the ordinary Agent contract small. Instrumented players can supply diagnostics."""
    start = perf_counter()
    action = agent.choose_action(request.observation)
    elapsed = (perf_counter() - start) * 1000
    diagnostics = getattr(agent, "decision_diagnostics", None)
    return DecisionResponse(
        decision_id=request.decision_id,
        action=action,
        latency_ms=elapsed,
        diagnostics=diagnostics if isinstance(diagnostics, DecisionDiagnostics) else DecisionDiagnostics(),
    )


class MatchRunner:
    """None seats are controlled by the caller. Limits count transitions since session creation."""

    def __init__(
        self,
        session: MatchSession,
        players: Mapping[Seat, Agent | None],
        *,
        recorder: Recorder | None = None,
        select: Choose = choose,
        on_commit: Recorder | None = None,
    ) -> None:
        if set(players) != set(Seat):
            raise ValueError("Exactly four seats are required")
        self.session = session
        self.players = dict(players)
        self._recorder = recorder
        self._select = select
        self._on_commit = on_commit

    def run(
        self,
        *,
        max_transitions: int | None = None,
        max_rounds: int | None = None,
        stop_at_round_end: bool = False,
        reaction_order: Literal["seat", "external_first", "agent_first"] = "seat",
    ) -> StopReason:
        """Choose who responds first within a reaction window. Game still arbitrates priority."""
        if reaction_order not in ("seat", "external_first", "agent_first"):
            raise ValueError("Unknown reaction order")
        session = self.session
        game = session.game
        while not game.is_game_terminal():
            if (stop_at_round_end and game.is_round_terminal()) or (
                max_rounds is not None and session.rounds_ended >= max_rounds
            ):
                return StopReason.ROUND_END
            if max_transitions is not None and session.transitions >= max_transitions:
                return StopReason.LIMIT
            decision = game.current_actor()
            if decision.kind is DecisionKind.AUTOMATIC:
                session.advance()
                continue
            actors = decision.eligible_actors
            if reaction_order == "external_first" and any(self.players[seat] is None for seat in actors):
                return StopReason.INPUT
            seat = actors[0]
            if reaction_order == "agent_first":
                seat = next((actor for actor in actors if self.players[actor] is not None), seat)
            agent = self.players[seat]
            if agent is None:
                return StopReason.INPUT
            request = session.request(seat)
            response = self._select(agent, request)
            if response is None:
                return StopReason.INTERRUPTED
            if response.action.actor != seat or response.decision_id != request.decision_id:
                raise InvalidActionError("Response does not match the requested seat or decision")
            if self._recorder is not None:
                self._recorder(request, response)
            session.submit(response)
            if self._on_commit is not None:
                self._on_commit(request, response)
        return StopReason.GAME_END
