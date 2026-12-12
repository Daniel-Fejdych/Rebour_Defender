"""Spatial lookups for fast collision queries (tiles and characters).

Physics used to test every character against *every* tile each frame, which
is fine for one screen but grinds in big rooms. A :class:`TileMap` files
tiles by grid cell, so "which tiles could this rectangle touch?" only looks
at the handful of cells under it, whatever the size of the room.

Code that accepts "tiles" works with either a TileMap or a plain list of
:class:`~platform_fighter.entities.Tile` (tests use lists); see
:func:`tiles_near` and :func:`line_blocked`.
"""

from __future__ import annotations

from typing import Any, Iterable, Iterator

import pygame

from .config import TILE_SIZE


class TileMap:
    """Solid tiles indexed by (column, row)."""

    def __init__(self, tiles: Iterable[Any], tile_size: int = TILE_SIZE) -> None:
        self.tile_size = tile_size
        self._cells: dict[tuple[int, int], Any] = {}
        for tile in tiles:
            self._cells[(tile.rect.x // tile_size, tile.rect.y // tile_size)] = tile

    def __iter__(self) -> Iterator[Any]:
        return iter(self._cells.values())

    def __len__(self) -> int:
        return len(self._cells)

    def solid(self, col: int, row: int) -> bool:
        return (col, row) in self._cells

    def near(self, area: pygame.Rect) -> list[Any]:
        """Tiles whose cell overlaps ``area`` (plus a 1 px margin)."""
        size = self.tile_size
        c0, c1 = (area.left - 1) // size, (area.right + 1) // size
        r0, r1 = (area.top - 1) // size, (area.bottom + 1) // size
        cells = self._cells
        found = []
        for row in range(r0, r1 + 1):
            for col in range(c0, c1 + 1):
                tile = cells.get((col, row))
                if tile is not None:
                    found.append(tile)
        return found

    def line_blocked(self, start: tuple[float, float], end: tuple[float, float]) -> bool:
        """Does any tile intersect the segment ``start``-``end``?"""
        x0, y0 = start
        x1, y1 = end
        area = pygame.Rect(min(x0, x1), min(y0, y1), abs(x1 - x0) + 1, abs(y1 - y0) + 1)
        return any(tile.rect.clipline(start, end) for tile in self.near(area))


class SpatialIndex:
    """Characters (or any objects with a ``rect``) bucketed by position.

    Rebuilt once per frame by the game, so "who is near this rectangle?"
    doesn't have to look at every character in a big room. Bodies move a few
    pixels per frame after the index is built, which the query margin covers.
    """

    def __init__(self, items: Iterable[Any], cell_size: int = 128, margin: int = 96) -> None:
        self.cell_size = cell_size
        self.margin = margin
        self._items = list(items)
        self._buckets: dict[tuple[int, int], list[Any]] = {}
        for item in self._items:
            key = (item.rect.centerx // cell_size, item.rect.centery // cell_size)
            self._buckets.setdefault(key, []).append(item)

    def __iter__(self) -> Iterator[Any]:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)

    def near(self, area: pygame.Rect) -> list[Any]:
        size = self.cell_size
        grown = area.inflate(2 * self.margin, 2 * self.margin)
        found = []
        for row in range(grown.top // size, grown.bottom // size + 1):
            for col in range(grown.left // size, grown.right // size + 1):
                found.extend(self._buckets.get((col, row), ()))
        return found


def as_collection(items: Any) -> Any:
    """Keep spatial lookups (TileMap, SpatialIndex) as they are; turn any
    other iterable into a tuple."""
    return items if hasattr(items, "near") else tuple(items)


def nearby(items: Any, area: pygame.Rect) -> Iterable[Any]:
    """Items that could touch ``area``: a grid lookup for spatial
    collections, everything for plain sequences."""
    if hasattr(items, "near"):
        return items.near(area)
    return items


# Older names, kept for readability at tile call sites.
as_tiles = as_collection
tiles_near = nearby


def line_blocked(tiles: Any, start: tuple[float, float], end: tuple[float, float]) -> bool:
    if isinstance(tiles, TileMap):
        return tiles.line_blocked(start, end)
    return any(tile.rect.clipline(start, end) for tile in tiles)
