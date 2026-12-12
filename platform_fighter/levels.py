"""Parsing and validating the room/door level file.

File format (``levels.txt``)::

    // Comments start with two slashes. Blank lines are ignored.
    room 0 name="The Gatehouse" tier=1
    reward scrap=5 iron=1          (optional; defaults depend on the tier)
    door 1 -> 1:1                  (door 1 here leads to door 1 of room 1)
    door 2 -> 4:1
    object a crafting_station station=workbench
    object c chest scrap=12 iron=2 (an object: see platform_fighter.objects)
    #########################
    #.......................#
    #1.....P.........G.....2#
    #########################

Grid legend::

    #      solid tile
    .      empty space
    P      player start (exactly one in the whole file)
    1-9    door (at most one of each digit per room; must stand on a tile)
    A-Z    enemy spawn, using the symbols defined in enemies.json
    a-z    an object declared with an ``object`` line (must stand on a tile)

Doors are two-way. A link only has to be written on one side: ``door 1 ->
4:2`` in room 3 automatically makes door 2 of room 4 lead back to door 1 of
room 3. Writing it on both sides is allowed as long as both sides agree.
"""

from __future__ import annotations

import shlex
from dataclasses import dataclass, field
from os import PathLike
from typing import Collection, Mapping, Union

from .config import ROOM_MAX_COLS, ROOM_MAX_ROWS, TILE_SIZE

TILE_SYMBOL = "#"
PLAYER_SYMBOL = "P"
EMPTY_SYMBOL = "."
DOOR_SYMBOLS = frozenset("123456789")
OBJECT_SYMBOLS = frozenset("abcdefghijklmnopqrstuvwxyz")
COMMENT_PREFIX = "//"

Level = list[str]
StrPath = Union[str, "PathLike[str]"]


class LevelError(ValueError):
    """A problem in the level file (message includes the room / line)."""


@dataclass(frozen=True)
class DoorLink:
    """Destination of a door: ``room`` id and the ``door`` digit there."""

    room: int
    door: str

    def __str__(self) -> str:
        return f"{self.room}:{self.door}"


@dataclass(frozen=True)
class ObjectDecl:
    """An ``object <letter> <kind> key=value...`` line (parameters are kept
    as strings; each object kind validates and converts its own)."""

    kind: str
    params: Mapping[str, str] = field(default_factory=dict)
    line: int = 0


@dataclass
class RoomSpec:
    """A room as written in the level file (validated)."""

    id: int
    name: str
    tier: int
    rows: Level
    links: dict[str, DoorLink] = field(default_factory=dict)
    reward: dict[str, int] | None = None
    objects: dict[str, ObjectDecl] = field(default_factory=dict)
    line: int = 0

    @property
    def doors(self) -> set[str]:
        """Door digits present in the grid."""
        return {ch for row in self.rows for ch in row if ch in DOOR_SYMBOLS}

    @property
    def placed_objects(self) -> set[str]:
        """Object letters present in the grid."""
        return {ch for row in self.rows for ch in row if ch in OBJECT_SYMBOLS}

    @property
    def enemy_symbols(self) -> list[str]:
        return [ch for row in self.rows for ch in row if ch.isascii() and ch.isupper() and ch != PLAYER_SYMBOL]

    @property
    def has_player_start(self) -> bool:
        return any(PLAYER_SYMBOL in row for row in self.rows)


@dataclass
class LevelLayout:
    """Pixel positions (cell top-left corners) of everything in a room."""

    tiles: list[tuple[int, int]] = field(default_factory=list)
    player: tuple[int, int] | None = None
    # (symbol, x, y) - the symbol is mapped to an enemy type by the room.
    enemies: list[tuple[str, int, int]] = field(default_factory=list)
    doors: dict[str, tuple[int, int]] = field(default_factory=dict)
    objects: dict[str, tuple[int, int]] = field(default_factory=dict)
    width: int = 0
    height: int = 0


# ---------------------------------------------------------------------------
# Single-room grid parsing
# ---------------------------------------------------------------------------
def parse_level(
    level: Level | None,
    tile_size: int = TILE_SIZE,
    enemy_symbols: Collection[str] | None = None,
    require_player: bool = False,
    object_symbols: Collection[str] | None = None,
) -> LevelLayout:
    """Validate one room grid and convert it into pixel positions.

    ``enemy_symbols`` limits which letters are accepted as enemies (default:
    any uppercase letter except ``P``); ``object_symbols`` does the same for
    lowercase object letters (default: any).
    """
    if not level:
        raise LevelError("The level cannot be empty.")

    row_width = len(level[0])
    if any(len(row) != row_width for row in level):
        raise LevelError("Every row in the level must have the same width.")
    if row_width > ROOM_MAX_COLS or len(level) > ROOM_MAX_ROWS:
        raise LevelError(
            f"Room is {row_width}x{len(level)} tiles; the maximum is {ROOM_MAX_COLS}x{ROOM_MAX_ROWS}."
        )

    layout = LevelLayout(width=row_width * tile_size, height=len(level) * tile_size)
    player_spawns = 0

    for tile_y, row in enumerate(level):
        for tile_x, symbol in enumerate(row):
            x = tile_x * tile_size
            y = tile_y * tile_size

            if symbol == TILE_SYMBOL:
                layout.tiles.append((x, y))
            elif symbol == PLAYER_SYMBOL:
                player_spawns += 1
                layout.player = (x, y)
            elif symbol in DOOR_SYMBOLS:
                if symbol in layout.doors:
                    raise LevelError(f"Door {symbol} appears more than once.")
                below = level[tile_y + 1][tile_x] if tile_y + 1 < len(level) else None
                if below != TILE_SYMBOL:
                    raise LevelError(f"Door {symbol} at ({tile_x}, {tile_y}) must stand on a '#' tile.")
                layout.doors[symbol] = (x, y)
            elif symbol in OBJECT_SYMBOLS and (object_symbols is None or symbol in object_symbols):
                if symbol in layout.objects:
                    raise LevelError(f"Object {symbol!r} appears more than once.")
                below = level[tile_y + 1][tile_x] if tile_y + 1 < len(level) else None
                if below != TILE_SYMBOL:
                    raise LevelError(f"Object {symbol!r} at ({tile_x}, {tile_y}) must stand on a '#' tile.")
                layout.objects[symbol] = (x, y)
            elif symbol.isascii() and symbol.isupper() and (
                enemy_symbols is None or symbol in enemy_symbols
            ):
                layout.enemies.append((symbol, x, y))
            elif symbol != EMPTY_SYMBOL:
                raise LevelError(f"Unknown level symbol {symbol!r} at ({tile_x}, {tile_y}).")

    if player_spawns > 1 or (require_player and player_spawns != 1):
        raise LevelError(f"The level must contain exactly one player spawn; found {player_spawns}.")

    return layout


# ---------------------------------------------------------------------------
# Whole-file parsing
# ---------------------------------------------------------------------------
def _parse_pairs(tokens: list[str], line_number: int) -> dict[str, str]:
    pairs = {}
    for token in tokens:
        key, sep, value = token.partition("=")
        if not sep or not key or not value:
            raise LevelError(f"Line {line_number}: expected key=value, got {token!r}.")
        pairs[key] = value
    return pairs


def _parse_int(value: str, what: str, line_number: int) -> int:
    if not (value.isascii() and value.isdecimal()):
        raise LevelError(f"Line {line_number}: {what} must be a whole number, got {value!r}.")
    return int(value)


def parse_world(text: str, enemy_symbols: Collection[str] | None = None) -> dict[int, RoomSpec]:
    """Parse a level file into validated, two-way-linked :class:`RoomSpec` s."""
    rooms: dict[int, RoomSpec] = {}
    current: RoomSpec | None = None

    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith(COMMENT_PREFIX):
            continue
        keyword = line.split(maxsplit=1)[0]

        if keyword == "room":
            try:
                tokens = shlex.split(line)[1:]
            except ValueError as exc:
                raise LevelError(f"Line {line_number}: {exc}.") from exc
            if not tokens:
                raise LevelError(f"Line {line_number}: 'room' needs an id.")
            room_id = _parse_int(tokens[0], "room id", line_number)
            if room_id in rooms:
                raise LevelError(f"Line {line_number}: duplicate room id {room_id}.")
            options = _parse_pairs(tokens[1:], line_number)
            unknown = set(options) - {"name", "tier"}
            if unknown:
                raise LevelError(f"Line {line_number}: unknown room option(s) {', '.join(sorted(unknown))}.")
            tier = _parse_int(options.get("tier", "1"), "tier", line_number)
            if tier < 1:
                raise LevelError(f"Line {line_number}: tier must be at least 1.")
            current = RoomSpec(
                id=room_id,
                name=options.get("name", f"Room {room_id}"),
                tier=tier,
                rows=[],
                line=line_number,
            )
            rooms[room_id] = current
            continue

        if current is None:
            raise LevelError(f"Line {line_number}: found {line!r} before any 'room' line.")

        if keyword == "door":
            parts = line.split()
            if len(parts) != 4 or parts[2] != "->" or ":" not in parts[3]:
                raise LevelError(f"Line {line_number}: expected 'door <digit> -> <room>:<digit>'.")
            door = parts[1]
            target_room, _, target_door = parts[3].partition(":")
            if door not in DOOR_SYMBOLS or target_door not in DOOR_SYMBOLS:
                raise LevelError(f"Line {line_number}: door names must be digits 1-9.")
            if door in current.links:
                raise LevelError(f"Line {line_number}: door {door} of room {current.id} is linked twice.")
            current.links[door] = DoorLink(_parse_int(target_room, "room id", line_number), target_door)
        elif keyword == "object":
            parts = line.split()
            if len(parts) < 3:
                raise LevelError(f"Line {line_number}: expected 'object <letter> <kind> [key=value ...]'.")
            letter, kind = parts[1], parts[2]
            if letter not in OBJECT_SYMBOLS:
                raise LevelError(f"Line {line_number}: object names must be one lowercase letter a-z.")
            if letter in current.objects:
                raise LevelError(f"Line {line_number}: object {letter!r} of room {current.id} is declared twice.")
            if not kind.replace("_", "").isalnum():
                raise LevelError(f"Line {line_number}: invalid object kind {kind!r}.")
            current.objects[letter] = ObjectDecl(kind, _parse_pairs(parts[3:], line_number), line_number)
        elif keyword == "reward":
            pairs = _parse_pairs(line.split()[1:], line_number)
            current.reward = {
                name: _parse_int(amount, f"reward {name!r}", line_number) for name, amount in pairs.items()
            }
        else:
            current.rows.append(line)

    _validate_world(rooms, enemy_symbols)
    return rooms


def _validate_world(rooms: dict[int, RoomSpec], enemy_symbols: Collection[str] | None) -> None:
    if not rooms:
        raise LevelError("The level file contains no rooms.")

    for room in rooms.values():
        where = f"Room {room.id} ({room.name!r})"
        for letter in sorted(room.placed_objects - set(room.objects)):
            raise LevelError(f"{where}: object {letter!r} is placed but has no 'object' line.")
        for letter in sorted(set(room.objects) - room.placed_objects):
            raise LevelError(f"{where}: object {letter!r} is declared but not placed in the grid.")

    for room in rooms.values():
        try:
            parse_level(room.rows, enemy_symbols=enemy_symbols, object_symbols=set(room.objects))
        except LevelError as exc:
            raise LevelError(f"Room {room.id} ({room.name!r}, line {room.line}): {exc}") from None

    starts = [room.id for room in rooms.values() if room.has_player_start]
    if len(starts) != 1:
        raise LevelError(f"Exactly one room must contain the player start 'P'; found {len(starts)}.")

    # Check declared links, then fill in the reverse direction.
    for room in rooms.values():
        where = f"Room {room.id} ({room.name!r})"
        for door, link in room.links.items():
            if door not in room.doors:
                raise LevelError(f"{where}: door {door} is linked but not placed in the grid.")
            if link.room not in rooms:
                raise LevelError(f"{where}: door {door} leads to unknown room {link.room}.")
            if link.door not in rooms[link.room].doors:
                raise LevelError(f"{where}: door {door} leads to door {link} which does not exist.")
            if link == DoorLink(room.id, door):
                raise LevelError(f"{where}: door {door} leads to itself.")

    for room in list(rooms.values()):
        for door, link in list(room.links.items()):
            target = rooms[link.room]
            back = DoorLink(room.id, door)
            existing = target.links.get(link.door)
            if existing is None:
                target.links[link.door] = back
            elif existing != back:
                raise LevelError(
                    f"Door link mismatch: {room.id}:{door} -> {link}, but {link} -> {existing}."
                )

    for room in rooms.values():
        unlinked = sorted(room.doors - set(room.links))
        if unlinked:
            raise LevelError(f"Room {room.id} ({room.name!r}): door(s) {', '.join(unlinked)} lead nowhere.")


def load_world(path: StrPath, enemy_symbols: Collection[str] | None = None) -> dict[int, RoomSpec]:
    """Load and validate a level file."""
    with open(path, "r", encoding="utf-8") as f:
        return parse_world(f.read(), enemy_symbols)


def start_room_id(rooms: dict[int, RoomSpec]) -> int:
    """The id of the room containing the player start ``P``."""
    for room in rooms.values():
        if room.has_player_start:
            return room.id
    raise LevelError("No room contains the player start 'P'.")
