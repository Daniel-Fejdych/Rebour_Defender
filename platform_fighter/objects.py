"""Interactable objects placed in rooms: chests, crafting stations...

In ``levels.txt`` an object is a lowercase letter in the grid plus a line
in the room header::

    object c chest scrap=12 iron=2
    object w crafting_station station=workbench

Stand on it and press E to use it. Each object *kind* is registered with
:func:`object_kind`, which also validates its parameters, so new kinds
(levers, shops, shrines...) are one class each.

* **chest** - gives exactly the resources written in the level file, once.
  Opened chests stay open for good (they are not re-filled when you come
  back), so chests can't be farmed.
* **crafting_station** - opens the crafting menu for a station defined in
  ``crafting.json``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Mapping

import pygame

from .config import GOLD, TILE_SIZE
from .levels import ObjectDecl, RoomSpec

if TYPE_CHECKING:  # pragma: no cover
    from .crafting import CraftingCatalog
    from .game import Game


class Interactable(pygame.sprite.Sprite):
    """Base class: something in a room the player can use with E."""

    kind = ""

    def __init__(self, room_id: int, letter: str, decl: ObjectDecl, x: int, y: int) -> None:
        super().__init__()
        self.room_id = room_id
        self.letter = letter
        self.decl = decl
        self.rect = pygame.Rect(x, y, TILE_SIZE, TILE_SIZE)
        self.image = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
        # Bumped whenever ``image`` is redrawn, so zoomed copies are refreshed.
        self.image_version = 0

    @property
    def key(self) -> tuple[int, str]:
        """Identifies this object across the whole world (for saved state)."""
        return (self.room_id, self.letter)

    def prompt(self, game: "Game") -> str | None:
        """Text shown while standing on it (None = nothing to do)."""
        return None

    def interact(self, game: "Game") -> None:
        """Called when the player presses E on it."""

    def refresh(self, game: "Game") -> None:
        """Update the look from the game state (e.g. an opened chest)."""


@dataclass
class ObjectKind:
    cls: type[Interactable]
    validate: Callable[[Mapping[str, str], "CraftingCatalog | None"], list[str]]


OBJECT_KINDS: dict[str, ObjectKind] = {}


def object_kind(name: str, validate: Callable[[Mapping[str, str], Any], list[str]]):
    """Register an :class:`Interactable` subclass as an object kind."""

    def register(cls: type[Interactable]) -> type[Interactable]:
        cls.kind = name
        OBJECT_KINDS[name] = ObjectKind(cls, validate)
        return cls

    return register


# ---------------------------------------------------------------------------
# Chests
# ---------------------------------------------------------------------------
def _validate_chest(params: Mapping[str, str], crafting: Any) -> list[str]:
    if not params:
        return ["a chest needs contents, e.g. 'scrap=10 iron=2'"]
    errors = []
    for resource, amount in params.items():
        if not (amount.isascii() and amount.isdecimal() and int(amount) > 0):
            errors.append(f"chest amount for {resource!r} must be a whole number > 0, got {amount!r}")
    return errors


@object_kind("chest", _validate_chest)
class Chest(Interactable):
    """Fixed contents, opened once."""

    def __init__(self, room_id: int, letter: str, decl: ObjectDecl, x: int, y: int) -> None:
        super().__init__(room_id, letter, decl, x, y)
        self.contents = {name: int(amount) for name, amount in decl.params.items()}
        self.opened = False
        self._draw()

    def refresh(self, game: "Game") -> None:
        opened = game.world.is_opened(self.key)
        if opened != self.opened:
            self.opened = opened
            self._draw()

    def _draw(self) -> None:
        self.image_version += 1
        img = self.image
        img.fill((0, 0, 0, 0))
        body = pygame.Rect(3, 12, TILE_SIZE - 6, TILE_SIZE - 12)
        pygame.draw.rect(img, (110, 70, 30), body)
        pygame.draw.rect(img, (60, 35, 15), body, width=2)
        if self.opened:
            pygame.draw.rect(img, (30, 20, 10), body.inflate(-8, -8))  # empty inside
            pygame.draw.rect(img, (110, 70, 30), pygame.Rect(3, 2, TILE_SIZE - 6, 6))  # lid up
        else:
            pygame.draw.rect(img, (130, 85, 40), pygame.Rect(3, 8, TILE_SIZE - 6, 8))  # lid
            pygame.draw.rect(img, GOLD, pygame.Rect(TILE_SIZE // 2 - 3, 12, 6, 7))  # lock

    def prompt(self, game: "Game") -> str | None:
        return None if game.world.is_opened(self.key) else f"[{game.key_label('interact')}] Open chest"

    def interact(self, game: "Game") -> None:
        if game.world.is_opened(self.key):
            return
        game.world.mark_opened(self.key)
        game.inventory.add_all(self.contents)
        from .loot import format_resources

        game.add_message(f"Chest: {format_resources(self.contents)}", GOLD)
        self.refresh(game)


# ---------------------------------------------------------------------------
# Crafting stations
# ---------------------------------------------------------------------------
def _validate_station(params: Mapping[str, str], crafting: "CraftingCatalog | None") -> list[str]:
    unknown = set(params) - {"station"}
    errors = [f"unknown crafting_station parameter(s): {', '.join(sorted(unknown))}"] if unknown else []
    station = params.get("station")
    if station is None:
        errors.append("a crafting_station needs 'station=<id>'")
    elif crafting is not None and station not in crafting.stations:
        errors.append(f"unknown crafting station {station!r} (known: {', '.join(sorted(crafting.stations))})")
    return errors


@object_kind("crafting_station", _validate_station)
class CraftingStation(Interactable):
    def __init__(self, room_id: int, letter: str, decl: ObjectDecl, x: int, y: int) -> None:
        super().__init__(room_id, letter, decl, x, y)
        self.station_id = decl.params["station"]
        self._drawn_for: tuple | None = None

    def refresh(self, game: "Game") -> None:
        station = game.crafting.stations[self.station_id]
        if self._drawn_for == station.color:
            return
        self._drawn_for = station.color
        self.image_version += 1
        img = self.image
        img.fill((0, 0, 0, 0))
        dark = tuple(c // 2 for c in station.color)
        pygame.draw.rect(img, station.color, pygame.Rect(2, 10, TILE_SIZE - 4, 8))  # top
        pygame.draw.rect(img, dark, pygame.Rect(6, 18, 6, TILE_SIZE - 18))  # legs
        pygame.draw.rect(img, dark, pygame.Rect(TILE_SIZE - 12, 18, 6, TILE_SIZE - 18))
        for i in range(station.level):  # one notch per level
            pygame.draw.rect(img, GOLD, pygame.Rect(5 + i * 7, 4, 5, 5))

    def prompt(self, game: "Game") -> str | None:
        return f"[{game.key_label('interact')}] Craft at the {game.crafting.stations[self.station_id].name}"

    def interact(self, game: "Game") -> None:
        game.open_crafting(self.station_id)


# ---------------------------------------------------------------------------
# Building and validation
# ---------------------------------------------------------------------------
def create_object(room_id: int, letter: str, decl: ObjectDecl, x: int, y: int) -> Interactable:
    return OBJECT_KINDS[decl.kind].cls(room_id, letter, decl, x, y)


def validate_objects(rooms: Mapping[int, RoomSpec], crafting: "CraftingCatalog | None" = None) -> list[str]:
    """Problems with object declarations (unknown kinds, bad parameters)."""
    errors = []
    for room in rooms.values():
        for letter, decl in sorted(room.objects.items()):
            where = f"Room {room.id} ({room.name!r}) object {letter!r} (line {decl.line})"
            kind = OBJECT_KINDS.get(decl.kind)
            if kind is None:
                errors.append(f"{where}: unknown object kind {decl.kind!r} (known: {', '.join(sorted(OBJECT_KINDS))})")
                continue
            errors.extend(f"{where}: {problem}" for problem in kind.validate(decl.params, crafting))
    return errors
