"""Hitboxes (:class:`Attack`) and the :class:`Hit` they deliver.

An :class:`Attack` is the low-level building block used by everything that
hurts: enemy swings, player weapon moves (one Attack per hitbox of a move)
and projectiles. A :class:`Hit` is what a target receives: damage plus
knockback and hitstun, so targets react physically to being struck.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable, Iterable

import pygame

from .config import DEFAULT_HITSTUN, DEFAULT_KNOCKBACK, WHITE
from .tilemap import nearby, tiles_near

if TYPE_CHECKING:  # pragma: no cover - imports for type checkers only
    from .entities import Entity, Tile


@dataclass
class Hit:
    """One instance of damage being dealt to a target."""

    damage: int
    attacker: "Entity | None" = None
    # World-space velocity given to the target (already pointing away from
    # the attacker). Scaled down by the target's knockback resistance.
    knockback: pygame.Vector2 = field(default_factory=pygame.Vector2)
    hitstun: float = 0.0
    source: str = ""


class Attack:
    """A short-lived hitbox that damages each target at most once.

    ``offset`` is measured from the owner's centre to the hitbox's near top
    corner; when facing left the hitbox is mirrored so it extends away from
    the owner. Attacks with zero velocity follow their owner (melee); attacks
    with a velocity detach and fly as projectiles, which are destroyed when
    they hit solid tiles (and, unless ``pierce``, on their first hit).

    Several attacks can share one ``hit_group`` set so that, for example, the
    segments of a sweeping arc hit each target only once per swing.
    """

    def __init__(
        self,
        owner: Entity,
        offset: tuple[float, float],
        size: tuple[int, int],
        damage: int,
        duration: float,
        velocity: tuple[float, float] = (0.0, 0.0),
        mirror: bool = True,
        *,
        knockback: tuple[float, float] | None = DEFAULT_KNOCKBACK,
        hitstun: float = DEFAULT_HITSTUN,
        hit_group: set | None = None,
        pierce: bool = True,
        gravity: float = 0.0,
        damage_fn: Callable[["Entity"], int] | None = None,
        source: str = "",
        on_hit: Callable[["Entity", Hit, int], None] | None = None,
    ) -> None:
        self.owner = owner
        self.offset = offset
        self.size = size
        self.damage = damage
        self.remaining = duration
        self.hit_targets: set[Entity] = hit_group if hit_group is not None else set()
        self.knockback = knockback
        self.hitstun = hitstun
        self.pierce = pierce
        self.gravity = gravity
        self.damage_fn = damage_fn
        self.source = source
        # Extra callback after a hit lands (e.g. a move's own effects).
        self.on_hit = on_hit
        # Facing is captured once, so a melee hitbox doesn't flip mid-swing
        # if the owner turns around.
        self.facing = owner.facing or 1

        # Compare numerically so lists, ints and floats all behave the same.
        self.follows_owner = velocity[0] == 0 and velocity[1] == 0
        # ``mirror`` flips the x velocity to match the owner's facing. Aimed
        # projectiles pass a world-space velocity with ``mirror=False``.
        x_sign = self.facing if mirror else 1
        self.velocity = pygame.Vector2(velocity[0] * x_sign, velocity[1])
        self.position = self._owner_anchored_position()

    def _owner_anchored_position(self) -> pygame.Vector2:
        """Return the top-left position for a hitbox attached to the owner."""
        x = self.owner.rect.centerx + self.offset[0] * self.facing

        # When facing left, the hitbox must extend to the left of its x anchor,
        # rather than starting at the anchor and extending back across the owner.
        if self.facing < 0:
            x -= self.size[0]

        y = self.owner.rect.centery + self.offset[1]
        return pygame.Vector2(x, y)

    def get_rect(self) -> pygame.Rect:
        """Build a hitbox from the attack's current position."""
        return pygame.Rect(
            round(self.position.x),
            round(self.position.y),
            self.size[0],
            self.size[1],
        )

    def _knockback_for(self, target: Entity) -> pygame.Vector2:
        if not self.knockback:
            return pygame.Vector2()
        if not self.follows_owner and self.velocity.x:
            direction = 1 if self.velocity.x > 0 else -1
        else:
            dx = target.rect.centerx - self.owner.rect.centerx
            direction = (1 if dx > 0 else -1) if dx else self.facing
        return pygame.Vector2(self.knockback[0] * direction, self.knockback[1])

    def make_hit(self, target: Entity) -> Hit:
        damage = self.damage_fn(target) if self.damage_fn is not None else self.damage
        return Hit(
            damage=damage,
            attacker=self.owner,
            knockback=self._knockback_for(target),
            hitstun=self.hitstun,
            source=self.source,
        )

    def update(
        self,
        dt: float,
        entities: Iterable[Entity],
        tiles: Iterable[Tile] = (),
    ) -> None:
        """Age the hitbox, move projectiles, and apply damage to new targets."""
        self.remaining -= dt
        if self.remaining <= 0:
            return

        if self.follows_owner:
            self.position = self._owner_anchored_position()
        else:
            self.velocity.y += self.gravity * dt
            self.position += self.velocity * dt

        hitbox = self.get_rect()

        # Projectiles are stopped by level geometry instead of flying through
        # walls for their whole lifetime.
        if not self.follows_owner and any(hitbox.colliderect(t.rect) for t in tiles_near(tiles, hitbox)):
            self.remaining = 0
            return

        owner_team = getattr(self.owner, "team", None)
        for entity in nearby(entities, hitbox):
            # Remember hits so a target does not lose health every frame while
            # standing inside one attack's active hitbox.
            if entity is self.owner or entity in self.hit_targets or entity.health <= 0:
                continue
            # No friendly fire: enemies cannot damage each other.
            if owner_team is not None and getattr(entity, "team", None) == owner_team:
                continue

            if hitbox.colliderect(entity.rect):
                # The hit is recorded even when it's soaked by invulnerability,
                # so this particular hitbox doesn't keep retrying every frame.
                self.hit_targets.add(entity)
                hit = self.make_hit(entity)
                dealt = entity.receive_hit(hit)
                if dealt:
                    self.owner.on_hit_landed(entity, hit, dealt)
                    if self.on_hit is not None:
                        self.on_hit(entity, hit, dealt)
                if not self.follows_owner and not self.pierce:
                    self.remaining = 0
                    return

    def draw(self, surface: pygame.Surface) -> None:
        """Draw the hitbox outline as a simple visual debugging aid."""
        pygame.draw.rect(surface, WHITE, self.get_rect(), width=2)

    def alive(self) -> bool:
        """Return whether the attack still has active time remaining."""
        return self.remaining > 0
