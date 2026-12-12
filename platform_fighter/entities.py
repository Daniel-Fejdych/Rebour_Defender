"""World tiles and the shared :class:`Entity` base class for characters."""

from __future__ import annotations

from typing import Iterable, Mapping

import pygame

from .attack_data import AttackDefinition
from .attacks import Attack, Hit
from .config import DEFAULT_HITSTUN, DEFAULT_KNOCKBACK, ENTITY_SIZE, GRAVITY, GRAY, TILE_SIZE, WHITE
from .tilemap import as_collection, as_tiles, nearby, tiles_near


class Tile(pygame.sprite.Sprite):
    """A single solid block in the level."""

    def __init__(self, x: int, y: int) -> None:
        super().__init__()
        self.image = pygame.Surface((TILE_SIZE, TILE_SIZE))
        self.image.fill(GRAY)
        self.rect = self.image.get_rect(topleft=(x, y))


class Entity(pygame.sprite.Sprite):
    """Shared movement, health, damage, and attack behaviour for characters."""

    # Default invulnerability window after a hit, in seconds. Subclasses (for
    # example, the player) can raise this so they are not shredded by multiple
    # overlapping attacks in a single frame. Enemies default to 0 to preserve
    # the original prototype's "every hit counts" feel.
    invuln_duration: float = 0.0

    # Characters on the same team cannot damage each other. ``None`` means
    # "no team": everyone else is a valid target.
    team: str | None = None

    # 0 = full knockback/hitstun from hits, 1 = immovable.
    knockback_resistance: float = 0.0

    # ``move`` turns the entity toward its horizontal velocity. The player
    # manages facing itself (so knockback doesn't spin it around).
    auto_face: bool = True

    def __init__(
        self,
        x: int,
        y: int,
        color: tuple[int, int, int],
        health: int,
        size: tuple[int, int] = (ENTITY_SIZE, ENTITY_SIZE),
    ) -> None:
        super().__init__()
        self.image = pygame.Surface(size)
        self.color = color
        self.image.fill(color)
        self._shown_color = tuple(color)
        self.rect = self.image.get_rect(topleft=(x, y))

        # Keep a floating-point position so slow movement is not lost when a
        # pygame.Rect truncates fractional pixel changes on every frame.
        self.position = pygame.Vector2(self.rect.topleft)
        self.vel = pygame.Vector2(0, 0)
        self.on_ground = False

        # Set during ``move`` when a horizontal collision occurs. Enemies use
        # this to detect that they are pressed against a wall and need to jump.
        self.blocked_horizontal = False
        # Same for vertical collisions (hitting a floor or ceiling). Flying AI
        # uses ``blocked`` (either flag) to end a dive that hit a wall/floor.
        self.blocked_vertical = False

        self.max_health = health
        self.health = health
        self.attacks: list[Attack] = []
        self.flash_timer = 0.0
        # Counts down while the entity is immune to further damage.
        self.invuln_timer = 0.0
        # While > 0 the entity reels from a hit and can't act (knockback).
        self.hitstun = 0.0
        self.facing = 1  # 1 = right, -1 = left

        # Each attack definition contains its hitbox, damage, active time, and
        # cooldown. Subclasses fill this mapping with their own moves.
        self.attack_defs: Mapping[str, AttackDefinition] = {}
        self.attack_cooldowns: dict[str, float] = {}

    # ------------------------------------------------------------------
    # Physics
    # ------------------------------------------------------------------
    def apply_gravity(self, dt: float) -> None:
        """Accelerate downward; callers can omit this for flying characters."""
        self.vel.y += GRAVITY * dt

    def move(
        self,
        tiles: Iterable[Tile],
        entities: Iterable[Entity],
        dt: float,
    ) -> None:
        """Move on each axis separately and resolve solid-object collisions."""
        # Tiles and living characters (other than ourselves) are both solid.
        # Characters we *already* overlap (e.g. after knockback or a summon
        # landing on us) are ignored until we separate: resolving against
        # them would teleport us to their far side.
        # Only tiles around the area we could sweep this frame matter (a
        # grid lookup when ``tiles`` is a TileMap, so big rooms stay fast).
        reach = self.rect.union(self.rect.move(round(self.vel.x * dt), round(self.vel.y * dt)))
        area = reach.inflate(6, 6)
        solids = [tile.rect for tile in tiles_near(tiles, area)]
        solids.extend(
            entity.rect
            for entity in nearby(entities, area)
            if entity is not self
            and entity.health > 0
            and entity.rect.colliderect(area)
            and not self.rect.colliderect(entity.rect)
        )

        # Update facing when horizontal movement is requested. Stationary
        # characters (such as the shooter) can set facing directly in update().
        if self.auto_face:
            if self.vel.x > 0:
                self.facing = 1
            elif self.vel.x < 0:
                self.facing = -1

        # Horizontal movement and collision resolution.
        self.position.x += self.vel.x * dt
        self.rect.x = round(self.position.x)
        horizontal_collision = False

        for solid in solids:
            if self.rect.colliderect(solid):
                if self.vel.x > 0:
                    self.rect.right = solid.left
                    horizontal_collision = True
                elif self.vel.x < 0:
                    self.rect.left = solid.right
                    horizontal_collision = True

        # Expose "I hit something while trying to move horizontally" so that
        # ground-based AI (e.g. enemies that walk into walls) can react.
        self.blocked_horizontal = horizontal_collision

        # Preserve fractional movement between frames unless a collision has
        # snapped the rectangle to a whole-pixel boundary.
        if horizontal_collision:
            self.position.x = float(self.rect.x)

        # Vertical movement and collision resolution. Gravity-driven actors
        # land on both tiles and other characters, which sets on_ground.
        self.position.y += self.vel.y * dt
        self.rect.y = round(self.position.y)
        self.on_ground = False
        vertical_collision = False

        for solid in solids:
            if self.rect.colliderect(solid):
                if self.vel.y > 0:
                    self.rect.bottom = solid.top
                    self.vel.y = 0
                    self.on_ground = True
                    vertical_collision = True
                elif self.vel.y < 0:
                    self.rect.top = solid.bottom
                    self.vel.y = 0
                    vertical_collision = True

        # Sub-pixel gravity steps can leave the rect exactly touching (but not
        # overlapping) the floor, which previously made ``on_ground`` flicker
        # every other frame and swallowed jump presses. Probe one pixel below
        # to detect that resting contact.
        if not self.on_ground and self.vel.y >= 0:
            probe = self.rect.move(0, 1)
            if any(probe.colliderect(solid) for solid in solids):
                self.on_ground = True
                self.vel.y = 0
                vertical_collision = True

        self.blocked_vertical = vertical_collision

        if vertical_collision:
            self.position.y = float(self.rect.y)

    # ------------------------------------------------------------------
    # Combat
    # ------------------------------------------------------------------
    def can_attack(self, name: str, current_time: float) -> bool:
        """Return whether ``name`` exists and its cooldown has elapsed."""
        data = self.attack_defs.get(name)
        if data is None:
            return False
        last_attack_time = self.attack_cooldowns.get(name, float("-inf"))
        return current_time - last_attack_time >= data["cooldown"]

    @property
    def blocked(self) -> bool:
        return self.blocked_horizontal or self.blocked_vertical

    def try_attack(
        self,
        name: str,
        current_time: float,
        target: "Entity | None" = None,
    ) -> bool:
        """Start an attack only if it exists and its cooldown has elapsed.

        ``target`` is used by aimed projectiles (``"aim": true``). Returns
        ``True`` when the attack was started.
        """
        if not self.can_attack(name, current_time):
            return False

        data = self.attack_defs[name]
        self.attack_cooldowns[name] = current_time
        velocity = data.get("velocity", (0.0, 0.0))
        common = dict(
            owner=self,
            offset=data["offset"],
            size=data["size"],
            damage=data["damage"],
            duration=data["duration"],
            knockback=data.get("knockback", DEFAULT_KNOCKBACK),
            hitstun=data.get("hitstun", DEFAULT_HITSTUN),
            source=name,
        )

        if velocity[0] == 0 and velocity[1] == 0:
            self.attacks.append(Attack(**common))
            return True

        # Projectile: work out the central direction, then fan out ``count``
        # projectiles evenly across ``spread`` degrees.
        speed = pygame.Vector2(velocity).length()
        if data.get("aim") and target is not None:
            direction = pygame.Vector2(target.rect.center) - pygame.Vector2(self.rect.center)
            if direction.length_squared() == 0:
                direction = pygame.Vector2(self.facing, 0)
        else:
            direction = pygame.Vector2(velocity[0] * self.facing, velocity[1])
        direction = direction.normalize() * speed

        count = data.get("count", 1)
        spread = data.get("spread", 0.0)
        for i in range(count):
            angle = 0.0 if count == 1 else -spread / 2 + spread * i / (count - 1)
            shot = direction.rotate(angle)
            self.attacks.append(Attack(**common, velocity=(shot.x, shot.y), mirror=False))
        return True

    def create_attack(self) -> None:
        """Create a simple default attack for callers that need one."""
        self.attacks.append(
            Attack(self, offset=(30, -10), size=(30, 20), damage=1, duration=0.2)
        )

    def take_damage(self, amount: int) -> bool:
        """Apply damage unless the target is dead, shielded, or invulnerable.

        Returns ``True`` only when the hit actually landed, which lets callers
        distinguish a real hit from one soaked by invulnerability frames.
        """
        if amount <= 0 or self.health <= 0 or self.invuln_timer > 0:
            return False
        self.health = max(0, self.health - amount)
        self.flash_timer = 0.1
        # Begin the i-frame window. Entities whose ``invuln_duration`` is 0
        # simply skip the window, preserving the original behaviour.
        self.invuln_timer = self.invuln_duration
        return True

    def receive_hit(self, hit: Hit) -> int:
        """Take a :class:`Hit`: damage, then knockback and hitstun (scaled by
        ``knockback_resistance``). Returns the damage actually dealt (0 if the
        hit was soaked by invulnerability)."""
        before = self.health
        if not self.take_damage(hit.damage):
            return 0
        dealt = before - self.health
        keep = 1.0 - min(max(self.knockback_resistance, 0.0), 1.0)
        if keep > 0 and (hit.knockback.x or hit.knockback.y):
            self.vel.x = hit.knockback.x * keep
            if hit.knockback.y:
                self.vel.y = hit.knockback.y * keep
            self.hitstun = max(self.hitstun, hit.hitstun * keep)
        self.on_hurt(hit, dealt)
        return dealt

    def heal(self, amount: float) -> int:
        """Restore health (not above the maximum, not when dead). Returns the
        amount actually healed."""
        if self.health <= 0 or amount <= 0:
            return 0
        before = self.health
        self.health = min(self.max_health, self.health + int(round(amount)))
        return self.health - before

    # Event hooks (the player uses them for on-hit / on-hurt effects).
    def on_hit_landed(self, target: "Entity", hit: Hit, dealt: int) -> None:
        """Called after one of our attacks dealt ``dealt`` damage."""

    def on_hurt(self, hit: Hit, dealt: int) -> None:
        """Called after we took ``dealt`` damage from ``hit``."""

    @property
    def is_alive(self) -> bool:
        return self.health > 0

    # ------------------------------------------------------------------
    # Per-frame bookkeeping and rendering
    # ------------------------------------------------------------------
    def update_flash(self, dt: float) -> None:
        """Animate hit flashes and invulnerability flicker, then restore colour."""
        self.flash_timer = max(0.0, self.flash_timer - dt)
        self.invuln_timer = max(0.0, self.invuln_timer - dt)
        self.hitstun = max(0.0, self.hitstun - dt)

        if self.flash_timer > 0:
            # Solid white immediately after taking a hit.
            shown = WHITE
        elif self.invuln_timer > 0:
            # Flicker between the entity's colour and a dimmed variant so the
            # player can see they are briefly immune to further hits.
            visible = int(self.invuln_timer * 20) % 2 == 0
            shown = self.color if visible else tuple(c // 2 for c in self.color)
        else:
            shown = self.color
        # Only repaint the sprite when its colour actually changes.
        if shown != self._shown_color:
            self.image.fill(shown)
            self._shown_color = shown

    def update_attacks(
        self,
        dt: float,
        entities: Iterable[Entity],
        tiles: Iterable[Tile] = (),
    ) -> None:
        """Update active attacks and discard expired hitboxes."""
        entities = as_collection(entities)
        tiles = as_tiles(tiles)
        for attack in self.attacks:
            attack.update(dt, entities, tiles)
        self.attacks = [attack for attack in self.attacks if attack.alive()]

    def draw_attacks(self, surface: pygame.Surface) -> None:
        """Render active hitboxes on top of the characters."""
        for attack in self.attacks:
            attack.draw(surface)
