"""The player's resource inventory.

Resources are plain string names (``"scrap"``, ``"iron"``...) mapped to
non-negative counts. They don't do anything yet; the API already covers what
a crafting system will need (``has`` / ``remove_all``).
"""

from __future__ import annotations

from typing import Iterator, Mapping


class Inventory:
    """A bag of named, countable resources."""

    def __init__(self, contents: Mapping[str, int] | None = None) -> None:
        self._counts: dict[str, int] = {}
        if contents:
            self.add_all(contents)

    # -- queries ---------------------------------------------------------
    def count(self, resource: str) -> int:
        return self._counts.get(resource, 0)

    def has(self, requirements: Mapping[str, int]) -> bool:
        """Return whether every ``resource: amount`` requirement is met."""
        return all(self.count(name) >= amount for name, amount in requirements.items())

    @property
    def total(self) -> int:
        return sum(self._counts.values())

    def as_dict(self) -> dict[str, int]:
        """A sorted copy of the contents, safe to mutate."""
        return dict(sorted(self._counts.items()))

    def __contains__(self, resource: object) -> bool:
        return self.count(resource) > 0 if isinstance(resource, str) else False

    def __iter__(self) -> Iterator[tuple[str, int]]:
        return iter(self.as_dict().items())

    def __len__(self) -> int:
        return len(self._counts)

    def __repr__(self) -> str:
        return f"Inventory({self.as_dict()!r})"

    # -- mutation --------------------------------------------------------
    def add(self, resource: str, amount: int = 1) -> None:
        if not resource:
            raise ValueError("Resource name cannot be empty.")
        if amount < 0:
            raise ValueError(f"Cannot add a negative amount of {resource!r}.")
        if amount:
            self._counts[resource] = self.count(resource) + amount

    def add_all(self, resources: Mapping[str, int]) -> None:
        for name, amount in resources.items():
            self.add(name, amount)

    def remove(self, resource: str, amount: int = 1) -> bool:
        """Remove ``amount`` of ``resource``; returns ``False`` (and changes
        nothing) if there isn't enough."""
        if amount < 0:
            raise ValueError(f"Cannot remove a negative amount of {resource!r}.")
        if self.count(resource) < amount:
            return False
        remaining = self.count(resource) - amount
        if remaining:
            self._counts[resource] = remaining
        else:
            self._counts.pop(resource, None)
        return True

    def remove_all(self, requirements: Mapping[str, int]) -> bool:
        """Atomically remove several resources (all or nothing)."""
        if not self.has(requirements):
            return False
        for name, amount in requirements.items():
            self.remove(name, amount)
        return True

    def clear(self) -> None:
        self._counts.clear()
