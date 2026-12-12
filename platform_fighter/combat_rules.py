"""Extension points of the combat system.

Weapons in ``items.json`` are built from four kinds of named building
blocks, each kept in a registry here:

* **requirements** - when a move may start (``"requires": {"in_air": true}``)
* **scalers**      - damage multipliers (``"scaling": [{"type": "fall_speed", ...}]``)
* **shapes**       - hitbox geometry over time (``"shape": "arc"``)
* **effects**      - reactions to events (``{"on": "hit", "type": "heal", ...}``)

Adding a new one is a decorated function; it is immediately usable from
JSON and known to the validator. For example, a mace that hits harder the
faster its wielder is falling uses the built-in ``fall_speed`` scaler.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable, Mapping

from .config_tools import is_number, is_pair

if TYPE_CHECKING:  # pragma: no cover
    from .entities import Entity
    from .input import InputTracker
    from .pools import Pools
    from .stats import Stats


# ---------------------------------------------------------------------------
# Contexts
# ---------------------------------------------------------------------------
@dataclass
class CombatContext:
    """What a requirement, scaler or effect may look at."""

    owner: "Entity"
    pools: "Pools | None" = None
    stats: "Stats | None" = None
    input: "InputTracker | None" = None
    target: "Entity | None" = None
    # Information about the move being performed (if any).
    charge: float = 0.0  # 0..1, how long the move was charged
    peak_fall_speed: float = 0.0  # fastest downward speed during the move
    damage: int = 0  # damage dealt (effects) or base damage (scalers)

    def pool_fraction(self, name: str) -> float:
        if name == "health":
            return self.owner.health / self.owner.max_health if self.owner.max_health else 0.0
        if self.pools is None or name not in self.pools:
            return 0.0
        return self.pools[name].fraction


# ---------------------------------------------------------------------------
# Registries
# ---------------------------------------------------------------------------
@dataclass
class Rule:
    fn: Callable[..., Any]
    value_type: Any = None  # for requirements: expected JSON type
    params: frozenset[str] = frozenset()
    required: frozenset[str] = frozenset()


REQUIREMENTS: dict[str, Rule] = {}
SCALERS: dict[str, Rule] = {}
SHAPES: dict[str, Rule] = {}
EFFECTS: dict[str, Rule] = {}
EFFECT_EVENTS = ("hit", "hurt", "kill")


def requirement(name: str, value_type: Any = bool):
    """Register ``fn(ctx, value) -> bool`` usable in a move's ``requires``."""

    def register(fn):
        REQUIREMENTS[name] = Rule(fn, value_type)
        return fn

    return register


def scaler(name: str, params: set[str] = frozenset(), required: set[str] = frozenset()):
    """Register ``fn(ctx, params) -> multiplier`` usable in a move's ``scaling``."""

    def register(fn):
        SCALERS[name] = Rule(fn, None, frozenset(params) | {"type"}, frozenset(required))
        return fn

    return register


def shape(name: str, params: set[str] = frozenset(), required: set[str] = frozenset()):
    """Register ``fn(params, start, end) -> list[TimedBox]`` usable as a hitbox shape."""

    def register(fn):
        SHAPES[name] = Rule(fn, None, frozenset(params), frozenset(required))
        return fn

    return register


def effect(name: str, params: set[str] = frozenset(), required: set[str] = frozenset()):
    """Register ``fn(ctx, params) -> None`` usable in ``effects`` lists."""

    def register(fn):
        EFFECTS[name] = Rule(fn, None, frozenset(params) | {"type", "on"}, frozenset(required))
        return fn

    return register


# ---------------------------------------------------------------------------
# Requirements
# ---------------------------------------------------------------------------
def _held(ctx: CombatContext, action: str) -> bool:
    return bool(ctx.input and ctx.input.held(action))


@requirement("on_ground")
def _on_ground(ctx: CombatContext, value: bool) -> bool:
    return ctx.owner.on_ground == value


@requirement("in_air")
def _in_air(ctx: CombatContext, value: bool) -> bool:
    return (not ctx.owner.on_ground) == value


@requirement("holding_down")
def _holding_down(ctx: CombatContext, value: bool) -> bool:
    return _held(ctx, "down") == value


@requirement("holding_up")
def _holding_up(ctx: CombatContext, value: bool) -> bool:
    return _held(ctx, "up") == value


@requirement("moving")
def _moving(ctx: CombatContext, value: bool) -> bool:
    return (abs(ctx.owner.vel.x) > 20) == value


@requirement("min_fall_speed", float)
def _min_fall_speed(ctx: CombatContext, value: float) -> bool:
    return ctx.owner.vel.y >= value


@requirement("health_below", float)
def _health_below(ctx: CombatContext, value: float) -> bool:
    return ctx.owner.health < value * ctx.owner.max_health


@requirement("pool_at_least", dict)
def _pool_at_least(ctx: CombatContext, value: Mapping[str, float]) -> bool:
    if ctx.pools is None:
        return False
    return all(name in ctx.pools and ctx.pools[name].current + 1e-9 >= amount for name, amount in value.items())


# ---------------------------------------------------------------------------
# Scalers (damage multipliers)
# ---------------------------------------------------------------------------
def _capped(value: float, params: Mapping[str, Any]) -> float:
    return min(value, params["max"]) if "max" in params else value


@scaler("fall_speed", {"per", "bonus", "max"}, {"bonus"})
def _fall_speed(ctx: CombatContext, params: Mapping[str, Any]) -> float:
    """+``bonus`` damage (as a fraction) per ``per`` px/s of falling speed,
    using the fastest fall during the move. ``max`` caps the multiplier."""
    per = params.get("per", 100.0)
    return _capped(1.0 + params["bonus"] * max(0.0, ctx.peak_fall_speed) / per, params)


@scaler("speed", {"per", "bonus", "max"}, {"bonus"})
def _speed(ctx: CombatContext, params: Mapping[str, Any]) -> float:
    """+``bonus`` per ``per`` px/s of horizontal speed when the hit lands."""
    per = params.get("per", 100.0)
    return _capped(1.0 + params["bonus"] * abs(ctx.owner.vel.x) / per, params)


@scaler("charge", {"bonus"}, {"bonus"})
def _charge(ctx: CombatContext, params: Mapping[str, Any]) -> float:
    """Fully charged moves deal ``1 + bonus`` times damage."""
    return 1.0 + params["bonus"] * ctx.charge


@scaler("pool_fraction", {"pool", "bonus"}, {"pool", "bonus"})
def _pool_fraction(ctx: CombatContext, params: Mapping[str, Any]) -> float:
    """Scales with how full a pool (or ``"health"``) is."""
    return 1.0 + params["bonus"] * ctx.pool_fraction(params["pool"])


@scaler("missing_health", {"bonus"}, {"bonus"})
def _missing_health(ctx: CombatContext, params: Mapping[str, Any]) -> float:
    """Berserker-style: stronger the more hurt the wielder is."""
    return 1.0 + params["bonus"] * (1.0 - ctx.pool_fraction("health"))


@scaler("airborne", {"bonus"}, {"bonus"})
def _airborne(ctx: CombatContext, params: Mapping[str, Any]) -> float:
    return 1.0 + params["bonus"] if not ctx.owner.on_ground else 1.0


# ---------------------------------------------------------------------------
# Shapes (hitbox geometry over the active window)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class TimedBox:
    """A rectangle active from ``start`` to ``end`` seconds after the move's
    active phase begins. ``center`` is relative to the owner's centre with x
    pointing the way the owner faces."""

    start: float
    end: float
    center: tuple[float, float]
    size: tuple[int, int]

    @property
    def attack_offset(self) -> tuple[float, float]:
        """The near-edge offset used by :class:`~platform_fighter.attacks.Attack`."""
        return (self.center[0] - self.size[0] / 2, self.center[1] - self.size[1] / 2)


@shape("rect", {"offset", "size"}, {"offset", "size"})
def _rect(params: Mapping[str, Any], start: float, end: float) -> list[TimedBox]:
    """``offset`` is the near top corner (like enemy attacks), ``size`` [w, h]."""
    (ox, oy), (w, h) = params["offset"], params["size"]
    return [TimedBox(start, end, (ox + w / 2, oy + h / 2), (int(w), int(h)))]


@shape("arc", {"center", "radius", "from", "to", "segments", "size", "sweep"}, {"radius", "from", "to"})
def _arc(params: Mapping[str, Any], start: float, end: float) -> list[TimedBox]:
    """A swing: ``segments`` boxes along a circle of ``radius`` around
    ``center``, from angle ``from`` to ``to`` (degrees; 0 = forward,
    -90 = up, 90 = down). With ``sweep`` (default) the boxes light up one
    after another across the active window, like a blade moving."""
    cx, cy = params.get("center", (0, 0))
    radius = params["radius"]
    a0, a1 = params["from"], params["to"]
    segments = max(1, int(params.get("segments", 4)))
    w, h = params.get("size", (20, 20))
    sweep = params.get("sweep", True)
    boxes = []
    span = end - start
    for i in range(segments):
        t = i / (segments - 1) if segments > 1 else 0.5
        angle = math.radians(a0 + (a1 - a0) * t)
        center = (cx + radius * math.cos(angle), cy + radius * math.sin(angle))
        if sweep and segments > 1:
            # Each segment is lit for a slice of the window (with overlap so
            # the blade never has gaps).
            slice_ = span / segments
            box_start = start + i * slice_
            box_end = min(end, box_start + slice_ * 1.75)
        else:
            box_start, box_end = start, end
        boxes.append(TimedBox(box_start, box_end, center, (int(w), int(h))))
    return boxes


# ---------------------------------------------------------------------------
# Effects (reactions to hit / hurt / kill events)
# ---------------------------------------------------------------------------
@effect("restore", {"pool", "amount"}, {"pool", "amount"})
def _restore(ctx: CombatContext, params: Mapping[str, Any]) -> None:
    """Add ``amount`` to a pool (``"health"`` heals)."""
    if params["pool"] == "health":
        ctx.owner.heal(params["amount"])
    elif ctx.pools is not None and params["pool"] in ctx.pools:
        ctx.pools[params["pool"]].gain(params["amount"])


@effect("heal", {"amount", "fraction"})
def _heal(ctx: CombatContext, params: Mapping[str, Any]) -> None:
    """Heal a flat ``amount`` and/or a ``fraction`` of the damage dealt."""
    amount = params.get("amount", 0) + params.get("fraction", 0.0) * ctx.damage
    ctx.owner.heal(amount)


# ---------------------------------------------------------------------------
# Validation helpers (used by the item / player loaders)
# ---------------------------------------------------------------------------
def _check_params(kind: str, registry: Mapping[str, Rule], name: Any, params: Mapping[str, Any], where: str) -> list[str]:
    if name not in registry:
        return [f"{where}: unknown {kind} {name!r} (known: {', '.join(sorted(registry))})"]
    rule = registry[name]
    keys = {k for k in params if not k.startswith("_")}
    errors = []
    unknown = keys - rule.params
    if unknown:
        errors.append(f"{where}: {kind} {name!r} has no parameter(s) {', '.join(sorted(unknown))}")
    missing = rule.required - keys
    if missing:
        errors.append(f"{where}: {kind} {name!r} needs {', '.join(sorted(missing))}")
    for key, value in params.items():
        if key in ("type", "on", "pool", "sweep") or key.startswith("_"):
            continue
        if key in ("offset", "size", "center"):
            if not is_pair(value):
                errors.append(f"{where}: {key!r} must be a pair of numbers")
        elif not is_number(value):
            errors.append(f"{where}: {key!r} must be a number")
    if "sweep" in params and not isinstance(params["sweep"], bool):
        errors.append(f"{where}: 'sweep' must be true or false")
    return errors


def validate_requirements(requires: Any, where: str) -> list[str]:
    if not isinstance(requires, Mapping):
        return [f"{where}: 'requires' must be an object"]
    errors = []
    for name, value in requires.items():
        if name.startswith("_"):
            continue
        rule = REQUIREMENTS.get(name)
        if rule is None:
            errors.append(f"{where}: unknown requirement {name!r} (known: {', '.join(sorted(REQUIREMENTS))})")
        elif rule.value_type is bool and not isinstance(value, bool):
            errors.append(f"{where}: requirement {name!r} expects true/false")
        elif rule.value_type is float and not is_number(value):
            errors.append(f"{where}: requirement {name!r} expects a number")
        elif rule.value_type is dict and not (
            isinstance(value, Mapping) and all(is_number(v) for v in value.values())
        ):
            errors.append(f"{where}: requirement {name!r} expects an object of numbers")
    return errors


def validate_scaler(data: Any, where: str) -> list[str]:
    if not isinstance(data, Mapping):
        return [f"{where}: each scaling entry must be an object"]
    return _check_params("scaler", SCALERS, data.get("type"), data, where)


def validate_shape(name: Any, params: Mapping[str, Any], where: str) -> list[str]:
    return _check_params("shape", SHAPES, name, params, where)


def validate_effect(data: Any, where: str) -> list[str]:
    if not isinstance(data, Mapping):
        return [f"{where}: each effect must be an object"]
    errors = []
    if data.get("on") not in EFFECT_EVENTS:
        errors.append(f"{where}: effect 'on' must be one of {', '.join(EFFECT_EVENTS)}")
    return errors + _check_params("effect", EFFECTS, data.get("type"), data, where)


def run_effects(effects, event: str, ctx: CombatContext) -> None:
    """Run every effect listening for ``event``."""
    for spec in effects:
        if spec.get("on") == event:
            EFFECTS[spec["type"]].fn(ctx, spec)
