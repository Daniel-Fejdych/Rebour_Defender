"""Drop tables: what resources an enemy leaves behind when it dies."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping


@dataclass(frozen=True)
class Drop:
    """``chance`` to drop between ``minimum`` and ``maximum`` of ``resource``."""

    resource: str
    minimum: int = 1
    maximum: int = 1
    chance: float = 1.0

    @classmethod
    def from_config(cls, data: Mapping[str, Any]) -> "Drop":
        """Build from ``{"resource": "scrap", "amount": 2 | [1, 3], "chance": 0.5}``."""
        if not isinstance(data, Mapping):
            raise ValueError(f"A drop must be an object, got {data!r}.")
        unknown = set(data) - {"resource", "amount", "chance"}
        if unknown:
            raise ValueError(f"Unknown drop field(s): {', '.join(sorted(unknown))}.")
        resource = data.get("resource")
        if not isinstance(resource, str) or not resource:
            raise ValueError("A drop needs a non-empty 'resource' name.")
        amount = data.get("amount", 1)
        if isinstance(amount, int) and not isinstance(amount, bool):
            low = high = amount
        elif (
            isinstance(amount, (list, tuple))
            and len(amount) == 2
            and all(isinstance(v, int) and not isinstance(v, bool) for v in amount)
        ):
            low, high = amount
        else:
            raise ValueError(f"Drop amount for {resource!r} must be an int or [min, max].")
        if low < 0 or high < low:
            raise ValueError(f"Invalid drop amount range for {resource!r}: {amount!r}.")
        chance = data.get("chance", 1.0)
        if not isinstance(chance, (int, float)) or not 0.0 <= chance <= 1.0:
            raise ValueError(f"Drop chance for {resource!r} must be between 0 and 1.")
        return cls(resource, low, high, float(chance))


def roll_drops(drops: Iterable[Drop], rng: Callable[[], float]) -> dict[str, int]:
    """Roll every drop once; ``rng`` returns floats in ``[0, 1)``."""
    result: dict[str, int] = {}
    for drop in drops:
        if drop.chance < 1.0 and rng() >= drop.chance:
            continue
        span = drop.maximum - drop.minimum
        amount = drop.minimum + min(span, int(rng() * (span + 1))) if span else drop.minimum
        if amount > 0:
            result[drop.resource] = result.get(drop.resource, 0) + amount
    return result


def format_resources(resources: Mapping[str, int]) -> str:
    """``{"scrap": 3, "iron": 1}`` -> ``"+1 iron, +3 scrap"``."""
    return ", ".join(f"+{amount} {name}" for name, amount in sorted(resources.items()))
