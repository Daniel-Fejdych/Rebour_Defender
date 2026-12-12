"""Tests for live rooms: tiles, doors, enemy spawning and summons."""

from __future__ import annotations

import pygame
import pytest

from platform_fighter.config import TILE_SIZE
from platform_fighter.levels import DoorLink, parse_world
from platform_fighter.room import Door, Room, place_in_cell
from tests.helpers import TWO_ROOMS, mini_registry, never


@pytest.fixture
def registry():
    return mini_registry()


@pytest.fixture
def rooms():
    return parse_world(TWO_ROOMS)


def test_place_in_cell_stands_bodies_on_the_floor():
    assert place_in_cell((64, 32), (28, 28)) == (66, 36)
    assert place_in_cell((64, 32), (56, 56)) == (52, 8), "big bodies grow upwards"


def test_room_builds_tiles_doors_and_enemies(registry, rooms):
    room = Room(rooms[0], registry, rng=never)
    assert len(room.tiles) == 10 + 2 + 2 + 10
    assert set(room.doors) == {"1", "2"}
    door = room.doors["1"]
    assert isinstance(door, Door)
    assert door.link == DoorLink(1, "1")
    assert door.rect.topleft == (8 * TILE_SIZE, 2 * TILE_SIZE)
    (enemy,) = room.enemies
    assert enemy.kind == "dummy"
    assert enemy.rect.bottom == 3 * TILE_SIZE, "stands on the floor"
    assert enemy.rng is never
    assert room.had_enemies
    assert (room.width, room.height) == (10 * TILE_SIZE, 4 * TILE_SIZE)


def test_cleared_rooms_spawn_no_enemies(registry, rooms):
    room = Room(rooms[0], registry, spawn_enemies=False)
    assert len(room.enemies) == 0
    assert not room.had_enemies


def test_spawn_points(registry, rooms):
    start = Room(rooms[0], registry)
    size = (28, 28)
    assert start.spawn_point(size) == place_in_cell((TILE_SIZE, 2 * TILE_SIZE), size), "P"
    assert start.spawn_point(size, "1") == place_in_cell((8 * TILE_SIZE, 2 * TILE_SIZE), size)
    assert start.spawn_point(size, "9") == start.spawn_point(size), "unknown door -> P"
    other = Room(rooms[1], registry)
    assert other.spawn_point(size) == other.spawn_point(size, "1"), "no P -> first door"


def test_spawn_point_fallback_without_doors_or_start(registry):
    rooms = parse_world('room 0\nP.\n##\nroom 1\n..\n##\n')
    assert Room(rooms[1], registry).spawn_point((28, 28)) == (TILE_SIZE, TILE_SIZE)


def test_door_at(registry, rooms):
    room = Room(rooms[0], registry)
    door = room.doors["1"]
    assert room.door_at(door.rect.move(10, 0)) is door
    assert room.door_at(door.rect.move(200, 0)) is None


def test_oversized_enemy_overlapping_a_wall_is_reported(registry):
    rooms = parse_world("room 0\n#####\n#P.M#\n#####\n")
    with pytest.raises(ValueError, match="overlaps a wall"):
        Room(rooms[0], registry)


def test_spawn_summons(registry):
    rooms = parse_world("room 0\n" + "#" * 12 + "\n" + ("#" + "." * 10 + "#\n") * 4 + "#P.......M.#\n" + "#" * 12 + "\n")
    room = Room(rooms[0], registry, rng=never)
    (boss,) = room.enemies
    boss.request_summon("flyer")
    boss.request_summon("flyer")
    spawned = room.spawn_summons()
    assert len(spawned) == 2
    assert all(m.summoned and m.kind == "flyer" for m in spawned)
    assert boss.alive_minion_count() == 2
    assert boss.pending_summons == []
    assert len(room.enemies) == 3
    for minion in spawned:
        assert not any(minion.rect.colliderect(t.rect) for t in room.tiles)
        assert minion.home == minion.rect.midbottom
        assert minion.rect.bottom <= boss.rect.bottom
    assert not spawned[0].rect.colliderect(spawned[1].rect)


def test_summons_one_at_a_time_find_separate_spots(registry):
    # Regression: single summons all picked the same spot, so the second
    # one collided with the first and fizzled.
    rooms = parse_world("room 0\n" + "#" * 12 + "\n" + ("#" + "." * 10 + "#\n") * 4 + "#P.......M.#\n" + "#" * 12 + "\n")
    room = Room(rooms[0], registry, rng=never)
    (boss,) = room.enemies
    for _ in range(3):
        boss.request_summon("flyer")
        room.spawn_summons()
    minions = [e for e in room.enemies if e.summoned]
    assert len(minions) == 3
    rects = [m.rect for m in minions]
    assert all(not a.colliderect(b) for i, a in enumerate(rects) for b in rects[i + 1:])


def test_summons_blocked_everywhere_are_skipped(registry):
    from platform_fighter.levels import RoomSpec

    cramped = RoomSpec(id=0, name="Closet", tier=1, rows=["###", "#H#", "###"])
    room = Room(cramped, registry)
    (enemy,) = room.enemies
    enemy.request_summon("flyer")
    assert room.spawn_summons() == []
    assert enemy.pending_summons == []


def test_summons_never_land_on_the_player(registry):
    rooms = parse_world("room 0\n" + "#" * 12 + "\n" + ("#" + "." * 10 + "#\n") * 4 + "#P.......M.#\n" + "#" * 12 + "\n")
    room = Room(rooms[0], registry, rng=never)
    (boss,) = room.enemies
    first_spot = room._summon_spots(boss.rect, (20, 20))[0]
    player_rect = pygame.Rect(0, 0, 28, 28)
    player_rect.midbottom = first_spot
    boss.request_summon("flyer")
    (minion,) = room.spawn_summons(avoid=player_rect)
    assert not minion.rect.colliderect(player_rect)
