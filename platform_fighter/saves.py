"""Save slots: writing, reading and applying saved games.

Each slot is a JSON file (``saves/slot_1.json``...). A save stores the
player's progress: rooms cleared/visited, opened chests, which room you're
in (and the door you came through), health, resources, inventory, weapons,
accessories, upgrades, play time and whether the game was won.

Loading puts you at the entrance of the saved room, just like entering it
through that door (an uncleared room's enemies are back; a cleared room
heals you). Files are written atomically, so a crash while saving can't
corrupt a slot. Saves survive content changes: a weapon or room that no
longer exists is simply dropped.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Mapping

from .config import DEFAULT_SAVE_DIR, SAVE_SLOTS
from .player import PlayerState
from .stats import Modifier

if TYPE_CHECKING:  # pragma: no cover
    from .game import Game

SAVE_VERSION = 1


class SaveError(Exception):
    """A save file is missing, unreadable or from an incompatible version."""


@dataclass(frozen=True)
class SlotInfo:
    slot: int
    exists: bool
    summary: str = ""
    saved_at: str = ""
    error: str | None = None

    @property
    def usable(self) -> bool:
        return self.exists and self.error is None

    @property
    def label(self) -> str:
        if not self.exists:
            return f"Slot {self.slot}: empty"
        if self.error:
            return f"Slot {self.slot}: unreadable ({self.error})"
        return f"Slot {self.slot}: {self.summary}"


class SaveManager:
    """Reads and writes the numbered save slots in one directory."""

    def __init__(self, directory: str | os.PathLike = DEFAULT_SAVE_DIR, slots: int = SAVE_SLOTS) -> None:
        self.directory = Path(directory)
        self.count = slots

    def path(self, slot: int) -> Path:
        if not 1 <= slot <= self.count:
            raise SaveError(f"There is no save slot {slot}.")
        return self.directory / f"slot_{slot}.json"

    def write(self, slot: int, data: Mapping[str, Any]) -> None:
        path = self.path(slot)
        self.directory.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")
        os.replace(tmp, path)  # atomic: the old save survives a crash mid-write

    def read(self, slot: int) -> dict[str, Any]:
        path = self.path(slot)
        if not path.exists():
            raise SaveError(f"Slot {slot} is empty.")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SaveError(f"Slot {slot} can't be read: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("version"), int):
            raise SaveError(f"Slot {slot} is not a save file.")
        if data["version"] > SAVE_VERSION:
            raise SaveError(f"Slot {slot} was saved by a newer version of the game.")
        return data

    def delete(self, slot: int) -> None:
        path = self.path(slot)
        if path.exists():
            path.unlink()

    def info(self, slot: int) -> SlotInfo:
        if not self.path(slot).exists():
            return SlotInfo(slot, False)
        try:
            data = self.read(slot)
        except SaveError as exc:
            message = str(exc)
            short = "newer version" if "newer" in message else "damaged"
            return SlotInfo(slot, True, error=short)
        return SlotInfo(slot, True, str(data.get("summary", "")), str(data.get("saved_at", "")))

    def slots(self) -> list[SlotInfo]:
        return [self.info(slot) for slot in range(1, self.count + 1)]

    def latest(self) -> SlotInfo | None:
        """The most recently saved usable slot (for "Continue")."""
        usable = [info for info in self.slots() if info.usable]
        return max(usable, key=lambda info: info.saved_at) if usable else None


# ---------------------------------------------------------------------------
# Game <-> data
# ---------------------------------------------------------------------------
def format_play_time(seconds: float) -> str:
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def capture(game: "Game") -> dict[str, Any]:
    """Everything needed to continue ``game`` later, as JSON-ready data."""
    player = game.player
    equipment = player.equipment.snapshot()
    equipment["upgrades"] = {
        name: [{"stat": m.stat, "add": m.add, "mul": m.mul} for m in modifiers]
        for name, modifiers in equipment["upgrades"].items()
    }
    room = game.world.room(game.current_room_id)
    cleared = len(game.world.cleared)
    return {
        "version": SAVE_VERSION,
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        "summary": f"{room.name} - {cleared}/{len(game.world.rooms)} rooms - {format_play_time(game.elapsed_time)}"
                   + (" - WON" if game.won else ""),
        "play_time": game.elapsed_time,
        "won": game.won,
        "room": game.current_room_id,
        "entry_door": game.entry_door,
        "world": {
            "cleared": sorted(game.world.cleared),
            "visited": sorted(game.world.visited),
            "opened": sorted([room_id, letter] for room_id, letter in game.world.opened),
        },
        "player": {
            "health": player.health,
            "pools": player.pools.snapshot(),
            "inventory": player.inventory.as_dict(),
            "equipment": equipment,
        },
    }


def apply(game: "Game", data: Mapping[str, Any]) -> None:
    """Put ``game`` into the saved state. Unknown rooms, objects, weapons
    and accessories (e.g. removed from the content since) are skipped."""
    try:
        world_data = data["world"]
        player_data = data["player"]
        rooms = game.world.rooms
        game.world.cleared = {int(r) for r in world_data["cleared"] if int(r) in rooms}
        game.world.visited = {int(r) for r in world_data["visited"] if int(r) in rooms}
        game.world.opened = {
            (int(room_id), str(letter)) for room_id, letter in world_data["opened"]
            if int(room_id) in rooms and letter in rooms[int(room_id)].objects
        }

        catalog = game.player.equipment.catalog
        saved = player_data["equipment"]
        weapons = [w for w in saved["weapons"] if w in catalog.weapons]
        weapon = saved.get("weapon") if saved.get("weapon") in weapons else (weapons[0] if weapons else None)
        owned = [a for a in saved.get("owned_accessories", saved["accessories"]) if a in catalog.accessories]
        equipped = [a for a in saved["accessories"] if a in owned][: game.player.equipment.accessory_slots]
        upgrades = {}
        for name, modifiers in saved.get("upgrades", {}).items():
            kept = tuple(Modifier(m["stat"], float(m.get("add", 0)), float(m.get("mul", 1)))
                         for m in modifiers if m.get("stat") in game.player.stats)
            if kept:
                upgrades[name] = kept
        state = PlayerState(
            health=int(player_data["health"]),
            pools={str(k): float(v) for k, v in player_data["pools"].items()},
            inventory={str(k): int(v) for k, v in player_data["inventory"].items() if int(v) > 0},
            equipment={"weapons": weapons, "weapon": weapon, "owned_accessories": owned,
                       "accessories": equipped, "upgrades": upgrades,
                       "unlocks": [str(u) for u in saved.get("unlocks", [])]},
        )
        room_id = int(data["room"])
        door = data.get("entry_door")
        play_time = float(data.get("play_time", 0.0))
        won = bool(data.get("won", False))
    except (KeyError, TypeError, ValueError) as exc:
        raise SaveError(f"The save data is incomplete or damaged ({exc!r}).") from exc

    if room_id not in rooms:
        room_id, door = game.world.start_room, None
    if door is not None and str(door) not in rooms[room_id].doors:
        door = None
    game.player.restore(state)
    if game.player.health <= 0:
        game.player.full_heal()
    game.elapsed_time = play_time
    game.won = won
    game.enter_room(room_id, door)
