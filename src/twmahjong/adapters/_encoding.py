"""Shared NumPy encodings for the canonical Taiwanese 16-tile adapters."""

import numpy as np

from twmahjong.core.action import (
    AddedKongAction,
    ChiAction,
    ConcealedKongAction,
    DiscardAction,
    ExposedKongAction,
    PassAction,
    PonAction,
    SemanticAction,
    WinAction,
)
from twmahjong.core.meld import MeldKind
from twmahjong.core.phase import Phase
from twmahjong.core.seat import Seat
from twmahjong.core.tile import TileCatalog, TileInstance
from twmahjong.observation import ConcealedMeldObservation, Observation
from twmahjong.rulesets.tw16_mm_2025.catalog import CANONICAL_TILE_CATALOG

NUM_ACTIONS = 1452
OBSERVATION_FLAT_SIZE = 1042  # Excludes the optional action mask.

_CONCEALED_KONG_START = 136
_ADDED_KONG_START = 170
_EXPOSED_KONG_START = 204
_PON_START = 238
_CHI_START = 442
_WIN_ID = 1450
_PASS_ID = 1451
_COPY_PAIRS = ((0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3))

_TILE_CODES = tuple(tile.code for tile in CANONICAL_TILE_CATALOG.semantic_tiles if not tile.is_flower)
_CODE_INDEX = {code: index for index, code in enumerate(_TILE_CODES)}
_FLOWER_INDEX = {
    code: index
    for index, code in enumerate(tile.code for tile in CANONICAL_TILE_CATALOG.semantic_tiles if tile.is_flower)
}
_SEAT_INDEX = {seat: index for index, seat in enumerate(Seat)}
_PHASE_INDEX = {phase: index for index, phase in enumerate(Phase)}
_MELD_INDEX = {
    MeldKind.CHI: 0,
    MeldKind.PON: 1,
    MeldKind.EXPOSED_KONG: 2,
    MeldKind.ADDED_KONG: 3,
    MeldKind.CONCEALED_KONG: 4,
}


def _tile_instance(tile_id: int, catalog: TileCatalog) -> TileInstance:
    if 0 <= tile_id < len(catalog.physical_tiles):
        tile = catalog.physical_tiles[tile_id]
        if tile.instance_id == tile_id:
            return tile
    for tile in catalog.physical_tiles:
        if tile.instance_id == tile_id:
            return tile
    raise ValueError(f"Unknown tile instance ID: {tile_id}")


def _action_tile_coordinates(tile_id: int, catalog: TileCatalog) -> tuple[int, int]:
    if not 0 <= tile_id < _CONCEALED_KONG_START:
        raise ValueError(f"Action requires a non-flower tile instance ID: {tile_id}")
    tile = _tile_instance(tile_id, catalog)
    return _CODE_INDEX[tile.tile.code], tile.copy_index


def encode_action(action: SemanticAction, catalog: TileCatalog = CANONICAL_TILE_CATALOG) -> int:
    """Encode a semantic action in the fixed space for one actor's decision."""
    match action:
        case DiscardAction(tile_instance_id=tile_id):
            _action_tile_coordinates(tile_id, catalog)
            return tile_id
        case ConcealedKongAction(tile_instance_ids=tile_ids):
            code, _ = _action_tile_coordinates(tile_ids[0], catalog)
            return _CONCEALED_KONG_START + code
        case AddedKongAction(tile_instance_id=tile_id):
            code, _ = _action_tile_coordinates(tile_id, catalog)
            return _ADDED_KONG_START + code
        case ExposedKongAction(claimed_tile_instance_id=tile_id):
            code, _ = _action_tile_coordinates(tile_id, catalog)
            return _EXPOSED_KONG_START + code
        case PonAction(hand_tile_instance_ids=(first, second), claimed_tile_instance_id=claimed):
            code, _ = _action_tile_coordinates(claimed, catalog)
            _, first_copy = _action_tile_coordinates(first, catalog)
            _, second_copy = _action_tile_coordinates(second, catalog)
            pair = (min(first_copy, second_copy), max(first_copy, second_copy))
            return _PON_START + code * 6 + _COPY_PAIRS.index(pair)
        case ChiAction(hand_tile_instance_ids=(first, second), claimed_tile_instance_id=claimed):
            claimed_code, _ = _action_tile_coordinates(claimed, catalog)
            (low_code, low_copy), (_, high_copy) = sorted(
                (_action_tile_coordinates(first, catalog), _action_tile_coordinates(second, catalog))
            )
            start_code = min(claimed_code, low_code)
            suit_index, rank_offset = divmod(start_code, 9)
            sequence_index = suit_index * 7 + rank_offset
            claimed_pos = claimed_code - start_code
            return _CHI_START + sequence_index * 48 + claimed_pos * 16 + low_copy * 4 + high_copy
        case WinAction():
            return _WIN_ID
        case PassAction():
            return _PASS_ID
    raise TypeError(f"Unsupported semantic action: {type(action).__name__}")


def _check_action_id(action_id: int) -> None:
    if not 0 <= action_id < NUM_ACTIONS:
        raise ValueError(f"Action ID out of range: {action_id}")


def decode_action(
    action_id: int, legal_actions: tuple[SemanticAction, ...], catalog: TileCatalog = CANONICAL_TILE_CATALOG
) -> SemanticAction:
    """Return the original legal action for this ID in the current decision."""
    _check_action_id(action_id)
    for action in legal_actions:
        if encode_action(action, catalog) == action_id:
            return action
    raise ValueError(f"Action ID is not legal in this decision: {action_id}")


def build_action_mask(observation: Observation, catalog: TileCatalog = CANONICAL_TILE_CATALOG) -> np.ndarray:
    """Mark each action ID offered by the observation."""
    mask = np.zeros(NUM_ACTIONS, dtype=np.int8)
    for action in observation.legal_actions:
        mask[encode_action(action, catalog)] = 1
    return mask


def action_description(action_id: int, catalog: TileCatalog = CANONICAL_TILE_CATALOG) -> str:
    """Describe an action ID without needing the current decision."""
    _check_action_id(action_id)
    if action_id < _CONCEALED_KONG_START:
        tile = _tile_instance(action_id, catalog)
        return f"Discard {tile.tile.code} (copy {tile.copy_index})"
    if action_id < _ADDED_KONG_START:
        return f"Concealed kong {_TILE_CODES[action_id - _CONCEALED_KONG_START]}"
    if action_id < _EXPOSED_KONG_START:
        return f"Added kong {_TILE_CODES[action_id - _ADDED_KONG_START]}"
    if action_id < _PON_START:
        return f"Exposed kong {_TILE_CODES[action_id - _EXPOSED_KONG_START]}"
    if action_id < _CHI_START:
        code, pair = divmod(action_id - _PON_START, 6)
        first, second = _COPY_PAIRS[pair]
        return f"Pon {_TILE_CODES[code]} (hand copies {first} and {second})"
    if action_id < _WIN_ID:
        sequence_index, within_sequence = divmod(action_id - _CHI_START, 48)
        claimed_pos, hand_copies = divmod(within_sequence, 16)
        low_copy, high_copy = divmod(hand_copies, 4)
        suit_index, rank_offset = divmod(sequence_index, 7)
        start_code = suit_index * 9 + rank_offset
        sequence = _TILE_CODES[start_code : start_code + 3]
        low, high = (code for position, code in enumerate(sequence) if position != claimed_pos)
        return f"Chi {low} (copy {low_copy}) and {high} (copy {high_copy}), claiming {sequence[claimed_pos]}"
    return "Win" if action_id == _WIN_ID else "Pass"


def encode_observation(
    observation: Observation, *, include_action_mask: bool = True, catalog: TileCatalog = CANONICAL_TILE_CATALOG
) -> dict[str, np.ndarray]:
    """Encode the semantic observation in fixed seat, meld-kind, and tile order."""
    tensors = {
        "own_concealed_counts": np.zeros(34, dtype=np.int32),
        "own_concealed_mask": np.zeros(136, dtype=np.int8),
        "public_melds": np.zeros((4, 5, 34), dtype=np.int8),
        "discards": np.zeros((4, 34), dtype=np.int32),
        "flowers": np.zeros((4, 8), dtype=np.int8),
        "concealed_counts": np.zeros(4, dtype=np.int32),
        "scores": np.zeros(4, dtype=np.float32),
        "round_meta": np.zeros(16, dtype=np.int32),
    }
    for tile in observation.own_concealed_tiles:
        if not tile.tile.is_flower:
            tensors["own_concealed_counts"][_CODE_INDEX[tile.tile.code]] += 1
            tensors["own_concealed_mask"][tile.instance_id] = 1

    for player in observation.public_players:
        seat = _SEAT_INDEX[player.seat]
        tensors["concealed_counts"][seat] = player.concealed_tile_count
        tensors["scores"][seat] = player.score
        for meld in player.melds:
            kind = _MELD_INDEX[meld.kind]
            if isinstance(meld, ConcealedMeldObservation):
                tensors["public_melds"][seat, kind, _CODE_INDEX[meld.tile_code]] += 1
            else:
                # A chi contributes all three ranks. Matching-tile melds contribute once.
                tile_ids = meld.tile_instance_ids if meld.kind is MeldKind.CHI else meld.tile_instance_ids[:1]
                for tile_id in tile_ids:
                    code = _tile_instance(tile_id, catalog).tile.code
                    tensors["public_melds"][seat, kind, _CODE_INDEX[code]] += 1
        for tile_id in player.discard_tile_ids:
            code = _tile_instance(tile_id, catalog).tile.code
            tensors["discards"][seat, _CODE_INDEX[code]] += 1
        for tile_id in player.flower_tile_ids:
            code = _tile_instance(tile_id, catalog).tile.code
            tensors["flowers"][seat, _FLOWER_INDEX[code]] = 1

    meta = tensors["round_meta"]
    meta[_SEAT_INDEX[observation.player]] = 1
    meta[4 + _SEAT_INDEX[observation.dealer]] = 1
    meta[8 + _SEAT_INDEX[observation.turn]] = 1
    meta[12:] = (
        _PHASE_INDEX[observation.phase],
        observation.round_index,
        observation.dealer_repeat_count,
        int(observation.own_passed_win),
    )
    if include_action_mask:
        tensors["action_mask"] = build_action_mask(observation, catalog)
    return tensors


def encode_observation_flat(
    observation: Observation, *, include_action_mask: bool = False, catalog: TileCatalog = CANONICAL_TILE_CATALOG
) -> np.ndarray:
    """Flatten the structured tensors in field order, appending the optional mask."""
    tensors = encode_observation(observation, include_action_mask=include_action_mask, catalog=catalog)
    return np.concatenate([tensor.ravel() for tensor in tensors.values()], dtype=np.float32)
