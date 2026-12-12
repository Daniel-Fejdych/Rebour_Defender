"""Tests for chunked tile rendering and the text cache."""

from __future__ import annotations

import pygame

from platform_fighter.camera import Camera
from platform_fighter.config import BACKGROUND, GRAY
from platform_fighter.entities import Tile
from platform_fighter.render import TextCache, TileLayer


def big_floor(cols=400, row=10):
    return [Tile(c * 32, row * 32) for c in range(cols)]


def test_only_visible_chunks_are_rendered_and_drawn():
    layer = TileLayer(big_floor())  # 12800 px wide: 25 chunks
    screen = pygame.Surface((800, 600))
    cam = Camera(pygame.Rect(0, 80, 800, 520))
    cam.follow(pygame.Rect(6000, 320, 28, 28), 12800, 640)
    drawn = layer.draw(screen, cam)
    # The view spans x = 5614..6414: chunks 10, 11 and 12 (512 px each) of 25.
    assert drawn == 3 and layer.renders == 3
    layer.draw(screen, cam)
    assert layer.renders == 3, "cached"
    tile_on_screen = cam.to_screen(pygame.Rect(6000 // 32 * 32, 320, 32, 32))
    assert screen.get_at(tile_on_screen.center)[:3] == GRAY


def test_cache_is_bounded():
    layer = TileLayer(big_floor(), max_cached=3)
    cam = Camera(pygame.Rect(0, 0, 800, 600))
    screen = pygame.Surface((800, 600))
    for x in range(0, 12800, 600):
        cam.follow(pygame.Rect(x, 320, 1, 1), 12800, 640)
        layer.draw(screen, cam)
    assert layer.cached_chunks == 3
    assert layer.renders > 3


def test_empty_areas_draw_nothing_and_chunks_are_opaque():
    layer = TileLayer([Tile(0, 0)])
    cam = Camera(pygame.Rect(0, 0, 100, 100))
    cam.follow(pygame.Rect(5000, 5000, 1, 1), 10000, 10000)
    assert layer.draw(pygame.Surface((100, 100)), cam) == 0
    surface = layer._surface((0, 0))
    assert surface.get_at((100, 100))[:3] == BACKGROUND
    assert layer.visible_chunks(pygame.Rect(0, 0, 10, 10)) == [(0, 0)]


def test_text_cache():
    font = pygame.font.Font(None, 20)
    cache = TextCache(max_entries=2)
    a = cache.render(font, "hello", (255, 255, 255))
    assert cache.render(font, "hello", (255, 255, 255)) is a
    cache.render(font, "b", (1, 1, 1))
    cache.render(font, "c", (1, 1, 1))
    assert len(cache) == 2
    assert cache.render(font, "hello", (255, 255, 255)) is not a, "evicted"
