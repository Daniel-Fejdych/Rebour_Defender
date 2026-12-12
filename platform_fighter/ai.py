
"""Data-driven enemy AI: a small state machine configured from JSON.
An AI definition looks like this (all keys except ``states`` are optional)::
    {
      "initial": "patrol",
      "transitions": [                      # checked from *any* state first
        {"to": "flee", "when": {"health_below": 0.25}, "once": true}
      ],
      "states": {
        "patrol": {
          "move": {"type": "patrol", "range": 96, "speed_scale": 0.5},
          "face": "movement",               # or "player"
          "jump": {"when_blocked": true, "chance": 0.01, "when_player_above": 48},
          "attacks": [{"attack": "slash", "chance": 0.1, "when": {"player_within": 50}}],
          "summon": {"enemy": "imp", "interval": 5, "max": 2},
          "contact_damage": 0,
          "tint": [255, 255, 255],
          "transitions": [{"to": "chase", "when": {"player_within": 250, "line_of_sight": true}}]
        }
      }
    }
Every frame the brain:
1. adds ``dt`` to the time spent in the current state;
2. takes the first matching global transition, otherwise the first matching
   transition of the current state (at most one transition per frame);
3. runs the (possibly new) state: movement, facing, jumping, attacks, summons.
A ``when`` block is a set of conditions that must *all* hold (they are
checked in the order written, so put ``chance`` last). For "or", add several
transitions to the same target state.
New behaviour is added in code by registering a function in
:data:`CONDITIONS` or :data:`MOVEMENTS` with the :func:`condition` /
:func:`movement` decorators; it then becomes usable from ``enemies.json``.
"""
from __future__ import annotations
import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable, Iterable, Mapping, Sequence
import pygame
from .tilemap import line_blocked, tiles_near
from .timing import chance_this_frame
if TYPE_CHECKING:  # pragma: no cover
    from .enemies import Enemy
    from .entities import Entity, Tile
# ---------------------------------------------------------------------------
# Context passed to conditions and movements
# ---------------------------------------------------------------------------
@dataclass
class AIContext:
    """Everything an AI decision may look at during one frame."""
    enemy: "Enemy"
    player: "Entity"
    tiles: Any  # a TileMap or a sequence of Tiles
    dt: float
    time: float
    state_time: float = 0.0
    _los: bool | None = field(default=None, repr=False)
    # Cached helpers -------------------------------------------------------
    @property
    def to_player(self) -> pygame.Vector2:
        return pygame.Vector2(self.player.rect.center) - pygame.Vector2(self.enemy.rect.center)
    @property
    def player_distance(self) -> float:
        return self.to_player.length()
    @property
    def to_home(self) -> pygame.Vector2:
        return self.enemy.home - pygame.Vector2(self.enemy.rect.midbottom)
    @property
    def line_of_sight(self) -> bool:
        """True when no solid tile lies on the line between both centres."""
        if self._los is None:
            start, end = self.enemy.rect.center, self.player.rect.center
            self._los = not line_blocked(self.tiles, start, end)
        return self._los
    def chance(self, probability_at_60_fps: float) -> bool:
        return chance_this_frame(probability_at_60_fps, self.dt, self.enemy.rng)
# ---------------------------------------------------------------------------
# Conditions
# ---------------------------------------------------------------------------
ConditionFn = Callable[[AIContext, Any], bool]
CONDITIONS: dict[str, ConditionFn] = {}
# Expected JSON type of each condition's value, used for validation.
CONDITION_TYPES: dict[str, type] = {}
def condition(name: str, value_type: type = float) -> Callable[[ConditionFn], ConditionFn]:
    """Register a condition usable in ``"when"`` blocks."""
    def register(fn: ConditionFn) -> ConditionFn:
        CONDITIONS[name] = fn
        CONDITION_TYPES[name] = value_type
        return fn
    return register
@condition("player_within")
def _player_within(ctx: AIContext, distance: float) -> bool:
    """Player centre is at most ``distance`` pixels away."""
    return ctx.player_distance <= distance
@condition("player_beyond")
def _player_beyond(ctx: AIContext, distance: float) -> bool:
    """Player centre is more than ``distance`` pixels away."""
    return ctx.player_distance > distance
@condition("player_dy_within")
def _player_dy_within(ctx: AIContext, distance: float) -> bool:
    """Player is roughly at the same height (vertical gap <= ``distance``)."""
    return abs(ctx.to_player.y) <= distance
@condition("player_above")
def _player_above(ctx: AIContext, distance: float) -> bool:
    """Player centre is more than ``distance`` pixels higher."""
    return -ctx.to_player.y > distance
@condition("player_below")
def _player_below(ctx: AIContext, distance: float) -> bool:
    """Player centre is more than ``distance`` pixels lower."""
    return ctx.to_player.y > distance
@condition("line_of_sight", bool)
def _line_of_sight(ctx: AIContext, expected: bool) -> bool:
    """No tile blocks the straight line to the player (or does, if false)."""
    return ctx.line_of_sight == expected
@condition("health_below")
def _health_below(ctx: AIContext, fraction: float) -> bool:
    """Health is below ``fraction`` (0..1) of maximum health."""
    return ctx.enemy.health < fraction * ctx.enemy.max_health
@condition("health_above")
def _health_above(ctx: AIContext, fraction: float) -> bool:
    return ctx.enemy.health >= fraction * ctx.enemy.max_health
@condition("after")
def _after(ctx: AIContext, seconds: float) -> bool:
    """At least ``seconds`` have been spent in the current state."""
    return ctx.state_time >= seconds
@condition("before")
def _before(ctx: AIContext, seconds: float) -> bool:
    return ctx.state_time < seconds
@condition("chance")
def _chance(ctx: AIContext, probability: float) -> bool:
    """Random roll; ``probability`` is per frame at 60 FPS."""
    return ctx.chance(probability)
@condition("away_from_home")
def _away_from_home(ctx: AIContext, distance: float) -> bool:
    """Further than ``distance`` pixels from the spawn point."""
    return ctx.to_home.length() > distance
@condition("near_home")
def _near_home(ctx: AIContext, distance: float) -> bool:
    """Horizontally within ``distance`` pixels of the spawn point (both axes
    for flying enemies)."""
    if ctx.enemy.uses_gravity:
        return abs(ctx.to_home.x) <= distance
    return ctx.to_home.length() <= distance
@condition("on_ground", bool)
def _on_ground(ctx: AIContext, expected: bool) -> bool:
    return ctx.enemy.on_ground == expected
@condition("blocked", bool)
def _blocked(ctx: AIContext, expected: bool) -> bool:
    """The last move bumped into a wall, floor, ceiling or character."""
    return ctx.enemy.blocked == expected
@condition("minions_below", int)
def _minions_below(ctx: AIContext, count: int) -> bool:
    """Fewer than ``count`` of this enemy's summons are alive."""
    return ctx.enemy.alive_minion_count() < count
def check_conditions(ctx: AIContext, when: Mapping[str, Any]) -> bool:
    """All conditions hold (an empty ``when`` is always true)."""
    return all(CONDITIONS[name](ctx, value) for name, value in when.items())
# ---------------------------------------------------------------------------
# Movements
# ---------------------------------------------------------------------------
MoveFn = Callable[[AIContext, Mapping[str, Any]], None]
@dataclass
class MovementType:
    apply: MoveFn
    on_enter: MoveFn | None = None
    params: frozenset[str] = frozenset()
MOVEMENTS: dict[str, MovementType] = {}
COMMON_MOVE_PARAMS = frozenset({"type", "speed", "speed_scale"})
def movement(
    name: str,
    params: Iterable[str] = (),
    on_enter: MoveFn | None = None,
) -> Callable[[MoveFn], MoveFn]:
    """Register a movement type usable as ``"move": {"type": name, ...}``."""
    def register(fn: MoveFn) -> MoveFn:
        MOVEMENTS[name] = MovementType(fn, on_enter, frozenset(params) | COMMON_MOVE_PARAMS)
        return fn
    return register
def move_speed(ctx: AIContext, params: Mapping[str, Any]) -> float:
    """``speed`` (absolute) wins over ``speed_scale`` x the enemy's speed."""
    if "speed" in params:
        return float(params["speed"])
    return ctx.enemy.speed * float(params.get("speed_scale", 1.0))
def _ground_has_floor_ahead(ctx: AIContext, direction: int) -> bool:
    """Is there solid ground just past the enemy's leading foot?"""
    rect = ctx.enemy.rect
    x = rect.right + 1 if direction > 0 else rect.left - 3
    probe = pygame.Rect(x, rect.bottom + 1, 2, 4)
    return any(probe.colliderect(tile.rect) for tile in tiles_near(ctx.tiles, probe))
def _steer(ctx: AIContext, direction: pygame.Vector2, speed: float, params: Mapping[str, Any]) -> None:
    """Move along ``direction``: horizontally for walkers, freely for flyers."""
    enemy = ctx.enemy
    if enemy.uses_gravity:
        dx = 0 if abs(direction.x) < 1e-6 else (1 if direction.x > 0 else -1)
        if dx and params.get("avoid_ledges") and enemy.on_ground and not _ground_has_floor_ahead(ctx, dx):
            dx = 0
        enemy.vel.x = dx * speed
    else:
        enemy.vel = direction.normalize() * speed if direction.length_squared() > 0 else pygame.Vector2()
@movement("idle")
def _idle(ctx: AIContext, params: Mapping[str, Any]) -> None:
    """Stand still (flyers hover in place)."""
    ctx.enemy.vel.x = 0
    if not ctx.enemy.uses_gravity:
        ctx.enemy.vel.y = 0
@movement("approach", params={"stop_distance", "avoid_ledges"})
def _approach(ctx: AIContext, params: Mapping[str, Any]) -> None:
    """Move toward the player, stopping ``stop_distance`` px short.
    Walkers only stop when they are level with the player: a walker standing
    on a ledge right above the player keeps walking so it drops down to fight
    (unless ``avoid_ledges`` holds it back).
    """
    offset = ctx.to_player
    enemy = ctx.enemy
    distance = abs(offset.x) if enemy.uses_gravity else offset.length()
    if distance <= params.get("stop_distance", 0):
        player_below = enemy.uses_gravity and offset.y > max(enemy.rect.height, 32)
        if not player_below:
            _idle(ctx, params)
            return
        # Keep going the way we face to step off the ledge.
        offset = pygame.Vector2(enemy.facing, 0)
    _steer(ctx, offset, move_speed(ctx, params), params)
@movement("flee", params={"avoid_ledges"})
def _flee(ctx: AIContext, params: Mapping[str, Any]) -> None:
    """Move directly away from the player."""
    away = -ctx.to_player
    if away.length_squared() == 0:
        away = pygame.Vector2(-ctx.enemy.facing, 0)
    _steer(ctx, away, move_speed(ctx, params), params)
@movement("keep_distance", params={"min", "max", "avoid_ledges"})
def _keep_distance(ctx: AIContext, params: Mapping[str, Any]) -> None:
    """Kite: back off inside ``min``, close in beyond ``max``, else hold."""
    offset = ctx.to_player
    distance = abs(offset.x) if ctx.enemy.uses_gravity else offset.length()
    if distance < params.get("min", 100):
        _steer(ctx, -offset if offset.length_squared() else pygame.Vector2(-ctx.enemy.facing, 0),
               move_speed(ctx, params), params)
    elif distance > params.get("max", 200):
        _steer(ctx, offset, move_speed(ctx, params), params)
    else:
        _idle(ctx, params)
def _patrol_enter(ctx: AIContext, params: Mapping[str, Any]) -> None:
    ctx.enemy.memory.setdefault("patrol_dir", ctx.enemy.facing or 1)
@movement("patrol", params={"range", "avoid_ledges"}, on_enter=_patrol_enter)
def _patrol(ctx: AIContext, params: Mapping[str, Any]) -> None:
    """Walk back and forth within ``range`` px of home, turning at walls and
    (unless ``avoid_ledges`` is false) at ledges."""
    enemy = ctx.enemy
    direction = enemy.memory.get("patrol_dir", 1)
    patrol_range = params.get("range", 96)
    from_home = enemy.rect.centerx - enemy.home.x
    if (from_home > patrol_range and direction > 0) or (from_home < -patrol_range and direction < 0):
        direction = -direction
    elif enemy.blocked_horizontal and enemy.vel.x * direction > 0:
        direction = -direction
    elif (
        enemy.uses_gravity
        and params.get("avoid_ledges", True)
        and enemy.on_ground
        and not _ground_has_floor_ahead(ctx, direction)
    ):
        direction = -direction
    enemy.memory["patrol_dir"] = direction
    enemy.vel.x = direction * move_speed(ctx, params)
    if not enemy.uses_gravity:
        enemy.vel.y = 0
@movement("return_home", params={"avoid_ledges"})
def _return_home(ctx: AIContext, params: Mapping[str, Any]) -> None:
    """Walk/fly back to the spawn point (the "leash" for guards)."""
    offset = ctx.to_home
    if ctx.enemy.uses_gravity:
        offset.y = 0
    if offset.length() <= 2:
        _idle(ctx, params)
        return
    _steer(ctx, offset, move_speed(ctx, params), params)
def _dash_enter(ctx: AIContext, params: Mapping[str, Any]) -> None:
    direction = ctx.to_player
    if ctx.enemy.uses_gravity or direction.length_squared() == 0:
        direction = pygame.Vector2(1 if direction.x > 0 else -1 if direction.x < 0 else ctx.enemy.facing, 0)
    ctx.enemy.memory["dash_dir"] = direction.normalize()
@movement("dash", on_enter=_dash_enter)
def _dash(ctx: AIContext, params: Mapping[str, Any]) -> None:
    """Charge in the direction of the player *as it was when the state began*
    (horizontal for walkers, diagonal dives for flyers)."""
    direction = ctx.enemy.memory.get("dash_dir", pygame.Vector2(ctx.enemy.facing, 0))
    speed = move_speed(ctx, params)
    if ctx.enemy.uses_gravity:
        ctx.enemy.vel.x = direction.x * speed
    else:
        ctx.enemy.vel = direction * speed
@movement("hover", params={"offset", "bob"})
def _hover(ctx: AIContext, params: Mapping[str, Any]) -> None:
    """Flyers: hold position at ``offset`` [x, y] from the player (x is
    mirrored to whichever side the enemy is on), bobbing by ``bob`` px."""
    enemy = ctx.enemy
    offset_x, offset_y = params.get("offset", (0, -100))
    side = -1 if enemy.rect.centerx < ctx.player.rect.centerx else 1
    bob = params.get("bob", 0) * math.sin(ctx.time * 3.0)
    target = pygame.Vector2(ctx.player.rect.center) + pygame.Vector2(offset_x * side, offset_y + bob)
    to_target = target - pygame.Vector2(enemy.rect.center)
    speed = move_speed(ctx, params)
    if to_target.length() < 4:
        _idle(ctx, params)
        return
    # Slow down near the target so the hover doesn't jitter.
    speed = min(speed, to_target.length() * 4)
    if enemy.uses_gravity:
        enemy.vel.x = math.copysign(speed, to_target.x)
    else:
        enemy.vel = to_target.normalize() * speed
@movement("wander", params={"interval"})
def _wander(ctx: AIContext, params: Mapping[str, Any]) -> None:
    """Pick a new random direction every ``interval`` seconds."""
    enemy = ctx.enemy
    timer = enemy.memory.get("wander_timer", 0.0) - ctx.dt
    if timer <= 0 or enemy.blocked:
        timer = float(params.get("interval", 1.0))
        angle = enemy.rng() * 360.0
        enemy.memory["wander_dir"] = pygame.Vector2(1, 0).rotate(angle)
    enemy.memory["wander_timer"] = timer
    direction = enemy.memory.get("wander_dir", pygame.Vector2(1, 0))
    speed = move_speed(ctx, params)
    if enemy.uses_gravity:
        enemy.vel.x = math.copysign(speed, direction.x)
    else:
        enemy.vel = direction * speed
# ---------------------------------------------------------------------------
# Brain: runs an AI definition for one enemy
# ---------------------------------------------------------------------------
class Brain:
    """Executes a validated AI definition for a single enemy."""
    def __init__(self, definition: Mapping[str, Any]) -> None:
        self.definition = definition
        self.states: Mapping[str, Mapping[str, Any]] = definition["states"]
        self.global_transitions: Sequence[Mapping[str, Any]] = definition.get("transitions", ())
        self.state = definition.get("initial") or next(iter(self.states))
        self.state_time = 0.0
        self.fired_once: set[int] = set()
        self._entered = False
        self.summon_timer = 0.0
    @property
    def current(self) -> Mapping[str, Any]:
        return self.states[self.state]
    def enter(self, state: str, ctx: AIContext) -> None:
        """Switch state and run the new state's movement ``on_enter`` hook."""
        self.state = state
        self.state_time = 0.0
        self.summon_timer = 0.0
        ctx.state_time = 0.0
        spec = self.current
        move = spec.get("move", {"type": "idle"})
        hook = MOVEMENTS[move["type"]].on_enter
        if hook is not None:
            hook(ctx, move)
        ctx.enemy.on_state_enter(spec)
    def _pick_transition(self, ctx: AIContext) -> str | None:
        for index, transition in enumerate(self.global_transitions):
            target = transition["to"]
            if target == self.state:
                continue
            if index in self.fired_once:
                continue
            allowed = transition.get("from")
            if allowed is not None and self.state not in allowed:
                continue
            if check_conditions(ctx, transition.get("when", {})):
                if transition.get("once"):
                    self.fired_once.add(index)
                return target
        for transition in self.current.get("transitions", ()):
            if check_conditions(ctx, transition.get("when", {})):
                return transition["to"]
        return None
    def update(self, ctx: AIContext) -> None:
        if not self._entered:
            self._entered = True
            self.enter(self.state, ctx)
        self.state_time += ctx.dt
        ctx.state_time = self.state_time
        target = self._pick_transition(ctx)
        if target is not None:
            self.enter(target, ctx)
        self._act(ctx)
    def _act(self, ctx: AIContext) -> None:
        enemy = ctx.enemy
        spec = self.current
        move = spec.get("move", {"type": "idle"})
        MOVEMENTS[move["type"]].apply(ctx, move)
        face = spec.get("face", "movement")
        if face == "player":
            enemy.facing_override = 1 if ctx.to_player.x >= 0 else -1
            enemy.facing = enemy.facing_override
        else:
            enemy.facing_override = None
        jump = spec.get("jump")
        if jump and enemy.uses_gravity and enemy.on_ground:
            wants_jump = (
                (jump.get("when_blocked") and enemy.blocked_horizontal)
                or ("when_player_above" in jump and -ctx.to_player.y > jump["when_player_above"])
                or ("chance" in jump and ctx.chance(jump["chance"]))
            )
            if wants_jump:
                enemy.vel.y = -enemy.jump_speed
        for attack in spec.get("attacks", ()):
            if not enemy.can_attack(attack["attack"], ctx.time):
                continue
            if not check_conditions(ctx, attack.get("when", {})):
                continue
            if "chance" in attack and not ctx.chance(attack["chance"]):
                continue
            enemy.try_attack(attack["attack"], ctx.time, target=ctx.player)
        summon = spec.get("summon")
        if summon:
            self.summon_timer += ctx.dt
            if self.summon_timer >= summon.get("interval", 5.0):
                self.summon_timer = 0.0
                free = summon.get("max", 3) - enemy.alive_minion_count()
                for _ in range(max(0, min(summon.get("count", 1), free))):
                    enemy.request_summon(summon["enemy"])
# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
STATE_KEYS = frozenset(
    {"move", "face", "jump", "attacks", "summon", "contact_damage", "tint", "transitions"}
)
TRANSITION_KEYS = frozenset({"to", "when", "once", "from"})
JUMP_KEYS = frozenset({"when_blocked", "when_player_above", "chance"})
ATTACK_USE_KEYS = frozenset({"attack", "when", "chance"})
SUMMON_KEYS = frozenset({"enemy", "interval", "max", "count"})
def _visible_keys(data: Mapping[str, Any]) -> set[str]:
    """Keys starting with ``_`` are comments and are ignored everywhere."""
    return {key for key in data if not key.startswith("_")}
def _check_when(when: Any, where: str, errors: list[str]) -> None:
    if not isinstance(when, Mapping):
        errors.append(f"{where}: 'when' must be an object")
        return
    for name, value in when.items():
        if name.startswith("_"):
            continue
        if name not in CONDITIONS:
            errors.append(
                f"{where}: unknown condition {name!r} (known: {', '.join(sorted(CONDITIONS))})"
            )
            continue
        expected = CONDITION_TYPES[name]
        if expected is bool:
            ok = isinstance(value, bool)
        elif expected is int:
            ok = isinstance(value, int) and not isinstance(value, bool)
        else:
            ok = isinstance(value, (int, float)) and not isinstance(value, bool)
        if not ok:
            errors.append(f"{where}: condition {name!r} expects a {expected.__name__}")
def _check_transitions(transitions: Any, states: Mapping[str, Any], where: str, errors: list[str]) -> None:
    if not isinstance(transitions, list):
        errors.append(f"{where}: 'transitions' must be a list")
        return
    for i, transition in enumerate(transitions):
        here = f"{where} transition #{i + 1}"
        if not isinstance(transition, Mapping):
            errors.append(f"{here}: must be an object")
            continue
        unknown = _visible_keys(transition) - TRANSITION_KEYS
        if unknown:
            errors.append(f"{here}: unknown key(s) {', '.join(sorted(unknown))}")
        if transition.get("to") not in states:
            errors.append(f"{here}: 'to' must name a state, got {transition.get('to')!r}")
        for source in transition.get("from", ()) or ():
            if source not in states:
                errors.append(f"{here}: 'from' names unknown state {source!r}")
        _check_when(transition.get("when", {}), here, errors)
def validate_ai(
    definition: Any,
    attack_names: Iterable[str] = (),
    enemy_names: Iterable[str] | None = None,
    where: str = "ai",
) -> list[str]:
    """Return a list of problems with an AI definition (empty when valid).
    ``attack_names`` are the attacks the enemy owns; ``enemy_names`` (if
    given) are the enemy kinds that may be summoned.
    """
    errors: list[str] = []
    if not isinstance(definition, Mapping):
        return [f"{where}: must be an object"]
    unknown = _visible_keys(definition) - {"initial", "transitions", "states"}
    if unknown:
        errors.append(f"{where}: unknown key(s) {', '.join(sorted(unknown))}")
    states = definition.get("states")
    if not isinstance(states, Mapping) or not states:
        return errors + [f"{where}: 'states' must be a non-empty object"]
    attack_names = set(attack_names)
    enemy_names = set(enemy_names) if enemy_names is not None else None
    initial = definition.get("initial")
    if initial is not None and initial not in states:
        errors.append(f"{where}: initial state {initial!r} does not exist")
    _check_transitions(definition.get("transitions", []), states, f"{where} (global)", errors)
    for state_name, state in states.items():
        here = f"{where} state {state_name!r}"
        if not isinstance(state, Mapping):
            errors.append(f"{here}: must be an object")
            continue
        unknown = _visible_keys(state) - STATE_KEYS
        if unknown:
            errors.append(f"{here}: unknown key(s) {', '.join(sorted(unknown))}")
        move = state.get("move", {"type": "idle"})
        if not isinstance(move, Mapping) or move.get("type") not in MOVEMENTS:
            errors.append(
                f"{here}: 'move.type' must be one of {', '.join(sorted(MOVEMENTS))}"
            )
        else:
            bad = _visible_keys(move) - MOVEMENTS[move["type"]].params
            if bad:
                errors.append(f"{here}: movement {move['type']!r} has no parameter(s) {', '.join(sorted(bad))}")
        if state.get("face", "movement") not in ("movement", "player"):
            errors.append(f"{here}: 'face' must be 'movement' or 'player'")
        jump = state.get("jump")
        if jump is not None:
            if not isinstance(jump, Mapping):
                errors.append(f"{here}: 'jump' must be an object")
            elif _visible_keys(jump) - JUMP_KEYS:
                errors.append(f"{here}: unknown jump key(s) {', '.join(sorted(_visible_keys(jump) - JUMP_KEYS))}")
        attacks = state.get("attacks", [])
        if not isinstance(attacks, list):
            errors.append(f"{here}: 'attacks' must be a list")
            attacks = []
        for use in attacks:
            if not isinstance(use, Mapping):
                errors.append(f"{here}: each attack use must be an object")
                continue
            if _visible_keys(use) - ATTACK_USE_KEYS:
                errors.append(f"{here}: unknown attack-use key(s) {', '.join(sorted(_visible_keys(use) - ATTACK_USE_KEYS))}")
            if use.get("attack") not in attack_names:
                errors.append(f"{here}: uses unknown attack {use.get('attack')!r}")
            _check_when(use.get("when", {}), f"{here} attack {use.get('attack')!r}", errors)
        summon = state.get("summon")
        if summon is not None:
            if not isinstance(summon, Mapping) or "enemy" not in summon:
                errors.append(f"{here}: 'summon' needs an 'enemy'")
            else:
                if _visible_keys(summon) - SUMMON_KEYS:
                    errors.append(f"{here}: unknown summon key(s) {', '.join(sorted(_visible_keys(summon) - SUMMON_KEYS))}")
                if enemy_names is not None and summon["enemy"] not in enemy_names:
                    errors.append(f"{here}: summons unknown enemy {summon['enemy']!r}")
        tint = state.get("tint")
        if tint is not None and not (
            isinstance(tint, list) and len(tint) == 3 and all(isinstance(c, int) and 0 <= c <= 255 for c in tint)
        ):
            errors.append(f"{here}: 'tint' must be [r, g, b] with values 0-255")
        contact = state.get("contact_damage", 0)
        if not isinstance(contact, (int, float)) or isinstance(contact, bool) or contact < 0:
            errors.append(f"{here}: 'contact_damage' must be a number >= 0")
        _check_transitions(state.get("transitions", []), states, here, errors)
    return errors
