"""The generic, data-driven :class:`Enemy`.

Every enemy type (grunt, charger, the boss...) is the same class configured by
an :class:`~platform_fighter.enemy_config.EnemySpec` loaded from
``enemies.json``. Behaviour comes from the spec's AI state machine
(:mod:`platform_fighter.ai`).
"""

from __future__ import annotations

import random
from typing import Any, Callable, Iterable, Mapping

import pygame

from .ai import AIContext, Brain
from .attacks import Hit
from .config import DEFAULT_HITSTUN, DEFAULT_KNOCKBACK, TEAM_ENEMY
from .enemy_config import EnemySpec
from .entities import Entity, Tile
from .tilemap import as_collection, as_tiles


# Deceleration (px/s^2) while an enemy reels from a hit.
HITSTUN_FRICTION = 900.0


class Enemy(Entity):
    """An AI-controlled character built from an :class:`EnemySpec`."""

    team = TEAM_ENEMY

    def __init__(
        self,
        spec: EnemySpec,
        x: int,
        y: int,
        rng: Callable[[], float] = random.random,
        summoned: bool = False,
    ) -> None:
        super().__init__(x, y, spec.color, spec.health, size=spec.size)
        self.spec = spec
        self.kind = spec.kind
        self.speed = spec.speed
        self.jump_speed = spec.jump_speed
        self.uses_gravity = spec.gravity
        self.attack_defs = spec.attacks
        self.knockback_resistance = spec.knockback_resistance
        # Random source for AI decisions; swap it out for deterministic tests.
        self.rng = rng
        # Summoned minions drop nothing, so a boss can't be farmed.
        self.summoned = summoned

        # Where the enemy spawned (bottom-centre). Guards leash back to it.
        self.home = pygame.Vector2(self.rect.midbottom)
        # Scratch space for movement types (patrol direction, dash vector...).
        self.memory: dict[str, Any] = {}
        self.facing_override: int | None = None
        self.contact_damage = 0.0
        self.minions: list[Enemy] = []
        # Enemy kinds to summon; the room places them after this update.
        self.pending_summons: list[str] = []

        self.brain = Brain(spec.ai)

    # ------------------------------------------------------------------
    # Hooks used by the AI
    # ------------------------------------------------------------------
    @property
    def blocked(self) -> bool:
        """Bumped into something. Walkers touch the floor every frame, so for
        them only horizontal bumps count; flyers also count floors/ceilings."""
        if self.uses_gravity:
            return self.blocked_horizontal
        return self.blocked_horizontal or self.blocked_vertical

    @property
    def state(self) -> str:
        return self.brain.state

    def on_state_enter(self, state_spec: Mapping[str, Any]) -> None:
        tint = state_spec.get("tint")
        self.color = tuple(tint) if tint else self.spec.color
        self.contact_damage = float(state_spec.get("contact_damage", 0))

    def alive_minion_count(self) -> int:
        self.minions = [m for m in self.minions if m.health > 0 and m.alive()]
        return len(self.minions)

    def request_summon(self, kind: str) -> None:
        """Ask the room to spawn ``kind`` next to this enemy this frame."""
        self.pending_summons.append(kind)

    def adopt_minion(self, minion: "Enemy") -> None:
        self.minions.append(minion)

    # ------------------------------------------------------------------
    # Per-frame update
    # ------------------------------------------------------------------
    def update(
        self,
        tiles: Iterable[Tile],
        player: Entity,
        dt: float,
        entities: Iterable[Entity],
        current_time: float,
    ) -> None:
        tiles = as_tiles(tiles)
        entities = as_collection(entities)

        if self.hitstun > 0:
            # Reeling from a hit: no decisions, just slide to a stop.
            self._apply_hitstun_friction(dt)
        else:
            ctx = AIContext(enemy=self, player=player, tiles=tiles, dt=dt, time=current_time)
            self.brain.update(ctx)

        if self.uses_gravity:
            self.apply_gravity(dt)
        self.move(tiles, entities, dt)
        # ``move`` turns the enemy toward its velocity; states that face the
        # player (e.g. kiting archers walking backwards) override that.
        if self.facing_override is not None:
            self.facing = self.facing_override

        self.update_attacks(dt, entities, tiles)
        self.apply_contact_damage(player)
        self.update_flash(dt)

    def _apply_hitstun_friction(self, dt: float) -> None:
        step = HITSTUN_FRICTION * dt
        self.vel.x = max(0.0, self.vel.x - step) if self.vel.x > 0 else min(0.0, self.vel.x + step)
        if not self.uses_gravity:
            self.vel.y = max(0.0, self.vel.y - step) if self.vel.y > 0 else min(0.0, self.vel.y + step)

    def apply_contact_damage(self, player: Entity) -> bool:
        """Hurt the player on touch while the current state allows it."""
        if self.contact_damage <= 0 or self.health <= 0 or self.hitstun > 0:
            return False
        if not self.rect.inflate(4, 4).colliderect(player.rect):
            return False
        direction = 1 if player.rect.centerx >= self.rect.centerx else -1
        hit = Hit(
            damage=round(self.contact_damage),
            attacker=self,
            knockback=pygame.Vector2(DEFAULT_KNOCKBACK[0] * 1.5 * direction, DEFAULT_KNOCKBACK[1]),
            hitstun=DEFAULT_HITSTUN,
            source=f"{self.kind}.contact",
        )
        return player.receive_hit(hit) > 0
