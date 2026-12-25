"""Pure physical-tile transitions for canonical deal, draw, discard, and round/game boundaries."""

from twmahjong.core.action import DiscardAction
from twmahjong.core.event import (
    DrawSource,
    Event,
    EventKind,
    EventPayload,
    FlowerReplacementDrawnPayload,
    FlowerRevealedPayload,
    GameEndedPayload,
    RoundDrawnPayload,
    RoundEndedPayload,
    RoundStartedPayload,
    SeatTileAllocation,
    TileDiscardedPayload,
    TileDrawnPayload,
    TilesDealtPayload,
)
from twmahjong.core.hand import Hand
from twmahjong.core.phase import Phase
from twmahjong.core.result import GameEndReason, GameResult, RoundEndReason, RoundResult
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState, LastDraw, PendingDiscard, PlayerState, ReactionWindow, RoundState, WallState
from twmahjong.core.tile import Wind
from twmahjong.core.transition import Transition

PROTOCOL_VERSION = "0.1"


def emit(state: GameState, kind: EventKind, payload: EventPayload, actor: Seat | None = None) -> Transition:
    """Allocate one contiguous semantic event without mutating the input."""
    event = Event(
        protocol_version=PROTOCOL_VERSION, sequence=state.next_event_sequence, kind=kind, actor=actor, payload=payload
    )
    return Transition(state=state.model_copy(update={"next_event_sequence": event.sequence + 1}), events=(event,))


def replace_player(state: GameState, player: PlayerState) -> GameState:
    """Replace exactly one immutable seat state."""
    return state.model_copy(
        update={"players": tuple(player if old.seat is player.seat else old for old in state.players)}
    )


def update_hand(state: GameState, seat: Seat, **changes: object) -> GameState:
    """Replace selected hand fields for exactly one seat."""
    player = state.player(seat)
    return replace_player(state, player.model_copy(update={"hand": player.hand.model_copy(update=changes)}))


def end_exhaustive_draw(state: GameState) -> Transition:
    """End only the round; exhaustive draw has no scoring or settlement."""
    result = RoundResult(reason=RoundEndReason.WALL_EXHAUSTED)
    state = state.model_copy(
        update={
            "round": state.round.model_copy(
                update={
                    "phase": Phase.ROUND_END,
                    "result": result,
                    "pending_discard": None,
                    "reaction_window": None,
                }
            )
        }
    )
    drawn = emit(state, EventKind.ROUND_DRAWN, RoundDrawnPayload())
    ended = emit(drawn.state, EventKind.ROUND_ENDED, RoundEndedPayload(result=result))
    return Transition(state=ended.state, events=drawn.events + ended.events)


def replace_flower(state: GameState, seat: Seat, flower: int, source: DrawSource) -> Transition:
    """Reveal and replace one flower, chaining before processing any other flower."""
    events: tuple[Event, ...] = ()
    while True:
        hand = state.player(seat).hand
        state = update_hand(
            state,
            seat,
            concealed_tile_ids=tuple(tile for tile in hand.concealed_tile_ids if tile != flower),
            flower_tile_ids=hand.flower_tile_ids + (flower,),
        )
        revealed = emit(
            state, EventKind.FLOWER_REVEALED, FlowerRevealedPayload(tile_instance_id=flower, source=source), seat
        )
        state, events = revealed.state, events + revealed.events
        ids = state.round.wall.remaining_tile_ids
        if not ids:
            ended = end_exhaustive_draw(state)
            return Transition(state=ended.state, events=events + ended.events)
        tile = ids[-1]
        state = update_hand(state, seat, concealed_tile_ids=state.player(seat).hand.concealed_tile_ids + (tile,))
        state = state.model_copy(
            update={
                "round": state.round.model_copy(
                    update={
                        "wall": WallState(remaining_tile_ids=ids[:-1]),
                        "initial_dealer_tile_instance_id": (
                            tile
                            if flower == state.round.initial_dealer_tile_instance_id
                            else state.round.initial_dealer_tile_instance_id
                        ),
                        "last_draw": LastDraw(player=seat, tile_instance_id=tile, source=DrawSource.FLOWER_REPLACEMENT),
                    }
                )
            }
        )
        drawn = emit(
            state,
            EventKind.FLOWER_REPLACEMENT_DRAWN,
            FlowerReplacementDrawnPayload(replaced_flower_tile_instance_id=flower, tile_instance_id=tile),
            seat,
        )
        state, events = drawn.state, events + drawn.events
        if not state.tile(tile).tile.is_flower:
            return Transition(state=state, events=events)
        flower, source = tile, DrawSource.FLOWER_REPLACEMENT


def deal(state: GameState) -> Transition:
    """Deal four packets per seat and the dealer extra, then replace initial flowers."""
    seats = tuple(Seat)
    start = seats.index(state.round.dealer)
    order = seats[start:] + seats[:start]
    ids = state.round.wall.remaining_tile_ids
    if len(ids) < 65:
        raise ValueError("initial deal requires at least 65 tiles")
    allocations = []
    for offset, seat in enumerate(order):
        tiles = tuple(tile for cycle in range(4) for tile in ids[cycle * 16 + offset * 4 : cycle * 16 + offset * 4 + 4])
        if seat is state.round.dealer:
            tiles += (ids[64],)
        allocations.append(SeatTileAllocation(seat=seat, tile_instance_ids=tiles))
        state = replace_player(state, state.player(seat).model_copy(update={"hand": Hand(concealed_tile_ids=tiles)}))
    state = state.model_copy(
        update={
            "round": state.round.model_copy(
                update={
                    "phase": Phase.FLOWER_REPLACEMENT,
                    "wall": WallState(remaining_tile_ids=ids[65:]),
                    "initial_dealer_tile_instance_id": ids[64],
                    "last_draw": LastDraw(
                        player=state.round.dealer, tile_instance_id=ids[64], source=DrawSource.LIVE_WALL
                    ),
                }
            )
        }
    )
    dealt = emit(state, EventKind.TILES_DEALT, TilesDealtPayload(allocations=tuple(allocations)))
    state, events = dealt.state, dealt.events
    for seat in order:
        for flower in state.player(seat).hand.concealed_tile_ids:
            if not state.tile(flower).tile.is_flower:
                continue
            replaced = replace_flower(state, seat, flower, DrawSource.LIVE_WALL)
            state, events = replaced.state, events + replaced.events
            if state.round.is_terminal:
                return Transition(state=state, events=events)
    state = state.model_copy(update={"round": state.round.model_copy(update={"phase": Phase.SELF_ACTION})})
    return Transition(state=state, events=events)


def draw(state: GameState, source: DrawSource = DrawSource.LIVE_WALL) -> Transition:
    """Draw the live front, or the back for a kong replacement, then complete any automatic flower chain."""
    ids = state.round.wall.remaining_tile_ids
    if not ids:
        return end_exhaustive_draw(state)
    tile, remaining = (ids[-1], ids[:-1]) if source is DrawSource.KONG_REPLACEMENT else (ids[0], ids[1:])
    seat = state.round.turn
    state = update_hand(state, seat, concealed_tile_ids=state.player(seat).hand.concealed_tile_ids + (tile,))
    state = state.model_copy(
        update={
            "round": state.round.model_copy(
                update={
                    "wall": WallState(remaining_tile_ids=remaining),
                    "initial_dealer_tile_instance_id": None,
                    "last_draw": LastDraw(player=seat, tile_instance_id=tile, source=source),
                }
            )
        }
    )
    drawn = emit(state, EventKind.TILE_DRAWN, TileDrawnPayload(tile_instance_id=tile, source=source), seat)
    state, events = drawn.state, drawn.events
    if state.tile(tile).tile.is_flower:
        state = state.model_copy(update={"round": state.round.model_copy(update={"phase": Phase.FLOWER_REPLACEMENT})})
        replaced = replace_flower(state, seat, tile, source)
        state, events = replaced.state, events + replaced.events
    if not state.round.is_terminal:
        state = state.model_copy(update={"round": state.round.model_copy(update={"phase": Phase.SELF_ACTION})})
    return Transition(state=state, events=events)


def discard(state: GameState, action: DiscardAction) -> Transition:
    """Move a legal discard to its owner's discard area and open its reaction window."""
    seat, tile = action.actor, action.tile_instance_id
    player = state.player(seat)
    hand = player.hand.model_copy(
        update={"concealed_tile_ids": tuple(held for held in player.hand.concealed_tile_ids if held != tile)}
    )
    state = replace_player(state, player.model_copy(update={"hand": hand, "discards": player.discards + (tile,)}))
    sequence = state.next_event_sequence
    state = state.model_copy(
        update={
            "round": state.round.model_copy(
                update={
                    "phase": Phase.REACTION,
                    "initial_dealer_tile_instance_id": None,
                    "pending_discard": PendingDiscard(player=seat, tile_instance_id=tile, event_sequence=sequence),
                    "reaction_window": ReactionWindow(trigger_event_sequence=sequence, eligible_actors=()),
                }
            )
        }
    )
    return emit(state, EventKind.TILE_DISCARDED, TileDiscardedPayload(tile_instance_id=tile), seat)


def resolve_empty_window(state: GameState) -> GameState:
    """Close an empty discard reaction window and pass the draw to the next seat."""
    return state.model_copy(
        update={
            "round": state.round.model_copy(
                update={
                    "phase": Phase.DRAW,
                    "turn": state.round.turn.next,
                    "pending_discard": None,
                    "reaction_window": None,
                }
            )
        }
    )


def _dealer_continues(state: GameState) -> bool:
    """Consume the completed round's dealer outcome; settled wins are accepted, never calculated."""
    result = state.round.result
    if not state.round.is_terminal or state.is_terminal or result is None:
        raise ValueError("next round requires a completed round and an ongoing game")
    if result.settlement is not None:
        return result.settlement.dealer_continues
    return result.reason is RoundEndReason.WALL_EXHAUSTED


def end_game(state: GameState) -> Transition | None:
    """Return the game-ending transition after a completed round, or ``None`` when another round follows."""
    continues = _dealer_continues(state)
    negative = any(player.score < 0 for player in state.players)
    if not negative and (continues or state.round.dealer is not Seat.NORTH):
        return None
    seats = tuple(Seat)
    result = GameResult(
        reason=GameEndReason.NEGATIVE_SCORE if negative else GameEndReason.DEALER_CYCLE_COMPLETE,
        final_scores=tuple((player.seat, player.score) for player in state.players),
        ranking=tuple(sorted(seats, key=lambda seat: (-state.player(seat).score, seats.index(seat)))),
        rounds_played=state.round.round_index + 1,
    )
    state = state.model_copy(
        update={"round": state.round.model_copy(update={"phase": Phase.GAME_END}), "result": result}
    )
    return emit(state, EventKind.GAME_ENDED, GameEndedPayload(result=result))


def start_round(state: GameState, wall: WallState) -> Transition:
    """Deal ``wall`` for the prepared ``GAME_START`` round or, once ``end_game`` declines, the next round."""
    dealer, repeat, index = state.round.dealer, state.round.dealer_repeat_count, state.round.round_index
    if state.round.phase is not Phase.GAME_START:
        continues = _dealer_continues(state)
        dealer = dealer if continues else dealer.next
        repeat = repeat + 1 if continues else 0
        index += 1
    players = tuple(PlayerState(player_id=p.player_id, seat=p.seat, score=p.score, hand=Hand()) for p in state.players)
    state = state.model_copy(
        update={
            "players": players,
            "round": RoundState(
                round_index=index,
                dealer=dealer,
                dealer_repeat_count=repeat,
                round_wind=Wind.EAST,
                turn=dealer,
                phase=Phase.DEALING,
                wall=wall,
            ),
        }
    )
    started = emit(
        state,
        EventKind.ROUND_STARTED,
        RoundStartedPayload(
            round_index=index, dealer=dealer, dealer_repeat_count=repeat, wall_tile_ids=wall.remaining_tile_ids
        ),
    )
    dealt = deal(started.state)
    return Transition(state=dealt.state, events=started.events + dealt.events)
