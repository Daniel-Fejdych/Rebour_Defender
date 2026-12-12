"""Design requirements for the shipped world (levels.txt + enemies.json).

These encode the brief: 20-30 rooms linked by two-way doors, a boss room,
doors to better rooms guarded (more strongly the better the room), and
rewards that grow with the room tier.
"""

from __future__ import annotations

from collections import defaultdict

import pytest

from platform_fighter.enemy_config import load_enemy_registry
from platform_fighter.levels import DOOR_SYMBOLS
from platform_fighter.world import World

GUARD_RADIUS = 3  # tiles (Chebyshev distance) around a door


@pytest.fixture(scope="module")
def registry():
    return load_enemy_registry()


@pytest.fixture(scope="module")
def world(registry):
    return World.load(enemy_symbols=registry.symbols)


def guard_strength(room, door, registry) -> int:
    """Total health of enemies within GUARD_RADIUS tiles of ``door``."""
    cells = {ch: (x, y) for y, row in enumerate(room.rows) for x, ch in enumerate(row) if ch in DOOR_SYMBOLS}
    dx, dy = cells[door]
    return sum(
        registry.for_symbol(ch).health
        for y, row in enumerate(room.rows)
        for x, ch in enumerate(row)
        if ch in registry.symbols and max(abs(x - dx), abs(y - dy)) <= GUARD_RADIUS
    )


def test_room_count(world):
    assert 20 <= len(world.rooms) <= 30


def test_every_door_is_two_way(world):
    for room in world.rooms.values():
        assert room.doors == set(room.links), room.name
        for door, link in room.links.items():
            back = world.rooms[link.room].links[link.door]
            assert (back.room, back.door) == (room.id, door)


def test_rooms_have_multiple_doors_mostly(world):
    multi = [room for room in world.rooms.values() if len(room.doors) >= 2]
    assert len(multi) >= len(world.rooms) * 0.75


def test_unique_room_names(world):
    names = [room.name for room in world.rooms.values()]
    assert len(names) == len(set(names))


def test_tiers_span_a_progression(world):
    assert {room.tier for room in world.rooms.values()} == {1, 2, 3, 4, 5, 6}
    assert world.rooms[world.start_room].tier == 1


def _boss_rooms(world, registry):
    boss_symbols = {spec.symbol for spec in registry if spec.boss}
    return [room for room in world.rooms.values() if boss_symbols & set(room.enemy_symbols)]


def test_two_bosses_the_stronger_one_at_the_top_tier(world, registry):
    rooms = _boss_rooms(world, registry)
    assert len(rooms) == 2
    strongest = max(rooms, key=lambda r: max(registry.for_symbol(s).health for s in r.enemy_symbols))
    assert strongest.tier == max(room.tier for room in world.rooms.values())
    assert registry.for_symbol("K").name == "The Hollow Emperor"


def test_the_stronger_boss_is_only_reachable_after_the_first(world, registry):
    from collections import deque

    king = next(r for r in _boss_rooms(world, registry) if "B" in r.enemy_symbols)
    emperor = next(r for r in _boss_rooms(world, registry) if "K" in r.enemy_symbols)
    seen, queue = {world.start_room}, deque([world.start_room])
    while queue:
        for link in world.rooms[queue.popleft()].links.values():
            if link.room not in seen and link.room != king.id:
                seen.add(link.room)
                queue.append(link.room)
    assert emperor.id not in seen, "must go through the Hollow King first"


def test_start_room_is_gentle(world, registry):
    start = world.rooms[world.start_room]
    assert len(start.enemy_symbols) <= 1


def test_every_door_to_a_better_room_is_guarded(world, registry):
    for room in world.rooms.values():
        for door, link in room.links.items():
            if world.rooms[link.room].tier > room.tier:
                assert guard_strength(room, door, registry) > 0, f"{room.name} door {door}"


def test_within_a_room_better_doors_are_better_guarded(world, registry):
    for room in world.rooms.values():
        doors = [(world.rooms[link.room].tier - room.tier, guard_strength(room, d, registry), d)
                 for d, link in room.links.items()]
        upward = [d for d in doors if d[0] > 0]
        others = [d for d in doors if d[0] <= 0]
        for jump, strength, door in upward:
            for _, other_strength, other in others:
                assert strength > other_strength, f"{room.name}: door {door} vs door {other}"
            for bigger_jump, bigger_strength, bigger in upward:
                if bigger_jump > jump:
                    assert bigger_strength > strength, f"{room.name}: door {bigger} vs door {door}"


def test_guards_get_stronger_toward_higher_tiers(world, registry):
    by_target_tier = defaultdict(list)
    for room in world.rooms.values():
        for door, link in room.links.items():
            target = world.rooms[link.room]
            if target.tier == room.tier + 1:
                by_target_tier[target.tier].append(guard_strength(room, door, registry))
    averages = [sum(v) / len(v) for _, v in sorted(by_target_tier.items())]
    assert averages == sorted(averages) and len(set(averages)) == len(averages), averages


def test_boss_doors_are_guarded(world, registry):
    """Every way into a boss room that doesn't itself lead through that boss
    is heavily guarded (the Sanctum behind the King is reached *through*
    the King, so its door back needs no guard)."""
    from collections import deque

    for boss_room in _boss_rooms(world, registry):
        seen, queue = {world.start_room}, deque([world.start_room])
        while queue:
            for link in world.rooms[queue.popleft()].links.values():
                if link.room not in seen and link.room != boss_room.id:
                    seen.add(link.room)
                    queue.append(link.room)
        for link in boss_room.links.values():
            if link.room in seen:
                assert guard_strength(world.rooms[link.room], link.door, registry) >= 400, boss_room.name


def test_clear_rewards_grow_with_tier(world):
    by_tier = defaultdict(list)
    for room in world.rooms.values():
        reward = world.clear_reward(room.id)
        if reward:
            by_tier[room.tier].append(sum(reward.values()))
    minimums = [min(v) for _, v in sorted(by_tier.items())]
    assert minimums == sorted(minimums)


def test_every_room_but_the_start_has_enemies(world):
    for room in world.rooms.values():
        if room.id != world.start_room:
            assert room.enemy_symbols, room.name


def test_every_shipped_door_works_in_game_both_ways():
    """Drive the real Game through every door of the shipped world."""
    import random

    from platform_fighter.game import Game
    from platform_fighter.player import PlayerInput

    game = Game(rng=random.Random(0))
    idle, use = PlayerInput(), PlayerInput(interact=True)
    for room in game.world.rooms.values():
        for door, link in room.links.items():
            game.enter_room(room.id, None)
            game.player.teleport(*game.room.spawn_point(game.player.rect.size, door))
            game.update(1 / 60, idle)
            game.update(1 / 60, use)
            assert (game.current_room_id, game.entry_door) == (link.room, link.door), f"{room.name} door {door}"
            assert game.door_under_player() is game.room.doors[link.door]
            game.update(1 / 60, idle)
            game.update(1 / 60, use)
            assert (game.current_room_id, game.entry_door) == (room.id, door), "and back"


# ---------------------------------------------------------------------------
# Crafting stations and chests
# ---------------------------------------------------------------------------
def _objects(world, kind):
    return [(room, letter, decl) for room in world.rooms.values()
            for letter, decl in room.objects.items() if decl.kind == kind]


def test_basic_station_in_the_start_room_and_a_better_one_later(world, registry):
    stations = _objects(world, "crafting_station")
    by_station = {decl.params["station"]: room for room, _, decl in stations}
    assert set(by_station) == {"workbench", "forge", "altar"}
    assert by_station["workbench"].id == world.start_room
    assert by_station["forge"].tier >= 3, "found later in the game"
    king = next(r for r in _boss_rooms(world, registry) if "B" in r.enemy_symbols)
    assert any(link.room == by_station["altar"].id for link in king.links.values()), "right after the boss"


def test_chests_have_fixed_contents_of_known_resources(world):
    from platform_fighter.crafting import default_crafting
    from platform_fighter.objects import validate_objects

    chests = _objects(world, "chest")
    assert len(chests) >= 6
    assert validate_objects(world.rooms, default_crafting()) == []
    known = {"scrap", "iron", "essence", "crystal"}
    for room, letter, decl in chests:
        assert set(decl.params) <= known, (room.name, decl.params)
        assert all(v.isdecimal() for v in decl.params.values())


def test_chests_are_richer_in_higher_tiers(world):
    """Every tier's ordinary (poorest) chest beats the lower tiers' ones; a
    special treasure room may of course be richer than anything above it."""
    value = {"scrap": 1, "iron": 4, "essence": 4, "crystal": 6}
    by_tier = defaultdict(list)
    for room, _, decl in _objects(world, "chest"):
        by_tier[room.tier].append(sum(value[k] * int(v) for k, v in decl.params.items()))
    poorest = [min(v) for _, v in sorted(by_tier.items())]
    assert poorest == sorted(poorest) and len(set(poorest)) == len(poorest)


def test_the_double_jump_only_needs_workbench_materials():
    """The Feather Charm is made entirely from workbench materials, so it's
    available early."""
    from platform_fighter.crafting import default_crafting

    catalog = default_crafting()
    workbench = {g["resource"] for r in catalog.recipes_at("workbench") for g in r.gives if g["type"] == "resource"}
    base = {"scrap", "iron", "essence", "crystal"}
    assert set(catalog.recipes["feather_charm"].cost) <= workbench | base
    assert catalog.recipes["feather_charm"].level == 1


# ---------------------------------------------------------------------------
# Economy: winning must be possible, and only thanks to the Hollow Emperor
# ---------------------------------------------------------------------------
BASE_RESOURCES = {"scrap", "iron", "crystal", "essence", "crown_shard"}


def guaranteed_income(world, registry, skip_symbols=()) -> dict[str, int]:
    """Resources a full run is sure to give: guaranteed enemy drops (minimum
    amounts), room clear rewards and chests."""
    income = defaultdict(int)
    for room in world.rooms.values():
        symbols = [s for s in room.enemy_symbols if s not in skip_symbols]
        for symbol in symbols:
            for drop in registry.for_symbol(symbol).drops:
                if drop.chance >= 1:
                    income[drop.resource] += drop.minimum
        if symbols:
            for k, v in world.clear_reward(room.id).items():
                income[k] += v
        for decl in room.objects.values():
            if decl.kind == "chest":
                for k, v in decl.params.items():
                    income[k] += int(v)
    return dict(income)


def pay(catalog, recipe_ids, income) -> dict[str, int]:
    """Pay for the recipes from ``income``, crafting missing materials from
    their own recipes. Returns what's left (negative = short)."""
    wallet = defaultdict(int, income)
    producers = catalog.producers(base=BASE_RESOURCES)

    def spend(resource, amount, depth=0):
        have = max(0, min(wallet[resource], amount))
        wallet[resource] -= have
        missing = amount - have
        if missing and resource in producers and depth < 10:
            recipe = producers[resource]
            made = next(g.get("amount", 1) for g in recipe.gives if g.get("resource") == resource)
            for _ in range(-(-missing // made)):
                for sub, n in recipe.cost.items():
                    spend(sub, n, depth + 1)
            wallet[resource] += (-(-missing // made)) * made - missing
        elif missing:
            wallet[resource] -= missing

    for recipe_id in recipe_ids:
        for resource, amount in catalog.recipes[recipe_id].cost.items():
            spend(resource, amount)
    return dict(wallet)


def _unique_recipes(catalog):
    weapons = [r.id for r in catalog.recipes.values() if any(g["type"] == "weapon" for g in r.gives)]
    others = [r.id for r in catalog.recipes.values() if r.unique and r.id not in weapons]
    return weapons, others


def test_winning_is_possible_with_guaranteed_income(world, registry):
    from platform_fighter.crafting import default_crafting

    catalog = default_crafting()
    weapons, others = _unique_recipes(catalog)
    left = pay(catalog, weapons, guaranteed_income(world, registry))
    assert all(v >= 0 for v in left.values()), f"can't craft every weapon: {left}"


def test_buying_every_extra_cannot_make_the_game_unwinnable(world, registry):
    """Even a player who crafts every optional item too can still craft all
    the weapons from what a run guarantees (no soft-lock)."""
    from platform_fighter.crafting import default_crafting

    catalog = default_crafting()
    weapons, others = _unique_recipes(catalog)
    left = pay(catalog, others + weapons, guaranteed_income(world, registry))
    assert all(v >= 0 for v in left.values()), left


def test_recipes_are_expensive_relative_to_income(world, registry):
    """Crafting everything should take most of what a run gives (it used to
    take under a fifth)."""
    from platform_fighter.crafting import default_crafting

    catalog = default_crafting()
    weapons, others = _unique_recipes(catalog)
    income = guaranteed_income(world, registry)
    left = pay(catalog, others + weapons, income)
    used = 1 - left["scrap"] / income["scrap"]
    assert used > 0.6, used


def test_without_the_emperor_only_one_weapon_can_be_ascended(world, registry):
    from platform_fighter.crafting import default_crafting

    catalog = default_crafting()
    weapons, _ = _unique_recipes(catalog)
    income = guaranteed_income(world, registry, skip_symbols={"K"})
    assert income.get("crown_shard") == 1, "the Hollow King drops one shard"
    left = pay(catalog, weapons, income)
    assert left["crown_shard"] == 1 - 5, "four ascensions short: winning is impossible"
    emperor = registry.for_symbol("K")
    shards = sum(d.minimum for d in emperor.drops if d.resource == "crown_shard")
    assert shards >= 4, "the Emperor's drop covers every other ascended weapon"
