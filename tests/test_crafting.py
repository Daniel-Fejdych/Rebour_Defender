"""Tests for crafting stations, recipes and grants."""

from __future__ import annotations

import copy
import json

import pytest

from platform_fighter.config import DEFAULT_CRAFTING_PATH
from platform_fighter.crafting import (
    GRANTS,
    MISSING,
    OWNED,
    READY,
    CraftingConfigError,
    craft,
    default_crafting,
    load_crafting,
    parse_crafting,
    recipe_status,
)
from platform_fighter.items import parse_items
from tests.helpers import TEST_CRAFTING, TEST_ITEMS, TEST_STATS, crafting_catalog, make_player


@pytest.fixture
def catalog():
    return crafting_catalog()


@pytest.fixture
def player():
    return make_player(equipment={"weapons": ["blade"], "accessories": []})


# ---------------------------------------------------------------------------
# Stations and recipe lists
# ---------------------------------------------------------------------------
def test_stations(catalog):
    assert catalog.stations["bench"].name == "Bench" and catalog.stations["bench"].level == 1
    assert catalog.stations["forge"].name == "Big Forge"


def test_better_stations_craft_everything_lower_ones_do(catalog):
    bench = [r.id for r in catalog.recipes_at("bench")]
    forge = [r.id for r in catalog.recipes_at("forge")]
    assert bench == ["wand", "wings", "ingot"]
    assert forge == bench + ["vigor"]


def test_recipe_names_and_uniqueness(catalog):
    assert catalog.recipes["wand"].name == "Wand"  # from the weapon
    assert catalog.recipes["ingot"].name == "Ingot"
    assert catalog.recipes["wand"].unique and not catalog.recipes["ingot"].unique
    assert catalog.recipes["vigor"].summary == "+25 max health"


# ---------------------------------------------------------------------------
# Crafting
# ---------------------------------------------------------------------------
def test_crafting_a_weapon_uses_up_resources(catalog, player):
    recipe = catalog.recipes["wand"]
    assert recipe_status(recipe, player) == MISSING
    player.inventory.add("scrap", 7)
    assert recipe_status(recipe, player) == READY
    assert craft(recipe, player)
    assert player.inventory.as_dict() == {"scrap": 2}
    assert "wand" in player.equipment.weapons
    assert player.weapon.id == "blade", "new weapons aren't forced on you"
    assert recipe_status(recipe, player) == OWNED
    assert not craft(recipe, player)
    assert player.inventory.as_dict() == {"scrap": 2}, "refused crafts cost nothing"


def test_crafting_without_resources_changes_nothing(catalog, player):
    player.inventory.add("scrap", 3)
    assert not craft(catalog.recipes["wings"], player)  # needs a gem too
    assert player.inventory.as_dict() == {"scrap": 3}
    assert player.equipment.owned_accessories == []


def test_crafting_an_accessory_equips_it(catalog, player):
    player.inventory.add_all({"scrap": 3, "gem": 1})
    assert craft(catalog.recipes["wings"], player)
    assert player.equipment.accessories == ["wings"]
    assert player.stats.int("air_jumps") == 1, "double jump"


def test_crafted_accessory_kept_when_slots_are_full(catalog, player):
    player.equipment.accessory_slots = 1
    player.equipment.equip_accessory("leech")
    player.inventory.add_all({"scrap": 3, "gem": 1})
    assert craft(catalog.recipes["wings"], player)
    assert player.equipment.owned_accessories == ["leech", "wings"]
    assert player.equipment.accessories == ["leech"]
    assert recipe_status(catalog.recipes["wings"], player) == OWNED


def test_resource_recipes_are_repeatable(catalog, player):
    player.inventory.add("scrap", 5)
    recipe = catalog.recipes["ingot"]
    assert craft(recipe, player) and craft(recipe, player)
    assert not craft(recipe, player)
    assert player.inventory.as_dict() == {"iron": 2, "scrap": 1}


def test_stat_upgrades_are_permanent_and_unique(catalog, player):
    player.inventory.add("gem", 4)
    recipe = catalog.recipes["vigor"]
    assert craft(recipe, player)
    assert player.max_health == 125
    assert recipe_status(recipe, player) == OWNED
    assert not craft(recipe, player)
    player.equipment.equip_weapon(None)
    assert player.max_health == 125, "survives equipment changes"


def test_upgrades_and_owned_accessories_are_part_of_snapshots(catalog, player):
    state = player.snapshot()
    player.inventory.add_all({"gem": 3, "scrap": 3})
    craft(catalog.recipes["vigor"], player)
    craft(catalog.recipes["wings"], player)
    player.restore(state)
    assert player.max_health == 100
    assert player.equipment.owned_accessories == [] and player.inventory.total == 0


def test_custom_grant_type(monkeypatch, catalog, player):
    from platform_fighter.crafting import Grant

    given = []
    monkeypatch.setitem(GRANTS, "title", Grant(
        apply=lambda p, params, rid: given.append(params["text"]),
        owned=None,
        validate=lambda params, cat, stats=None: [] if "text" in params else ["needs text"],
        describe=lambda params, cat: params["text"],
    ))
    data = copy.deepcopy(TEST_CRAFTING)
    data["recipes"]["title"] = {"cost": {"scrap": 1}, "gives": [{"type": "title", "text": "Hero"}]}
    custom = crafting_catalog(data)
    player.inventory.add("scrap", 1)
    assert craft(custom.recipes["title"], player) and given == ["Hero"]


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def problems(data) -> list[str]:
    with pytest.raises(CraftingConfigError) as info:
        parse_crafting(data, parse_items(copy.deepcopy(TEST_ITEMS)), TEST_STATS)
    return info.value.problems


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda d: d["recipes"]["wand"].update(cost={}), "'cost'"),
        (lambda d: d["recipes"]["wand"].update(cost={"scrap": 0}), "'cost'"),
        (lambda d: d["recipes"]["wand"].update(gives=[]), "'gives'"),
        (lambda d: d["recipes"]["wand"].update(gives=[{"type": "pet"}]), "'type' must be one of"),
        (lambda d: d["recipes"]["wand"].update(gives=[{"type": "weapon", "id": "laser"}]), "unknown weapon 'laser'"),
        (lambda d: d["recipes"]["wand"].update(gives=[{"type": "accessory", "id": "crown"}]), "unknown accessory 'crown'"),
        (lambda d: d["recipes"]["wand"].update(gives=[{"type": "resource"}]), "'resource'"),
        (lambda d: d["recipes"]["wand"].update(gives=[{"type": "resource", "resource": "x", "amount": 0}]), "'amount'"),
        (lambda d: d["recipes"]["wand"].update(gives=[{"type": "stat", "stat": "luck", "add": 1}]), "Unknown stat"),
        (lambda d: d["recipes"]["wand"].update(level=0), "'level'"),
        (lambda d: d["recipes"]["wand"].update(level=9), "no station is that good"),
        (lambda d: d["recipes"]["wand"].update(price=3), "unknown field"),
        (lambda d: d["recipes"].update(bad=[]), "must be an object"),
        (lambda d: d["stations"]["bench"].update(level="high"), "'level'"),
        (lambda d: d["stations"]["bench"].update(color=[1]), "'color'"),
        (lambda d: d["stations"]["bench"].update(size=2), "unknown field"),
        (lambda d: d["stations"].update(bad=3), "must be an object"),
    ],
)
def test_validation(change, message):
    data = copy.deepcopy(TEST_CRAFTING)
    change(data)
    found = problems(data)
    assert any(message in p for p in found), found


@pytest.mark.parametrize(
    "data, message",
    [([], "top level"), ({"stations": {}}, "'stations'"), ({"stations": {"a": {}}, "recipes": []}, "'recipes'"),
     ({"stations": {"a": {}}, "shops": {}}, "unknown top-level")],
)
def test_structural_errors(data, message):
    assert any(message in p for p in problems(data))


def test_load_from_file(tmp_path):
    path = tmp_path / "crafting.json"
    path.write_text(json.dumps(TEST_CRAFTING), encoding="utf-8")
    catalog = load_crafting(path, parse_items(copy.deepcopy(TEST_ITEMS)), TEST_STATS)
    assert "forge" in catalog.stations


# ---------------------------------------------------------------------------
# The shipped crafting.json
# ---------------------------------------------------------------------------
def test_shipped_crafting_stations_build_on_each_other():
    catalog = default_crafting()
    assert set(catalog.stations) == {"workbench", "forge", "altar"}
    basic = {r.id for r in catalog.recipes_at("workbench")}
    forge = {r.id for r in catalog.recipes_at("forge")}
    altar = {r.id for r in catalog.recipes_at("altar")}
    assert basic < forge < altar
    assert {"steel_sword", "steel_bar", "enchanted_core"} <= forge - basic
    assert altar - forge == {f"ascended_{w}" for w in ("sword", "spear", "mace", "staff", "axe")}


def test_shipped_crafting_chains_use_intermediate_materials():
    """Longer chains: base resources -> materials -> better materials -> gear."""
    catalog = default_crafting()
    materials = {g["resource"] for r in catalog.recipes.values() for g in r.gives
                 if g["type"] == "resource" and g["resource"] not in ("iron",)}
    assert {"iron_ingot", "reinforced_haft", "arcane_dust", "steel_bar", "enchanted_core"} <= materials
    # Materials made from other materials (chain depth >= 3 to an ascended weapon).
    assert "iron_ingot" in catalog.recipes["steel_bar"].cost
    assert "arcane_dust" in catalog.recipes["enchanted_core"].cost
    assert {"steel_bar", "enchanted_core"} <= set(catalog.recipes["ascended_spear"].cost)
    for recipe in catalog.recipes.values():
        if any(g["type"] == "weapon" for g in recipe.gives):
            assert set(recipe.cost) & materials, f"{recipe.id} should need crafted materials"


def test_shipped_forge_has_very_expensive_extras():
    catalog = default_crafting()
    extras = [r for r in catalog.recipes_at("forge") if r.level == 2 and r.unique
              and not any(g["type"] == "weapon" for g in r.gives)]
    assert len(extras) >= 3
    base = {"scrap", "iron", "crystal", "essence", "crown_shard"}
    weight = {"scrap": 1, "iron": 4, "crystal": 6, "essence": 4}

    def value(recipe):
        return sum(weight[k] * v for k, v in catalog.base_cost(recipe.cost, base).items())

    priciest_weapon = max(value(catalog.recipes[w]) for w in ("spear", "mace", "staff", "axe"))
    for recipe in extras:
        assert value(recipe) > priciest_weapon, recipe.id


def test_ascension_needs_the_base_weapon_and_a_crown_shard():
    catalog = default_crafting()
    for weapon in ("sword", "spear", "mace", "staff", "axe"):
        recipe = catalog.recipes[f"ascended_{weapon}"]
        assert recipe.requires == ({"type": "weapon", "id": weapon},)
        assert recipe.cost.get("crown_shard") == 1


def test_shipped_recipes_cover_the_existing_weapons_and_a_double_jump():
    from platform_fighter.player_config import default_content

    catalog = default_crafting()
    config, items = default_content()
    craftable_weapons = {g["id"] for r in catalog.recipes.values() for g in r.gives if g["type"] == "weapon"}
    assert {"spear", "mace", "staff", "axe"} <= craftable_weapons
    assert "kill_rod" not in craftable_weapons
    accessory_recipes = [g["id"] for r in catalog.recipes.values() for g in r.gives if g["type"] == "accessory"]
    assert "feather_charm" in accessory_recipes
    assert catalog.recipes["feather_charm"].level == 1, "the double jump is a workbench item"
    assert any(m.stat == "air_jumps" and m.add >= 1 for m in items.accessory("feather_charm").modifiers)


def test_shipped_forge_weapon_is_stronger():
    from platform_fighter.player_config import default_content

    _, items = default_content()
    sword, steel = items.weapon("sword"), items.weapon("steel_sword")
    assert set(steel.moves) == set(sword.moves)
    assert all(steel.moves[m].damage > sword.moves[m].damage for m in sword.moves)


def test_crafting_file_path():
    assert DEFAULT_CRAFTING_PATH.name == "crafting.json" and DEFAULT_CRAFTING_PATH.exists()


def test_multiplier_stat_upgrade_description():
    data = copy.deepcopy(TEST_CRAFTING)
    data["recipes"]["swift"] = {"level": 1, "cost": {"scrap": 1},
                                "gives": [{"type": "stat", "stat": "move_speed", "mul": 1.1}]}
    assert crafting_catalog(data).recipes["swift"].summary == "x1.1 move speed"


def test_give_unknown_accessory_is_an_error(player):
    with pytest.raises(ValueError, match="Unknown accessory"):
        player.equipment.give_accessory("crown")


def test_base_cost_expands_materials(catalog):
    data = copy.deepcopy(TEST_CRAFTING)
    data["recipes"]["bar"] = {"level": 1, "cost": {"iron": 2, "scrap": 1},
                              "gives": [{"type": "resource", "resource": "bar", "amount": 2}]}
    data["recipes"]["blade2"] = {"level": 1, "cost": {"bar": 3, "gem": 1}, "gives": [{"type": "weapon", "id": "wand"}]}
    custom = crafting_catalog(data)
    # 3 bars = 2 batches (2 per batch) = 4 iron + 2 scrap
    assert custom.base_cost({"bar": 3, "gem": 1}, base={"iron"}) == {"iron": 4, "scrap": 2, "gem": 1}
    # Without declaring iron as base, it's expanded through 'ingot' (2 scrap each).
    assert custom.base_cost({"bar": 3}) == {"scrap": 10}
    assert custom.base_cost({"iron": 1}, base={"iron"}) == {"iron": 1}
    assert "iron" in custom.producers()  # 'ingot' gives iron...
    assert "iron" not in custom.producers(base={"iron"})  # ...unless iron is a base resource


# ---------------------------------------------------------------------------
# Required items
# ---------------------------------------------------------------------------
def test_requires_locks_a_recipe_until_owned(player):
    data = copy.deepcopy(TEST_CRAFTING)
    data["recipes"]["super_wand"] = {"cost": {"scrap": 1}, "requires": [{"type": "weapon", "id": "wand"}],
                                     "gives": [{"type": "accessory", "id": "leech"}]}
    catalog = crafting_catalog(data)
    recipe = catalog.recipes["super_wand"]
    assert recipe.requires_text == "Wand"
    player.inventory.add("scrap", 10)
    from platform_fighter.crafting import LOCKED

    assert recipe_status(recipe, player) == LOCKED
    assert not craft(recipe, player)
    player.equipment.give_weapon("wand")
    assert craft(recipe, player), "requirements are not used up"
    assert "wand" in player.equipment.weapons


@pytest.mark.parametrize(
    "requires, message",
    [
        ({"type": "weapon"}, "must be a list"),
        ([{"type": "resource", "resource": "x"}], "'type' must be one of"),
        ([{"type": "weapon", "id": "laser"}], "unknown weapon"),
    ],
)
def test_requires_validation(requires, message):
    data = copy.deepcopy(TEST_CRAFTING)
    data["recipes"]["wand"]["requires"] = requires
    assert any(message in p for p in problems(data))


def test_locked_recipes_are_explained_in_the_game():
    import random

    from platform_fighter.game import Game
    from platform_fighter.player import PlayerInput
    from platform_fighter.world import World
    from tests.helpers import OBJECT_ROOMS, mini_registry

    data = copy.deepcopy(TEST_CRAFTING)
    data["recipes"] = {"super": {"cost": {"scrap": 1}, "requires": [{"type": "weapon", "id": "wand"}],
                                 "gives": [{"type": "accessory", "id": "leech"}]}}
    registry = mini_registry()
    game = Game(world=World.from_text(OBJECT_ROOMS, registry.symbols), registry=registry, rng=random.Random(0),
                player=make_player(equipment={"weapons": ["blade"], "accessories": []}),
                crafting=crafting_catalog(data))
    game.inventory.add("scrap", 5)
    game.open_crafting("bench")
    game.draw()
    game.update(1 / 60, PlayerInput(attack=True))
    assert "Requires Wand" in game.messages[-1][0]


# ---------------------------------------------------------------------------
# The crafting menu scrolls long lists
# ---------------------------------------------------------------------------
def test_menu_scrolls_to_keep_the_selection_visible():
    from platform_fighter.crafting_ui import CraftingMenu

    catalog = default_crafting()
    menu = CraftingMenu(catalog, "altar")
    assert len(menu.recipes) > menu.VISIBLE_ROWS
    assert menu.first_visible == 0
    menu.selected = len(menu.recipes) - 1
    assert menu.first_visible == len(menu.recipes) - menu.VISIBLE_ROWS
    menu.selected = 12
    assert menu.first_visible <= 12 < menu.first_visible + menu.VISIBLE_ROWS
    short = CraftingMenu(catalog, "workbench")
    short.selected = len(short.recipes) - 1
    assert short.first_visible == 0


def test_scrolled_menu_draws(player):
    import pygame

    from platform_fighter.crafting_ui import CraftingMenu

    menu = CraftingMenu(default_crafting(), "altar")
    menu.selected = 12  # rows above and below are hidden
    screen = pygame.Surface((800, 600))
    font = pygame.font.Font(None, 20)
    menu.draw(screen, player, lambda f, t, c: f.render(t, True, c), (font, font))
