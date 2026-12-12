"""Crafting: stations, recipes and what recipes give.

``crafting.json`` defines:

* **stations** - each with a ``level``. A station can craft every recipe
  whose ``level`` is at most its own, so a better station (higher level)
  crafts everything a basic one can, plus more.
* **recipes** - a ``cost`` in inventory resources and a list of things it
  ``gives``.

What a recipe can give is a registry (:data:`GRANTS`), like the other
building blocks of the game:

* ``{"type": "weapon", "id": "spear"}``
* ``{"type": "accessory", "id": "feather_charm"}`` (equipped if a slot is free)
* ``{"type": "resource", "resource": "iron", "amount": 1}``
* ``{"type": "stat", "stat": "max_health", "add": 25}`` (a permanent upgrade)
* ``{"type": "unlock", "id": "fast_travel"}`` (a permanent ability, no slot used)

Weapons, accessories and upgrades are unique: once you own them the recipe
shows as *owned*. Recipes that only give resources can be crafted again
(they make the intermediate materials of longer crafting chains). A recipe
may also ``require`` things you must already own without using them up,
e.g. ``"requires": [{"type": "weapon", "id": "spear"}]`` to ascend a spear.
Crafting always uses up the cost.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from typing import TYPE_CHECKING, Any, Callable, Collection, Mapping

from .config import DEFAULT_CRAFTING_PATH
from .config_tools import ConfigError, StrPath, is_color, load_json, strip_comments
from .items import ItemCatalog
from .stats import Modifier

if TYPE_CHECKING:  # pragma: no cover
    from .player import Player


class CraftingConfigError(ConfigError):
    title = "Invalid crafting configuration"


# ---------------------------------------------------------------------------
# Grants: what a recipe gives
# ---------------------------------------------------------------------------
@dataclass
class Grant:
    apply: Callable[["Player", Mapping[str, Any], str], None]
    # True if the player already has it (unique grants only).
    owned: Callable[["Player", Mapping[str, Any], str], bool] | None
    validate: Callable[[Mapping[str, Any], ItemCatalog, Collection[str] | None], list[str]]
    describe: Callable[[Mapping[str, Any], ItemCatalog], str]


GRANTS: dict[str, Grant] = {}


def grant(name: str, *, validate, describe, owned=None):
    """Register ``fn(player, params, recipe_id)`` as a grant type."""

    def register(fn):
        GRANTS[name] = Grant(fn, owned, validate, describe)
        return fn

    return register


def _needs_id(table: str, singular: str):
    def validate(params, catalog: ItemCatalog, known_stats=None) -> list[str]:
        items = getattr(catalog, table)
        if params.get("id") not in items:
            return [f"unknown {singular} {params.get('id')!r}"]
        return []

    return validate


@grant(
    "weapon",
    validate=_needs_id("weapons", "weapon"),
    describe=lambda p, c: c.weapons[p["id"]].name,
    owned=lambda player, p, rid: p["id"] in player.equipment.weapons,
)
def _grant_weapon(player: "Player", params: Mapping[str, Any], recipe_id: str) -> None:
    player.equipment.give_weapon(params["id"])


@grant(
    "accessory",
    validate=_needs_id("accessories", "accessory"),
    describe=lambda p, c: c.accessories[p["id"]].name,
    owned=lambda player, p, rid: p["id"] in player.equipment.owned_accessories,
)
def _grant_accessory(player: "Player", params: Mapping[str, Any], recipe_id: str) -> None:
    player.equipment.give_accessory(params["id"])


def _validate_resource(params, catalog, known_stats=None) -> list[str]:
    errors = []
    if not isinstance(params.get("resource"), str) or not params["resource"]:
        errors.append("'resource' must be a resource name")
    amount = params.get("amount", 1)
    if not isinstance(amount, int) or isinstance(amount, bool) or amount < 1:
        errors.append("'amount' must be a whole number >= 1")
    return errors


@grant("resource", validate=_validate_resource,
       describe=lambda p, c: f"{p.get('amount', 1)} {p['resource']}")
def _grant_resource(player: "Player", params: Mapping[str, Any], recipe_id: str) -> None:
    player.inventory.add(params["resource"], params.get("amount", 1))


def _validate_stat(params, catalog, known_stats=None) -> list[str]:
    try:
        Modifier.from_config({k: v for k, v in params.items() if k != "type"}, known_stats)
    except ValueError as exc:
        return [str(exc)]
    return []


def _describe_stat(params, catalog) -> str:
    if "add" in params:
        return f"+{params['add']:g} {params['stat'].replace('_', ' ')}"
    return f"x{params['mul']:g} {params['stat'].replace('_', ' ')}"


@grant("stat", validate=_validate_stat, describe=_describe_stat,
       owned=lambda player, p, rid: player.equipment.has_upgrade(rid))
def _grant_stat(player: "Player", params: Mapping[str, Any], recipe_id: str) -> None:
    modifier = Modifier.from_config({k: v for k, v in params.items() if k != "type"})
    player.equipment.add_upgrade(recipe_id, [modifier])


# Abilities an "unlock" recipe can grant, with their display names.
UNLOCKS = {"fast_travel": "Fast travel"}


def _validate_unlock(params, catalog, known_stats=None) -> list[str]:
    if params.get("id") not in UNLOCKS:
        return [f"unknown unlock {params.get('id')!r} (known: {', '.join(sorted(UNLOCKS))})"]
    return []


@grant("unlock", validate=_validate_unlock, describe=lambda p, c: UNLOCKS[p["id"]],
       owned=lambda player, p, rid: player.equipment.has_unlock(p["id"]))
def _grant_unlock(player: "Player", params: Mapping[str, Any], recipe_id: str) -> None:
    player.equipment.unlock(params["id"])


# ---------------------------------------------------------------------------
# Specs
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class StationSpec:
    id: str
    name: str
    level: int
    color: tuple[int, int, int] = (150, 110, 60)
    description: str = ""


@dataclass(frozen=True)
class RecipeSpec:
    id: str
    name: str
    level: int
    cost: Mapping[str, int]
    gives: tuple[Mapping[str, Any], ...]
    description: str = ""
    summary: str = field(default="", compare=False)  # e.g. "Long Spear"
    # Things that must already be owned (not used up), e.g. the base weapon.
    requires: tuple[Mapping[str, Any], ...] = ()
    requires_text: str = field(default="", compare=False)

    @property
    def unique(self) -> bool:
        """Gives at least one one-of-a-kind thing (weapon, accessory, upgrade)."""
        return any(GRANTS[g["type"]].owned is not None for g in self.gives)


class CraftingCatalog:
    def __init__(self, stations: Mapping[str, StationSpec], recipes: Mapping[str, RecipeSpec]) -> None:
        self.stations = dict(stations)
        self.recipes = dict(recipes)

    def recipes_at(self, station_id: str) -> list[RecipeSpec]:
        """Recipes a station can craft, in file order."""
        level = self.stations[station_id].level
        return [r for r in self.recipes.values() if r.level <= level]

    def producers(self, base: Collection[str] = ()) -> dict[str, RecipeSpec]:
        """Crafted materials -> the recipe that makes them. Resources in
        ``base`` (found in the world, e.g. iron, even though smelting can
        also make it) are never treated as crafted."""
        found: dict[str, RecipeSpec] = {}
        for recipe in self.recipes.values():
            for item in recipe.gives:
                if item["type"] == "resource" and item["resource"] not in base:
                    found.setdefault(item["resource"], recipe)
        return found

    def base_cost(self, cost: Mapping[str, int], base: Collection[str] = ()) -> dict[str, int]:
        """Expand crafted materials in ``cost`` into what they are made of,
        down to ``base`` resources (e.g. a steel bar -> iron, scrap, crystal)."""
        producers = self.producers(base)
        total: dict[str, int] = {}

        def add(resource: str, amount: int, depth: int = 0) -> None:
            recipe = producers.get(resource)
            if recipe is None or depth > 20:
                total[resource] = total.get(resource, 0) + amount
                return
            made = next(g.get("amount", 1) for g in recipe.gives if g.get("resource") == resource)
            batches = -(-amount // made)  # round up
            for sub, n in recipe.cost.items():
                add(sub, n * batches, depth + 1)

        for resource, amount in cost.items():
            add(resource, amount)
        return total


# ---------------------------------------------------------------------------
# Crafting
# ---------------------------------------------------------------------------
READY, OWNED, MISSING, LOCKED = "ready", "owned", "missing", "locked"


def recipe_status(recipe: RecipeSpec, player: "Player") -> str:
    """``owned`` (nothing new to get), ``locked`` (a required item is
    missing), ``missing`` (can't afford) or ``ready``."""
    unique = [g for g in recipe.gives if GRANTS[g["type"]].owned is not None]
    if unique and len(unique) == len(recipe.gives) and all(
        GRANTS[g["type"]].owned(player, g, recipe.id) for g in unique
    ):
        return OWNED
    if not all(GRANTS[r["type"]].owned(player, r, recipe.id) for r in recipe.requires):
        return LOCKED
    if not player.inventory.has(recipe.cost):
        return MISSING
    return READY


def craft(recipe: RecipeSpec, player: "Player") -> bool:
    """Pay the cost and hand over the results. Returns False (and changes
    nothing) if the recipe isn't ready."""
    if recipe_status(recipe, player) != READY:
        return False
    if not player.inventory.remove_all(recipe.cost):  # pragma: no cover - checked above
        return False
    for item in recipe.gives:
        GRANTS[item["type"]].apply(player, item, recipe.id)
    return True


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------
STATION_FIELDS = frozenset({"name", "level", "color", "description"})
RECIPE_FIELDS = frozenset({"name", "level", "cost", "gives", "description", "requires"})


def parse_crafting(data: Any, catalog: ItemCatalog, known_stats: Collection[str] | None = None) -> CraftingCatalog:
    if not isinstance(data, Mapping):
        raise CraftingConfigError(["the top level must be an object"])
    data = strip_comments(data)
    unknown = set(data) - {"stations", "recipes"}
    if unknown:
        raise CraftingConfigError([f"unknown top-level key(s): {', '.join(sorted(unknown))}"])
    raw_stations, raw_recipes = data.get("stations"), data.get("recipes", {})
    if not isinstance(raw_stations, Mapping) or not raw_stations:
        raise CraftingConfigError(["'stations' must be a non-empty object"])
    if not isinstance(raw_recipes, Mapping):
        raise CraftingConfigError(["'recipes' must be an object"])

    errors: list[str] = []
    stations = {}
    for station_id, raw in raw_stations.items():
        where = f"station {station_id!r}"
        if not isinstance(raw, Mapping):
            errors.append(f"{where}: must be an object")
            continue
        if set(raw) - STATION_FIELDS:
            errors.append(f"{where}: unknown field(s) {', '.join(sorted(set(raw) - STATION_FIELDS))}")
        level = raw.get("level", 1)
        if not isinstance(level, int) or isinstance(level, bool) or level < 1:
            errors.append(f"{where}: 'level' must be a whole number >= 1")
            level = 1
        color = raw.get("color", [150, 110, 60])
        if not is_color(color):
            errors.append(f"{where}: 'color' must be [r, g, b]")
            color = [150, 110, 60]
        stations[station_id] = StationSpec(
            station_id, str(raw.get("name", station_id.replace("_", " ").title())), level,
            tuple(color), str(raw.get("description", "")),
        )

    recipes = {}
    for recipe_id, raw in raw_recipes.items():
        where = f"recipe {recipe_id!r}"
        if not isinstance(raw, Mapping):
            errors.append(f"{where}: must be an object")
            continue
        if set(raw) - RECIPE_FIELDS:
            errors.append(f"{where}: unknown field(s) {', '.join(sorted(set(raw) - RECIPE_FIELDS))}")
        level = raw.get("level", 1)
        if not isinstance(level, int) or isinstance(level, bool) or level < 1:
            errors.append(f"{where}: 'level' must be a whole number >= 1")
            level = 1
        cost = raw.get("cost", {})
        if not isinstance(cost, Mapping) or not cost or not all(
            isinstance(v, int) and not isinstance(v, bool) and v > 0 for v in cost.values()
        ):
            errors.append(f"{where}: 'cost' must be a non-empty object of resource: whole number > 0")
            cost = {}
        gives = raw.get("gives")
        if not isinstance(gives, list) or not gives:
            errors.append(f"{where}: 'gives' must be a non-empty list")
            gives = []
        names = []
        for i, item in enumerate(gives):
            here = f"{where} gives #{i + 1}"
            if not isinstance(item, Mapping) or item.get("type") not in GRANTS:
                errors.append(f"{here}: 'type' must be one of {', '.join(sorted(GRANTS))}")
                continue
            problems = GRANTS[item["type"]].validate(item, catalog, known_stats)
            errors.extend(f"{here}: {p}" for p in problems)
            if not problems:
                names.append(GRANTS[item["type"]].describe(item, catalog))
        requires = raw.get("requires", [])
        required_names = []
        if not isinstance(requires, list):
            errors.append(f"{where}: 'requires' must be a list")
            requires = []
        for i, item in enumerate(requires):
            here = f"{where} requires #{i + 1}"
            if not isinstance(item, Mapping) or item.get("type") not in GRANTS or GRANTS[item["type"]].owned is None:
                ownable = sorted(name for name, g in GRANTS.items() if g.owned is not None)
                errors.append(f"{here}: 'type' must be one of {', '.join(ownable)}")
                continue
            problems = GRANTS[item["type"]].validate(item, catalog, known_stats)
            errors.extend(f"{here}: {p}" for p in problems)
            if not problems:
                required_names.append(GRANTS[item["type"]].describe(item, catalog))
        recipes[recipe_id] = RecipeSpec(
            recipe_id, str(raw.get("name", ", ".join(names) or recipe_id)), level,
            dict(cost), tuple(gives), str(raw.get("description", "")), ", ".join(names),
            tuple(requires), ", ".join(required_names),
        )

    max_level = max((s.level for s in stations.values()), default=1)
    for recipe in recipes.values():
        if recipe.level > max_level:
            errors.append(f"recipe {recipe.id!r}: level {recipe.level} but no station is that good")

    if errors:
        raise CraftingConfigError(errors)
    return CraftingCatalog(stations, recipes)


def load_crafting(path: StrPath = DEFAULT_CRAFTING_PATH, catalog: ItemCatalog | None = None,
                  known_stats: Collection[str] | None = None) -> CraftingCatalog:
    if catalog is None:
        from .player_config import default_content

        config, catalog = default_content()
        known_stats = config.stats if known_stats is None else known_stats
    return parse_crafting(load_json(path, CraftingConfigError), catalog, known_stats)


@lru_cache(maxsize=1)
def default_crafting() -> CraftingCatalog:
    return load_crafting()

