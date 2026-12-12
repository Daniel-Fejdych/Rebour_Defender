"""A live room: the sprites built from a :class:`RoomSpec`."""

from __future__ import annotations

import random
from typing import Callable

import pygame

from .config import DOOR_COLOR, DOOR_FRAME, TILE_SIZE
from .enemies import Enemy
from .enemy_config import EnemyRegistry
from .entities import Tile
from .levels import DoorLink, RoomSpec, parse_level
from .objects import Interactable, create_object
from .tilemap import TileMap


class Door(pygame.sprite.Sprite):
    """A doorway occupying one tile cell, leading to another room's door."""

    def __init__(self, digit: str, x: int, y: int, link: DoorLink) -> None:
        super().__init__()
        self.digit = digit
        self.link = link
        self.image = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
        self.image.fill(DOOR_FRAME)
        pygame.draw.rect(self.image, DOOR_COLOR, pygame.Rect(4, 2, TILE_SIZE - 8, TILE_SIZE - 2))
        pygame.draw.circle(self.image, DOOR_FRAME, (TILE_SIZE - 9, TILE_SIZE // 2 + 2), 2)
        self.rect = self.image.get_rect(topleft=(x, y))


def place_in_cell(cell: tuple[int, int], size: tuple[int, int]) -> tuple[int, int]:
    """Top-left position that stands a ``size`` body on the floor of ``cell``,
    horizontally centred. Bodies taller than a tile extend upwards."""
    x, y = cell
    width, height = size
    return x + (TILE_SIZE - width) // 2, y + TILE_SIZE - height


class Room:
    """Tiles, doors and enemies for one visit to a room."""

    def __init__(
        self,
        spec: RoomSpec,
        registry: EnemyRegistry,
        spawn_enemies: bool = True,
        rng: Callable[[], float] = random.random,
    ) -> None:
        self.spec = spec
        self.registry = registry
        self.rng = rng
        self.layout = parse_level(spec.rows, enemy_symbols=registry.symbols, object_symbols=set(spec.objects))
        self.width = self.layout.width
        self.height = self.layout.height

        self.tiles: pygame.sprite.Group = pygame.sprite.Group(
            Tile(x, y) for x, y in self.layout.tiles
        )
        # Grid index of the same tiles, used for all collision queries.
        self.tile_map = TileMap(self.tiles)
        self.doors: dict[str, Door] = {
            digit: Door(digit, x, y, spec.links[digit]) for digit, (x, y) in self.layout.doors.items()
        }
        self.objects: dict[str, Interactable] = {
            letter: create_object(spec.id, letter, spec.objects[letter], x, y)
            for letter, (x, y) in self.layout.objects.items()
        }
        self.enemies: pygame.sprite.Group = pygame.sprite.Group()
        self.had_enemies = False

        if spawn_enemies:
            for symbol, x, y in self.layout.enemies:
                spec_ = registry.for_symbol(symbol)
                enemy = Enemy(spec_, *place_in_cell((x, y), spec_.size), rng=rng)
                if any(enemy.rect.colliderect(t.rect) for t in self.tiles):
                    raise ValueError(
                        f"Room {spec.id}: {spec_.name} at cell ({x // TILE_SIZE}, {y // TILE_SIZE}) "
                        f"is {spec_.size[0]}x{spec_.size[1]} px and overlaps a wall."
                    )
                self.enemies.add(enemy)
            self.had_enemies = bool(self.enemies)

    # -- spawn points ------------------------------------------------------
    def spawn_point(self, size: tuple[int, int], door: str | None = None) -> tuple[int, int]:
        """Where a body of ``size`` appears: at ``door``, else at ``P``, else
        at the first door, else the room's top-left corner."""
        if door is not None and door in self.layout.doors:
            return place_in_cell(self.layout.doors[door], size)
        if self.layout.player is not None:
            return place_in_cell(self.layout.player, size)
        if self.layout.doors:
            first = sorted(self.layout.doors)[0]
            return place_in_cell(self.layout.doors[first], size)
        return (TILE_SIZE, TILE_SIZE)

    def door_at(self, rect: pygame.Rect) -> Door | None:
        """The door overlapping ``rect`` the most, if any."""
        target = self.interactable_at(rect, objects=False)
        return target if isinstance(target, Door) else None

    def interactable_at(self, rect: pygame.Rect, objects: bool = True) -> "Door | Interactable | None":
        """The door or object overlapping ``rect`` the most, if any."""
        candidates = list(self.doors.values()) + (list(self.objects.values()) if objects else [])
        best, best_area = None, 0
        for door in candidates:
            clip = door.rect.clip(rect)
            area = clip.width * clip.height
            if area > best_area:
                best, best_area = door, area
        return best

    # -- summons -----------------------------------------------------------
    def spawn_summons(self, avoid: pygame.Rect | None = None) -> list[Enemy]:
        """Create the enemies requested by summoners this frame.

        Each minion goes to the first free spot around its summoner (beside
        it, then above, then diagonally above) that doesn't overlap walls,
        other enemies or ``avoid`` (the player). If there is no such spot,
        that summon fizzles.
        """
        spawned = []
        for summoner in list(self.enemies):
            for kind in summoner.pending_summons:
                spec = self.registry[kind]
                minion = Enemy(spec, 0, 0, rng=self.rng, summoned=True)
                for midbottom in self._summon_spots(summoner.rect, minion.rect.size):
                    minion.rect.midbottom = midbottom
                    if not self._blocked(minion.rect) and not (avoid and minion.rect.colliderect(avoid)):
                        break
                else:
                    continue
                minion.position.update(minion.rect.topleft)
                minion.home.update(minion.rect.midbottom)
                summoner.adopt_minion(minion)
                self.enemies.add(minion)
                spawned.append(minion)
            summoner.pending_summons.clear()
        return spawned

    @staticmethod
    def _summon_spots(rect: pygame.Rect, size: tuple[int, int]) -> list[tuple[int, int]]:
        gap = 8
        side = rect.width // 2 + size[0] // 2 + gap
        above = rect.top - gap
        return [
            (rect.centerx + side, rect.bottom),
            (rect.centerx - side, rect.bottom),
            (rect.centerx, above),
            (rect.centerx + side, above),
            (rect.centerx - side, above),
            (rect.centerx + 2 * side, rect.bottom),
            (rect.centerx - 2 * side, rect.bottom),
        ]

    def _blocked(self, rect: pygame.Rect) -> bool:
        if rect.left < 0 or rect.top < 0 or rect.right > self.width or rect.bottom > self.height:
            return True
        if any(rect.colliderect(t.rect) for t in self.tile_map.near(rect)):
            return True
        return any(rect.colliderect(e.rect) for e in self.enemies)
