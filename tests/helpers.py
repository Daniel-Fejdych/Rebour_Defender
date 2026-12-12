"""Small helpers shared by several test modules."""

from __future__ import annotations

import copy
from typing import Any

DT = 1 / 60


def never() -> float:
    """RNG stub that never triggers a random event."""
    return 0.999999


def always() -> float:
    """RNG stub that always triggers a random event."""
    return 0.0


MELEE = {"offset": [20, -10], "size": [30, 20], "damage": 10, "duration": 0.2, "cooldown": 0.5}

# A small, self-contained enemy configuration so tests don't depend on the
# tuning values in the shipped enemies.json.
MINI_CONFIG: dict[str, Any] = {
    "behaviors": {
        "stand": {"states": {"idle": {"move": {"type": "idle"}}}},
        "chaser": {
            "initial": "wait",
            "states": {
                "wait": {"transitions": [{"to": "chase", "when": {"player_within": 200}}]},
                "chase": {
                    "move": {"type": "approach", "stop_distance": 20},
                    "attacks": [{"attack": "melee", "when": {"player_within": 50}}],
                },
            },
        },
    },
    "enemies": {
        "dummy": {
            "symbol": "D",
            "color": [10, 20, 30],
            "health": 40,
            "speed": 100,
            "attacks": {"melee": MELEE},
            "drops": [{"resource": "scrap", "amount": 2}],
            "ai": "stand",
        },
        "chaser": {
            "symbol": "H",
            "health": 60,
            "speed": 120,
            "attacks": {"melee": MELEE},
            "drops": [{"resource": "iron", "amount": 1}],
            "ai": "chaser",
        },
        "flyer": {
            "symbol": "Y",
            "health": 20,
            "speed": 100,
            "gravity": False,
            "size": [20, 20],
            "attacks": {},
            "ai": "stand",
        },
        "summoner": {
            "symbol": "M",
            "boss": True,
            "health": 100,
            "size": [40, 40],
            "attacks": {},
            "drops": [{"resource": "crystal", "amount": 3}],
            "ai": {"states": {"call": {"summon": {"enemy": "flyer", "interval": 0.1, "max": 2}}}},
        },
    },
}


def mini_config(**enemy_overrides: Any) -> dict[str, Any]:
    """A deep copy of :data:`MINI_CONFIG`, with ``enemies`` entries replaced."""
    config = copy.deepcopy(MINI_CONFIG)
    config["enemies"].update(copy.deepcopy(enemy_overrides))
    return config


def mini_registry(**enemy_overrides: Any):
    from platform_fighter.enemy_config import parse_enemy_registry

    return parse_enemy_registry(mini_config(**enemy_overrides))


def spawn(registry, kind: str, x: int = 0, y: int = 0, rng=never):
    from platform_fighter.enemies import Enemy

    return Enemy(registry[kind], x, y, rng=rng)


# Two rooms joined by two door pairs (0:1 <-> 1:1 and 0:2 <-> 1:2). Room 0
# holds the start and a dummy guarding door 1; room 1 has a chaser and a
# custom clear reward.
TWO_ROOMS = """\
room 0 name="Start" tier=1
door 1 -> 1:1
##########
#........#
#P.2...D1#
##########

room 1 name="Next" tier=2
reward gold=7
door 2 -> 0:2
##########
#........#
#1..H...2#
##########
"""

# Start room with no enemies and a door to a room with one dummy.
EMPTY_START = """\
room 0 name="Hub" tier=1
door 1 -> 1:1
########
#P....1#
########

room 1 name="Den" tier=1
########
#1...D.#
########
"""


# ---------------------------------------------------------------------------
# Player / item test content (round numbers, independent of the shipped JSON)
# ---------------------------------------------------------------------------
TEST_STATS: dict[str, float] = {
    "max_health": 100, "damage_mult": 1.0, "attack_speed": 1.0,
    "hurt_invulnerability": 0.5, "knockback_resistance": 0.0, "invulnerable": 0,
    "move_speed": 240, "ground_accel": 2400, "ground_decel": 2400,
    "air_accel": 1200, "air_decel": 600, "hitstun_decel": 600,
    "gravity": 1200, "fall_gravity_mult": 1.0, "max_fall_speed": 900,
    "jump_speed": 600, "jump_cut_gravity_mult": 3.0, "coyote_time": 0.1,
    "air_jumps": 0, "air_jump_speed": 500,
    "dash_speed": 600, "dash_time": 0.2, "dash_cooldown": 0.5, "dash_cost": 20,
    "air_dashes": 1, "dash_invulnerability": 0.1,
    "fast_fall_speed": 1500, "fast_fall_gravity_mult": 2.0,
    "max_stamina": 100, "stamina_regen": 50, "max_mana": 30, "mana_regen": 0,
    "max_rage": 100, "rage_regen": -10,
}

TEST_PLAYER: dict[str, Any] = {
    "stats": TEST_STATS,
    "pools": {
        "stamina": {"max": "max_stamina", "regen": "stamina_regen", "regen_delay": 0.5},
        "mana": {"max": "max_mana", "regen": "mana_regen"},
        "rage": {"max": "max_rage", "regen": "rage_regen", "regen_delay": 1.0, "start": "empty"},
    },
    "abilities": ["jump", "dash", "fast_fall"],
    "effects": [{"on": "hit", "type": "restore", "pool": "rage", "amount": 5}],
    "equipment": {"weapons": ["blade", "wand"], "weapon": "blade", "accessories": []},
}

RECT_HIT = [{"shape": "rect", "offset": [0, -10], "size": [40, 20]}]

TEST_ITEMS: dict[str, Any] = {
    "weapons": {
        "blade": {
            "inputs": {"attack": ["dive", "cut"], "special": ["charged"]},
            "moves": {
                "cut": {"windup": 0.1, "active": 0.1, "recovery": 0.2, "damage": 10,
                        "cost": {"stamina": 10}, "hitboxes": RECT_HIT, "combo": {"next": "cut2"}},
                "cut2": {"windup": 0.0, "active": 0.1, "recovery": 0.2, "damage": 20, "hitboxes": RECT_HIT},
                "charged": {"windup": 0.1, "active": 0.1, "recovery": 0.1, "damage": 10,
                            "charge": {"max": 0.5}, "scaling": [{"type": "charge", "bonus": 1.0}],
                            "hitboxes": RECT_HIT},
                "dive": {"requires": {"in_air": True, "holding_down": True},
                         "windup": 0.0, "active": 1.0, "recovery": 0.1, "damage": 10,
                         "scaling": [{"type": "fall_speed", "per": 100, "bonus": 0.5}],
                         "hitboxes": [{"shape": "rect", "offset": [-15, 0], "size": [30, 30]}],
                         "land_hitboxes": [{"shape": "rect", "offset": [-40, -10], "size": [80, 20], "end": 0.1}],
                         "motion": {"lunge": [0, 400], "land_cancel": True, "lock_facing": False}},
            },
        },
        "wand": {
            "modifiers": [{"stat": "move_speed", "mul": 0.5}],
            "inputs": {"attack": ["zap"]},
            "moves": {
                "zap": {"windup": 0.0, "active": 0.05, "recovery": 0.1, "damage": 7, "cost": {"mana": 10},
                        "hitboxes": [{"shape": "projectile", "offset": [10, -5], "size": [8, 8],
                                      "velocity": [600, 0], "lifetime": 1.0}]},
            },
        },
    },
    "accessories": {
        "wings": {"modifiers": [{"stat": "air_jumps", "add": 1}]},
        "leech": {"effects": [{"on": "hit", "type": "heal", "fraction": 0.5}]},
    },
}


def build_content(player_overrides: dict | None = None, items: dict | None = None):
    """(PlayerConfig, ItemCatalog) built from the test data above."""
    from platform_fighter.player_config import parse_content

    player = copy.deepcopy(TEST_PLAYER)
    for key, value in (player_overrides or {}).items():
        if key == "stats":
            player["stats"] = {**player["stats"], **value}
        else:
            player[key] = value
    return parse_content(player, copy.deepcopy(items or TEST_ITEMS))


def make_player(x: int = 0, y: int = 0, **overrides):
    from platform_fighter.player import Player

    config, catalog = build_content(overrides or None)
    return Player(x, y, config, catalog)


def run_player(player, tiles, frames: int, controls=None, dt: float = DT, entities=None, start: float = 0.0):
    """Update ``player`` for ``frames`` frames; ``controls`` may be a
    PlayerInput or a callable frame -> PlayerInput. Returns the end time."""
    from platform_fighter.player import PlayerInput

    t = start
    for frame in range(frames):
        c = controls(frame) if callable(controls) else (controls or PlayerInput())
        t += dt
        player.update(tiles, dt, entities if entities is not None else [player], t, c)
    return t


# ---------------------------------------------------------------------------
# Crafting test content (uses TEST_ITEMS)
# ---------------------------------------------------------------------------
TEST_CRAFTING: dict[str, Any] = {
    "stations": {"bench": {"level": 1}, "forge": {"name": "Big Forge", "level": 2}},
    "recipes": {
        "wand": {"level": 1, "cost": {"scrap": 5}, "gives": [{"type": "weapon", "id": "wand"}]},
        "wings": {"level": 1, "cost": {"scrap": 3, "gem": 1}, "gives": [{"type": "accessory", "id": "wings"}],
                  "description": "Double jump."},
        "ingot": {"name": "Ingot", "level": 1, "cost": {"scrap": 2}, "gives": [{"type": "resource", "resource": "iron"}]},
        "vigor": {"level": 2, "cost": {"gem": 2}, "gives": [{"type": "stat", "stat": "max_health", "add": 25}]},
    },
}


def crafting_catalog(data: dict | None = None):
    from platform_fighter.crafting import parse_crafting
    from platform_fighter.items import parse_items

    return parse_crafting(copy.deepcopy(data or TEST_CRAFTING), parse_items(copy.deepcopy(TEST_ITEMS)), TEST_STATS)


# A start room with a bench and a chest; a second room with a forge and a dummy.
OBJECT_ROOMS = """\
room 0 name="Camp" tier=1
door 1 -> 1:1
object w crafting_station station=bench
object c chest scrap=4 gem=1
##########
#........#
#P.w.c..1#
##########

room 1 name="Den" tier=1
object f crafting_station station=forge
##########
#........#
#1..f..D.#
##########
"""


def object_game(**kwargs):
    """A Game on OBJECT_ROOMS with the test player, items and crafting."""
    import random

    from platform_fighter.game import Game
    from platform_fighter.world import World

    registry = mini_registry()
    player = kwargs.pop("player", None) or make_player(equipment={"weapons": ["blade"], "accessories": []})
    return Game(world=World.from_text(OBJECT_ROOMS, registry.symbols), registry=registry,
                rng=random.Random(0), player=player, crafting=crafting_catalog(), **kwargs)
