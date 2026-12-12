"""Player movement: a controller plus pluggable abilities.

The :class:`MovementController` handles running (with acceleration and
deceleration) and gravity. Everything else is an :class:`Ability`:

* ``jump``      - ground jump with coyote time, jump buffering, variable
                  height (release early for a short hop) and extra air
                  jumps (the ``air_jumps`` stat: an accessory with
                  ``{"stat": "air_jumps", "add": 1}`` gives a double jump)
* ``dash``      - a quick burst that costs stamina, has a cooldown and gives
                  brief invulnerability; limited uses in the air
* ``fast_fall`` - hold down in the air to fall faster

Each frame the abilities run in order and may adjust a shared
:class:`MovementFrame` (e.g. the dash turns off running and gravity). New
abilities, such as a wall jump, are added with the :func:`ability`
decorator and granted by name in ``player.json`` or by an accessory.

All tuning lives in stats (``player.json``), so equipment can change it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Iterable

if TYPE_CHECKING:  # pragma: no cover
    from .combat import CombatController
    from .entities import Entity
    from .input import InputTracker
    from .pools import Pools
    from .stats import Stats

# Stats the movement code reads; player.json must define all of them.
MOVEMENT_STATS = (
    "move_speed", "ground_accel", "ground_decel", "air_accel", "air_decel", "hitstun_decel",
    "gravity", "fall_gravity_mult", "max_fall_speed",
    "jump_speed", "jump_cut_gravity_mult", "coyote_time", "air_jumps", "air_jump_speed",
    "dash_speed", "dash_time", "dash_cooldown", "dash_cost", "air_dashes", "dash_invulnerability",
    "fast_fall_speed", "fast_fall_gravity_mult",
)

# The pool paid for dashing.
DASH_POOL = "stamina"


@dataclass
class MovementFrame:
    """Per-frame scratch space shared by the controller and abilities."""

    dt: float
    input: "InputTracker"
    allow_run: bool = True
    allow_gravity: bool = True
    gravity_scale: float = 1.0
    run_scale: float = 1.0
    max_fall: float = 0.0


ABILITIES: dict[str, type["Ability"]] = {}


def ability(name: str) -> Callable[[type["Ability"]], type["Ability"]]:
    """Register an :class:`Ability` subclass under ``name``."""

    def register(cls: type[Ability]) -> type[Ability]:
        cls.name = name
        ABILITIES[name] = cls
        return cls

    return register


class Ability:
    """Base class for movement abilities."""

    name = ""

    def __init__(self, controller: "MovementController") -> None:
        self.controller = controller

    @property
    def body(self) -> "Entity":
        return self.controller.body

    @property
    def stats(self) -> "Stats":
        return self.controller.stats

    def update(self, frame: MovementFrame) -> None:
        """Run every frame (skipped while the body is in hitstun)."""

    def on_land(self) -> None:
        """Called on the frame the body touches the ground."""

    def reset(self) -> None:
        """Forget any in-progress state (teleports, respawns)."""


@ability("jump")
class JumpAbility(Ability):
    def __init__(self, controller: "MovementController") -> None:
        super().__init__(controller)
        self.reset()

    def reset(self) -> None:
        self.air_jumps_used = 0
        self.rising = False  # in the upward part of a jump we started
        self.jumped_since_ground = False

    def update(self, frame: MovementFrame) -> None:
        c = self.controller
        if frame.input.buffered("jump") and c.can_act("jump"):
            coyote = c.air_time <= self.stats.get("coyote_time") and not self.jumped_since_ground
            if c.grounded or coyote:
                self._jump(frame, self.stats.get("jump_speed"))
            elif self.air_jumps_used < self.stats.int("air_jumps"):
                self.air_jumps_used += 1
                self._jump(frame, self.stats.get("air_jump_speed"))

        if self.rising:
            if self.body.vel.y >= 0:
                self.rising = False
            elif not frame.input.held("jump"):
                # Variable jump height: letting go early cuts the jump short.
                frame.gravity_scale *= self.stats.get("jump_cut_gravity_mult")

    def _jump(self, frame: MovementFrame, speed: float) -> None:
        frame.input.consume("jump")
        self.controller.took_action("jump")
        self.body.vel.y = -speed
        self.rising = True
        self.jumped_since_ground = True
        self.controller.grounded = False

    def on_land(self) -> None:
        self.reset()


@ability("dash")
class DashAbility(Ability):
    def __init__(self, controller: "MovementController") -> None:
        super().__init__(controller)
        self.ready_at = 0.0
        self.clock = 0.0
        self.reset()

    def reset(self) -> None:
        self.time_left = 0.0
        self.direction = 1
        self.air_dashes_used = 0

    @property
    def dashing(self) -> bool:
        return self.time_left > 0

    def update(self, frame: MovementFrame) -> None:
        self.clock += frame.dt
        if not self.dashing and frame.input.buffered("dash"):
            self._try_start(frame)
        if self.dashing:
            self.time_left -= frame.dt
            frame.allow_run = False
            frame.allow_gravity = False
            self.body.vel.update(self.direction * self.stats.get("dash_speed"), 0)
            if self.time_left <= 0:
                # Come out of the dash at running speed rather than dash speed.
                self.body.vel.x = self.direction * self.stats.get("move_speed")

    def _try_start(self, frame: MovementFrame) -> None:
        c = self.controller
        if self.clock < self.ready_at or not c.can_act("dash"):
            return
        if not c.grounded and self.air_dashes_used >= self.stats.int("air_dashes"):
            return
        cost = self.stats.get("dash_cost")
        if c.pools is not None and DASH_POOL in c.pools and not c.pools[DASH_POOL].spend(cost):
            return
        frame.input.consume("dash")
        c.took_action("dash")
        self.direction = frame.input.horizontal or self.body.facing or 1
        self.body.facing = self.direction
        self.time_left = self.stats.get("dash_time")
        self.ready_at = self.clock + self.stats.get("dash_cooldown")
        if not c.grounded:
            self.air_dashes_used += 1
        self.body.invuln_timer = max(self.body.invuln_timer, self.stats.get("dash_invulnerability"))

    def on_land(self) -> None:
        self.air_dashes_used = 0


@ability("fast_fall")
class FastFallAbility(Ability):
    def update(self, frame: MovementFrame) -> None:
        if not self.controller.grounded and frame.input.held("down") and self.body.vel.y > -60:
            frame.max_fall = self.stats.get("fast_fall_speed")
            frame.gravity_scale *= self.stats.get("fast_fall_gravity_mult")


class MovementController:
    """Turns input + stats into velocity for one body."""

    def __init__(
        self,
        body: "Entity",
        stats: "Stats",
        pools: "Pools | None" = None,
        abilities: Iterable[str] = ("jump", "dash", "fast_fall"),
    ) -> None:
        self.body = body
        self.stats = stats
        self.pools = pools
        self.combat: CombatController | None = None
        self.grounded = False
        self.air_time = 0.0
        self.abilities: list[Ability] = []
        self.set_abilities(abilities)

    # -- abilities -------------------------------------------------------
    def set_abilities(self, names: Iterable[str]) -> None:
        """(Re)build the ability list, keeping the state of ones we keep."""
        existing = {a.name: a for a in self.abilities}
        ordered = []
        for name in names:
            if name not in ABILITIES:
                raise KeyError(f"Unknown ability {name!r}.")
            if name not in (a.name for a in ordered):
                ordered.append(existing.get(name) or ABILITIES[name](self))
        self.abilities = ordered

    def ability(self, name: str) -> Ability | None:
        return next((a for a in self.abilities if a.name == name), None)

    @property
    def ability_names(self) -> tuple[str, ...]:
        return tuple(a.name for a in self.abilities)

    @property
    def is_dashing(self) -> bool:
        dash = self.ability("dash")
        return isinstance(dash, DashAbility) and dash.dashing

    # -- coordination with combat ---------------------------------------
    def can_act(self, action: str) -> bool:
        """May ``action`` (jump/dash) happen now, given the current attack?"""
        return self.combat is None or self.combat.allows(action)

    def took_action(self, action: str) -> None:
        """A movement action happened: it cancels an interruptible attack."""
        if self.combat is not None and self.combat.busy:
            self.combat.cancel()

    # -- per-frame -------------------------------------------------------
    def update(self, input: "InputTracker", dt: float) -> MovementFrame:
        """Set the body's velocity for this frame (before collisions)."""
        frame = MovementFrame(dt=dt, input=input, max_fall=self.stats.get("max_fall_speed"))
        motion = self.combat.motion if self.combat is not None else None
        if motion is not None:
            frame.run_scale = motion.speed_scale
            frame.gravity_scale *= motion.gravity_scale
            if self.combat.holding_velocity:
                frame.allow_run = False

        stunned = self.body.hitstun > 0
        if not stunned:
            for item in self.abilities:
                item.update(frame)
            if motion is None or not motion.lock_facing:
                if input.horizontal:
                    self.body.facing = input.horizontal
        if motion is not None:
            frame.max_fall *= motion.max_fall_scale

        if frame.allow_run:
            self._run(frame, 0 if stunned else input.horizontal, stunned)
        if frame.allow_gravity:
            self._gravity(frame)
        return frame

    def after_move(self, dt: float) -> None:
        """Call after collisions: detects landing and tracks air time."""
        if self.body.on_ground:
            if not self.grounded:
                for item in self.abilities:
                    item.on_land()
            self.grounded = True
            self.air_time = 0.0
        else:
            self.grounded = False
            self.air_time += dt

    def reset(self) -> None:
        self.grounded = False
        self.air_time = 0.0
        for item in self.abilities:
            item.reset()

    # -- physics helpers ---------------------------------------------------
    def _run(self, frame: MovementFrame, direction: int, stunned: bool) -> None:
        s = self.stats
        vx = self.body.vel.x
        target = direction * s.get("move_speed") * frame.run_scale
        if stunned:
            rate = s.get("hitstun_decel")
        elif self.grounded:
            speeding_up = target != 0 and (vx == 0 or (target > 0) == (vx > 0)) and abs(target) > abs(vx)
            rate = s.get("ground_accel") if speeding_up else s.get("ground_decel")
        else:
            speeding_up = target != 0 and (vx == 0 or (target > 0) == (vx > 0)) and abs(target) > abs(vx)
            rate = s.get("air_accel") if speeding_up else s.get("air_decel")
        step = rate * frame.dt
        if vx < target:
            vx = min(target, vx + step)
        elif vx > target:
            vx = max(target, vx - step)
        self.body.vel.x = vx

    def _gravity(self, frame: MovementFrame) -> None:
        s = self.stats
        g = s.get("gravity") * frame.gravity_scale
        if self.body.vel.y > 0:
            g *= s.get("fall_gravity_mult")
        self.body.vel.y = min(self.body.vel.y + g * frame.dt, frame.max_fall)
