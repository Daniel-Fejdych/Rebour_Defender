"""The player's base configuration, loaded from ``player.json``.

It defines the base **stats** (movement tuning, health, damage...), the
resource **pools** (stamina, mana, rage...), the movement **abilities** the
player always has, global **effects** (e.g. rage gained when hitting), and
the starting equipment. Equipment modifies these stats at runtime.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Mapping

from .combat_rules import validate_effect
from .config import DEFAULT_ITEMS_PATH, DEFAULT_PLAYER_PATH, ENTITY_SIZE, GREEN
from .config_tools import ConfigError, StrPath, is_color, is_number, load_json, strip_comments
from .items import ItemCatalog, ItemConfigError, parse_items
from .movement import ABILITIES, MOVEMENT_STATS
from .pools import PoolSpec

# Stats the rest of the game reads (besides movement).
CORE_STATS = (
    "max_health", "damage_mult", "attack_speed", "hurt_invulnerability", "knockback_resistance", "invulnerable",
)
REQUIRED_STATS = CORE_STATS + MOVEMENT_STATS
PLAYER_FIELDS = frozenset({"color", "size", "stats", "pools", "abilities", "effects", "equipment"})
EQUIPMENT_FIELDS = frozenset({"weapons", "weapon", "accessories", "accessory_slots"})


class PlayerConfigError(ConfigError):
    title = "Invalid player configuration"


@dataclass(frozen=True)
class PlayerConfig:
    stats: Mapping[str, float]
    pools: tuple[PoolSpec, ...]
    abilities: tuple[str, ...] = ("jump", "dash", "fast_fall")
    effects: tuple[Mapping[str, Any], ...] = ()
    weapons: tuple[str, ...] = ()
    weapon: str | None = None
    accessories: tuple[str, ...] = ()
    accessory_slots: int = 2
    color: tuple[int, int, int] = GREEN
    size: tuple[int, int] = (ENTITY_SIZE, ENTITY_SIZE)
    pool_names: frozenset[str] = field(default=frozenset(), repr=False)


def parse_player_config(data: Any) -> PlayerConfig:
    if not isinstance(data, Mapping):
        raise PlayerConfigError(["the top level must be an object"])
    data = strip_comments(data)
    errors: list[str] = []
    unknown = set(data) - PLAYER_FIELDS
    if unknown:
        errors.append(f"unknown field(s): {', '.join(sorted(unknown))}")

    stats = data.get("stats")
    if not isinstance(stats, Mapping):
        raise PlayerConfigError(errors + ["'stats' must be an object of name: number"])
    for name, value in stats.items():
        if not is_number(value):
            errors.append(f"stat {name!r} must be a number")
    missing = [name for name in REQUIRED_STATS if name not in stats]
    if missing:
        errors.append(f"missing stat(s): {', '.join(missing)}")

    pools = []
    raw_pools = data.get("pools", {})
    if not isinstance(raw_pools, Mapping):
        errors.append("'pools' must be an object")
        raw_pools = {}
    for name, raw in raw_pools.items():
        try:
            pools.append(PoolSpec.from_config(name, raw, stats))
        except ValueError as exc:
            errors.append(str(exc))
    if "health" in raw_pools:
        errors.append("'health' is built in and can't be a pool")

    abilities = data.get("abilities", ["jump", "dash", "fast_fall"])
    if not isinstance(abilities, list):
        errors.append("'abilities' must be a list")
        abilities = []
    for name in abilities:
        if name not in ABILITIES:
            errors.append(f"unknown ability {name!r} (known: {', '.join(sorted(ABILITIES))})")

    effects = data.get("effects", [])
    if not isinstance(effects, list):
        errors.append("'effects' must be a list")
        effects = []
    for i, effect in enumerate(effects):
        errors.extend(validate_effect(effect, f"effect #{i + 1}"))

    equipment = data.get("equipment", {})
    if not isinstance(equipment, Mapping):
        errors.append("'equipment' must be an object")
        equipment = {}
    bad = set(equipment) - EQUIPMENT_FIELDS
    if bad:
        errors.append(f"'equipment' has unknown field(s): {', '.join(sorted(bad))}")
    weapons = equipment.get("weapons", [])
    accessories = equipment.get("accessories", [])
    for key, value in (("weapons", weapons), ("accessories", accessories)):
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            errors.append(f"'equipment.{key}' must be a list of ids")
    weapon = equipment.get("weapon", weapons[0] if isinstance(weapons, list) and weapons else None)
    slots = equipment.get("accessory_slots", 2)
    if not isinstance(slots, int) or slots < 0:
        errors.append("'equipment.accessory_slots' must be a whole number >= 0")
        slots = 2
    if isinstance(accessories, list) and len(accessories) > slots:
        errors.append(f"{len(accessories)} starting accessories but only {slots} slot(s)")

    color = data.get("color", list(GREEN))
    if not is_color(color):
        errors.append("'color' must be [r, g, b]")
        color = list(GREEN)
    size = data.get("size", [ENTITY_SIZE, ENTITY_SIZE])
    if not (isinstance(size, list) and len(size) == 2 and all(isinstance(v, int) and 8 <= v <= 31 for v in size)):
        errors.append("'size' must be [width, height] between 8 and 31 (the player must fit through one tile)")
        size = [ENTITY_SIZE, ENTITY_SIZE]

    if errors:
        raise PlayerConfigError(errors)
    return PlayerConfig(
        stats={name: float(value) for name, value in stats.items()},
        pools=tuple(pools),
        abilities=tuple(abilities),
        effects=tuple(effects),
        weapons=tuple(weapons),
        weapon=weapon,
        accessories=tuple(accessories),
        accessory_slots=slots,
        color=tuple(color),
        size=tuple(size),
        pool_names=frozenset(p.name for p in pools),
    )


def parse_content(player_data: Any, items_data: Any) -> tuple[PlayerConfig, ItemCatalog]:
    """Parse both files and check they agree (stats, pools, starting items)."""
    config = parse_player_config(player_data)
    catalog = parse_items(items_data, known_stats=config.stats, known_pools=config.pool_names)
    errors = []
    for weapon in config.weapons:
        if weapon not in catalog.weapons:
            errors.append(f"starting weapon {weapon!r} is not in items.json")
    if config.weapon is not None and config.weapon not in config.weapons:
        errors.append(f"equipped weapon {config.weapon!r} must be in 'equipment.weapons'")
    for accessory in config.accessories:
        if accessory not in catalog.accessories:
            errors.append(f"starting accessory {accessory!r} is not in items.json")
    if errors:
        raise PlayerConfigError(errors)
    return config, catalog


def load_content(
    player_path: StrPath = DEFAULT_PLAYER_PATH,
    items_path: StrPath = DEFAULT_ITEMS_PATH,
) -> tuple[PlayerConfig, ItemCatalog]:
    return parse_content(load_json(player_path, PlayerConfigError), load_json(items_path, ItemConfigError))


@lru_cache(maxsize=1)
def default_content() -> tuple[PlayerConfig, ItemCatalog]:
    """The shipped player.json + items.json (loaded once)."""
    return load_content()
