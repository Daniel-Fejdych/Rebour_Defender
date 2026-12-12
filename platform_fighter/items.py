"""Weapons and accessories, loaded from ``items.json``.

A **weapon** is a set of named *moves* plus an input table saying which move
each button starts (the first move whose requirements are met wins)::

    "sword": {
      "name": "Iron Sword",
      "modifiers": [{"stat": "move_speed", "mul": 1.0}],
      "inputs": {"attack": ["plunge", "air_slash", "slash1"], "special": ["thrust"]},
      "moves": {
        "slash1": {
          "windup": 0.06, "active": 0.12, "recovery": 0.18,
          "damage": 10, "cost": {"stamina": 6},
          "hitboxes": [{"shape": "arc", "radius": 30, "from": -60, "to": 40}],
          "combo": {"next": "slash2"}
        },
        ...
      }
    }

An **accessory** changes stats, grants movement abilities and/or adds
effects::

    "feather_charm": {"modifiers": [{"stat": "air_jumps", "add": 1}]}

See README.md ("Weapons, moves and accessories") for every field.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Collection, Mapping

from .combat_rules import (
    SHAPES,
    TimedBox,
    validate_effect,
    validate_requirements,
    validate_scaler,
    validate_shape,
)
from .config import DEFAULT_ITEMS_PATH
from .config_tools import (
    ConfigError,
    StrPath,
    is_color,
    is_number,
    is_pair,
    load_json,
    resolve_extends,
    strip_comments,
)
from .stats import Modifier

ATTACK_ACTIONS = ("attack", "special")


class ItemConfigError(ConfigError):
    title = "Invalid item configuration"


# ---------------------------------------------------------------------------
# Specs
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ProjectileSpec:
    """A hitbox that flies on its own once spawned."""

    start: float
    offset: tuple[float, float]
    size: tuple[int, int]
    velocity: tuple[float, float]
    lifetime: float = 1.5
    aim: bool = False  # fly toward the nearest enemy in front instead
    aim_range: float = 520.0  # how far away an aimed projectile looks for targets
    gravity: float = 0.0
    pierce: bool = False
    count: int = 1
    spread: float = 0.0


@dataclass(frozen=True)
class MoveMotion:
    """How a move affects movement."""

    speed_scale: float = 1.0  # multiplier on run speed while the move runs
    gravity_scale: float = 1.0
    lock_facing: bool = True  # can't turn around mid-move
    lunge: tuple[float, float] = (0.0, 0.0)  # velocity set when the active phase starts
    hold_velocity: bool = False  # during the active phase, ignore run input (keep lunge speed)
    land_cancel: bool = False  # landing ends the active phase (plunges)
    max_fall_scale: float = 1.0  # multiplier on terminal velocity (slams can fall faster)


@dataclass(frozen=True)
class MoveSpec:
    name: str
    windup: float
    active: float
    recovery: float
    damage: int
    knockback: tuple[float, float] = (150.0, -100.0)
    hitstun: float = 0.2
    cooldown: float = 0.0
    cost: Mapping[str, float] = field(default_factory=dict)
    requires: Mapping[str, Any] = field(default_factory=dict)
    boxes: tuple[TimedBox, ...] = ()
    projectiles: tuple[ProjectileSpec, ...] = ()
    land_boxes: tuple[TimedBox, ...] = ()  # spawned on landing (shockwaves)
    motion: MoveMotion = MoveMotion()
    combo_next: str | None = None
    combo_window: tuple[float, float] | None = None  # seconds into recovery
    charge_time: float = 0.0  # >0: hold the button during windup to charge
    scaling: tuple[Mapping[str, Any], ...] = ()
    effects: tuple[Mapping[str, Any], ...] = ()
    interruptible: bool = True
    cancel_window: float = 0.5  # fraction of recovery after which jump/dash/attack may cancel
    dash_cancel: bool = False  # dashing may cancel windup/active too
    rehit: float = 0.0  # >0: the same target can be hit again after this many seconds

    @property
    def total_time(self) -> float:
        return self.windup + self.active + self.recovery


@dataclass(frozen=True)
class WeaponSpec:
    id: str
    name: str
    moves: Mapping[str, MoveSpec]
    inputs: Mapping[str, tuple[str, ...]]
    modifiers: tuple[Modifier, ...] = ()
    effects: tuple[Mapping[str, Any], ...] = ()
    color: tuple[int, int, int] = (255, 255, 255)
    description: str = ""


@dataclass(frozen=True)
class AccessorySpec:
    id: str
    name: str
    modifiers: tuple[Modifier, ...] = ()
    abilities: tuple[str, ...] = ()
    effects: tuple[Mapping[str, Any], ...] = ()
    description: str = ""


class ItemCatalog:
    """Every weapon and accessory, by id."""

    def __init__(self, weapons: Mapping[str, WeaponSpec], accessories: Mapping[str, AccessorySpec]) -> None:
        self.weapons = dict(weapons)
        self.accessories = dict(accessories)

    def weapon(self, weapon_id: str) -> WeaponSpec:
        return self.weapons[weapon_id]

    def accessory(self, accessory_id: str) -> AccessorySpec:
        return self.accessories[accessory_id]


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------
MOVE_FIELDS = frozenset({
    "windup", "active", "recovery", "damage", "knockback", "hitstun", "cooldown", "cost",
    "requires", "hitboxes", "land_hitboxes", "motion", "combo", "charge", "scaling", "effects",
    "interruptible", "cancel_window", "dash_cancel", "rehit",
})
MOTION_FIELDS = frozenset({
    "speed_scale", "gravity_scale", "lock_facing", "lunge", "hold_velocity", "land_cancel", "max_fall_scale",
})
PROJECTILE_FIELDS = frozenset({
    "shape", "start", "offset", "size", "velocity", "lifetime", "aim", "aim_range", "gravity", "pierce",
    "count", "spread",
})
WEAPON_FIELDS = frozenset({"extends", "name", "description", "color", "moves", "inputs", "modifiers", "effects"})
ACCESSORY_FIELDS = frozenset({"name", "description", "modifiers", "abilities", "effects"})


def _num(data: Mapping[str, Any], key: str, default: float, where: str, errors: list[str], minimum: float = 0.0) -> float:
    value = data.get(key, default)
    if not is_number(value) or value < minimum:
        errors.append(f"{where}: {key!r} must be a number >= {minimum:g}")
        return default
    return float(value)


def _flag(data: Mapping[str, Any], key: str, default: bool, where: str, errors: list[str]) -> bool:
    value = data.get(key, default)
    if not isinstance(value, bool):
        errors.append(f"{where}: {key!r} must be true or false")
        return default
    return value


def _parse_hitboxes(raw: Any, active: float, where: str, errors: list[str]) -> tuple[list[TimedBox], list[ProjectileSpec]]:
    boxes: list[TimedBox] = []
    projectiles: list[ProjectileSpec] = []
    if not isinstance(raw, list):
        errors.append(f"{where}: must be a list")
        return boxes, projectiles
    for i, hitbox in enumerate(raw):
        here = f"{where} #{i + 1}"
        if not isinstance(hitbox, Mapping):
            errors.append(f"{here}: must be an object")
            continue
        kind = hitbox.get("shape", "rect")
        start = _num(hitbox, "start", 0.0, here, errors)
        if kind == "projectile":
            unknown = set(hitbox) - PROJECTILE_FIELDS
            if unknown:
                errors.append(f"{here}: projectile has no field(s) {', '.join(sorted(unknown))}")
            missing = [key for key in ("offset", "size", "velocity") if not is_pair(hitbox.get(key))]
            for key in missing:
                errors.append(f"{here}: projectile needs {key!r} as a pair of numbers")
            if missing:
                continue
            count = hitbox.get("count", 1)
            if not isinstance(count, int) or count < 1:
                errors.append(f"{here}: 'count' must be an integer >= 1")
                count = 1
            projectiles.append(ProjectileSpec(
                start=start,
                offset=tuple(hitbox["offset"]),
                size=(int(hitbox["size"][0]), int(hitbox["size"][1])),
                velocity=tuple(hitbox["velocity"]),
                lifetime=_num(hitbox, "lifetime", 1.5, here, errors, 0.01),
                aim=_flag(hitbox, "aim", False, here, errors),
                aim_range=_num(hitbox, "aim_range", 520.0, here, errors, 1.0),
                gravity=_num(hitbox, "gravity", 0.0, here, errors, -10_000),
                pierce=_flag(hitbox, "pierce", False, here, errors),
                count=count,
                spread=_num(hitbox, "spread", 0.0, here, errors),
            ))
            continue
        params = {k: v for k, v in hitbox.items() if k not in ("shape", "start", "end")}
        problems = validate_shape(kind, params, here)
        if problems:
            errors.extend(problems)
            continue
        end = _num(hitbox, "end", active, here, errors)
        if end < start:
            errors.append(f"{here}: 'end' must not be before 'start'")
            continue
        boxes.extend(SHAPES[kind].fn(params, start, end))
    return boxes, projectiles


def parse_move(name: str, data: Any, where: str, errors: list[str], known_pools: Collection[str] | None) -> MoveSpec | None:
    if not isinstance(data, Mapping):
        errors.append(f"{where}: must be an object")
        return None
    data = strip_comments(data)
    unknown = set(data) - MOVE_FIELDS
    if unknown:
        errors.append(f"{where}: unknown field(s) {', '.join(sorted(unknown))}")
    before = len(errors)

    windup = _num(data, "windup", 0.0, where, errors)
    active = _num(data, "active", 0.1, where, errors)
    if active <= 0:
        errors.append(f"{where}: 'active' must be greater than 0")
    recovery = _num(data, "recovery", 0.0, where, errors)
    damage = data.get("damage")
    if not isinstance(damage, int) or isinstance(damage, bool) or damage < 0:
        errors.append(f"{where}: 'damage' must be a whole number >= 0")
        damage = 0
    knockback = data.get("knockback", [150, -100])
    if not is_pair(knockback):
        errors.append(f"{where}: 'knockback' must be [x, y]")
        knockback = (150, -100)

    cost = data.get("cost", {})
    if not isinstance(cost, Mapping) or not all(is_number(v) and v >= 0 for v in cost.values()):
        errors.append(f"{where}: 'cost' must be an object of pool: amount")
        cost = {}
    elif known_pools is not None:
        for pool in cost:
            if pool not in known_pools:
                errors.append(f"{where}: costs unknown pool {pool!r}")

    requires = data.get("requires", {})
    errors.extend(validate_requirements(requires, where))

    boxes, projectiles = _parse_hitboxes(data.get("hitboxes", []), active, f"{where} hitbox", errors)
    if not boxes and not projectiles and damage:
        errors.append(f"{where}: a damaging move needs at least one hitbox")
    land_boxes, land_projectiles = _parse_hitboxes(data.get("land_hitboxes", []), active, f"{where} land_hitbox", errors)
    if land_projectiles:
        errors.append(f"{where}: land_hitboxes cannot contain projectiles")

    motion_raw = data.get("motion", {})
    motion = MoveMotion()
    if not isinstance(motion_raw, Mapping):
        errors.append(f"{where}: 'motion' must be an object")
    else:
        bad = set(motion_raw) - MOTION_FIELDS
        if bad:
            errors.append(f"{where}: 'motion' has unknown field(s) {', '.join(sorted(bad))}")
        lunge = motion_raw.get("lunge", (0, 0))
        if not is_pair(lunge):
            errors.append(f"{where}: 'motion.lunge' must be [x, y]")
            lunge = (0, 0)
        motion = MoveMotion(
            speed_scale=_num(motion_raw, "speed_scale", 1.0, f"{where} motion", errors),
            gravity_scale=_num(motion_raw, "gravity_scale", 1.0, f"{where} motion", errors),
            lock_facing=_flag(motion_raw, "lock_facing", True, f"{where} motion", errors),
            lunge=(float(lunge[0]), float(lunge[1])),
            hold_velocity=_flag(motion_raw, "hold_velocity", False, f"{where} motion", errors),
            land_cancel=_flag(motion_raw, "land_cancel", False, f"{where} motion", errors),
            max_fall_scale=_num(motion_raw, "max_fall_scale", 1.0, f"{where} motion", errors, 0.01),
        )
    if land_boxes and not motion.land_cancel:
        errors.append(f"{where}: land_hitboxes need 'motion.land_cancel': true")

    combo_next = None
    combo_window = None
    combo = data.get("combo")
    if combo is not None:
        if not isinstance(combo, Mapping) or not isinstance(combo.get("next"), str):
            errors.append(f"{where}: 'combo' needs a 'next' move name")
        else:
            combo_next = combo["next"]
            window = combo.get("window", (0.0, recovery))
            if not is_pair(window) or window[0] > window[1]:
                errors.append(f"{where}: 'combo.window' must be [from, to] seconds into recovery")
            else:
                combo_window = (float(window[0]), float(window[1]))

    charge_time = 0.0
    charge = data.get("charge")
    if charge is not None:
        if not isinstance(charge, Mapping) or not is_number(charge.get("max")) or charge["max"] <= 0:
            errors.append(f"{where}: 'charge' needs a positive 'max' (seconds)")
        else:
            charge_time = float(charge["max"])

    scaling = data.get("scaling", [])
    if not isinstance(scaling, list):
        errors.append(f"{where}: 'scaling' must be a list")
        scaling = []
    for i, entry in enumerate(scaling):
        errors.extend(validate_scaler(entry, f"{where} scaling #{i + 1}"))

    effects = data.get("effects", [])
    if not isinstance(effects, list):
        errors.append(f"{where}: 'effects' must be a list")
        effects = []
    for i, entry in enumerate(effects):
        errors.extend(validate_effect(entry, f"{where} effect #{i + 1}"))

    spec = MoveSpec(
        name=name,
        windup=windup,
        active=active,
        recovery=recovery,
        damage=damage,
        knockback=(float(knockback[0]), float(knockback[1])),
        hitstun=_num(data, "hitstun", 0.2, where, errors),
        cooldown=_num(data, "cooldown", 0.0, where, errors),
        cost=dict(cost),
        requires=dict(requires) if isinstance(requires, Mapping) else {},
        boxes=tuple(boxes),
        projectiles=tuple(projectiles),
        land_boxes=tuple(land_boxes),
        motion=motion,
        combo_next=combo_next,
        combo_window=combo_window,
        charge_time=charge_time,
        scaling=tuple(scaling),
        effects=tuple(effects),
        interruptible=_flag(data, "interruptible", True, where, errors),
        cancel_window=min(1.0, _num(data, "cancel_window", 0.5, where, errors)),
        dash_cancel=_flag(data, "dash_cancel", False, where, errors),
        rehit=_num(data, "rehit", 0.0, where, errors),
    )
    return spec if len(errors) == before else None


def _parse_modifiers(raw: Any, where: str, errors: list[str], known_stats: Collection[str] | None) -> tuple[Modifier, ...]:
    if not isinstance(raw, list):
        errors.append(f"{where}: 'modifiers' must be a list")
        return ()
    result = []
    for entry in raw:
        try:
            result.append(Modifier.from_config(entry, known_stats))
        except ValueError as exc:
            errors.append(f"{where}: {exc}")
    return tuple(result)


def _parse_effects(raw: Any, where: str, errors: list[str]) -> tuple[Mapping[str, Any], ...]:
    if not isinstance(raw, list):
        errors.append(f"{where}: 'effects' must be a list")
        return ()
    for i, entry in enumerate(raw):
        errors.extend(validate_effect(entry, f"{where} effect #{i + 1}"))
    return tuple(strip_comments(e) for e in raw if isinstance(e, Mapping))


def parse_weapon(weapon_id: str, data: Mapping[str, Any], errors: list[str],
                 known_stats: Collection[str] | None = None,
                 known_pools: Collection[str] | None = None) -> WeaponSpec | None:
    where = f"weapon {weapon_id!r}"
    before = len(errors)
    unknown = set(data) - WEAPON_FIELDS
    if unknown:
        errors.append(f"{where}: unknown field(s) {', '.join(sorted(unknown))}")

    moves: dict[str, MoveSpec] = {}
    raw_moves = data.get("moves")
    if not isinstance(raw_moves, Mapping) or not raw_moves:
        errors.append(f"{where}: 'moves' must be a non-empty object")
        raw_moves = {}
    for move_name, move_data in raw_moves.items():
        spec = parse_move(move_name, move_data, f"{where} move {move_name!r}", errors, known_pools)
        if spec is not None:
            moves[move_name] = spec
    for move in moves.values():
        if move.combo_next is not None and move.combo_next not in raw_moves:
            errors.append(f"{where} move {move.name!r}: combo leads to unknown move {move.combo_next!r}")

    inputs: dict[str, tuple[str, ...]] = {}
    raw_inputs = data.get("inputs")
    if not isinstance(raw_inputs, Mapping) or not raw_inputs:
        errors.append(f"{where}: 'inputs' must map actions to lists of moves")
        raw_inputs = {}
    for action, candidates in raw_inputs.items():
        if action not in ATTACK_ACTIONS:
            errors.append(f"{where}: input {action!r} must be one of {', '.join(ATTACK_ACTIONS)}")
            continue
        if isinstance(candidates, str):
            candidates = [candidates]
        if not isinstance(candidates, list) or not candidates:
            errors.append(f"{where}: input {action!r} must list at least one move")
            continue
        for move_name in candidates:
            if move_name not in raw_moves:
                errors.append(f"{where}: input {action!r} uses unknown move {move_name!r}")
        inputs[action] = tuple(candidates)

    color = data.get("color", [255, 255, 255])
    if not is_color(color):
        errors.append(f"{where}: 'color' must be [r, g, b]")
        color = [255, 255, 255]

    weapon = WeaponSpec(
        id=weapon_id,
        name=str(data.get("name", weapon_id.replace("_", " ").title())),
        moves=moves,
        inputs=inputs,
        modifiers=_parse_modifiers(data.get("modifiers", []), where, errors, known_stats),
        effects=_parse_effects(data.get("effects", []), where, errors),
        color=tuple(color),
        description=str(data.get("description", "")),
    )
    return weapon if len(errors) == before else None


def parse_accessory(accessory_id: str, data: Any, errors: list[str],
                    known_stats: Collection[str] | None = None) -> AccessorySpec | None:
    from .movement import ABILITIES  # local import: movement doesn't depend on items

    where = f"accessory {accessory_id!r}"
    if not isinstance(data, Mapping):
        errors.append(f"{where}: must be an object")
        return None
    data = strip_comments(data)
    before = len(errors)
    unknown = set(data) - ACCESSORY_FIELDS
    if unknown:
        errors.append(f"{where}: unknown field(s) {', '.join(sorted(unknown))}")
    abilities = data.get("abilities", [])
    if not isinstance(abilities, list) or not all(isinstance(a, str) for a in abilities):
        errors.append(f"{where}: 'abilities' must be a list of names")
        abilities = []
    for ability in abilities:
        if ability not in ABILITIES:
            errors.append(f"{where}: unknown ability {ability!r} (known: {', '.join(sorted(ABILITIES))})")
    accessory = AccessorySpec(
        id=accessory_id,
        name=str(data.get("name", accessory_id.replace("_", " ").title())),
        modifiers=_parse_modifiers(data.get("modifiers", []), where, errors, known_stats),
        abilities=tuple(abilities),
        effects=_parse_effects(data.get("effects", []), where, errors),
        description=str(data.get("description", "")),
    )
    return accessory if len(errors) == before else None


def parse_items(
    data: Any,
    known_stats: Collection[str] | None = None,
    known_pools: Collection[str] | None = None,
) -> ItemCatalog:
    """Validate raw (JSON-decoded) item data and build an :class:`ItemCatalog`.

    ``known_stats`` / ``known_pools`` (from the player configuration) let the
    validator catch typos in modifiers and costs.
    """
    if not isinstance(data, Mapping):
        raise ItemConfigError(["the top level must be an object"])
    unknown = {k for k in data if not k.startswith("_")} - {"weapons", "accessories"}
    if unknown:
        raise ItemConfigError([f"unknown top-level key(s): {', '.join(sorted(unknown))}"])
    raw_weapons = data.get("weapons", {})
    raw_accessories = data.get("accessories", {})
    if not isinstance(raw_weapons, Mapping) or not isinstance(raw_accessories, Mapping):
        raise ItemConfigError(["'weapons' and 'accessories' must be objects"])
    raw_weapons = {k: v for k, v in raw_weapons.items() if not k.startswith("_")}
    raw_accessories = {k: v for k, v in raw_accessories.items() if not k.startswith("_")}

    errors: list[str] = []
    weapons: dict[str, WeaponSpec] = {}
    for weapon_id in raw_weapons:
        try:
            resolved = strip_comments(resolve_extends(weapon_id, raw_weapons, "weapon", ItemConfigError))
        except ItemConfigError as exc:
            errors.extend(exc.problems)
            continue
        weapon = parse_weapon(weapon_id, resolved, errors, known_stats, known_pools)
        if weapon is not None:
            weapons[weapon_id] = weapon

    accessories: dict[str, AccessorySpec] = {}
    for accessory_id, raw in raw_accessories.items():
        accessory = parse_accessory(accessory_id, raw, errors, known_stats)
        if accessory is not None:
            accessories[accessory_id] = accessory

    if errors:
        raise ItemConfigError(errors)
    return ItemCatalog(weapons, accessories)


def load_items(
    path: StrPath = DEFAULT_ITEMS_PATH,
    known_stats: Collection[str] | None = None,
    known_pools: Collection[str] | None = None,
) -> ItemCatalog:
    return parse_items(load_json(path, ItemConfigError), known_stats, known_pools)
