"""Tests for fast travel (the Wayfinder's Compass)."""

from __future__ import annotations

import random

import pytest

from platform_fighter.config import STATE_PAUSED, STATE_PLAYING
from platform_fighter.game import FAST_TRAVEL, Game
from platform_fighter.player import PlayerInput
from platform_fighter.world import World
from tests.helpers import DT, make_player, mini_registry

# A corridor 0 - 1 - 2 - 3, plus 4 hanging off room 1.
#   0 <-> 1 (doors 1/1), 1 <-> 2 (2/1), 2 <-> 3 (2/1), 1 <-> 4 (3/1)
CORRIDOR = """\
room 0 name="Hall"
door 1 -> 1:1
######
#P..1#
######
room 1 name="Gallery"
door 2 -> 2:1
door 3 -> 4:1
########
#1..2.3#
########
room 2 name="Vault" tier=2
door 2 -> 3:1
######
#1.D2#
######
room 3 name="Tower" tier=3
######
#1...#
######
room 4 name="Cellar"
######
#1...#
######
"""


@pytest.fixture
def world():
    return World.from_text(CORRIDOR, mini_registry().symbols)


def test_destinations_need_a_cleared_start(world):
    world.cleared = {1, 2}
    assert world.travel_destinations(0) == {}


def test_destinations_follow_cleared_routes_only(world):
    world.cleared = {0, 1, 3, 4}  # room 2 (the vault) is not cleared
    destinations = world.travel_destinations(0)
    assert destinations == {1: "1", 4: "1"}, "the tower is behind the uncleared vault"
    world.cleared.add(2)
    assert world.travel_destinations(0) == {1: "1", 2: "1", 3: "1", 4: "1"}


def test_arrival_door_is_the_routes_last_door(world):
    world.cleared = {0, 1, 2, 3, 4}
    assert world.travel_destinations(3) == {2: "2", 1: "2", 0: "1", 4: "1"}


@pytest.fixture
def game():
    registry = mini_registry()
    player = make_player(equipment={"weapons": ["blade"], "accessories": []})
    return Game(world=World.from_text(CORRIDOR, registry.symbols), registry=registry,
                rng=random.Random(0), player=player)


def test_needs_the_compass(game):
    game.world.cleared = {0, 1}
    assert game.can_fast_travel() == (False, "needs the Wayfinder's Compass")
    game.player.equipment.unlock(FAST_TRAVEL)
    assert game.can_fast_travel() == (True, "")


def test_needs_a_cleared_room_and_a_route(game):
    game.player.equipment.unlock(FAST_TRAVEL)
    game.world.cleared = {1}
    game.world.cleared.discard(0)
    assert game.can_fast_travel() == (False, "clear this room first")
    game.world.cleared = {0}
    assert game.can_fast_travel() == (False, "no cleared route to another room")


def test_fast_travel_moves_and_heals(game):
    game.player.equipment.unlock(FAST_TRAVEL)
    game.world.cleared = {0, 1, 2, 3}
    game.player.health = 10
    assert game.fast_travel(3)
    assert game.current_room_id == 3 and game.entry_door == "1"
    assert game.player.rect.colliderect(game.room.doors["1"].rect)
    assert game.player.health == game.player.max_health, "arriving in a cleared room heals"
    assert "Travelled to Tower" in game.messages[-1][0]
    assert not game.fast_travel(4), "the cellar isn't cleared"
    assert not game.fast_travel(3), "already there"


def test_travel_key_opens_the_travel_menu(game):
    game.player.equipment.unlock(FAST_TRAVEL)
    game.world.cleared = {0, 1, 4}
    game.update(DT, PlayerInput(travel=True))
    assert game.state == STATE_PAUSED
    menu = game.pause_menus.top
    assert menu.title == "Fast travel"
    assert [item.label for item in menu.items] == ["Cellar (tier 1)", "Gallery (tier 1)", "Back"]
    game.update(DT, PlayerInput(attack=True))
    assert game.state == STATE_PLAYING and game.current_room_id == 4


def test_travel_key_explains_why_not(game):
    game.update(DT, PlayerInput(travel=True))
    assert game.state == STATE_PLAYING
    assert "needs the Wayfinder's Compass" in game.messages[-1][0]


def test_pause_menu_travel_item(game):
    game.open_pause()
    item = next(i for i in game.pause_menus.top.items if i.action == "travel_menu")
    assert not item.enabled and "Compass" in item.label
    game.close_pause()
    game.player.equipment.unlock(FAST_TRAVEL)
    game.world.cleared = {0, 1}
    game.open_pause()
    while game.pause_menus.top.current.action != "travel_menu":
        game.update(DT, PlayerInput(down=True))
        game.update(DT, PlayerInput())
    game.update(DT, PlayerInput(attack=True))
    assert game.pause_menus.top.title == "Fast travel"
    game.update(DT, PlayerInput())
    game.update(DT, PlayerInput(cancel=True))
    assert game.pause_menus.top.title == "Paused", "Back returns to the pause menu"


def test_compass_is_saved_and_undone_by_death(game):
    from platform_fighter.config import RESPAWN_DELAY
    from platform_fighter.saves import capture

    game.player.equipment.unlock(FAST_TRAVEL)
    assert capture(game)["player"]["equipment"]["unlocks"] == [FAST_TRAVEL]
    game.player.equipment.unlocks.clear()
    game.enter_room(0, None)  # snapshot without the compass
    game.player.equipment.unlock(FAST_TRAVEL)
    game.player.health = 0
    game.update(DT, PlayerInput())
    game.update(RESPAWN_DELAY + 0.1, PlayerInput())
    assert not game.player.equipment.has_unlock(FAST_TRAVEL)


def test_unlock_survives_a_save_round_trip(game):
    from platform_fighter.saves import capture

    game.player.equipment.unlock(FAST_TRAVEL)
    data = capture(game)
    registry = mini_registry()
    fresh = Game(world=World.from_text(CORRIDOR, registry.symbols), registry=registry, rng=random.Random(0),
                 player=make_player())
    fresh.load_save(data)
    assert fresh.player.equipment.has_unlock(FAST_TRAVEL)


# ---------------------------------------------------------------------------
# The recipe
# ---------------------------------------------------------------------------
def test_unlock_grant(tmp_path):
    import copy

    from platform_fighter.crafting import OWNED, craft, recipe_status
    from tests.helpers import TEST_CRAFTING, crafting_catalog

    data = copy.deepcopy(TEST_CRAFTING)
    data["recipes"]["compass"] = {"cost": {"scrap": 2}, "gives": [{"type": "unlock", "id": "fast_travel"}]}
    catalog = crafting_catalog(data)
    assert catalog.recipes["compass"].name == "Fast travel"
    player = make_player()
    player.inventory.add("scrap", 5)
    assert craft(catalog.recipes["compass"], player)
    assert player.equipment.has_unlock("fast_travel")
    assert recipe_status(catalog.recipes["compass"], player) == OWNED
    data["recipes"]["compass"]["gives"] = [{"type": "unlock", "id": "teleport"}]
    from platform_fighter.crafting import CraftingConfigError

    with pytest.raises(CraftingConfigError, match="unknown unlock 'teleport'"):
        crafting_catalog(data)


def test_shipped_compass_recipe():
    from platform_fighter.crafting import default_crafting

    recipe = default_crafting().recipes["wayfinders_compass"]
    assert recipe.level == 1, "craftable at the workbench"
    assert recipe.gives == ({"type": "unlock", "id": "fast_travel"},)
