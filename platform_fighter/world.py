"""World progression: which rooms exist, how they connect, which are cleared.

This module is pure Python (no PyGame), so progression rules are easy to test.
"""

from __future__ import annotations

from typing import Collection, Mapping

from .config import DEFAULT_CLEAR_REWARDS, DEFAULT_LEVELS_PATH
from .levels import DoorLink, RoomSpec, StrPath, load_world, parse_world, start_room_id


def default_clear_reward(tier: int) -> dict[str, int]:
    """The reward for clearing a room of ``tier`` without a ``reward`` line."""
    if tier in DEFAULT_CLEAR_REWARDS:
        return dict(DEFAULT_CLEAR_REWARDS[tier])
    return {"scrap": 5 * tier}


class World:
    """All rooms plus the player's progress through them."""

    def __init__(self, rooms: Mapping[int, RoomSpec], start_room: int | None = None) -> None:
        if not rooms:
            raise ValueError("A world needs at least one room.")
        self.rooms: dict[int, RoomSpec] = dict(rooms)
        self.start_room = start_room if start_room is not None else start_room_id(self.rooms)
        if self.start_room not in self.rooms:
            raise ValueError(f"Start room {self.start_room} does not exist.")
        self.cleared: set[int] = set()
        self.visited: set[int] = set()
        # Objects used up for good, e.g. opened chests: (room id, letter).
        self.opened: set[tuple[int, str]] = set()

    # -- construction --------------------------------------------------
    @classmethod
    def from_text(cls, text: str, enemy_symbols: Collection[str] | None = None) -> "World":
        return cls(parse_world(text, enemy_symbols))

    @classmethod
    def load(cls, path: StrPath = DEFAULT_LEVELS_PATH, enemy_symbols: Collection[str] | None = None) -> "World":
        return cls(load_world(path, enemy_symbols))

    # -- queries ---------------------------------------------------------
    def room(self, room_id: int) -> RoomSpec:
        return self.rooms[room_id]

    def destination(self, room_id: int, door: str) -> DoorLink:
        """Where ``door`` in ``room_id`` leads."""
        return self.rooms[room_id].links[door]

    def is_cleared(self, room_id: int) -> bool:
        return room_id in self.cleared

    def clear_reward(self, room_id: int) -> dict[str, int]:
        room = self.rooms[room_id]
        if not room.enemy_symbols:
            return {}  # nothing to fight, nothing to earn
        return dict(room.reward) if room.reward is not None else default_clear_reward(room.tier)

    # -- fast travel -----------------------------------------------------
    def travel_destinations(self, from_room: int) -> dict[int, str]:
        """Cleared rooms reachable from ``from_room`` through cleared rooms
        only, mapped to the door the route arrives through. Empty unless
        ``from_room`` itself is cleared."""
        if from_room not in self.cleared:
            return {}
        arrivals: dict[int, str] = {}
        frontier = [from_room]
        seen = {from_room}
        while frontier:
            room_id = frontier.pop(0)
            for link in self.rooms[room_id].links.values():
                if link.room in seen or link.room not in self.cleared:
                    continue
                seen.add(link.room)
                arrivals[link.room] = link.door
                frontier.append(link.room)
        return arrivals

    # -- progress --------------------------------------------------------
    def is_opened(self, key: tuple[int, str]) -> bool:
        return key in self.opened

    def mark_opened(self, key: tuple[int, str]) -> None:
        self.opened.add(key)

    def mark_visited(self, room_id: int) -> None:
        self.visited.add(room_id)

    def mark_cleared(self, room_id: int) -> dict[str, int]:
        """Record that ``room_id`` has no enemies left.

        Returns the clear reward the first time, ``{}`` afterwards. Cleared
        rooms never respawn their enemies.
        """
        if room_id in self.cleared:
            return {}
        self.cleared.add(room_id)
        return self.clear_reward(room_id)
