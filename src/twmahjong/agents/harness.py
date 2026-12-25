"""Numbered legal choices and default chat harness over the public view."""

import json
from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from twmahjong.agents.goal import AgentGoal, GoalMode, goal_guidance_text
from twmahjong.agents.public_view import PublicView, build_public_view, build_tile_lookup, public_view_to_dict
from twmahjong.agents.reference import canonical_action_sort_key
from twmahjong.core.action import (
    ActionKind,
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
from twmahjong.core.model import DomainModel
from twmahjong.observation.semantic import Observation

DEFAULT_SYSTEM_PROMPT = """<Context>
You play one seat of Taiwanese 16-tile Mahjong (tw16-mm-2025). The turn input gives your concealed hand, each seat's
public tiles, recent events, and the engine's legal actions. Downstream (下家) plays after you, upstream (上家) plays
before you, and across (對家) sits opposite you. Each river runs oldest to newest. The other seats' concealed tile
counts give hand size only. Tile codes m/p/s are characters (萬), dots (筒), and bamboo (條).
Public visible counts include the rivers, melds and flowers; a called tile is counted in its meld.

<Objective>
Choose the legal action that best advances the stated goal, or a balanced chance to win and retain points if no
goal is given. A normal win needs five groups and one pair. Melds already on the table count toward the five.
Check for WIN first. Three identical tiles in your hand already form a triplet. CHI claims the upstream seat's
discard to complete a sequence; PON uses two matching tiles from your hand and another seat's discard.
CONCEALED_KONG uses four identical concealed tiles. EXPOSED_KONG uses three and another seat's discard.
ADDED_KONG adds your fourth tile to your existing PON. Calls on a discard resolve in this order: WIN, exposed
kong, PON, CHI, with ties going to the closest seat in turn order from the discarder. Use your passed-win flag
(過水) as context. The engine's numbered list decides which moves are available in this exact position.

<Style>
Think like a careful Mahjong player. For a call, compare the shape left in hand, remaining routes to a win and
the cost of opening your hand. For a discard, check the groups, pairs and sequences each choice preserves or
breaks. Use visible copies to judge how many useful tiles may still be available.

<Tone>
Be decisive about the action and cautious about hidden information. Treat the other seats' rivers and melds as
evidence of risk, not proof of what they hold or are waiting for.

<Audience>
The game controller applies your selected ID to the current turn. IDs refer only to this turn's list. Two options
showing the same tile code can use different physical copies, so use the exact listed ID.

<Response>
Return exactly one JSON object with just the integer key "action_id". Choose an ID from the numbered legal actions.
Do not include markdown, comments, reasoning, or other keys."""
_ACTION_TYPE_LABELS = {
    ActionKind.WIN: "WIN (胡牌)",
    ActionKind.CHI: "CHI (吃)",
    ActionKind.PON: "PON (碰)",
    ActionKind.DECLARE_CONCEALED_KONG: "CONCEALED_KONG (暗槓)",
    ActionKind.DECLARE_EXPOSED_KONG: "EXPOSED_KONG (明槓)",
    ActionKind.DECLARE_ADDED_KONG: "ADDED_KONG (加槓)",
    ActionKind.DISCARD: "DISCARD (打牌)",
    ActionKind.PASS: "PASS (過)",
}


class ActionParseError(ValueError):
    """A response that cannot select a single legal action."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


class NumberedAction(DomainModel):
    action_id: int
    kind: ActionKind
    description: str
    action: SemanticAction


def format_action_description(action: SemanticAction, tile_lookup: Mapping[int, str] | None = None) -> str:
    """Keep distinct physical copies selectable even when their semantic codes match."""
    lookup = tile_lookup or {}
    label = action.kind.name.removeprefix("DECLARE_")

    def ids(values: Sequence[int]) -> str:
        return ",".join(f"#{value}" for value in values)

    match action:
        case PassAction():
            return label
        case DiscardAction(tile_instance_id=i) | AddedKongAction(tile_instance_id=i):
            suffix = f" to meld {action.meld_index}" if isinstance(action, AddedKongAction) else ""
            return f"{label} {lookup.get(i, '?')} (#{i}){suffix}"
        case WinAction(winning_tile_instance_id=i):
            return f"{label} {action.source} {lookup.get(i, '?')} (#{i})"
        case ConcealedKongAction(tile_instance_ids=tiles):
            return f"{label} {lookup.get(tiles[0], '?')} (use {ids(tiles)})"
        case PonAction() | ChiAction() | ExposedKongAction():
            hand = action.hand_tile_instance_ids
            claim = action.claimed_tile_instance_id
            code = lookup.get(claim, "?")
            if isinstance(action, ChiAction):
                code = " ".join(sorted(lookup.get(i, "?") for i in (*hand, claim)))
            return f"{label} {code} (use {ids(hand)} claim #{claim})"


def number_legal_actions(
    observation: Observation, tile_lookup: Mapping[int, str] | None = None
) -> tuple[NumberedAction, ...]:
    lookup = tile_lookup if tile_lookup is not None else build_tile_lookup(None, observation)
    actions = sorted(observation.legal_actions, key=canonical_action_sort_key)
    return tuple(
        NumberedAction(
            action_id=i, kind=action.kind, description=format_action_description(action, lookup), action=action
        )
        for i, action in enumerate(actions)
    )


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return obj


def parse_action_id(raw_text: str, option_count: int) -> int:
    if option_count <= 0:
        raise ValueError("At least one legal action is required")
    text = raw_text.strip()
    if not text:
        raise ActionParseError("empty_content", "Empty action response")
    try:
        data = json.loads(text, object_pairs_hook=_unique_object)
    except (ValueError, RecursionError):
        raise ActionParseError("invalid_json", "Expected a JSON response") from None
    if not isinstance(data, dict) or data.keys() != {"action_id"} or type(data["action_id"]) is not int:
        raise ActionParseError("invalid_schema", "Expected an object with just one integer action_id")
    action_id = data["action_id"]
    if not 0 <= action_id < option_count:
        raise ActionParseError("out_of_range", f"Expected action_id from 0 through {option_count - 1}")
    return action_id


def build_visible_info(observation: Observation, tile_lookup: Mapping[int, str] | None = None) -> dict[str, Any]:
    """Use the same public fields for prompts and decision records."""
    return public_view_to_dict(build_public_view(observation, tile_lookup))


def format_observation_prompt(
    observation: Observation,
    numbered_actions: Sequence[NumberedAction],
    *,
    tile_lookup: Mapping[int, str] | None = None,
    skill_text: str | None = None,
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    goal: AgentGoal | None = None,
) -> list[dict[str, str]]:
    info = build_visible_info(observation, tile_lookup)
    return _format_messages(info, numbered_actions, skill_text, system_prompt, goal)


def _format_messages(
    info: dict[str, Any],
    numbered_actions: Sequence[NumberedAction],
    skill_text: str | None,
    system_prompt: str,
    goal: AgentGoal | None,
) -> list[dict[str, str]]:
    lines = ["Current decision"]
    for key in (
        "player",
        "phase",
        "turn",
        "round_index",
        "dealer",
        "dealer_repeat_count",
        "round_wind",
        "own_passed_win",
        "active_claim_tile",
    ):
        lines.append(f"{key}: {json.dumps(info[key], ensure_ascii=False)}")
    lines.extend(["", "Your concealed hand"])
    for key in ("own_concealed_tiles", "own_tile_counts"):
        lines.append(f"{key}: {json.dumps(info[key], ensure_ascii=False)}")

    relative_order = ("self", "downstream", "across", "upstream")
    lines.extend(["", "Public table in relative seat order (discards oldest first)", "public_players:"])
    for player in sorted(info["public_players"], key=lambda player: relative_order.index(player["relative_seat"])):
        lines.append(json.dumps(player, ensure_ascii=False))
    for key in ("public_visible_counts", "estimated_wall_remaining", "visible_event_sequence"):
        lines.append(f"{key}: {json.dumps(info[key], ensure_ascii=False)}")
    lines.extend(["", "recent_events:"])
    lines.extend(json.dumps(event, ensure_ascii=False) for event in info["recent_events"])

    if skill_text and skill_text.strip():
        lines.extend(["", "Strategy", skill_text.strip()])
    if goal is not None and goal.mode is not GoalMode.BALANCED:
        lines.extend(["", "Goal:", goal.summary, goal_guidance_text(goal)])
    available = dict.fromkeys(option.kind for option in numbered_actions)
    available_labels = ", ".join(_ACTION_TYPE_LABELS[kind] for kind in available)
    lines.extend(
        [
            "",
            f"Available action types this turn: {available_labels or 'none'}",
            "Check for WIN first. If a claim or kong is listed, compare it with the other listed choices.",
            "Three identical tiles in your concealed hand already form a triplet. "
            "PON claims another player's matching discard. CONCEALED_KONG requires four identical concealed tiles.",
            "Only the numbered actions below are legal. Before discarding, check what groups the discard breaks.",
        ]
    )
    lines.extend(["", "Numbered legal actions"])
    lines.extend(f"{option.action_id}: {option.description}" for option in numbered_actions)
    return [{"role": "system", "content": system_prompt}, {"role": "user", "content": "\n".join(lines)}]


class PromptHarness(Protocol):
    """Swap strategy or add analysis tools without passing model credentials to them."""

    def messages(
        self, view: PublicView, options: Sequence[NumberedAction], goal: AgentGoal
    ) -> list[dict[str, str]]: ...


class DirectHarness:
    def __init__(self, system_prompt: str = DEFAULT_SYSTEM_PROMPT, skill_text: str | None = None) -> None:
        self.system_prompt = system_prompt
        self.skill_text = skill_text

    def messages(self, view: PublicView, options: Sequence[NumberedAction], goal: AgentGoal) -> list[dict[str, str]]:
        return _format_messages(public_view_to_dict(view), options, self.skill_text, self.system_prompt, goal)
