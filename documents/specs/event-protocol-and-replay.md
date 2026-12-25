# Event Protocol and Replay Specification

## Versions

- Engine version describes the Python implementation release.
- Ruleset ID/version describes rule behavior.
- Protocol version describes event names and wire schemas.
- Observation schema version describes player-visible semantic fields.

## Event requirements

- **EVENT-001:** Every meaningful transition MUST emit one or more ordered semantic events.
- **EVENT-002:** Event sequence numbers MUST be strictly increasing from a defined origin.
- **EVENT-003:** Event kind and payload schema MUST be versioned.
- **EVENT-004:** Event payloads MUST be typed and validated; arbitrary dictionaries are forbidden at
  the public protocol boundary.
- **EVENT-005:** Serialization MUST be canonical so the same replay value produces identical bytes.
- **EVENT-006:** Private information policy MUST be explicit for any exported event stream.
- **EVENT-007:** Unknown protocol versions or event kinds MUST fail validation explicitly.

## Replay requirements

- **REPLAY-001:** A replay MUST include game ID, engine version, ruleset identity, protocol version,
  seed, players, ordered events, and optional terminal result.
- **REPLAY-002:** Reconstruction MUST validate sequence, ruleset identity, and event legality.
- **REPLAY-003:** Replaying the same accepted event stream MUST produce state equivalent to the
  original state.
- **REPLAY-004:** Replay reconstruction MUST NOT call uncontrolled randomness or external systems.
- **REPLAY-005:** Tampering, missing events, duplicate sequence numbers, and incompatible versions
  MUST produce typed failures rather than partial state.

Canonical JSON is the initial wire format. It is an interoperability boundary, not the internal
state representation.
