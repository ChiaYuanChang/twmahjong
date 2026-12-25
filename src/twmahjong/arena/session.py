"""Single-writer decision boundaries over a started Game."""

from uuid import uuid4

from twmahjong.core.action import SemanticAction
from twmahjong.core.event import EventKind
from twmahjong.core.exceptions import InvalidActionError
from twmahjong.core.game import Game
from twmahjong.core.model import DomainModel
from twmahjong.core.seat import Seat
from twmahjong.core.transition import Transition
from twmahjong.observation import Observation


class DecisionRequest(DomainModel):
    """Viewer-local input. The opaque correlation ID contains no engine metadata."""

    decision_id: str
    observation: Observation


class DecisionDiagnostics(DomainModel):
    model: str | None = None
    provider: str = "local"
    thinking: str = "off"
    skill_version: str = "none"
    attempts: int = 1
    fallback_reason: str | None = None
    reasoning_tokens: int | None = None
    finish_reason: str | None = None
    goal_mode: str = "balanced"
    goal_posture: str | None = None
    raw_response: str | None = None
    error: str | None = None


class DecisionResponse(DomainModel):
    decision_id: str
    action: SemanticAction
    diagnostics: DecisionDiagnostics = DecisionDiagnostics()
    latency_ms: float = 0


class MatchSession:
    """All writers submit through this session. Only Game commits state and events."""

    def __init__(self, game: Game) -> None:
        self.game = game
        self.transitions = 0
        self.rounds_ended = 0
        self._pending: dict[Seat, DecisionRequest] = {}

    def request(self, seat: Seat | None = None) -> DecisionRequest:
        actors = self.game.current_actor().eligible_actors
        if not actors or (seat is not None and seat not in actors):
            raise InvalidActionError("No pending decision for this player")
        actor = actors[0] if seat is None else seat
        if actor not in self._pending:
            self._pending[actor] = DecisionRequest(decision_id=uuid4().hex, observation=self.game.observe(actor))
        return self._pending[actor]

    def submit(self, response: DecisionResponse) -> Transition:
        pending = self._pending.get(response.action.actor)
        if pending is None or response.decision_id != pending.decision_id:
            raise InvalidActionError("Stale decision or wrong actor")
        transition = self.game.apply(response.action)
        # Other eligible responders may already have viewer-local requests in flight.
        # Only retain them while their original window is still open.
        if len(self._pending) > 1:
            remaining = self.game.current_actor().eligible_actors
            self._pending = {seat: req for seat, req in self._pending.items() if seat in remaining}
        else:
            self._pending.clear()
        return self._accepted(transition)

    def advance(self) -> Transition:
        transition = self.game.advance()
        self._pending.clear()
        return self._accepted(transition)

    def _accepted(self, transition: Transition) -> Transition:
        self.transitions += 1
        self.rounds_ended += sum(event.kind is EventKind.ROUND_ENDED for event in transition.events)
        return transition
