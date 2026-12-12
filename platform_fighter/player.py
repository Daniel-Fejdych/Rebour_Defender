"""The player character.

The player is assembled from small, independent parts:

* :class:`~platform_fighter.stats.Stats`      - base stats + equipment modifiers
* :class:`~platform_fighter.pools.Pools`      - stamina / mana / rage ...
* :class:`~platform_fighter.input.InputTracker` - presses, releases, buffering
* :class:`~platform_fighter.movement.MovementController` - running, jumping, dashing
* :class:`~platform_fighter.combat.CombatController` - weapon moves
* :class:`~platform_fighter.equipment.Equipment` - weapons and accessories
* :class:`~platform_fighter.inventory.Inventory` - crafting resources

Everything is configured by ``player.json`` and ``items.json``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from .attacks import Hit
from .combat import CombatController
from .combat_rules import CombatContext, run_effects
from .config import TEAM_PLAYER
from .entities import Entity, Tile
from .equipment import Equipment
from .input import InputTracker, PlayerInput
from .inventory import Inventory
from .items import ItemCatalog
from .movement import MovementController
from .player_config import PlayerConfig, default_content
from .pools import Pools
from .stats import Stats
from .tilemap import as_collection, as_tiles

__all__ = ["Player", "PlayerInput", "PlayerState"]


@dataclass(frozen=True)
class PlayerState:
    """Everything needed to put the player back as they were (room entry)."""

    health: int
    pools: Mapping[str, float]
    inventory: Mapping[str, int]
    equipment: Mapping[str, Any]


class Player(Entity):
    """The keyboard-controlled fighter."""

    team = TEAM_PLAYER
    auto_face = False  # facing follows input, not knockback

    def __init__(
        self,
        x: int,
        y: int,
        config: PlayerConfig | None = None,
        catalog: ItemCatalog | None = None,
    ) -> None:
        if config is None or catalog is None:
            default_config, default_catalog = default_content()
            config = config or default_config
            catalog = catalog or default_catalog
        self.config = config
        self.stats = Stats(config.stats)
        super().__init__(x, y, config.color, self.stats.int("max_health"), size=config.size)

        self.pools = Pools(config.pools, self.stats)
        self.inventory = Inventory()
        self.input = InputTracker()
        self.combat = CombatController(self, self.stats, self.pools)
        self.movement = MovementController(self, self.stats, self.pools, config.abilities)
        self.movement.combat = self.combat
        self.equipment = Equipment(catalog, self.stats, config.accessory_slots, on_change=self._equipment_changed)
        for weapon_id in config.weapons:
            self.equipment.give_weapon(weapon_id)
        if config.weapon is not None:
            self.equipment.equip_weapon(config.weapon)
        for accessory_id in config.accessories:
            self.equipment.equip_accessory(accessory_id)
        self._equipment_changed()
        self.health = self.max_health
        self.pools.reset()

    # -- stat-driven properties -------------------------------------------
    @property
    def invuln_duration(self) -> float:  # type: ignore[override]
        return self.stats.get("hurt_invulnerability")

    @property
    def knockback_resistance(self) -> float:  # type: ignore[override]
        return self.stats.get("knockback_resistance")

    @property
    def invulnerable(self) -> bool:
        """True while equipment grants the ``invulnerable`` stat (kill rod)."""
        return self.stats.get("invulnerable") >= 1

    def take_damage(self, amount: int) -> bool:
        if self.invulnerable:
            return False
        return super().take_damage(amount)

    @property
    def weapon(self):
        return self.equipment.weapon

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        return tuple(self.config.effects) + self.equipment.effects()

    def _equipment_changed(self) -> None:
        self.combat.set_weapon(self.equipment.weapon)
        self.movement.set_abilities(tuple(self.config.abilities) + self.equipment.granted_abilities())
        self.max_health = max(1, self.stats.int("max_health"))
        self.health = min(self.health, self.max_health)
        for pool in self.pools:
            pool.current = min(pool.current, pool.maximum)

    # -- per-frame ---------------------------------------------------------
    def update(
        self,
        tiles: Iterable[Tile],
        dt: float,
        entities: Iterable[Entity],
        current_time: float,
        controls: PlayerInput | None = None,
    ) -> None:
        """Input -> attacks -> movement -> collisions -> hitboxes."""
        if controls is None:
            controls = PlayerInput.from_keyboard()
        tiles = as_tiles(tiles)
        entities = as_collection(entities)

        self.input.update(controls, dt)
        if self.input.pressed("switch_weapon") and not self.combat.busy:
            self.equipment.cycle_weapon()
        self.pools.update(dt)

        can_attack = not self.movement.is_dashing and self.hitstun <= 0
        self.combat.update(dt, current_time, self.input, entities, can_attack)
        self.movement.update(self.input, dt)
        self.move(tiles, entities, dt)
        self.movement.after_move(dt)
        self.combat.after_move()

        self.update_attacks(dt, entities, tiles)
        self.update_flash(dt)

    # -- events --------------------------------------------------------------
    def _context(self, target: Entity | None = None, damage: int = 0) -> CombatContext:
        ctx = self.combat.context(target)
        ctx.damage = damage
        return ctx

    def on_hit_landed(self, target: Entity, hit: Hit, dealt: int) -> None:
        ctx = self._context(target, dealt)
        run_effects(self.effects, "hit", ctx)
        if target.health <= 0:
            run_effects(self.effects, "kill", ctx)

    def on_hurt(self, hit: Hit, dealt: int) -> None:
        run_effects(self.effects, "hurt", self._context(hit.attacker, dealt))

    # -- state -------------------------------------------------------------
    def teleport(self, x: int, y: int) -> None:
        """Place the player at ``(x, y)`` at rest, dropping active attacks."""
        self.rect.topleft = (x, y)
        self.position.update(x, y)
        self.vel.update(0, 0)
        self.on_ground = False
        self.hitstun = 0.0
        self.combat.cancel()
        self.attacks.clear()
        self.movement.reset()
        self.input.clear()

    def full_heal(self) -> None:
        self.health = self.max_health

    def snapshot(self) -> PlayerState:
        return PlayerState(
            health=self.health,
            pools=self.pools.snapshot(),
            inventory=self.inventory.as_dict(),
            equipment=self.equipment.snapshot(),
        )

    def restore(self, state: PlayerState) -> None:
        self.equipment.restore(state.equipment)
        self.inventory.clear()
        self.inventory.add_all(state.inventory)
        self.health = min(state.health, self.max_health)
        self.pools.restore(state.pools)
        self.flash_timer = 0.0
        self.invuln_timer = 0.0
        self.hitstun = 0.0
