"""Resource pools such as stamina, mana and rage.

Every pool is described by a :class:`PoolSpec` in ``player.json``: which stat
sets its maximum, which stat regenerates it per second (negative values make
it decay, like rage), how long regeneration pauses after spending, and how
full it starts. Adding a new resource (say "focus") is purely configuration.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Collection, Iterator, Mapping

from .config_tools import is_color, is_number
from .stats import Stats


@dataclass(frozen=True)
class PoolSpec:
    name: str
    max_stat: str
    regen_stat: str | None = None
    regen_delay: float = 0.0
    start: float | str = "full"  # "full", "empty" or a number
    color: tuple[int, int, int] = (200, 200, 200)

    @classmethod
    def from_config(cls, name: str, data: Any, known_stats: Collection[str]) -> "PoolSpec":
        if not isinstance(data, Mapping):
            raise ValueError(f"pool {name!r} must be an object")
        unknown = {k for k in data if not k.startswith("_")} - {"max", "regen", "regen_delay", "start", "color"}
        if unknown:
            raise ValueError(f"pool {name!r} has unknown field(s): {', '.join(sorted(unknown))}")
        max_stat = data.get("max")
        if max_stat not in known_stats:
            raise ValueError(f"pool {name!r}: 'max' must name a stat, got {max_stat!r}")
        regen = data.get("regen")
        if regen is not None and regen not in known_stats:
            raise ValueError(f"pool {name!r}: 'regen' must name a stat, got {regen!r}")
        delay = data.get("regen_delay", 0.0)
        if not is_number(delay) or delay < 0:
            raise ValueError(f"pool {name!r}: 'regen_delay' must be a number >= 0")
        start = data.get("start", "full")
        if start not in ("full", "empty") and not (is_number(start) and start >= 0):
            raise ValueError(f"pool {name!r}: 'start' must be 'full', 'empty' or a number >= 0")
        color = data.get("color", [200, 200, 200])
        if not is_color(color):
            raise ValueError(f"pool {name!r}: 'color' must be [r, g, b]")
        return cls(name, max_stat, regen, float(delay), start, tuple(color))


class Pool:
    """A bounded resource that can be spent, gained and regenerated."""

    def __init__(self, spec: PoolSpec, stats: Stats) -> None:
        self.spec = spec
        self.stats = stats
        self.since_spent = spec.regen_delay  # regen is active from the start
        self.current = 0.0
        self.reset()

    @property
    def name(self) -> str:
        return self.spec.name

    @property
    def maximum(self) -> float:
        return max(0.0, self.stats.get(self.spec.max_stat))

    @property
    def fraction(self) -> float:
        return self.current / self.maximum if self.maximum > 0 else 0.0

    def reset(self) -> None:
        start = self.spec.start
        if start == "full":
            self.current = self.maximum
        elif start == "empty":
            self.current = 0.0
        else:
            self.current = min(float(start), self.maximum)

    def update(self, dt: float) -> None:
        """Regenerate (or decay, for negative rates) once ``regen_delay``
        seconds have passed since the last change against that direction."""
        self.since_spent += dt
        if self.spec.regen_stat and self.since_spent >= self.spec.regen_delay:
            self.current += self._regen_rate() * dt
        self.current = min(max(self.current, 0.0), self.maximum)

    def can_afford(self, amount: float) -> bool:
        return self.current + 1e-9 >= amount

    def spend(self, amount: float) -> bool:
        if amount <= 0:
            return True
        if not self.can_afford(amount):
            return False
        self.current = max(0.0, self.current - amount)
        if self._regen_rate() > 0:
            # Regenerating pools (stamina) pause after being spent.
            self.since_spent = 0.0
        return True

    def gain(self, amount: float) -> None:
        self.current = min(max(self.current + amount, 0.0), self.maximum)
        if amount > 0 and self._regen_rate() < 0:
            # Decaying pools (rage) pause their decay after being topped up.
            self.since_spent = 0.0

    def _regen_rate(self) -> float:
        return self.stats.get(self.spec.regen_stat) if self.spec.regen_stat else 0.0


class Pools:
    """All of a character's pools, by name."""

    def __init__(self, specs: Mapping[str, PoolSpec] | Iterator[PoolSpec] | Any, stats: Stats) -> None:
        specs = specs.values() if isinstance(specs, Mapping) else specs
        self._pools = {spec.name: Pool(spec, stats) for spec in specs}

    def __getitem__(self, name: str) -> Pool:
        return self._pools[name]

    def __contains__(self, name: object) -> bool:
        return name in self._pools

    def __iter__(self) -> Iterator[Pool]:
        return iter(self._pools.values())

    def get(self, name: str) -> Pool | None:
        return self._pools.get(name)

    def update(self, dt: float) -> None:
        for pool in self._pools.values():
            pool.update(dt)

    def can_afford(self, costs: Mapping[str, float]) -> bool:
        return all(name in self._pools and self._pools[name].can_afford(amount) for name, amount in costs.items())

    def spend_all(self, costs: Mapping[str, float]) -> bool:
        """Spend several costs atomically (all or nothing)."""
        if not self.can_afford(costs):
            return False
        for name, amount in costs.items():
            self._pools[name].spend(amount)
        return True

    def reset(self) -> None:
        for pool in self._pools.values():
            pool.reset()

    def snapshot(self) -> dict[str, float]:
        return {name: pool.current for name, pool in self._pools.items()}

    def restore(self, values: Mapping[str, float]) -> None:
        for name, value in values.items():
            if name in self._pools:
                pool = self._pools[name]
                pool.current = min(max(float(value), 0.0), pool.maximum)
