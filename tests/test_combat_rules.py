"""Tests for the combat registries: requirements, scalers, shapes, effects."""

from __future__ import annotations

import math

import pytest

from platform_fighter.combat_rules import (
    EFFECTS,
    REQUIREMENTS,
    SCALERS,
    SHAPES,
    CombatContext,
    TimedBox,
    run_effects,
    scaler,
    validate_effect,
    validate_requirements,
    validate_scaler,
    validate_shape,
)
from platform_fighter.input import InputTracker
from platform_fighter.player import PlayerInput
from tests.helpers import make_player


@pytest.fixture
def player():
    return make_player()


def ctx_for(player, **kw):
    return CombatContext(owner=player, pools=player.pools, stats=player.stats, input=player.input, **kw)


# ---------------------------------------------------------------------------
# Requirements
# ---------------------------------------------------------------------------
def test_ground_and_air(player):
    ctx = ctx_for(player)
    player.on_ground = True
    assert REQUIREMENTS["on_ground"].fn(ctx, True)
    assert not REQUIREMENTS["in_air"].fn(ctx, True)
    player.on_ground = False
    assert REQUIREMENTS["in_air"].fn(ctx, True)


def test_holding_directions(player):
    tracker = InputTracker()
    tracker.update(PlayerInput(down=True), 0.016)
    ctx = CombatContext(owner=player, input=tracker)
    assert REQUIREMENTS["holding_down"].fn(ctx, True)
    assert REQUIREMENTS["holding_up"].fn(ctx, False)
    assert not REQUIREMENTS["holding_down"].fn(CombatContext(owner=player), True), "no input = not held"


def test_motion_and_health_requirements(player):
    ctx = ctx_for(player)
    player.vel.update(100, 300)
    assert REQUIREMENTS["moving"].fn(ctx, True)
    assert REQUIREMENTS["min_fall_speed"].fn(ctx, 300)
    assert not REQUIREMENTS["min_fall_speed"].fn(ctx, 301)
    player.health = 40
    assert REQUIREMENTS["health_below"].fn(ctx, 0.5)


def test_pool_at_least(player):
    ctx = ctx_for(player)
    assert REQUIREMENTS["pool_at_least"].fn(ctx, {"stamina": 100})
    assert not REQUIREMENTS["pool_at_least"].fn(ctx, {"rage": 1})
    assert not REQUIREMENTS["pool_at_least"].fn(ctx, {"ghost": 0})
    assert not REQUIREMENTS["pool_at_least"].fn(CombatContext(owner=player), {"stamina": 1})


@pytest.mark.parametrize(
    "requires, message",
    [
        ([], "must be an object"),
        ({"flying": True}, "unknown requirement"),
        ({"in_air": 1}, "true/false"),
        ({"min_fall_speed": "fast"}, "number"),
        ({"pool_at_least": {"rage": "lots"}}, "object of numbers"),
    ],
)
def test_requirement_validation(requires, message):
    assert any(message in e for e in validate_requirements(requires, "m"))


def test_valid_requirements():
    assert validate_requirements({"in_air": True, "min_fall_speed": 10, "pool_at_least": {"rage": 5}, "_c": 1}, "m") == []


# ---------------------------------------------------------------------------
# Scalers
# ---------------------------------------------------------------------------
def test_fall_speed_scaler(player):
    rule = SCALERS["fall_speed"].fn
    assert rule(ctx_for(player, peak_fall_speed=0), {"bonus": 0.5}) == 1.0
    assert rule(ctx_for(player, peak_fall_speed=400), {"per": 100, "bonus": 0.5}) == pytest.approx(3.0)
    assert rule(ctx_for(player, peak_fall_speed=400), {"per": 100, "bonus": 0.5, "max": 2}) == 2
    assert rule(ctx_for(player, peak_fall_speed=-300), {"bonus": 1}) == 1.0, "rising doesn't count"


def test_speed_charge_and_airborne_scalers(player):
    player.vel.x = -300
    assert SCALERS["speed"].fn(ctx_for(player), {"per": 300, "bonus": 1}) == pytest.approx(2)
    assert SCALERS["charge"].fn(ctx_for(player, charge=0.5), {"bonus": 1}) == pytest.approx(1.5)
    player.on_ground = False
    assert SCALERS["airborne"].fn(ctx_for(player), {"bonus": 0.25}) == pytest.approx(1.25)
    player.on_ground = True
    assert SCALERS["airborne"].fn(ctx_for(player), {"bonus": 0.25}) == 1.0


def test_pool_and_health_scalers(player):
    player.pools["rage"].current = 50
    assert SCALERS["pool_fraction"].fn(ctx_for(player), {"pool": "rage", "bonus": 1}) == pytest.approx(1.5)
    assert SCALERS["pool_fraction"].fn(ctx_for(player), {"pool": "ghost", "bonus": 1}) == 1.0
    player.health = 25
    assert SCALERS["pool_fraction"].fn(ctx_for(player), {"pool": "health", "bonus": 1}) == pytest.approx(1.25)
    assert SCALERS["missing_health"].fn(ctx_for(player), {"bonus": 1}) == pytest.approx(1.75)


@pytest.mark.parametrize(
    "data, message",
    [
        ("fall_speed", "must be an object"),
        ({"type": "luck"}, "unknown scaler"),
        ({"type": "charge"}, "needs bonus"),
        ({"type": "charge", "bonus": 1, "per": 2}, "no parameter"),
        ({"type": "charge", "bonus": "big"}, "must be a number"),
    ],
)
def test_scaler_validation(data, message):
    assert any(message in e for e in validate_scaler(data, "m"))


def test_custom_scaler_registration():
    @scaler("moon", {"bonus"}, {"bonus"})
    def moon(ctx, params):
        return 1 + params["bonus"]

    try:
        assert validate_scaler({"type": "moon", "bonus": 2}, "m") == []
    finally:
        del SCALERS["moon"]


# ---------------------------------------------------------------------------
# Shapes
# ---------------------------------------------------------------------------
def test_rect_shape():
    (box,) = SHAPES["rect"].fn({"offset": (10, -10), "size": (40, 20)}, 0.0, 0.1)
    assert box == TimedBox(0.0, 0.1, (30.0, 0.0), (40, 20))
    assert box.attack_offset == (10, -10)


def test_arc_shape_sweeps_in_order():
    boxes = SHAPES["arc"].fn({"radius": 30, "from": -90, "to": 90, "segments": 3, "size": (10, 10)}, 0.0, 0.3)
    assert len(boxes) == 3
    (x0, y0), (x1, y1), (x2, y2) = (b.center for b in boxes)
    assert (round(x0), round(y0)) == (0, -30)  # straight up
    assert (round(x1), round(y1)) == (30, 0)  # forward
    assert (round(x2), round(y2)) == (0, 30)  # down
    starts = [b.start for b in boxes]
    assert starts == sorted(starts) and starts[0] == 0
    assert all(b.end <= 0.3 for b in boxes)
    assert boxes[0].end > boxes[1].start, "segments overlap in time (no gaps)"


def test_arc_without_sweep_is_all_at_once():
    boxes = SHAPES["arc"].fn({"radius": 20, "from": 0, "to": 270, "segments": 4, "sweep": False}, 0.1, 0.5)
    assert all((b.start, b.end) == (0.1, 0.5) for b in boxes)
    assert boxes[0].size == (20, 20)


def test_single_segment_arc_uses_the_middle_angle():
    (box,) = SHAPES["arc"].fn({"radius": 10, "from": 0, "to": 180, "segments": 1}, 0, 1)
    assert box.center[0] == pytest.approx(10 * math.cos(math.radians(90)), abs=1e-9)


@pytest.mark.parametrize(
    "name, params, message",
    [
        ("blob", {}, "unknown shape"),
        ("rect", {"size": [1, 1]}, "needs offset"),
        ("rect", {"offset": [1], "size": [1, 1]}, "pair of numbers"),
        ("arc", {"radius": 1, "from": 0, "to": 1, "sweep": "yes"}, "'sweep'"),
        ("arc", {"radius": 1, "from": 0, "to": 1, "angle": 3}, "no parameter"),
    ],
)
def test_shape_validation(name, params, message):
    assert any(message in e for e in validate_shape(name, params, "m"))


# ---------------------------------------------------------------------------
# Effects
# ---------------------------------------------------------------------------
def test_restore_effect(player):
    run_effects([{"on": "hit", "type": "restore", "pool": "rage", "amount": 30}], "hit", ctx_for(player))
    assert player.pools["rage"].current == 30
    player.health = 50
    run_effects([{"on": "hit", "type": "restore", "pool": "health", "amount": 10}], "hit", ctx_for(player))
    assert player.health == 60
    run_effects([{"on": "hit", "type": "restore", "pool": "ghost", "amount": 10}], "hit", ctx_for(player))


def test_heal_effect(player):
    player.health = 50
    run_effects([{"on": "hit", "type": "heal", "fraction": 0.5, "amount": 1}], "hit", ctx_for(player, damage=20))
    assert player.health == 61


def test_effects_only_run_for_their_event(player):
    effects = [{"on": "kill", "type": "restore", "pool": "rage", "amount": 30}]
    run_effects(effects, "hit", ctx_for(player))
    assert player.pools["rage"].current == 0
    run_effects(effects, "kill", ctx_for(player))
    assert player.pools["rage"].current == 30


@pytest.mark.parametrize(
    "data, message",
    [
        (3, "must be an object"),
        ({"on": "jump", "type": "heal"}, "'on' must be"),
        ({"on": "hit", "type": "explode"}, "unknown effect"),
        ({"on": "hit", "type": "restore", "pool": "rage"}, "needs amount"),
    ],
)
def test_effect_validation(data, message):
    assert any(message in e for e in validate_effect(data, "m"))


def test_every_registered_effect_accepts_type_and_on():
    for rule in EFFECTS.values():
        assert {"type", "on"} <= rule.params
