"""Allowlist-based observation construction boundary."""

from collections.abc import Mapping

from twmahjong.core.action import SemanticAction
from twmahjong.core.seat import Seat
from twmahjong.core.state import GameState, PlayerState
from twmahjong.core.tile import TileInstance
from twmahjong.observation.events import VisibleEvent
from twmahjong.observation.projection import project_meld
from twmahjong.observation.semantic import Observation, PublicPlayerObservation


class ObservationBuilder:
    """Build semantic observations without exposing full state."""

    @staticmethod
    def build(
        state: GameState,
        player: Seat,
        legal_actions: tuple[SemanticAction, ...] = (),
        visible_events: tuple[VisibleEvent, ...] = (),
    ) -> Observation:
        """Map only allowlisted fields; legality and event visibility are supplied already authorized."""
        tiles = {tile.instance_id: tile for tile in state.tiles}
        own = state.player(player)
        return Observation(
            player=player,
            phase=state.round.phase,
            turn=state.round.turn,
            round_index=state.round.round_index,
            dealer=state.round.dealer,
            dealer_repeat_count=state.round.dealer_repeat_count,
            round_wind=state.round.round_wind,
            own_concealed_tiles=tuple(tiles[tile] for tile in own.hand.concealed_tile_ids),
            own_passed_win=own.rule_state.passed_win,
            public_players=tuple(_public_player(state.player(seat), player, tiles) for seat in Seat),
            legal_actions=legal_actions,
            visible_events=visible_events,
            visible_event_sequence=visible_events[-1].sequence if visible_events else -1,
        )


def _public_player(player: PlayerState, viewer: Seat, tiles: Mapping[int, TileInstance]) -> PublicPlayerObservation:
    """Opponent concealed tiles contribute only their count."""
    return PublicPlayerObservation(
        seat=player.seat,
        melds=tuple(project_meld(meld, owner=player.seat is viewer, tiles=tiles) for meld in player.hand.melds),
        concealed_tile_count=len(player.hand.concealed_tile_ids),
        discard_tile_ids=player.discards,
        flower_tile_ids=player.hand.flower_tile_ids,
        score=player.score,
    )
