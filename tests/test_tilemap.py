"""Tests for spatial lookups (tile grid, character index)."""

from __future__ import annotations

import random

import pygame
import pytest

from platform_fighter.entities import Entity, Tile
from platform_fighter.tilemap import SpatialIndex, TileMap, as_collection, line_blocked, nearby, tiles_near
from tests.helpers import DT


def test_tilemap_lookup():
    tiles = [Tile(0, 0), Tile(32, 0), Tile(320, 320)]
    tm = TileMap(tiles)
    assert len(tm) == 3 and set(tm) == set(tiles)
    assert tm.solid(1, 0) and not tm.solid(2, 0)
    assert tm.near(pygame.Rect(10, 10, 5, 5)) == [tiles[0]]
    assert set(tm.near(pygame.Rect(20, 10, 11, 5))) == {tiles[0], tiles[1]}, "1 px margin reaches the neighbour cell"
    assert tm.near(pygame.Rect(100, 100, 10, 10)) == []
    assert tm.near(pygame.Rect(330, 330, 4, 4)) == [tiles[2]]


def test_line_blocked():
    tm = TileMap([Tile(64, 64)])
    assert tm.line_blocked((0, 80), (200, 80))
    assert not tm.line_blocked((0, 10), (200, 10))
    assert line_blocked(tm, (80, 0), (80, 200))
    assert line_blocked([Tile(64, 64)], (0, 80), (200, 80)), "plain lists still work"


def test_spatial_index():
    a, b = Entity(0, 0, (1, 1, 1), 1), Entity(1000, 0, (1, 1, 1), 1)
    index = SpatialIndex([a, b])
    assert list(index) == [a, b] and len(index) == 2
    assert index.near(pygame.Rect(10, 10, 5, 5)) == [a]
    assert set(index.near(pygame.Rect(0, 0, 1100, 50))) == {a, b}


def test_helpers_accept_plain_sequences():
    tiles = [Tile(0, 0)]
    assert tiles_near(tiles, pygame.Rect(500, 500, 1, 1)) is tiles
    assert nearby(tiles, pygame.Rect(0, 0, 1, 1)) is tiles
    assert isinstance(as_collection(iter(tiles)), tuple)
    tm = TileMap(tiles)
    assert as_collection(tm) is tm


def test_movement_is_identical_with_tilemap_and_list():
    """The grid lookup is an optimisation only: physics must not change."""
    rng = random.Random(4)
    tiles = [Tile(c * 32, r * 32) for r in range(20) for c in range(30)
             if r in (0, 19) or c in (0, 29) or (r % 4 == 0 and rng.random() < 0.4)]
    tm = TileMap(tiles)
    for trial in range(5):
        a = Entity(100 + trial * 40, 100, (1, 1, 1), 1)
        b = Entity(100 + trial * 40, 100, (1, 1, 1), 1)
        for frame in range(240):
            vx = rng.choice((-300, 0, 300))
            vy = rng.choice((-600, 0, 200))
            for body, collection in ((a, tiles), (b, tm)):
                body.vel.update(vx, body.vel.y + vy * DT * 10)
                body.apply_gravity(DT)
                body.move(collection, [body], DT)
            assert a.rect == b.rect and a.on_ground == b.on_ground, (trial, frame)


def test_attacks_and_ai_use_the_grid():
    from platform_fighter.ai import AIContext
    from platform_fighter.attacks import Attack
    from platform_fighter.player import Player
    from tests.helpers import mini_registry, spawn

    tm = TileMap([Tile(100, 96)])
    owner = Entity(200, 100, (1, 1, 1), 1)
    owner.facing = -1
    shot = Attack(owner, (0, 0), (8, 8), 1, 3.0, velocity=(400.0, 0.0))
    for _ in range(30):
        shot.update(DT, [owner], tm)
    assert not shot.alive(), "stopped by a tile found through the grid"
    enemy = spawn(mini_registry(), "dummy", 200, 100)
    ctx = AIContext(enemy=enemy, player=Player(0, 100), tiles=tm, dt=DT, time=0)
    assert not ctx.line_of_sight
