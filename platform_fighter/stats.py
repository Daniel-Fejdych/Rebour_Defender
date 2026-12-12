"""Character statistics with stackable modifiers.

A stat's value is ``(base + sum of adds) * product of multipliers``. Modifiers
are grouped by *source* (``"weapon"``, ``"accessory:feather_charm"``...), so
equipping or removing an item is a single :meth:`Stats.set_source` /
:meth:`Stats.remove_source` call and can never leave stale bonuses behind.

Example: a crafted accessory granting a permanent double jump is just
``Modifier("air_jumps", add=1)``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Collection, Iterable, Iterator, Mapping

from .config_tools import is_number


@dataclass(frozen=True)
class Modifier:
    """Change ``stat`` by ``add`` (flat) and ``mul`` (multiplier)."""

    stat: str
    add: float = 0.0
    mul: float = 1.0

    @classmethod
    def from_config(cls, data: Any, known_stats: Collection[str] | None = None) -> "Modifier":
        """Build from ``{"stat": "air_jumps", "add": 1}`` / ``{"stat": ..., "mul": 1.1}``."""
        if not isinstance(data, Mapping):
            raise ValueError(f"A modifier must be an object, got {data!r}.")
        unknown = {k for k in data if not k.startswith("_")} - {"stat", "add", "mul"}
        if unknown:
            raise ValueError(f"Unknown modifier field(s): {', '.join(sorted(unknown))}.")
        stat = data.get("stat")
        if not isinstance(stat, str) or not stat:
            raise ValueError("A modifier needs a 'stat' name.")
        if known_stats is not None and stat not in known_stats:
            raise ValueError(f"Unknown stat {stat!r} in modifier.")
        add = data.get("add", 0.0)
        mul = data.get("mul", 1.0)
        if not is_number(add) or not is_number(mul):
            raise ValueError(f"Modifier for {stat!r}: 'add' and 'mul' must be numbers.")
        if "add" not in data and "mul" not in data:
            raise ValueError(f"Modifier for {stat!r} needs 'add' and/or 'mul'.")
        return cls(stat, float(add), float(mul))


class Stats:
    """A set of named numeric stats plus modifiers from named sources."""

    def __init__(self, base: Mapping[str, float]) -> None:
        self._base = {name: float(value) for name, value in base.items()}
        self._sources: dict[str, tuple[Modifier, ...]] = {}
        self._cache: dict[str, float] = {}

    # -- queries ---------------------------------------------------------
    def get(self, name: str) -> float:
        if name not in self._base:
            raise KeyError(f"Unknown stat {name!r}.")
        if name not in self._cache:
            add = 0.0
            mul = 1.0
            for modifiers in self._sources.values():
                for modifier in modifiers:
                    if modifier.stat == name:
                        add += modifier.add
                        mul *= modifier.mul
            self._cache[name] = (self._base[name] + add) * mul
        return self._cache[name]

    __getitem__ = get

    def int(self, name: str) -> int:
        """The stat rounded to the nearest whole number (e.g. ``air_jumps``)."""
        return int(round(self.get(name)))

    def base(self, name: str) -> float:
        return self._base[name]

    def __contains__(self, name: object) -> bool:
        return name in self._base

    def __iter__(self) -> Iterator[str]:
        return iter(self._base)

    @property
    def names(self) -> frozenset[str]:
        return frozenset(self._base)

    @property
    def sources(self) -> dict[str, tuple[Modifier, ...]]:
        return dict(self._sources)

    # -- mutation --------------------------------------------------------
    def set_base(self, name: str, value: float) -> None:
        self._base[name] = float(value)
        self._cache.clear()

    def set_source(self, source: str, modifiers: Iterable[Modifier]) -> None:
        """Replace every modifier from ``source`` (an empty list removes it)."""
        modifiers = tuple(modifiers)
        for modifier in modifiers:
            if modifier.stat not in self._base:
                raise KeyError(f"Modifier from {source!r} targets unknown stat {modifier.stat!r}.")
        if modifiers:
            self._sources[source] = modifiers
        else:
            self._sources.pop(source, None)
        self._cache.clear()

    def remove_source(self, source: str) -> None:
        self.set_source(source, ())

    def snapshot(self) -> dict[str, float]:
        """Current final values of every stat (handy for debugging / HUDs)."""
        return {name: self.get(name) for name in self._base}
