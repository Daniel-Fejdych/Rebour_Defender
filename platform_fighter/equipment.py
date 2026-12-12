
"""What the player carries: weapons, accessories and permanent upgrades.
Equipping applies each item's stat modifiers under its own source name
(``"weapon"``, ``"accessory:<id>"``, ``"upgrade:<id>"``), so unequipping
removes exactly what it added. Accessories can also grant movement
abilities and add effects. Crafting uses ``give_weapon``,
``give_accessory`` and ``add_upgrade``.
"""
from __future__ import annotations
from typing import Any, Callable, Iterable, Mapping
from .items import AccessorySpec, ItemCatalog, WeaponSpec
from .stats import Modifier, Stats
class Equipment:
    def __init__(
        self,
        catalog: ItemCatalog,
        stats: Stats,
        accessory_slots: int = 2,
        on_change: Callable[[], None] | None = None,
    ) -> None:
        self.catalog = catalog
        self.stats = stats
        self.accessory_slots = accessory_slots
        self.on_change = on_change
        self.weapons: list[str] = []
        self.weapon_id: str | None = None
        self.owned_accessories: list[str] = []
        self.accessories: list[str] = []  # the equipped ones
        # Permanent stat upgrades (e.g. crafted): name -> modifiers.
        self.upgrades: dict[str, tuple[Modifier, ...]] = {}
        # Permanent abilities that aren't items, e.g. "fast_travel".
        self.unlocks: set[str] = set()
    # -- queries -----------------------------------------------------------
    @property
    def weapon(self) -> WeaponSpec | None:
        return self.catalog.weapon(self.weapon_id) if self.weapon_id else None
    @property
    def accessory_specs(self) -> list[AccessorySpec]:
        return [self.catalog.accessory(a) for a in self.accessories]
    def granted_abilities(self) -> tuple[str, ...]:
        return tuple(name for spec in self.accessory_specs for name in spec.abilities)
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        weapon_effects = self.weapon.effects if self.weapon else ()
        return tuple(weapon_effects) + tuple(e for spec in self.accessory_specs for e in spec.effects)
    # -- weapons -----------------------------------------------------------
    def give_weapon(self, weapon_id: str, equip: bool = False) -> None:
        if weapon_id not in self.catalog.weapons:
            raise ValueError(f"Unknown weapon {weapon_id!r}.")
        if weapon_id not in self.weapons:
            self.weapons.append(weapon_id)
        if equip or self.weapon_id is None:
            self.equip_weapon(weapon_id)
    def equip_weapon(self, weapon_id: str | None) -> None:
        if weapon_id is not None and weapon_id not in self.weapons:
            raise ValueError(f"The player doesn't own {weapon_id!r}.")
        self.weapon_id = weapon_id
        self._apply()
    def cycle_weapon(self, step: int = 1) -> WeaponSpec | None:
        """Equip the next owned weapon (wrapping around)."""
        if not self.weapons:
            return None
        index = self.weapons.index(self.weapon_id) if self.weapon_id in self.weapons else -step
        self.equip_weapon(self.weapons[(index + step) % len(self.weapons)])
        return self.weapon
    # -- accessories -------------------------------------------------------
    def give_accessory(self, accessory_id: str, equip: bool = True) -> bool:
        """Add an accessory to the player's collection; equip it if asked and
        a slot is free. Returns whether it ended up equipped."""
        if accessory_id not in self.catalog.accessories:
            raise ValueError(f"Unknown accessory {accessory_id!r}.")
        if accessory_id not in self.owned_accessories:
            self.owned_accessories.append(accessory_id)
        if equip and accessory_id not in self.accessories and len(self.accessories) < self.accessory_slots:
            self.equip_accessory(accessory_id)
        return accessory_id in self.accessories
    def equip_accessory(self, accessory_id: str) -> None:
        if accessory_id not in self.catalog.accessories:
            raise ValueError(f"Unknown accessory {accessory_id!r}.")
        if accessory_id not in self.owned_accessories:
            self.owned_accessories.append(accessory_id)
        if accessory_id in self.accessories:
            raise ValueError(f"{accessory_id!r} is already equipped.")
        if len(self.accessories) >= self.accessory_slots:
            raise ValueError(f"All {self.accessory_slots} accessory slots are full.")
        self.accessories.append(accessory_id)
        self._apply()
    def unequip_accessory(self, accessory_id: str) -> None:
        if accessory_id not in self.accessories:
            raise ValueError(f"{accessory_id!r} is not equipped.")
        self.accessories.remove(accessory_id)
        self._apply()
    # -- upgrades ----------------------------------------------------------
    def add_upgrade(self, name: str, modifiers: Iterable[Modifier]) -> None:
        """A permanent stat change (e.g. a crafted max-health upgrade)."""
        self.upgrades[name] = tuple(modifiers)
        self._apply()
    def has_upgrade(self, name: str) -> bool:
        return name in self.upgrades
    # -- unlocks -----------------------------------------------------------
    def unlock(self, name: str) -> None:
        self.unlocks.add(name)
    def has_unlock(self, name: str) -> bool:
        return name in self.unlocks
    # -- state -------------------------------------------------------------
    def snapshot(self) -> dict[str, Any]:
        return {
            "weapons": list(self.weapons),
            "weapon": self.weapon_id,
            "owned_accessories": list(self.owned_accessories),
            "accessories": list(self.accessories),
            "upgrades": dict(self.upgrades),
            "unlocks": sorted(self.unlocks),
        }
    def restore(self, state: Mapping[str, Any]) -> None:
        self.weapons = list(state["weapons"])
        self.weapon_id = state["weapon"]
        self.accessories = list(state["accessories"])
        self.owned_accessories = list(state.get("owned_accessories", self.accessories))
        self.upgrades = dict(state.get("upgrades", {}))
        self.unlocks = set(state.get("unlocks", ()))
        self._apply()
    def _apply(self) -> None:
        for source in list(self.stats.sources):
            if source == "weapon" or source.startswith(("accessory:", "upgrade:")):
                self.stats.remove_source(source)
        weapon = self.weapon
        if weapon is not None:
            self.stats.set_source("weapon", weapon.modifiers)
        for spec in self.accessory_specs:
            self.stats.set_source(f"accessory:{spec.id}", spec.modifiers)
        for name, modifiers in self.upgrades.items():
            self.stats.set_source(f"upgrade:{name}", modifiers)
        if self.on_change is not None:
            self.on_change()
