"""Typed exceptions exposed by the core engine boundary."""


class TWMahjongError(Exception):
    """Base exception for package-defined failures."""


class InvalidActionError(TWMahjongError):
    """Raised when an action is not legal in the current decision window."""


class TerminalStateError(TWMahjongError):
    """Raised when an action is submitted after the relevant terminal state."""


class InvalidTileCatalogError(TWMahjongError, ValueError):
    """Raised by ruleset catalog validation outside Pydantic model construction."""


class ProtocolError(TWMahjongError):
    """Base exception for event protocol failures."""


class UnsupportedProtocolVersionError(ProtocolError, ValueError):
    """Raised when an event protocol version is unsupported."""


class InvalidReplayPayloadError(ProtocolError, ValueError):
    """Raised when a replay or event projection violates its wire contract."""


class ReplayValidationError(ProtocolError, ValueError):
    """Raised when a replay is incompatible with authoritative reconstruction."""

    def __init__(self, message: str, sequence: int | None = None) -> None:
        super().__init__(message)
        self.sequence = sequence


class FeatureNotImplementedError(TWMahjongError, NotImplementedError):
    """Raised by a declared contract whose implementation ticket is still open."""

    def __init__(self, capability: str, ticket_id: str) -> None:
        self.capability = capability
        self.ticket_id = ticket_id
        super().__init__(f"{capability} is not implemented; see {ticket_id}")
