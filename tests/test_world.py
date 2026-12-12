"""Tests for world progression (pure logic, no PyGame objects)."""

from __future__ import annotations

import pytest

from platform_fighter.config import DEFAULT_CLEAR_REWARDS
from platform_fighter.levels import DoorLink
from platform_fighter.world import World, default_clear_reward
from tests.helpers import EMPTY_START, TWO_ROOMS


def test_world_from_text():
    world = World.from_text(TWO_ROOMS)
    assert world.start_room == 0
    assert world.room(1).name == "Next"
    assert world.destination(0, "1") == DoorLink(1, "1")
    assert world.destination(1, "2") == DoorLink(0, "2")


def test_world_load_shipped_file():
    world = World.load()
    assert world.rooms[world.start_room].has_player_start


def test_explicit_start_room():
    assert World.from_text(TWO_ROOMS).start_room == 0
    assert World(World.from_text(TWO_ROOMS).rooms, start_room=1).start_room == 1
    with pytest.raises(ValueError, match="does not exist"):
        World(World.from_text(TWO_ROOMS).rooms, start_room=9)


def test_world_needs_rooms():
    with pytest.raises(ValueError):
        World({})


def test_default_clear_reward_by_tier():
    assert default_clear_reward(1) == DEFAULT_CLEAR_REWARDS[1]
    assert default_clear_reward(99) == {"scrap": 495}
    reward = default_clear_reward(1)
    reward["scrap"] = 0
    assert DEFAULT_CLEAR_REWARDS[1]["scrap"] != 0, "returns a copy"


def test_default_rewards_grow_with_tier():
    totals = [sum(default_clear_reward(t).values()) for t in range(1, 6)]
    assert totals == sorted(totals)


def test_clear_reward_prefers_room_reward_line():
    world = World.from_text(TWO_ROOMS)
    assert world.clear_reward(0) == DEFAULT_CLEAR_REWARDS[1]
    assert world.clear_reward(1) == {"gold": 7}


def test_rooms_without_enemies_give_no_reward():
    world = World.from_text(EMPTY_START)
    assert world.clear_reward(0) == {}


def test_mark_cleared_pays_once():
    world = World.from_text(TWO_ROOMS)
    assert not world.is_cleared(1)
    assert world.mark_cleared(1) == {"gold": 7}
    assert world.is_cleared(1)
    assert world.mark_cleared(1) == {}


def test_visited_tracking():
    world = World.from_text(TWO_ROOMS)
    world.mark_visited(1)
    world.mark_visited(1)
    assert world.visited == {1}
