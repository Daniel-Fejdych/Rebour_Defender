"""Tests for the data-driven AI engine (conditions, movements, brain, validation)."""

from __future__ import annotations

import pygame
import pytest

from platform_fighter import ai
from platform_fighter.ai import AIContext, Brain, CONDITIONS, MOVEMENTS, check_conditions, validate_ai
from platform_fighter.entities import Tile
from platform_fighter.player import Player
from tests.helpers import DT, always, mini_registry, never, spawn

GROUND_Y = 64 - 28


@pytest.fixture
def registry():
    return mini_registry()


@pytest.fixture
def floor():
    return [Tile(x, 64) for x in range(0, 640, 32)]


def ctx_for(enemy, player, tiles=(), dt=DT, time=0.0, state_time=0.0):
    return AIContext(enemy=enemy, player=player, tiles=tuple(tiles), dt=dt, time=time, state_time=state_time)


# ---------------------------------------------------------------------------
# Conditions
# ---------------------------------------------------------------------------
def test_distance_conditions(registry):
    enemy = spawn(registry, "dummy", 0, 0)
    player = Player(300, 400)  # centre distance exactly 500
    ctx = ctx_for(enemy, player)
    assert CONDITIONS["player_within"](ctx, 500)
    assert not CONDITIONS["player_within"](ctx, 499)
    assert CONDITIONS["player_beyond"](ctx, 499)
    assert not CONDITIONS["player_beyond"](ctx, 500)


def test_vertical_conditions(registry):
    enemy = spawn(registry, "dummy", 0, 100)
    ctx_above = ctx_for(enemy, Player(0, 0))
    assert CONDITIONS["player_above"](ctx_above, 50)
    assert not CONDITIONS["player_above"](ctx_above, 100)
    assert not CONDITIONS["player_below"](ctx_above, 0)
    assert CONDITIONS["player_dy_within"](ctx_above, 100)
    assert not CONDITIONS["player_dy_within"](ctx_above, 99)
    ctx_below = ctx_for(enemy, Player(0, 200))
    assert CONDITIONS["player_below"](ctx_below, 99)


def test_line_of_sight(registry):
    enemy = spawn(registry, "dummy", 0, 0)
    player = Player(200, 0)
    assert CONDITIONS["line_of_sight"](ctx_for(enemy, player), True)
    wall = Tile(100, 0)
    ctx = ctx_for(enemy, player, [wall])
    assert CONDITIONS["line_of_sight"](ctx, False)
    assert not CONDITIONS["line_of_sight"](ctx, True)


def test_line_of_sight_is_cached_per_context(registry):
    enemy = spawn(registry, "dummy", 0, 0)
    ctx = ctx_for(enemy, Player(200, 0))
    assert ctx.line_of_sight
    ctx.tiles = (Tile(100, 0),)
    assert ctx.line_of_sight, "computed once per frame"


def test_health_conditions(registry):
    enemy = spawn(registry, "dummy")  # 40 hp
    ctx = ctx_for(enemy, Player(0, 0))
    enemy.health = 19
    assert CONDITIONS["health_below"](ctx, 0.5)
    enemy.health = 20
    assert not CONDITIONS["health_below"](ctx, 0.5)
    assert CONDITIONS["health_above"](ctx, 0.5)


def test_time_conditions(registry):
    ctx = ctx_for(spawn(registry, "dummy"), Player(0, 0), state_time=1.0)
    assert CONDITIONS["after"](ctx, 1.0)
    assert not CONDITIONS["after"](ctx, 1.5)
    assert CONDITIONS["before"](ctx, 1.5)
    assert not CONDITIONS["before"](ctx, 1.0)


def test_chance_condition_uses_enemy_rng(registry):
    player = Player(0, 0)
    assert CONDITIONS["chance"](ctx_for(spawn(registry, "dummy", rng=always), player), 0.1)
    assert not CONDITIONS["chance"](ctx_for(spawn(registry, "dummy", rng=never), player), 0.1)


def test_home_conditions_for_walkers_use_horizontal_distance(registry):
    enemy = spawn(registry, "dummy", 100, 0)
    ctx = ctx_for(enemy, Player(0, 0))
    assert CONDITIONS["near_home"](ctx, 0)
    enemy.rect.x += 50
    enemy.rect.y -= 500  # height doesn't matter for walkers
    assert CONDITIONS["near_home"](ctx, 50)
    assert not CONDITIONS["near_home"](ctx, 49)
    assert CONDITIONS["away_from_home"](ctx, 100)


def test_home_conditions_for_flyers_use_full_distance(registry):
    enemy = spawn(registry, "flyer", 100, 100)
    ctx = ctx_for(enemy, Player(0, 0))
    enemy.rect.y -= 40
    assert not CONDITIONS["near_home"](ctx, 39)
    assert CONDITIONS["near_home"](ctx, 40)


def test_state_flag_conditions(registry):
    enemy = spawn(registry, "dummy")
    ctx = ctx_for(enemy, Player(0, 0))
    enemy.on_ground = True
    assert CONDITIONS["on_ground"](ctx, True)
    enemy.blocked_horizontal = True
    assert CONDITIONS["blocked"](ctx, True)
    assert not CONDITIONS["blocked"](ctx, False)


def test_walkers_ignore_vertical_bumps_for_blocked(registry):
    # Walkers touch the floor every frame; that must not count as "blocked"
    # (otherwise a charger would stun itself the moment it starts charging).
    walker = spawn(registry, "dummy")
    walker.blocked_vertical = True
    assert not walker.blocked
    flyer = spawn(registry, "flyer")
    flyer.blocked_vertical = True
    assert flyer.blocked


def test_minions_below(registry):
    boss = spawn(registry, "summoner")
    ctx = ctx_for(boss, Player(0, 0))
    assert CONDITIONS["minions_below"](ctx, 1)
    minion = spawn(registry, "flyer")
    group = pygame.sprite.Group(minion)
    boss.adopt_minion(minion)
    assert not CONDITIONS["minions_below"](ctx, 1)
    minion.health = 0
    assert CONDITIONS["minions_below"](ctx, 1)
    group.empty()


def test_check_conditions_is_an_and_and_short_circuits(registry):
    rolls = []

    def rng():
        rolls.append(1)
        return 0.0

    enemy = spawn(registry, "dummy", rng=rng)
    ctx = ctx_for(enemy, Player(1000, 0))
    assert check_conditions(ctx, {})
    assert not check_conditions(ctx, {"player_within": 10, "chance": 1.0})
    assert rolls == [], "chance isn't rolled when an earlier condition fails"
    assert check_conditions(ctx, {"player_beyond": 10, "chance": 1.0})


def test_custom_condition_registration(registry, monkeypatch):
    monkeypatch.setitem(CONDITIONS, "always_true", lambda ctx, value: True)
    monkeypatch.setitem(ai.CONDITION_TYPES, "always_true", bool)
    assert validate_ai({"states": {"a": {"transitions": [{"to": "a", "when": {"always_true": True}}]}}}) == []


# ---------------------------------------------------------------------------
# Movements
# ---------------------------------------------------------------------------
def run_move(enemy, player, move, tiles=(), **ctx_kwargs):
    ctx = ctx_for(enemy, player, tiles, **ctx_kwargs)
    movement = MOVEMENTS[move["type"]]
    if movement.on_enter:
        movement.on_enter(ctx, move)
    movement.apply(ctx, move)
    return ctx


def test_idle(registry):
    walker = spawn(registry, "dummy")
    walker.vel.update(50, 30)
    run_move(walker, Player(0, 0), {"type": "idle"})
    assert walker.vel == (0, 30), "walkers keep falling"
    flyer = spawn(registry, "flyer")
    flyer.vel.update(50, 30)
    run_move(flyer, Player(0, 0), {"type": "idle"})
    assert flyer.vel == (0, 0)


@pytest.mark.parametrize("player_x, direction", [(300, 1), (-300, -1)])
def test_approach_walker(registry, player_x, direction):
    enemy = spawn(registry, "dummy", 0, GROUND_Y)
    run_move(enemy, Player(player_x, GROUND_Y), {"type": "approach"})
    assert enemy.vel.x == 100 * direction


def test_approach_stop_distance_when_level(registry):
    enemy = spawn(registry, "dummy", 0, GROUND_Y)
    run_move(enemy, Player(30, GROUND_Y), {"type": "approach", "stop_distance": 40})
    assert enemy.vel.x == 0


def test_approach_walker_steps_off_ledge_when_player_is_below(registry):
    enemy = spawn(registry, "dummy", 0, 0)
    enemy.facing = -1
    run_move(enemy, Player(10, 200), {"type": "approach", "stop_distance": 40})
    assert enemy.vel.x == -100


def test_approach_flyer_moves_diagonally(registry):
    enemy = spawn(registry, "flyer", 0, 0)
    player = Player(0, 0)
    player.rect.center = (enemy.rect.centerx + 300, enemy.rect.centery + 400)
    run_move(enemy, player, {"type": "approach", "speed": 50})
    assert enemy.vel.x == pytest.approx(30)
    assert enemy.vel.y == pytest.approx(40)


def test_speed_scale_and_absolute_speed(registry):
    enemy = spawn(registry, "dummy", 0, GROUND_Y)
    run_move(enemy, Player(300, GROUND_Y), {"type": "approach", "speed_scale": 0.5})
    assert enemy.vel.x == 50
    run_move(enemy, Player(300, GROUND_Y), {"type": "approach", "speed": 7, "speed_scale": 3})
    assert enemy.vel.x == 7, "absolute speed wins"


def test_avoid_ledges_stops_at_the_edge(registry):
    ledge = [Tile(0, 64), Tile(32, 64)]
    enemy = spawn(registry, "dummy", 36, GROUND_Y)  # right foot past x=64
    enemy.on_ground = True
    run_move(enemy, Player(400, GROUND_Y), {"type": "approach", "avoid_ledges": True}, ledge)
    assert enemy.vel.x == 0
    run_move(enemy, Player(400, GROUND_Y), {"type": "approach"}, ledge)
    assert enemy.vel.x == 100, "without avoid_ledges it walks off"


def test_flee(registry):
    enemy = spawn(registry, "dummy", 100, GROUND_Y)
    run_move(enemy, Player(0, GROUND_Y), {"type": "flee"})
    assert enemy.vel.x == 100


def test_flee_from_same_spot_backs_away_from_facing(registry):
    enemy = spawn(registry, "flyer", 0, 0)
    player = Player(0, 0)
    player.rect.center = enemy.rect.center
    enemy.facing = 1
    run_move(enemy, player, {"type": "flee"})
    assert enemy.vel.x < 0


@pytest.mark.parametrize("gap, expected", [(50, -100), (150, 0), (400, 100)])
def test_keep_distance(registry, gap, expected):
    enemy = spawn(registry, "dummy", 0, GROUND_Y)
    player = Player(0, GROUND_Y)
    player.rect.centerx = enemy.rect.centerx + gap
    run_move(enemy, player, {"type": "keep_distance", "min": 100, "max": 200})
    assert enemy.vel.x == expected


def test_patrol_turns_at_range(registry, floor):
    enemy = spawn(registry, "dummy", 200, GROUND_Y)
    enemy.on_ground = True
    move = {"type": "patrol", "range": 32}
    run_move(enemy, Player(0, GROUND_Y), move, floor)
    assert enemy.vel.x == 100
    enemy.rect.x += 40
    run_move(enemy, Player(0, GROUND_Y), move, floor)
    assert enemy.vel.x == -100


def test_patrol_turns_at_walls(registry, floor):
    enemy = spawn(registry, "dummy", 200, GROUND_Y)
    enemy.memory["patrol_dir"] = 1
    enemy.vel.x = 100
    enemy.blocked_horizontal = True
    run_move(enemy, Player(0, GROUND_Y), {"type": "patrol", "range": 500}, floor)
    assert enemy.vel.x == -100


def test_patrol_turns_at_ledges_unless_disabled(registry):
    ledge = [Tile(0, 64), Tile(32, 64)]
    enemy = spawn(registry, "dummy", 36, GROUND_Y)
    enemy.on_ground = True
    enemy.memory["patrol_dir"] = 1
    run_move(enemy, Player(0, GROUND_Y), {"type": "patrol", "range": 500}, ledge)
    assert enemy.vel.x == -100
    enemy.memory["patrol_dir"] = 1
    run_move(enemy, Player(0, GROUND_Y), {"type": "patrol", "range": 500, "avoid_ledges": False}, ledge)
    assert enemy.vel.x == 100


def test_flying_patrol_holds_altitude(registry):
    enemy = spawn(registry, "flyer", 100, 100)
    enemy.vel.y = 50
    run_move(enemy, Player(0, 0), {"type": "patrol"})
    assert enemy.vel.y == 0 and enemy.vel.x != 0


def test_return_home(registry):
    enemy = spawn(registry, "dummy", 100, GROUND_Y)
    enemy.rect.x += 80
    run_move(enemy, Player(0, GROUND_Y), {"type": "return_home"})
    assert enemy.vel.x == -100
    enemy.rect.x -= 80
    run_move(enemy, Player(0, GROUND_Y), {"type": "return_home"})
    assert enemy.vel.x == 0


def test_flyer_returns_home_in_2d(registry):
    enemy = spawn(registry, "flyer", 100, 100)
    enemy.rect.y -= 100
    run_move(enemy, Player(0, 0), {"type": "return_home"})
    assert enemy.vel.y == pytest.approx(100)


def test_dash_locks_direction_on_enter(registry):
    enemy = spawn(registry, "dummy", 100, GROUND_Y)
    player = Player(300, GROUND_Y)
    ctx = run_move(enemy, player, {"type": "dash", "speed": 400})
    assert enemy.vel.x == 400
    player.rect.x = -300  # player moves behind: the dash doesn't turn
    MOVEMENTS["dash"].apply(ctx, {"type": "dash", "speed": 400})
    assert enemy.vel.x == 400


def test_flying_dash_dives_at_player(registry):
    enemy = spawn(registry, "flyer", 0, 0)
    player = Player(0, 0)
    player.rect.center = (enemy.rect.centerx + 30, enemy.rect.centery + 40)
    run_move(enemy, player, {"type": "dash", "speed": 100})
    assert (round(enemy.vel.x), round(enemy.vel.y)) == (60, 80)


def test_hover_moves_to_offset_point(registry):
    enemy = spawn(registry, "flyer", 0, 0)
    player = Player(400, 400)
    run_move(enemy, player, {"type": "hover", "offset": [0, -100], "speed": 100})
    assert enemy.vel.y > 0 and enemy.vel.x > 0
    # At the target it stops.
    enemy.rect.center = (player.rect.centerx, player.rect.centery - 100)
    run_move(enemy, player, {"type": "hover", "offset": [0, -100]})
    assert enemy.vel == (0, 0)


def test_wander_changes_direction_on_interval(registry):
    values = iter([0.25, 0.75])
    enemy = spawn(registry, "flyer", 100, 100, rng=lambda: next(values))
    move = {"type": "wander", "interval": 0.5, "speed": 10}
    run_move(enemy, Player(0, 0), move, dt=0.1)
    first = pygame.Vector2(enemy.vel)
    assert first.y == pytest.approx(10)  # 90 degrees
    run_move(enemy, Player(0, 0), move, dt=0.1)
    assert enemy.vel == first, "keeps direction until the interval passes"
    run_move(enemy, Player(0, 0), move, dt=0.5)
    assert enemy.vel.y == pytest.approx(-10)  # 270 degrees


# ---------------------------------------------------------------------------
# Brain
# ---------------------------------------------------------------------------
def make_brain_enemy(registry, ai_def, rng=never, kind="dummy"):
    enemy = spawn(registry, kind, rng=rng)
    enemy.brain = Brain(ai_def)
    return enemy


def test_initial_state_defaults_to_first_state(registry):
    brain = Brain({"states": {"b": {}, "a": {}}})
    assert brain.state == "b"
    assert Brain({"initial": "a", "states": {"b": {}, "a": {}}}).state == "a"


def test_transition_after_time(registry):
    enemy = make_brain_enemy(registry, {"states": {
        "a": {"transitions": [{"to": "b", "when": {"after": 0.45}}]},
        "b": {},
    }})
    player = Player(0, 0)
    for _ in range(4):
        enemy.brain.update(ctx_for(enemy, player, dt=0.1))
    assert enemy.state == "a"
    enemy.brain.update(ctx_for(enemy, player, dt=0.1))
    assert enemy.state == "b"
    assert enemy.brain.state_time == 0.0


def test_first_matching_transition_wins(registry):
    enemy = make_brain_enemy(registry, {"states": {
        "a": {"transitions": [{"to": "b"}, {"to": "c"}]},
        "b": {}, "c": {},
    }})
    enemy.brain.update(ctx_for(enemy, Player(0, 0)))
    assert enemy.state == "b"


def test_only_one_transition_per_frame(registry):
    enemy = make_brain_enemy(registry, {"states": {
        "a": {"transitions": [{"to": "b"}]},
        "b": {"transitions": [{"to": "c"}]},
        "c": {},
    }})
    enemy.brain.update(ctx_for(enemy, Player(0, 0)))
    assert enemy.state == "b"
    enemy.brain.update(ctx_for(enemy, Player(0, 0)))
    assert enemy.state == "c"


def test_global_transitions_take_priority_and_once(registry):
    ai_def = {
        "transitions": [{"to": "rage", "when": {"health_below": 0.5}, "once": True}],
        "states": {
            "calm": {},
            "rage": {"transitions": [{"to": "calm", "when": {"after": 0.1}}]},
        },
    }
    enemy = make_brain_enemy(registry, ai_def)
    player = Player(0, 0)
    enemy.brain.update(ctx_for(enemy, player))
    assert enemy.state == "calm"
    enemy.health = 1
    enemy.brain.update(ctx_for(enemy, player))
    assert enemy.state == "rage"
    for _ in range(20):
        enemy.brain.update(ctx_for(enemy, player))
    assert enemy.state == "calm", "'once' transitions never fire again"


def test_global_transition_from_filter(registry):
    ai_def = {
        "transitions": [{"to": "c", "from": ["b"]}],
        "states": {"a": {"transitions": [{"to": "b", "when": {"after": 0.05}}]}, "b": {}, "c": {}},
    }
    enemy = make_brain_enemy(registry, ai_def)
    player = Player(0, 0)
    enemy.brain.update(ctx_for(enemy, player))
    assert enemy.state == "a", "global transition ignored outside 'from'"
    for _ in range(5):
        enemy.brain.update(ctx_for(enemy, player))
    assert enemy.state == "c"


def test_global_transition_skips_current_state(registry):
    enemy = make_brain_enemy(registry, {"transitions": [{"to": "a"}], "states": {"a": {}}})
    enemy.brain.update(ctx_for(enemy, Player(0, 0)))
    enemy.brain.update(ctx_for(enemy, Player(0, 0)))
    assert enemy.brain.state_time == pytest.approx(2 * DT), "no self re-entry"


def test_state_tint_and_contact_damage(registry):
    enemy = make_brain_enemy(registry, {"states": {
        "a": {"tint": [1, 2, 3], "contact_damage": 7, "transitions": [{"to": "b", "when": {"after": 0.02}}]},
        "b": {},
    }})
    enemy.brain.update(ctx_for(enemy, Player(0, 0)))
    assert enemy.color == (1, 2, 3)
    assert enemy.contact_damage == 7
    enemy.brain.update(ctx_for(enemy, Player(0, 0)))
    assert enemy.color == enemy.spec.color
    assert enemy.contact_damage == 0


def test_face_player(registry):
    enemy = make_brain_enemy(registry, {"states": {"a": {"face": "player"}}})
    enemy.facing = 1
    enemy.brain.update(ctx_for(enemy, Player(-300, 0)))
    assert enemy.facing == -1 and enemy.facing_override == -1


def test_face_movement_clears_override(registry):
    enemy = make_brain_enemy(registry, {"states": {"a": {}}})
    enemy.facing_override = 1
    enemy.brain.update(ctx_for(enemy, Player(-300, 0)))
    assert enemy.facing_override is None


@pytest.mark.parametrize(
    "jump, setup, expected",
    [
        ({"when_blocked": True}, {"blocked_horizontal": True}, True),
        ({"when_blocked": True}, {}, False),
        ({"when_player_above": 50}, {"player_y": -200}, True),
        ({"when_player_above": 50}, {"player_y": 0}, False),
        ({"chance": 0.5}, {"rng": always}, True),
        ({"chance": 0.5}, {}, False),
        ({"when_blocked": True}, {"blocked_horizontal": True, "airborne": True}, False),
    ],
)
def test_jump_rules(registry, jump, setup, expected):
    enemy = make_brain_enemy(registry, {"states": {"a": {"jump": jump}}}, rng=setup.get("rng", never))
    enemy.on_ground = not setup.get("airborne", False)
    enemy.blocked_horizontal = setup.get("blocked_horizontal", False)
    player = Player(enemy.rect.x, enemy.rect.y + setup.get("player_y", 0))
    enemy.brain.update(ctx_for(enemy, player))
    assert (enemy.vel.y == -enemy.jump_speed) is expected


def test_flyers_never_jump(registry):
    enemy = make_brain_enemy(registry, {"states": {"a": {"jump": {"when_blocked": True}}}}, kind="flyer")
    enemy.on_ground = True
    enemy.blocked_horizontal = True
    enemy.brain.update(ctx_for(enemy, Player(0, 0)))
    assert enemy.vel.y == 0


def test_attacks_respect_conditions_chance_and_cooldown(registry):
    ai_def = {"states": {"a": {"attacks": [{"attack": "melee", "when": {"player_within": 60}, "chance": 0.5}]}}}
    far = make_brain_enemy(registry, ai_def, rng=always)
    far.brain.update(ctx_for(far, Player(500, 0)))
    assert far.attacks == []

    unlucky = make_brain_enemy(registry, ai_def, rng=never)
    unlucky.brain.update(ctx_for(unlucky, Player(10, 0)))
    assert unlucky.attacks == []

    lucky = make_brain_enemy(registry, ai_def, rng=always)
    lucky.brain.update(ctx_for(lucky, Player(10, 0), time=1.0))
    assert len(lucky.attacks) == 1
    lucky.brain.update(ctx_for(lucky, Player(10, 0), time=1.1))
    assert len(lucky.attacks) == 1, "cooldown (0.5 s) respected"


def test_first_ready_attack_does_not_block_others(registry):
    ai_def = {"states": {"a": {"attacks": [{"attack": "melee"}]}}}
    enemy = make_brain_enemy(registry, ai_def)
    enemy.brain.update(ctx_for(enemy, Player(10, 0)))
    assert len(enemy.attacks) == 1


def test_summon_interval_and_cap(registry):
    boss = spawn(registry, "summoner")
    player = Player(0, 0)
    boss.brain.update(ctx_for(boss, player, dt=0.05))
    assert boss.pending_summons == []
    boss.brain.update(ctx_for(boss, player, dt=0.05))
    assert len(boss.pending_summons) == 1
    # Pretend two minions are alive: the cap (max 2) stops further summons.
    group = pygame.sprite.Group()
    for _ in range(2):
        minion = spawn(registry, "flyer")
        group.add(minion)
        boss.adopt_minion(minion)
    boss.pending_summons.clear()
    for _ in range(10):
        boss.brain.update(ctx_for(boss, player, dt=0.05))
    assert boss.pending_summons == []


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def errors_for(ai_def, attacks=("melee",), enemies=("imp",)):
    return validate_ai(ai_def, attacks, enemies)


def test_valid_definition_has_no_errors():
    ai_def = {
        "initial": "a",
        "_comment": "ignored",
        "transitions": [{"to": "b", "when": {"health_below": 0.5}, "once": True, "from": ["a"]}],
        "states": {
            "a": {
                "move": {"type": "patrol", "range": 10, "speed_scale": 0.5},
                "face": "player",
                "jump": {"when_blocked": True, "chance": 0.1, "when_player_above": 4},
                "attacks": [{"attack": "melee", "chance": 0.1, "when": {"player_within": 5}}],
                "summon": {"enemy": "imp", "interval": 1, "max": 2, "count": 1},
                "contact_damage": 5,
                "tint": [1, 2, 3],
                "transitions": [{"to": "b", "when": {"after": 1, "line_of_sight": True}}],
            },
            "b": {},
        },
    }
    assert errors_for(ai_def) == []


@pytest.mark.parametrize(
    "ai_def, message",
    [
        ([], "must be an object"),
        ({"states": {}}, "non-empty"),
        ({"states": {"a": {}}, "brain": 1}, "unknown key"),
        ({"initial": "x", "states": {"a": {}}}, "initial state 'x'"),
        ({"states": {"a": "idle"}}, "must be an object"),
        ({"states": {"a": {"speed": 3}}}, "unknown key(s) speed"),
        ({"states": {"a": {"move": {"type": "teleport"}}}}, "move.type"),
        ({"states": {"a": {"move": {"type": "idle", "range": 3}}}}, "no parameter(s) range"),
        ({"states": {"a": {"face": "left"}}}, "'face'"),
        ({"states": {"a": {"jump": {"height": 3}}}}, "unknown jump key"),
        ({"states": {"a": {"jump": True}}}, "'jump' must be an object"),
        ({"states": {"a": {"attacks": {"attack": "melee"}}}}, "'attacks' must be a list"),
        ({"states": {"a": {"attacks": ["melee"]}}}, "must be an object"),
        ({"states": {"a": {"attacks": [{"attack": "fireball"}]}}}, "unknown attack 'fireball'"),
        ({"states": {"a": {"attacks": [{"attack": "melee", "delay": 1}]}}}, "unknown attack-use key"),
        ({"states": {"a": {"summon": {"interval": 1}}}}, "needs an 'enemy'"),
        ({"states": {"a": {"summon": {"enemy": "dragon"}}}}, "unknown enemy 'dragon'"),
        ({"states": {"a": {"summon": {"enemy": "imp", "limit": 1}}}}, "unknown summon key"),
        ({"states": {"a": {"tint": [300, 0, 0]}}}, "'tint'"),
        ({"states": {"a": {"contact_damage": -1}}}, "contact_damage"),
        ({"states": {"a": {"transitions": {"to": "a"}}}}, "must be a list"),
        ({"states": {"a": {"transitions": ["a"]}}}, "must be an object"),
        ({"states": {"a": {"transitions": [{"to": "zzz"}]}}}, "'to' must name a state"),
        ({"states": {"a": {"transitions": [{"to": "a", "if": {}}]}}}, "unknown key(s) if"),
        ({"states": {"a": {"transitions": [{"to": "a", "when": []}]}}}, "'when' must be an object"),
        ({"states": {"a": {"transitions": [{"to": "a", "when": {"player_near": 3}}]}}}, "unknown condition 'player_near'"),
        ({"states": {"a": {"transitions": [{"to": "a", "when": {"player_within": "far"}}]}}}, "expects a float"),
        ({"states": {"a": {"transitions": [{"to": "a", "when": {"line_of_sight": 1}}]}}}, "expects a bool"),
        ({"states": {"a": {"transitions": [{"to": "a", "when": {"minions_below": 1.5}}]}}}, "expects a int"),
        ({"transitions": [{"to": "a", "from": ["nope"]}], "states": {"a": {}}}, "'from' names unknown state"),
    ],
)
def test_invalid_definitions_are_reported(ai_def, message):
    errors = errors_for(ai_def)
    assert any(message in e for e in errors), errors


def test_summon_names_not_checked_when_unknown():
    assert validate_ai({"states": {"a": {"summon": {"enemy": "anything"}}}}, (), None) == []


def test_comment_keys_are_ignored_everywhere():
    ai_def = {"states": {"a": {"_note": 1, "move": {"type": "idle", "_x": 1},
                               "transitions": [{"to": "a", "_y": 1, "when": {"_z": 1}}]}}}
    assert errors_for(ai_def) == []


def test_walkers_can_use_hover_and_wander_horizontally(registry):
    walker = spawn(registry, "dummy", 0, GROUND_Y, rng=lambda: 0.5)  # 180 degrees
    run_move(walker, Player(400, GROUND_Y), {"type": "hover", "offset": [0, 0], "speed": 50})
    assert walker.vel.x == 50 and walker.vel.y == 0
    run_move(walker, Player(0, 0), {"type": "wander", "speed": 30})
    assert walker.vel.x == -30
