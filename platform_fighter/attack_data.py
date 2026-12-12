"""Simple attack definitions, as used by enemies in ``enemies.json``.

(The player's weapons use the richer move format in ``items.json``; see
:mod:`platform_fighter.items`.)
"""

from __future__ import annotations

from typing import Any, Mapping, TypedDict


class _RequiredAttackFields(TypedDict):
    offset: tuple[int, int]
    size: tuple[int, int]
    damage: int
    duration: float
    cooldown: float


class AttackDefinition(_RequiredAttackFields, total=False):
    """Configuration for one attack.

    Required:
        offset    hitbox position relative to the owner's centre (x mirrored by facing)
        size      hitbox width/height in pixels
        damage    damage dealt to each target (once per attack)
        duration  seconds the hitbox stays active
        cooldown  minimum seconds between two uses

    Optional (projectiles):
        velocity  pixels/second; a non-zero velocity turns the attack into a
                  projectile whose x component follows the owner's facing
        aim       if true, the projectile flies toward the target instead,
                  at the speed given by ``velocity``
        count     number of projectiles fired at once (default 1)
        spread    total fan angle in degrees shared by ``count`` projectiles
        knockback [x, y] push given to the target (x away from the attacker)
        hitstun   seconds the target reels and can't act
    """

    velocity: tuple[float, float]
    aim: bool
    count: int
    spread: float
    knockback: tuple[float, float]
    hitstun: float


REQUIRED_ATTACK_FIELDS = ("offset", "size", "damage", "duration", "cooldown")
OPTIONAL_ATTACK_FIELDS = ("velocity", "aim", "count", "spread", "knockback", "hitstun")


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_pair(value: Any) -> bool:
    return isinstance(value, (list, tuple)) and len(value) == 2 and all(map(_is_number, value))


def validate_attack(name: str, data: Mapping[str, Any]) -> list[str]:
    """Return a list of human-readable problems with an attack definition."""
    if not isinstance(data, Mapping):
        return [f"attack {name!r} must be an object"]
    errors = [f"attack {name!r} is missing {key!r}" for key in REQUIRED_ATTACK_FIELDS if key not in data]
    unknown = set(data) - set(REQUIRED_ATTACK_FIELDS) - set(OPTIONAL_ATTACK_FIELDS)
    unknown = {key for key in unknown if not key.startswith("_")}
    if unknown:
        errors.append(f"attack {name!r} has unknown field(s): {', '.join(sorted(unknown))}")
    for key in ("offset", "size", "velocity", "knockback"):
        if key in data and not _is_pair(data[key]):
            errors.append(f"attack {name!r}: {key!r} must be a pair of numbers")
    if "size" in data and _is_pair(data["size"]) and min(data["size"]) <= 0:
        errors.append(f"attack {name!r}: 'size' must be positive")
    for key in ("damage", "duration", "cooldown"):
        if key in data and (not _is_number(data[key]) or data[key] <= 0):
            errors.append(f"attack {name!r}: {key!r} must be a positive number")
    if "count" in data and (not isinstance(data["count"], int) or data["count"] < 1):
        errors.append(f"attack {name!r}: 'count' must be an integer >= 1")
    if "hitstun" in data and (not _is_number(data["hitstun"]) or data["hitstun"] < 0):
        errors.append(f"attack {name!r}: 'hitstun' must be a number >= 0")
    if "spread" in data and (not _is_number(data["spread"]) or data["spread"] < 0):
        errors.append(f"attack {name!r}: 'spread' must be a number >= 0")
    if "aim" in data and not isinstance(data["aim"], bool):
        errors.append(f"attack {name!r}: 'aim' must be true or false")
    if data.get("aim") and not _is_pair(data.get("velocity")):
        errors.append(f"attack {name!r}: 'aim' needs a 'velocity' to know the projectile speed")
    return errors


def normalise_attack(data: Mapping[str, Any]) -> AttackDefinition:
    """Convert JSON lists to tuples so definitions behave like the Python ones."""
    result: dict[str, Any] = {k: v for k, v in data.items() if not k.startswith("_")}
    for key in ("offset", "size", "velocity", "knockback"):
        if key in result:
            result[key] = tuple(result[key])
    return result  # type: ignore[return-value]
