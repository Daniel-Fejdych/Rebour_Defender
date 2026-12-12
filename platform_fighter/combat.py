"""Runs weapon moves: phases, hitboxes, combos, charging, costs and damage.

A move (see :class:`~platform_fighter.items.MoveSpec`) goes through three
phases::

    windup  ->  active  ->  recovery
    (tell)      (hitboxes)  (vulnerable; may combo or be cancelled)

* **Starting**: pressing ``attack`` / ``special`` starts the first move in
  the weapon's input list whose requirements, cooldown and cost are met.
  Presses are buffered briefly, so pressing slightly early still works.
* **Charging**: moves with ``charge`` keep winding up while the button is
  held (up to ``charge.max`` seconds); the ``charge`` scaler turns the held
  time into damage.
* **Combos**: pressing the same button during a move's combo window starts
  ``combo.next``.
* **Cancelling**: after ``cancel_window`` of the recovery has passed, jumping,
  dashing or attacking cancels the rest. Getting hit cancels interruptible
  moves.
* **Damage** is computed when a hitbox connects: ``damage`` x the
  ``damage_mult`` stat x every scaler (e.g. the mace's ``fall_speed``).

The controller works on any :class:`~platform_fighter.entities.Entity`; the
player owns one, and enemies could use weapons the same way later.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Iterable

import pygame

from .attacks import Attack, Hit
from .combat_rules import REQUIREMENTS, SCALERS, CombatContext, TimedBox, run_effects
from .items import ATTACK_ACTIONS, MoveMotion, MoveSpec, ProjectileSpec, WeaponSpec

if TYPE_CHECKING:  # pragma: no cover
    from .entities import Entity
    from .input import InputTracker
    from .pools import Pools
    from .stats import Stats

WINDUP, ACTIVE, RECOVERY = "windup", "active", "recovery"

# Phase timers accumulate ``dt``; six frames of 1/60 s add up to 0.0999...,
# so comparisons allow a tiny tolerance to keep frame counts exact.
EPSILON = 1e-6

# Aimed projectiles look for a target within this cone / range.
AIM_CONE_DEGREES = 40.0
AIM_RANGE = 520.0


class ActiveMove:
    """The state of one move being performed."""

    def __init__(self, spec: MoveSpec, action: str, weapon_id: str, attack_speed: float) -> None:
        self.spec = spec
        self.action = action
        self.source = f"{weapon_id}.{spec.name}"
        speed = max(0.1, attack_speed)
        self.windup = spec.windup / speed
        self.active = spec.active / speed
        self.recovery = spec.recovery / speed
        self.speed = speed
        self.phase = WINDUP
        self.phase_time = 0.0
        self.charge_time = 0.0
        self.peak_fall_speed = 0.0
        self.spawned: set[int] = set()
        self.rehit_timer = 0.0
        # Every hitbox of this move shares one hit group: each target is hit
        # at most once per move (unless the move has ``rehit``).
        self.hit_group: set = set()
        self.attacks: list[Attack] = []

    @property
    def charge(self) -> float:
        """0..1: how much of the maximum charge was built up."""
        if self.spec.charge_time <= 0:
            return 0.0
        return min(1.0, self.charge_time / self.spec.charge_time)

    @property
    def in_cancel_window(self) -> bool:
        return self.phase == RECOVERY and self.phase_time >= self.spec.cancel_window * self.recovery - EPSILON

    def in_combo_window(self) -> bool:
        if self.phase != RECOVERY or self.spec.combo_next is None or self.spec.combo_window is None:
            return False
        start, end = self.spec.combo_window
        return start / self.speed - EPSILON <= self.phase_time <= end / self.speed + EPSILON


class CombatController:
    """Performs the moves of the equipped weapon for ``owner``."""

    def __init__(
        self,
        owner: "Entity",
        stats: "Stats | None" = None,
        pools: "Pools | None" = None,
        weapon: WeaponSpec | None = None,
    ) -> None:
        self.owner = owner
        self.stats = stats
        self.pools = pools
        self.weapon = weapon
        self.current: ActiveMove | None = None
        self.time = 0.0
        self.ready_at: dict[str, float] = {}
        self.input: InputTracker | None = None
        self.entities: Iterable[Entity] = ()

    # -- queries -----------------------------------------------------------
    @property
    def busy(self) -> bool:
        return self.current is not None

    @property
    def motion(self) -> MoveMotion | None:
        return self.current.spec.motion if self.current else None

    @property
    def holding_velocity(self) -> bool:
        """During a lunge's active phase, run input is ignored."""
        return bool(self.current and self.current.phase == ACTIVE and self.current.spec.motion.hold_velocity)

    def allows(self, action: str) -> bool:
        """Can ``action`` (jump, dash, attack) interrupt what we're doing?"""
        if self.current is None:
            return True
        if action == "dash" and self.current.spec.dash_cancel:
            return True
        return self.current.in_cancel_window

    def context(self, target: "Entity | None" = None) -> CombatContext:
        move = self.current
        return CombatContext(
            owner=self.owner,
            pools=self.pools,
            stats=self.stats,
            input=self.input,
            target=target,
            charge=move.charge if move else 0.0,
            peak_fall_speed=move.peak_fall_speed if move else max(0.0, self.owner.vel.y),
        )

    def can_start(self, spec: MoveSpec) -> bool:
        if self.time < self.ready_at.get(spec.name, float("-inf")):
            return False
        ctx = self.context()
        if not all(REQUIREMENTS[name].fn(ctx, value) for name, value in spec.requires.items()):
            return False
        return self.pools.can_afford(spec.cost) if (self.pools is not None and spec.cost) else not spec.cost

    # -- control -----------------------------------------------------------
    def set_weapon(self, weapon: WeaponSpec | None) -> None:
        self.cancel()
        self.weapon = weapon
        self.ready_at.clear()

    def cancel(self) -> None:
        """Stop the current move and remove its remaining hitboxes."""
        if self.current is None:
            return
        for attack in self.current.attacks:
            if attack.follows_owner:
                attack.remaining = 0
        self._finish()

    def try_start(self, action: str) -> bool:
        """Start the first available move bound to ``action``."""
        if self.weapon is None:
            return False
        for name in self.weapon.inputs.get(action, ()):
            spec = self.weapon.moves[name]
            if self.can_start(spec):
                self._start(spec, action)
                return True
        return False

    def _start(self, spec: MoveSpec, action: str) -> None:
        if self.current is not None:
            self.cancel()
        if self.pools is not None and spec.cost:
            self.pools.spend_all(spec.cost)
        attack_speed = self.stats.get("attack_speed") if self.stats is not None and "attack_speed" in self.stats else 1.0
        self.current = ActiveMove(spec, action, self.weapon.id if self.weapon else "", attack_speed)
        if self.input is not None and self.input.horizontal:
            self.owner.facing = self.input.horizontal
        self._advance(0.0)  # zero-length windups act immediately

    def _finish(self) -> None:
        move = self.current
        if move is not None:
            self.ready_at[move.spec.name] = self.time + move.spec.cooldown
        self.current = None

    # -- per-frame ---------------------------------------------------------
    def update(
        self,
        dt: float,
        time: float,
        input: "InputTracker | None",
        entities: Iterable["Entity"] = (),
        can_attack: bool = True,
    ) -> None:
        """Advance the current move, then react to buffered attack presses."""
        self.time = time
        self.input = input
        self.entities = entities
        if self.current is not None and self.owner.hitstun > 0 and self.current.spec.interruptible:
            self.cancel()
        if self.current is not None:
            self.current.peak_fall_speed = max(self.current.peak_fall_speed, self.owner.vel.y)
            self._advance(dt)
        if can_attack and input is not None:
            self._handle_input(input)

    def after_move(self) -> None:
        """Call after collisions: plunges end (and shockwave) on landing."""
        move = self.current
        if move is None or move.phase != ACTIVE or not move.spec.motion.land_cancel:
            return
        if self.owner.on_ground:
            for attack in move.attacks:
                if attack.follows_owner:
                    attack.remaining = 0
            for box in move.spec.land_boxes:
                self._spawn_box(move, box)
            self._enter(RECOVERY)

    def _handle_input(self, input: "InputTracker") -> None:
        for action in ATTACK_ACTIONS:
            if not input.buffered(action):
                continue
            move = self.current
            if move is not None:
                if action == move.action and move.in_combo_window():
                    next_spec = self.weapon.moves[move.spec.combo_next] if self.weapon else None
                    if next_spec is not None and self.can_start(next_spec):
                        input.consume(action)
                        self._start(next_spec, action)
                        return
                if not move.in_cancel_window:
                    continue
            if self.try_start(action):
                input.consume(action)
                return

    def _enter(self, phase: str) -> None:
        move = self.current
        move.phase = phase
        move.phase_time = 0.0
        if phase == ACTIVE:
            lunge_x, lunge_y = move.spec.motion.lunge
            if lunge_x:
                self.owner.vel.x = lunge_x * (self.owner.facing or 1)
            if lunge_y:
                self.owner.vel.y = lunge_y

    def _advance(self, dt: float) -> None:
        move = self.current
        move.phase_time += dt
        if move.phase == WINDUP and move.phase_time >= move.windup - EPSILON:
            holding = self.input is not None and self.input.held(move.action)
            if move.spec.charge_time > 0 and holding and move.charge < 1.0:
                move.charge_time += dt
            else:
                self._enter(ACTIVE)
        if move.phase == ACTIVE:
            self._spawn_due(move)
            if move.spec.rehit > 0:
                move.rehit_timer += dt
                if move.rehit_timer >= move.spec.rehit / move.speed - EPSILON:
                    move.rehit_timer = 0.0
                    move.hit_group.clear()
            if move.phase_time >= move.active - EPSILON:
                self._enter(RECOVERY)
        if move.phase == RECOVERY and move.phase_time >= move.recovery - EPSILON:
            self._finish()

    # -- hitboxes ----------------------------------------------------------
    def _spawn_due(self, move: ActiveMove) -> None:
        for index, box in enumerate(move.spec.boxes):
            if index not in move.spawned and box.start / move.speed <= move.phase_time + EPSILON:
                move.spawned.add(index)
                self._spawn_box(move, box)
        offset = len(move.spec.boxes)
        for index, projectile in enumerate(move.spec.projectiles, start=offset):
            if index not in move.spawned and projectile.start / move.speed <= move.phase_time + EPSILON:
                move.spawned.add(index)
                self._spawn_projectile(move, projectile)

    def _spawn_box(self, move: ActiveMove, box: TimedBox) -> None:
        duration = max(1e-3, (box.end - box.start) / move.speed)
        attack = Attack(
            self.owner,
            box.attack_offset,
            box.size,
            move.spec.damage,
            duration,
            knockback=move.spec.knockback,
            hitstun=move.spec.hitstun,
            hit_group=move.hit_group,
            damage_fn=self._damage_fn(move),
            source=move.source,
            on_hit=self._on_hit_fn(move),
        )
        move.attacks.append(attack)
        self.owner.attacks.append(attack)

    def _spawn_projectile(self, move: ActiveMove, spec: ProjectileSpec) -> None:
        facing = self.owner.facing or 1
        speed = pygame.Vector2(spec.velocity).length()
        direction = pygame.Vector2(spec.velocity[0] * facing, spec.velocity[1])
        if spec.aim:
            target = self._aim_target(facing, spec.aim_range)
            if target is not None:
                direction = pygame.Vector2(target.rect.center) - pygame.Vector2(self.owner.rect.center)
        if direction.length_squared() == 0:
            direction = pygame.Vector2(facing, 0)
        direction = direction.normalize() * speed
        for i in range(spec.count):
            angle = 0.0 if spec.count == 1 else -spec.spread / 2 + spec.spread * i / (spec.count - 1)
            velocity = direction.rotate(angle)
            attack = Attack(
                self.owner,
                spec.offset,
                spec.size,
                move.spec.damage,
                spec.lifetime,
                velocity=(velocity.x, velocity.y),
                mirror=False,
                knockback=move.spec.knockback,
                hitstun=move.spec.hitstun,
                # Each projectile has its own hit group: a volley can hit
                # the same target with several projectiles.
                pierce=spec.pierce,
                gravity=spec.gravity,
                damage_fn=self._damage_fn(move),
                source=move.source,
                on_hit=self._on_hit_fn(move),
            )
            self.owner.attacks.append(attack)

    def _aim_target(self, facing: int, aim_range: float = AIM_RANGE) -> "Entity | None":
        origin = pygame.Vector2(self.owner.rect.center)
        forward = pygame.Vector2(facing, 0)
        best, best_distance = None, aim_range
        team = getattr(self.owner, "team", None)
        for entity in self.entities:
            if entity is self.owner or entity.health <= 0 or getattr(entity, "team", None) == team:
                continue
            offset = pygame.Vector2(entity.rect.center) - origin
            distance = offset.length()
            if 0 < distance <= best_distance and abs(forward.angle_to(offset)) <= AIM_CONE_DEGREES:
                best, best_distance = entity, distance
        return best

    # -- damage ------------------------------------------------------------
    def damage_for(self, move: ActiveMove, target: "Entity | None" = None) -> int:
        ctx = self.context(target)
        ctx.charge = move.charge
        ctx.peak_fall_speed = move.peak_fall_speed
        ctx.damage = move.spec.damage
        multiplier = self.stats.get("damage_mult") if self.stats is not None and "damage_mult" in self.stats else 1.0
        for entry in move.spec.scaling:
            multiplier *= max(0.0, SCALERS[entry["type"]].fn(ctx, entry))
        return max(0, int(round(move.spec.damage * multiplier)))

    def _damage_fn(self, move: ActiveMove):
        return lambda target: self.damage_for(move, target)

    def _on_hit_fn(self, move: ActiveMove):
        def on_hit(target: "Entity", hit: Hit, dealt: int) -> None:
            if move.spec.effects:
                ctx = self.context(target)
                ctx.damage = dealt
                run_effects(move.spec.effects, "hit", ctx)
                if target.health <= 0:
                    run_effects(move.spec.effects, "kill", ctx)

        return on_hit
