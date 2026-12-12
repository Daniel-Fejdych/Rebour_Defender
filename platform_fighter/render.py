"""Rendering helpers that keep drawing cheap in big rooms.

* :class:`TileLayer` pre-renders the (static) tiles into chunk surfaces the
  first time they are seen and then blits only the chunks under the camera,
  so drawing cost depends on the screen size, not the room size. A bounded
  cache evicts the least recently used chunks, so memory stays flat even
  in huge rooms.
* :class:`TextCache` renders each distinct HUD string once.
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Any, Iterable

import pygame

from .camera import Camera
from .config import BACKGROUND

CHUNK_PIXELS = 512
# Chunks are cached already zoomed (512 world px = 896 screen px at 1.75x,
# ~3 MB each). A full HD view shows at most ~12 chunks.
MAX_CACHED_CHUNKS = 24


class TileLayer:
    def __init__(
        self,
        tiles: Iterable[Any],
        chunk_pixels: int = CHUNK_PIXELS,
        max_cached: int = MAX_CACHED_CHUNKS,
        background: tuple[int, int, int] = BACKGROUND,
    ) -> None:
        self.chunk = chunk_pixels
        self.background = background
        self.max_cached = max_cached
        # Tiles grouped by the chunk that contains their top-left corner.
        self._tiles: dict[tuple[int, int], list[Any]] = {}
        for tile in tiles:
            key = (tile.rect.x // chunk_pixels, tile.rect.y // chunk_pixels)
            self._tiles.setdefault(key, []).append(tile)
        self._cache: OrderedDict[tuple, pygame.Surface] = OrderedDict()
        self.renders = 0  # how many chunks have been rendered (for tests)

    def _surface(self, key: tuple[int, int], size: tuple[int, int] | None = None) -> pygame.Surface:
        """The chunk's picture, scaled to ``size`` on screen (cached)."""
        size = size or (self.chunk, self.chunk)
        cache_key = (key, size)
        surface = self._cache.get(cache_key)
        if surface is not None:
            self._cache.move_to_end(cache_key)
            return surface
        # Opaque chunks (filled with the background colour) blit much faster
        # than per-pixel-alpha surfaces.
        surface = pygame.Surface((self.chunk, self.chunk))
        surface.fill(self.background)
        if pygame.display.get_surface() is not None:
            surface = surface.convert()
        ox, oy = key[0] * self.chunk, key[1] * self.chunk
        for tile in self._tiles.get(key, ()):
            surface.blit(tile.image, (tile.rect.x - ox, tile.rect.y - oy))
        if size != (self.chunk, self.chunk):
            # Nearest-neighbour scaling keeps the flat tiles sharp.
            surface = pygame.transform.scale(surface, size)
        self.renders += 1
        self._cache[cache_key] = surface
        if len(self._cache) > self.max_cached:
            self._cache.popitem(last=False)
        return surface

    def visible_chunks(self, area: pygame.Rect) -> list[tuple[int, int]]:
        c = self.chunk
        return [
            (cx, cy)
            for cy in range(area.top // c, (area.bottom - 1) // c + 1)
            for cx in range(area.left // c, (area.right - 1) // c + 1)
            if (cx, cy) in self._tiles
        ]

    def draw(self, screen: pygame.Surface, camera: Camera) -> int:
        """Blit the chunks the camera can see; returns how many were drawn."""
        keys = self.visible_chunks(camera.visible_area)
        for key in keys:
            rect = camera.to_screen(pygame.Rect(key[0] * self.chunk, key[1] * self.chunk, self.chunk, self.chunk))
            screen.blit(self._surface(key, rect.size), rect)
        return len(keys)

    @property
    def cached_chunks(self) -> int:
        return len(self._cache)


class TextCache:
    """Renders each (font, text, colour) once."""

    def __init__(self, max_entries: int = 256) -> None:
        self.max_entries = max_entries
        self._cache: OrderedDict[tuple, pygame.Surface] = OrderedDict()

    def render(self, font: pygame.font.Font, text: str, color: tuple[int, int, int]) -> pygame.Surface:
        key = (id(font), text, tuple(color))
        surface = self._cache.get(key)
        if surface is None:
            surface = font.render(text, True, color)
            self._cache[key] = surface
            if len(self._cache) > self.max_entries:
                self._cache.popitem(last=False)
        else:
            self._cache.move_to_end(key)
        return surface

    def __len__(self) -> int:
        return len(self._cache)
