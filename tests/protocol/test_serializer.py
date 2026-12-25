"""Protocol 0.1 canonical bytes, validation, and DEC-014 projection tests."""

import json
import os
import subprocess
import sys
from collections import Counter
from hashlib import sha256
from typing import Any

import pytest
from pydantic import ValidationError

from twmahjong import TW16MM2025, Game
from twmahjong.core.action import DiscardAction, WinAction
from twmahjong.core.decision import DecisionKind
from twmahjong.core.event import EventKind, TileDiscardedPayload
from twmahjong.core.exceptions import InvalidReplayPayloadError, ProtocolError, UnsupportedProtocolVersionError
from twmahjong.core.seat import Seat
from twmahjong.observation import OBSERVATION_SCHEMA_VERSION, VisibleEventKind, project_events
from twmahjong.protocol import (
    PROTOCOL_VERSION,
    ProjectionKind,
    PublicEventExport,
    Replay,
    ReplayHeader,
    dumps,
    dumps_public_events,
    export_public_events,
    loads,
    loads_public_events,
)

# These fragments are literal wire bytes for tw16-mm-2025@2. The event matrix
# exercises payload contracts independently of the engine's transition ordering.
_RULESET = '{"ruleset_id":"tw16-mm-2025","ruleset_version":2}'
_PLAYERS = '["東家","南家","西家","北家"]'
_WINNING = (
    '{"decomposition":{"groups":['
    '{"concealed":true,"kind":"sequence","tile_instance_ids":[0,4,8]},'
    '{"concealed":true,"kind":"sequence","tile_instance_ids":[12,16,20]},'
    '{"concealed":true,"kind":"sequence","tile_instance_ids":[36,40,44]},'
    '{"concealed":true,"kind":"triplet","tile_instance_ids":[52,53,55]},'
    '{"concealed":true,"kind":"triplet","tile_instance_ids":[108,109,110]}'
    '],"pair_tile_instance_ids":[68,69]},'
    '"payer":"west","source":"discard","winner":"south","winning_tile_instance_id":55}'
)
_SCORING = (
    '{"exclusions":[],"patterns":[{"evidence":["門清"],"pattern_id":"concealed_hand","tai":1}],'
    f'"winner":"south","winning":{_WINNING}}}'
)
_SETTLEMENT = (
    '{"dealer_continues":false,"transfers":['
    '{"pattern_tai":1,"payer":"west","points":900,"receiver":"south","relation_tai":0}]}'
)
_ROUND_RESULT = f'{{"reason":"win","scoring":{_SCORING},"settlement":{_SETTLEMENT},"winning":{_WINNING}}}'
_GAME_RESULT = (
    '{"final_scores":[["east",30000],["south",30900],["west",29100],["north",30000]],'
    '"ranking":["south","east","north","west"],"reason":"dealer_cycle_complete","rounds_played":4}'
)
_GOLDEN_EVENTS = (
    (None, "game_started", f'{{"game_id":"牌局","players":{_PLAYERS},"ruleset":{_RULESET},"seed":4242424242}}'),
    (None, "round_started", '{"dealer":"east","dealer_repeat_count":0,"round_index":0,"wall_tile_ids":[901,902]}'),
    (
        None,
        "tiles_dealt",
        '{"allocations":[{"seat":"east","tile_instance_ids":[100]},{"seat":"south","tile_instance_ids":[101]},'
        '{"seat":"west","tile_instance_ids":[102]},{"seat":"north","tile_instance_ids":[103]}]}',
    ),
    ("east", "flower_revealed", '{"source":"live_wall","tile_instance_id":136}'),
    ("north", "flower_replacement_drawn", '{"replaced_flower_tile_instance_id":137,"tile_instance_id":111}'),
    ("north", "tile_drawn", '{"source":"live_wall","tile_instance_id":18}'),
    ("east", "tile_discarded", '{"tile_instance_id":55}'),
    ("north", "reaction_passed", '{"trigger_event_sequence":6}'),
    ("north", "passed_win_changed", '{"passed_win":true}'),
    (
        "south",
        "reaction_claimed",
        '{"response":{"actor":"south","claimed_tile_instance_id":55,"hand_tile_instance_ids":[52,53],'
        '"kind":"pon"},"trigger_event_sequence":6}',
    ),
    (
        "south",
        "chi_called",
        '{"meld":{"claimed_from":"east","claimed_tile_instance_id":55,"kind":"chi","tile_instance_ids":[48,55,56]}}',
    ),
    (
        "south",
        "pon_called",
        '{"meld":{"claimed_from":"east","claimed_tile_instance_id":55,"kind":"pon","tile_instance_ids":[52,53,55]}}',
    ),
    (
        "north",
        "kong_declared",
        '{"meld":{"claimed_from":null,"claimed_tile_instance_id":null,"kind":"concealed_kong",'
        '"tile_instance_ids":[28,29,30,31]}}',
    ),
    ("south", "added_kong_proposed", '{"meld_index":0,"tile_instance_id":54}'),
    ("south", "win_declared", f'{{"winning":{_WINNING}}}'),
    (None, "hand_scored", f'{{"scoring":{_SCORING}}}'),
    (None, "score_settled", f'{{"settlement":{_SETTLEMENT}}}'),
    (None, "round_ended", f'{{"result":{_ROUND_RESULT}}}'),
    (None, "round_drawn", "{}"),
    (None, "game_ended", f'{{"result":{_GAME_RESULT}}}'),
)
_EVENTS_JSON = ",".join(
    f'{{"actor":{json.dumps(actor)},"kind":"{kind}","payload":{payload},"protocol_version":"0.1","sequence":{sequence}}}'
    for sequence, (actor, kind, payload) in enumerate(_GOLDEN_EVENTS)
)
_GOLDEN_BYTES = (
    f'{{"events":[{_EVENTS_JSON}],"header":{{"engine_version":"0.1.0","game_id":"牌局","players":{_PLAYERS},'
    f'"protocol_version":"0.1","ruleset":{_RULESET},"seed":4242424242}},"result":{_GAME_RESULT}}}'
).encode()
_MISSING = object()


@pytest.fixture
def replay() -> Replay:
    return loads(_GOLDEN_BYTES.decode("utf-8"))


def test_canonical_utf8_golden_covers_every_event_kind(replay: Replay) -> None:
    assert tuple(ReplayHeader.model_fields) == (
        "game_id",
        "engine_version",
        "protocol_version",
        "ruleset",
        "seed",
        "players",
    )
    assert tuple(Replay.model_fields) == ("header", "events", "result")
    assert {event.kind for event in replay.events} == set(EventKind)
    assert dumps(replay).encode("utf-8") == _GOLDEN_BYTES
    assert loads(dumps(replay)) == replay
    assert dumps(replay.model_copy(update={"result": None})).endswith(',"result":null}')


def _reverse_keys(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _reverse_keys(value[key]) for key in reversed(value)}
    if isinstance(value, list):
        return [_reverse_keys(item) for item in value]
    return value


def test_canonical_bytes_ignore_input_and_model_field_order(replay: Replay) -> None:
    reordered = _reverse_keys(json.loads(_GOLDEN_BYTES))
    from_json = loads(json.dumps(reordered))
    from_dict = Replay.model_validate(reordered)
    assert from_json == from_dict == replay
    assert dumps(from_json) == dumps(from_dict) == dumps(loads(dumps(replay))) == dumps(replay)


@pytest.mark.parametrize("hash_seed", ["17", "200"])
def test_fresh_process_reproduces_canonical_utf8_bytes(hash_seed: str) -> None:
    script = (
        "import sys; from twmahjong.protocol import dumps, loads; "
        "sys.stdout.buffer.write(dumps(loads(sys.stdin.buffer.read().decode('utf-8'))).encode('utf-8'))"
    )
    completed = subprocess.run(
        [sys.executable, "-c", script],
        input=_GOLDEN_BYTES,
        capture_output=True,
        check=True,
        env={**os.environ, "PYTHONHASHSEED": hash_seed},
    )
    assert completed.stdout == _GOLDEN_BYTES


def test_completed_seed_42_game_round_trips_to_golden_digest() -> None:
    game = Game.create(TW16MM2025(), seed=42)
    state = game.start()
    tile_codes = {tile.instance_id: tile.tile.code for tile in state.tiles}
    assert state.ruleset.ruleset_id == "tw16-mm-2025"
    assert state.ruleset.ruleset_version == 2
    for _ in range(1500):
        decision = game.current_actor()
        if decision.kind is DecisionKind.TERMINAL:
            break
        if decision.kind is DecisionKind.REACTION:
            for actor in decision.eligible_actors:
                actions = game.legal_actions(actor)
                game.apply(next((action for action in actions if isinstance(action, WinAction)), actions[0]))
        elif decision.kind is DecisionKind.PLAYER:
            actor = game.current_player()
            actions = game.legal_actions(actor)
            special_action = next((action for action in actions if not isinstance(action, DiscardAction)), None)
            if special_action is not None:
                game.apply(special_action)
                continue
            counts = Counter(tile_codes[tile] for tile in game.state.player(actor).hand.concealed_tile_ids)
            discards = (action for action in actions if isinstance(action, DiscardAction))
            game.apply(
                min(discards, key=lambda action: (counts[tile_codes[action.tile_instance_id]], action.tile_instance_id))
            )
        else:
            game.advance()
    assert game.is_game_terminal()
    result = game.game_result()
    assert result.rounds_played > 1
    replay = Replay(
        header=ReplayHeader(
            game_id=state.game_id,
            engine_version=state.engine_version,
            protocol_version=PROTOCOL_VERSION,
            ruleset=state.ruleset,
            seed=state.seed,
            players=tuple(player.player_id for player in state.players),
        ),
        events=game.events,
        result=result,
    )
    wire = dumps(replay)
    assert (
        sha256(wire.encode("utf-8")).hexdigest() == "6415d9d338f658807847e255714ac60ba7deb47eb358dfc7f479581570b9ec53"
    )
    assert loads(wire) == replay
    assert dumps(loads(wire)) == wire


def _replace(data: Any, path: tuple[str | int, ...], value: Any) -> None:
    for part in path[:-1]:
        data = data[part]
    if value is _MISSING:
        del data[path[-1]]
    else:
        data[path[-1]] = value


@pytest.mark.parametrize(
    "payload",
    [
        None,
        _GOLDEN_BYTES,
        '{"header":',
        '["header","events","result"]',
        '{"header":{},"header":{},"events":[],"result":null}',
        r'{"header":{"protocol_version":"0.1","protocol_versio\u006e":"0.1"},"events":[],"result":null}',
        '{"header":{"protocol_version":"0.1","seed":NaN},"events":[],"result":null}',
        '{"header":{"protocol_version":"0.1","seed":Infinity},"events":[],"result":null}',
        '{"header":{"protocol_version":"0.1","seed":-Infinity},"events":[],"result":null}',
        _GOLDEN_BYTES.decode().replace("牌局", chr(0xD800)),
        _GOLDEN_BYTES.decode().replace("牌局", r"\ud800"),
    ],
)
def test_loads_rejects_invalid_json_or_utf8(payload: Any) -> None:
    with pytest.raises(InvalidReplayPayloadError):
        loads(payload)


@pytest.mark.parametrize(
    "path,value",
    [
        (("extra",), 0),
        (("result",), _MISSING),
        (("header", "game_id"), ""),
        (("header", "engine_version"), ""),
        (("header", "seed"), _MISSING),
        (("header", "seed"), True),
        (("header", "seed"), 42.0),
        (("header", "seed"), -1),
        (("header", "seed"), 2**64),
        (("header", "players"), ["east", "south", "west"]),
        (("header", "players", 0), ""),
        (("header", "players", 0), "南家"),
        (("header", "players", 0), 1),
        (("header", "ruleset", "ruleset_version"), False),
        (("events",), {}),
        (("events", 1, "protocol_version"), "9.9"),
        (("events", 1, "kind"), "unknown_kind"),
        (("events", 1, "actor"), "east"),
        (("events", 0, "sequence"), -1),
        (("events", 1, "sequence"), 0),
        (("events", 2, "sequence"), 0),
        (("events", 1, "sequence"), True),
        (("events", 1, "sequence"), 1.0),
        (("events", 1, "extra"), 0),
        (("events", 2, "payload", "allocations", 0, "tile_instance_ids", 0), False),
        (("events", 5, "actor"), None),
        (("events", 5, "payload"), {"tile_instance_id": 18}),
        (("events", 5, "payload", "tile_instance_id"), 18.0),
        (("events", 5, "payload", "extra"), 0),
        (("events", 8, "payload", "passed_win"), 1),
        (("events", 9, "payload", "response", "hand_tile_instance_ids", 0), 52.0),
        (("events", 9, "payload", "response", "actor"), "west"),
        (("events", 10, "payload", "meld", "kind"), "pon"),
        (("result", "rounds_played"), True),
        (("result", "final_scores", 0, 1), 30000.0),
        (("result", "ranking", 0), "east"),
    ],
)
def test_loads_rejects_invalid_replay_fields(path: tuple[str | int, ...], value: Any) -> None:
    data = json.loads(_GOLDEN_BYTES)
    _replace(data, path, value)
    with pytest.raises(InvalidReplayPayloadError):
        loads(json.dumps(data))


def test_loads_checks_header_version_before_decoding_events() -> None:
    data = json.loads(_GOLDEN_BYTES)
    data["header"]["protocol_version"] = "9.9"
    data["header"]["players"] = None
    data["events"][0]["kind"] = "unknown"
    with pytest.raises(UnsupportedProtocolVersionError, match="9.9"):
        loads(json.dumps(data))


def test_replay_models_validate_header_and_order(replay: Replay) -> None:
    data = replay.header.model_dump()
    assert ReplayHeader(**{**data, "seed": 2**64 - 1}).seed == 2**64 - 1
    with pytest.raises(ValidationError, match="seed"):
        ReplayHeader(**{**data, "seed": True})
    events = replay.events
    with pytest.raises(ValidationError, match="strictly increasing"):
        Replay(header=replay.header, events=(events[1], events[0]))
    with pytest.raises(ValidationError, match="match the replay header"):
        Replay(header=replay.header, events=(events[0].model_copy(update={"protocol_version": "9.9"}),))


def test_dumps_revalidates_typed_models_and_nested_payloads(replay: Replay) -> None:
    with pytest.raises(ProtocolError):
        dumps(replay.model_dump())
    with pytest.raises(InvalidReplayPayloadError):
        dumps(replay.model_copy(update={"header": replay.header.model_copy(update={"seed": True})}))
    with pytest.raises(UnsupportedProtocolVersionError):
        dumps(replay.model_copy(update={"header": replay.header.model_copy(update={"protocol_version": "9.9"})}))
    discard = replay.events[6]
    forged = discard.model_copy(update={"payload": TileDiscardedPayload.model_construct(tile_instance_id=55.0)})
    with pytest.raises(InvalidReplayPayloadError):
        dumps(replay.model_copy(update={"events": (forged,)}))


@pytest.mark.parametrize("viewer", [Seat.EAST, None])
def test_public_exports_are_canonical_allowlisted_views(replay: Replay, viewer: Seat | None) -> None:
    tiles = TW16MM2025().tile_catalog.physical_tiles
    export = export_public_events(replay.events, tiles=tiles, viewer=viewer)
    assert export.events == project_events(replay.events, tiles=tiles, viewer=viewer)
    assert export.viewer is viewer
    assert export.protocol_version == PROTOCOL_VERSION
    assert export.observation_schema_version == OBSERVATION_SCHEMA_VERSION
    if viewer is None:
        assert export.projection_kind is ProjectionKind.SPECTATOR
    else:
        assert export.projection_kind is ProjectionKind.PLAYER
    wire = dumps_public_events(export)
    assert loads_public_events(wire) == export
    assert dumps_public_events(loads_public_events(wire)) == wire
    assert (
        export_public_events(replay.events, tiles=tiles, viewer=viewer, projection_kind=export.projection_kind)
        == export
    )
    for forbidden in (
        "seed",
        "game_id",
        "wall_tile_ids",
        "4242424242",
        "牌局",
        "reaction_passed",
        "reaction_claimed",
        "passed_win",
    ):
        assert forbidden not in wire

    events = json.loads(wire)["events"]
    assert [event["sequence"] for event in events] == list(range(len(events)))
    assert len([event for event in events if event["kind"] == "reaction_window_closed"]) == 2
    by_kind = {event["kind"]: event["payload"] for event in events}
    assert by_kind["tiles_dealt"]["allocations"] == [
        {"seat": "east", "tile_count": 1, "tile_instance_ids": [100] if viewer is Seat.EAST else None},
        {"seat": "south", "tile_count": 1, "tile_instance_ids": None},
        {"seat": "west", "tile_count": 1, "tile_instance_ids": None},
        {"seat": "north", "tile_count": 1, "tile_instance_ids": None},
    ]
    assert by_kind["tile_drawn"] == {"source": "live_wall", "tile_code": None, "tile_instance_id": None}
    assert by_kind["flower_replacement_drawn"] == {
        "replaced_flower_tile_instance_id": None,
        "source": "flower_replacement",
        "tile_code": None,
        "tile_instance_id": None,
    }
    assert by_kind["kong_declared"]["meld"] == {"kind": "concealed_kong", "tile_code": "m8", "tile_count": 4}
    assert by_kind["win_declared"]["winning"]["winner"] == "south"


def test_player_export_preserves_own_draws_kong_and_private_reactions(replay: Replay) -> None:
    tiles = TW16MM2025().tile_catalog.physical_tiles
    north = export_public_events(replay.events, tiles=tiles, viewer=Seat.NORTH)
    south = export_public_events(replay.events, tiles=tiles, viewer=Seat.SOUTH)
    north_payloads = {event.kind: event.payload for event in loads_public_events(dumps_public_events(north)).events}
    assert north_payloads[VisibleEventKind.TILE_DRAWN].tile_instance_id == 18
    assert north_payloads[VisibleEventKind.KONG_DECLARED].meld.tile_instance_ids == (28, 29, 30, 31)
    assert north_payloads[VisibleEventKind.PASSED_WIN_CHANGED].passed_win is True
    assert VisibleEventKind.REACTION_PASSED in north_payloads
    assert VisibleEventKind.REACTION_CLAIMED not in north_payloads
    assert VisibleEventKind.REACTION_CLAIMED in {event.kind for event in south.events}


@pytest.mark.parametrize(
    "kind,viewer",
    [
        (ProjectionKind.AUTHORITATIVE, None),
        ("unknown", None),
        (ProjectionKind.PLAYER, None),
        (ProjectionKind.PLAYER, "east"),
        (ProjectionKind.SPECTATOR, Seat.EAST),
    ],
)
def test_public_projection_rejects_invalid_kind_or_viewer(kind: Any, viewer: Any) -> None:
    with pytest.raises(InvalidReplayPayloadError):
        export_public_events((), tiles=(), projection_kind=kind, viewer=viewer)


def test_public_projection_rejects_unknown_source_event_version(replay: Replay) -> None:
    event = replay.events[0].model_copy(update={"protocol_version": "9.9"})
    with pytest.raises(UnsupportedProtocolVersionError):
        export_public_events((event,), tiles=())


@pytest.fixture
def spectator(replay: Replay) -> PublicEventExport:
    return export_public_events(replay.events, tiles=TW16MM2025().tile_catalog.physical_tiles)


def test_public_loads_rejects_invalid_roots_duplicate_keys_and_versions(spectator: PublicEventExport) -> None:
    wire = dumps_public_events(spectator)
    for invalid in (None, [], b"{}", '{"events":[],"events":[]}', '{"viewer":NaN}', '{"viewer":Infinity}'):
        with pytest.raises(InvalidReplayPayloadError):
            loads_public_events(invalid)
    with pytest.raises(UnsupportedProtocolVersionError):
        loads_public_events(wire.replace('"protocol_version":"0.1"', '"protocol_version":"9.9"'))
    with pytest.raises(InvalidReplayPayloadError):
        loads_public_events(
            wire.replace('"observation_schema_version":"semantic-v1"', '"observation_schema_version":"unknown"')
        )


@pytest.mark.parametrize(
    "kind,path,value",
    [
        (None, ("game_id",), "牌局"),
        (None, ("seed",), 42),
        (None, ("events",), _MISSING),
        (None, ("projection_kind",), "authoritative"),
        (None, ("projection_kind",), "unknown"),
        (None, ("projection_kind",), "player"),
        (None, ("viewer",), "east"),
        ("round_started", ("payload", "wall_tile_ids"), [1]),
        ("round_started", ("payload", "round_index"), False),
        ("tiles_dealt", ("payload", "allocations", 0, "tile_instance_ids"), [100]),
        ("tile_drawn", ("payload", "tile_instance_id"), 18),
        ("flower_replacement_drawn", ("payload", "replaced_flower_tile_instance_id"), 137),
        ("reaction_window_closed", ("kind",), "reaction_passed"),
        ("reaction_window_closed", ("kind",), "unknown"),
        ("tile_discarded", ("payload", "tile_instance_id"), 55.0),
        ("kong_declared", ("payload", "meld"), {"kind": "concealed_kong", "tile_instance_ids": [28, 29, 30, 31]}),
        (
            "kong_declared",
            ("payload", "meld"),
            {"kind": "pon", "tile_instance_ids": [52, 53, 55], "claimed_from": "east", "claimed_tile_instance_id": 55},
        ),
    ],
)
def test_public_loads_rejects_malformed_or_private_fields(
    spectator: PublicEventExport, kind: str | None, path: tuple[str | int, ...], value: Any
) -> None:
    data = json.loads(dumps_public_events(spectator))
    target = data if kind is None else next(event for event in data["events"] if event["kind"] == kind)
    _replace(target, path, value)
    with pytest.raises(InvalidReplayPayloadError):
        loads_public_events(json.dumps(data))


def test_public_dump_revalidates_the_viewer_and_rejects_authoritative_input(
    spectator: PublicEventExport, replay: Replay
) -> None:
    with pytest.raises(InvalidReplayPayloadError):
        dumps_public_events(replay)
    player = export_public_events(replay.events, tiles=TW16MM2025().tile_catalog.physical_tiles, viewer=Seat.NORTH)
    forged = spectator.model_copy(update={"events": player.events})
    with pytest.raises(InvalidReplayPayloadError):
        dumps_public_events(forged)
