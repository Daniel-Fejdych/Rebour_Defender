"""Tests for interactable objects: chests and crafting stations."""

from __future__ import annotations

import pytest

from platform_fighter.config import RESPAWN_DELAY, STATE_CRAFTING, STATE_PLAYING
from platform_fighter.levels import LevelError, ObjectDecl, parse_world
from platform_fighter.objects import OBJECT_KINDS, Chest, CraftingStation, Interactable, create_object, object_kind, validate_objects
from platform_fighter.player import PlayerInput
from tests.helpers import DT, OBJECT_ROOMS, crafting_catalog, object_game

IDLE, USE = PlayerInput(), PlayerInput(interact=True)


def stand_on(game, letter):
    obj = game.room.objects[letter]
    game.player.teleport(obj.rect.x + 2, obj.rect.y + 4)
    game.update(DT, IDLE)
    return obj


# ---------------------------------------------------------------------------
# Level file
# ---------------------------------------------------------------------------
def test_objects_are_parsed():
    rooms = parse_world(OBJECT_ROOMS)
    assert rooms[0].objects["c"] == ObjectDecl("chest", {"scrap": "4", "gem": "1"}, 4)
    assert rooms[0].placed_objects == {"w", "c"}
    assert rooms[0].enemy_symbols == [], "object letters are not enemies"


@pytest.mark.parametrize(
    "text, message",
    [
        ("room 0\nobject c\nPc\n##\n", "expected 'object"),
        ("room 0\nobject C chest a=1\nP.\n##\n", "one lowercase letter"),
        ("room 0\nobject c che$t a=1\nPc\n##\n", "invalid object kind"),
        ("room 0\nobject c chest a=1\nobject c chest a=1\nPc\n##\n", "declared twice"),
        ("room 0\nobject c chest scrap\nPc\n##\n", "key=value"),
        ("room 0\nPc\n##\n", "has no 'object' line"),
        ("room 0\nobject c chest a=1\nP.\n##\n", "not placed"),
        ("room 0\nobject c chest a=1\nPc\n#.\n", "must stand on"),
        ("room 0\nobject c chest a=1\nPcc\n###\n", "more than once"),
    ],
)
def test_object_syntax_errors(text, message):
    with pytest.raises(LevelError, match=message):
        parse_world(text)


@pytest.mark.parametrize(
    "decl, message",
    [
        ("object c vault a=1", "unknown object kind 'vault'"),
        ("object c chest", "needs contents"),
        ("object c chest scrap=lots", "whole number > 0"),
        ("object c chest scrap=0", "whole number > 0"),
        ("object c crafting_station", "needs 'station=<id>'"),
        ("object c crafting_station station=anvil", "unknown crafting station 'anvil'"),
        ("object c crafting_station station=bench color=red", "unknown crafting_station parameter"),
    ],
)
def test_object_validation(decl, message):
    rooms = parse_world(f"room 0\n{decl}\nPc\n##\n")
    problems = validate_objects(rooms, crafting_catalog())
    assert any(message in p for p in problems), problems


def test_game_refuses_invalid_objects():
    with pytest.raises(LevelError, match="unknown crafting station"):
        object_game_with(OBJECT_ROOMS.replace("station=bench", "station=anvil"))


def object_game_with(text):
    import random

    from platform_fighter.game import Game
    from platform_fighter.world import World
    from tests.helpers import make_player, mini_registry

    registry = mini_registry()
    return Game(world=World.from_text(text, registry.symbols), registry=registry, rng=random.Random(0),
                player=make_player(), crafting=crafting_catalog())


def test_custom_object_kind(monkeypatch):
    monkeypatch.setattr("platform_fighter.objects.OBJECT_KINDS", dict(OBJECT_KINDS))
    from platform_fighter import objects

    @object_kind("lever", lambda params, crafting: [])
    class Lever(Interactable):
        def prompt(self, game):
            return "[E] Pull"

    assert objects.OBJECT_KINDS["lever"].cls is Lever and Lever.kind == "lever"
    obj = objects.create_object(0, "l", ObjectDecl("lever"), 32, 64)
    assert isinstance(obj, Lever) and obj.key == (0, "l") and obj.rect.topleft == (32, 64)
    assert obj.prompt(None) == "[E] Pull"


def test_base_interactable_is_inert():
    obj = Interactable(0, "x", ObjectDecl("thing"), 0, 0)
    assert obj.prompt(None) is None
    obj.interact(None)
    obj.refresh(None)


# ---------------------------------------------------------------------------
# Chests
# ---------------------------------------------------------------------------
def test_chest_gives_its_fixed_contents_once():
    game = object_game()
    chest = stand_on(game, "c")
    assert isinstance(chest, Chest) and chest.contents == {"scrap": 4, "gem": 1}
    assert game.interaction_target() is chest
    assert chest.prompt(game) == "[E] Open chest"
    game.update(DT, USE)
    assert game.inventory.as_dict() == {"gem": 1, "scrap": 4}
    assert chest.opened and chest.prompt(game) is None
    game.update(DT, IDLE)
    game.update(DT, USE)
    assert game.inventory.as_dict() == {"gem": 1, "scrap": 4}, "empty now"


def test_opened_chests_stay_open_when_coming_back():
    game = object_game()
    stand_on(game, "c")
    game.update(DT, USE)
    game.use_door(game.room.doors["1"])
    game.use_door(game.room.doors["1"])
    assert game.room.objects["c"].opened
    stand_on(game, "c")
    game.update(DT, USE)
    assert game.inventory.count("scrap") == 4


def test_chest_contents_are_never_random():
    totals = set()
    for _ in range(5):
        game = object_game()
        stand_on(game, "c")
        game.update(DT, USE)
        totals.add(tuple(sorted(game.inventory.as_dict().items())))
    assert len(totals) == 1


def test_dying_after_opening_a_chest_closes_it_again():
    game = object_game()
    game.use_door(game.room.doors["1"])
    game.use_door(game.room.doors["1"])  # entry snapshot: chest unopened
    stand_on(game, "c")
    game.update(DT, USE)
    game.player.health = 0
    game.update(DT, IDLE)
    game.update(RESPAWN_DELAY + 0.1, IDLE)
    assert not game.room.objects["c"].opened
    assert game.inventory.total == 0


# ---------------------------------------------------------------------------
# Stations and the crafting menu
# ---------------------------------------------------------------------------
def test_station_opens_the_menu_and_pauses_the_game():
    game = object_game()
    station = stand_on(game, "w")
    assert isinstance(station, CraftingStation)
    assert station.prompt(game) == "[E] Craft at the Bench"
    game.update(DT, USE)
    assert game.state == STATE_CRAFTING
    assert [r.id for r in game.menu.recipes] == ["wand", "wings", "ingot"]
    t = game.elapsed_time
    game.update(DT, IDLE)
    assert game.elapsed_time == t, "world paused"


def test_menu_crafts_and_closes():
    game = object_game()
    game.inventory.add_all({"scrap": 10, "gem": 1})
    stand_on(game, "w")
    game.update(DT, USE)
    game.update(DT, IDLE)
    game.update(DT, PlayerInput(down=True))  # -> wings
    game.update(DT, IDLE)
    game.update(DT, PlayerInput(attack=True))
    assert game.player.equipment.accessories == ["wings"]
    assert game.inventory.as_dict() == {"scrap": 7}
    assert "Crafted" in game.messages[-1][0]
    game.update(DT, IDLE)
    game.update(DT, PlayerInput(attack=True))
    assert "already have" in game.messages[-1][0]
    game.update(DT, IDLE)
    game.update(DT, PlayerInput(up=True))
    game.update(DT, IDLE)
    game.update(DT, PlayerInput(up=True))  # wraps around to the last recipe
    assert game.menu.current.id == "ingot"
    game.update(DT, IDLE)
    game.update(DT, PlayerInput(cancel=True))
    assert game.state == STATE_PLAYING and game.menu is None


def test_menu_refuses_when_poor_and_closes_with_e():
    game = object_game()
    stand_on(game, "w")
    game.update(DT, USE)
    game.update(DT, IDLE)
    game.update(DT, PlayerInput(attack=True))
    assert "Not enough" in game.messages[-1][0]
    game.update(DT, IDLE)
    game.update(DT, USE)
    assert game.state == STATE_PLAYING


def test_closing_the_menu_does_not_attack_or_reopen():
    game = object_game()
    stand_on(game, "w")
    game.update(DT, USE)
    game.update(DT, IDLE)
    game.update(DT, USE)  # close
    game.update(DT, USE)  # still holding E: doesn't reopen
    assert game.state == STATE_PLAYING
    assert not game.player.combat.busy


def test_forge_offers_one_more_recipe():
    game = object_game()
    game.use_door(game.room.doors["1"])
    stand_on(game, "f")
    game.update(DT, USE)
    assert [r.id for r in game.menu.recipes] == ["wand", "wings", "ingot", "vigor"]


def test_menu_draws():
    game = object_game()
    game.inventory.add("scrap", 3)
    stand_on(game, "w")
    game.draw()
    game.update(DT, USE)
    game.draw()
    assert game.screen.get_at((400, 300))[:3] != (30, 30, 30)


def test_stations_and_chests_are_drawn_highlighted():
    game = object_game()
    stand_on(game, "c")
    game.draw()
    rect = game.camera.to_screen(game.room.objects["c"].rect)
    assert game.screen.get_at(rect.topleft)[:3] != (30, 30, 30)


def test_create_object_uses_the_registry():
    obj = create_object(3, "c", ObjectDecl("chest", {"gold": "2"}), 0, 0)
    assert isinstance(obj, Chest) and obj.key == (3, "c") and obj.contents == {"gold": 2}


def test_menu_shows_the_selected_recipes_description():
    game = object_game()
    stand_on(game, "w")
    game.update(DT, USE)
    game.update(DT, IDLE)
    game.update(DT, PlayerInput(down=True))  # wings has a description
    assert game.menu.current.description
    game.draw()
    station = game.room.objects["w"]
    station.refresh(game)  # already drawn: no-op
