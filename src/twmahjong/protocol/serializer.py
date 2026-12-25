"""Wire-format serialization boundary."""

import json
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from enum import StrEnum
from typing import Any

from twmahjong.core.event import _PAYLOAD_TYPES as _EVENT_PAYLOAD_TYPES, Event, EventKind
from twmahjong.core.exceptions import InvalidReplayPayloadError, ProtocolError
from twmahjong.core.model import DomainModel
from twmahjong.core.result import GameResult
from twmahjong.core.seat import Seat
from twmahjong.core.tile import TileInstance
from twmahjong.observation.events import _PAYLOAD_TYPES as _VISIBLE_PAYLOAD_TYPES, VisibleEvent, VisibleEventKind
from twmahjong.observation.projection import project_events
from twmahjong.observation.semantic import OBSERVATION_SCHEMA_VERSION
from twmahjong.protocol.schema import (
    PROTOCOL_VERSION,
    ProjectionKind,
    PublicEventExport,
    Replay,
    ReplayHeader,
    _require_public_viewer,
    _require_supported_version,
)


def dumps(replay: Replay) -> str:
    """Serialize a privileged authoritative replay to canonical JSON."""
    return _dump_model(replay, Replay, loads)


def loads(payload: str) -> Replay:
    """Validate and deserialize an authoritative replay."""
    with _protocol_validation():
        data = _load_object(payload)
        if data.keys() != {"header", "events", "result"}:
            raise InvalidReplayPayloadError("replay requires exactly header, events, and result")
        header_data = data["header"]
        if not isinstance(header_data, dict):
            raise InvalidReplayPayloadError("replay header must be an object")
        _require_supported_version(header_data.get("protocol_version"))
        header = ReplayHeader.model_validate_json(_canonical_json(header_data), strict=True)
        events = _load_events(data["events"], Event, EventKind, _EVENT_PAYLOAD_TYPES)
        result_data = data["result"]
        result = (
            None if result_data is None else GameResult.model_validate_json(_canonical_json(result_data), strict=True)
        )
        return Replay(header=header, events=events, result=result)


def export_public_events(
    events: tuple[Event, ...],
    *,
    tiles: tuple[TileInstance, ...],
    viewer: Seat | None = None,
    projection_kind: ProjectionKind | None = None,
) -> PublicEventExport:
    """Project a privileged event history for one player or for spectators."""
    with _protocol_validation():
        if projection_kind is None:
            projection_kind = ProjectionKind.SPECTATOR if viewer is None else ProjectionKind.PLAYER
        kind = ProjectionKind(projection_kind)
        _require_public_viewer(kind, viewer)
        for event in events:
            if not isinstance(event, Event):
                raise InvalidReplayPayloadError("public projection requires authoritative Event records")
            _require_supported_version(event.protocol_version)
        try:
            visible = project_events(events, tiles=tiles, viewer=viewer)
        except KeyError as error:
            raise InvalidReplayPayloadError(f"projection is missing tile ID {error.args[0]}") from error
        return PublicEventExport(
            protocol_version=PROTOCOL_VERSION,
            observation_schema_version=OBSERVATION_SCHEMA_VERSION,
            projection_kind=kind,
            viewer=viewer,
            events=visible,
        )


def dumps_public_events(export: PublicEventExport) -> str:
    """Serialize a player or spectator export to canonical JSON."""
    return _dump_model(export, PublicEventExport, loads_public_events)


def loads_public_events(payload: str) -> PublicEventExport:
    """Validate and deserialize a player or spectator export."""
    with _protocol_validation():
        data = _load_object(payload)
        _require_supported_version(data.get("protocol_version"))
        return PublicEventExport.model_validate(
            {
                **data,
                "projection_kind": ProjectionKind(data.get("projection_kind")),
                "viewer": _parse_seat(data.get("viewer")),
                "events": _load_events(data.get("events"), VisibleEvent, VisibleEventKind, _VISIBLE_PAYLOAD_TYPES),
            },
            strict=True,
        )


@contextmanager
def _protocol_validation() -> Iterator[None]:
    try:
        yield
    except ProtocolError:
        raise
    except (ValueError, TypeError, RecursionError) as error:
        raise InvalidReplayPayloadError(str(error)) from error


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _dump_model[ModelT: (Replay, PublicEventExport)](
    value: ModelT, model: type[ModelT], load: Callable[[str], ModelT]
) -> str:
    with _protocol_validation():
        if not isinstance(value, model):
            raise InvalidReplayPayloadError(f"expected {model.__name__}")
        payload = _canonical_json(value.model_dump(warnings="error"))
        # Revalidate nested data even when a caller bypassed model construction.
        if load(payload) != value:
            raise InvalidReplayPayloadError(f"{model.__name__} does not match its wire contract")
        return payload


def _load_object(payload: str) -> dict[str, Any]:
    if not isinstance(payload, str):
        raise InvalidReplayPayloadError("payload must be a JSON string")
    payload.encode("utf-8", errors="strict")
    data = json.loads(payload, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
    if not isinstance(data, dict):
        raise InvalidReplayPayloadError("payload must be a JSON object")
    return data


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidReplayPayloadError(f"duplicate JSON object key {key!r}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise InvalidReplayPayloadError(f"invalid JSON constant {value}")


def _parse_seat(value: object) -> Seat | None:
    return None if value is None else Seat(value)


def _load_events[EventT: (Event, VisibleEvent), KindT: StrEnum](
    data: object,
    event_type: type[EventT],
    kind_type: type[KindT],
    payload_types: Mapping[KindT, type[DomainModel]],
) -> tuple[EventT, ...]:
    if not isinstance(data, list):
        raise InvalidReplayPayloadError("events must be an array")
    events: list[EventT] = []
    for entry in data:
        if not isinstance(entry, dict):
            raise InvalidReplayPayloadError("each event must be an object")
        kind = kind_type(entry.get("kind"))
        # Validate the selected payload in JSON mode so enum strings and tuple arrays
        # are accepted while nested scalar values are checked without coercion.
        payload = payload_types[kind].model_validate_json(_canonical_json(entry.get("payload")), strict=True)
        events.append(
            event_type.model_validate(
                {**entry, "kind": kind, "actor": _parse_seat(entry.get("actor")), "payload": payload},
                strict=True,
            )
        )
    return tuple(events)
