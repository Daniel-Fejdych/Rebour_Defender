"""Tests for the movement controller and abilities (using the test player)."""

from __future__ import annotations

import pytest

from platform_fighter.entities import Tile
from platform_fighter.movement import ABILITIES, Ability, MovementController, ability
from platform_fighter.player import PlayerInput
from tests.helpers import DT, make_player, run_player

FLOOR_Y = 320


@pytest.fixture
def floor():
    return [Tile(x, FLOOR_Y) for x in range(0, 2000, 32)]


def grounded(floor, x=400, **overrides):
    player = make_player(x, FLOOR_Y - 28, **overrides)
    run_player(player, floor, 3)
    assert player.movement.grounded
    return player


def jump_height(player, floor, controls) -> float:
    start = player.rect.bottom
    top = start
    for frame in range(90):
        run_player(player, floor, 1, controls(frame))
        top = min(top, player.rect.bottom)
    return start - top


# ---------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------
def test_acceleration_is_gradual(floor):
    player = grounded(floor)
    run_player(player, floor, 1, PlayerInput(right=True))
    assert player.vel.x == pytest.approx(40)  # 2400 px/s^2 for one frame
    run_player(player, floor, 10, PlayerInput(right=True))
    assert player.vel.x == pytest.approx(240), "capped at move_speed"


def test_deceleration_when_released(floor):
    player = grounded(floor)
    run_player(player, floor, 10, PlayerInput(right=True))
    run_player(player, floor, 3, PlayerInput())
    assert 0 < player.vel.x < 240
    run_player(player, floor, 10, PlayerInput())
    assert player.vel.x == 0


def test_turning_around_uses_deceleration_then_acceleration(floor):
    player = grounded(floor)
    run_player(player, floor, 10, PlayerInput(right=True))
    run_player(player, floor, 1, PlayerInput(left=True))
    assert player.vel.x == pytest.approx(200)
    assert player.facing == -1, "facing follows input immediately"


def test_air_control_is_weaker(floor):
    player = grounded(floor)
    run_player(player, floor, 1, PlayerInput(jump=True))
    run_player(player, floor, 1, PlayerInput(jump=True, right=True))
    assert player.vel.x == pytest.approx(20)  # 1200 px/s^2


def test_weapon_modifiers_change_speed(floor):
    player = grounded(floor)
    player.equipment.equip_weapon("wand")  # move_speed x0.5
    run_player(player, floor, 20, PlayerInput(right=True))
    assert player.vel.x == pytest.approx(120)


# ---------------------------------------------------------------------------
# Jumping
# ---------------------------------------------------------------------------
def test_full_jump_height_matches_physics(floor):
    player = grounded(floor)
    height = jump_height(player, floor, lambda f: PlayerInput(jump=True))
    assert height == pytest.approx(600 ** 2 / (2 * 1200), abs=6)


def test_releasing_early_gives_a_short_hop(floor):
    player = grounded(floor)
    full = jump_height(player, floor, lambda f: PlayerInput(jump=True))
    run_player(player, floor, 60)
    short = jump_height(player, floor, lambda f: PlayerInput(jump=f < 4))
    assert short < full * 0.5


def test_no_jump_in_the_air_without_air_jumps(floor):
    player = grounded(floor)
    run_player(player, floor, 20, PlayerInput(jump=True))
    run_player(player, floor, 1, PlayerInput())
    vy = player.vel.y
    run_player(player, floor, 1, PlayerInput(jump=True))
    assert player.vel.y > vy, "second press does nothing"


def test_holding_jump_does_not_bunny_hop(floor):
    player = grounded(floor)
    run_player(player, floor, 120, PlayerInput(jump=True))
    assert player.movement.grounded, "must release and press again"


def test_jump_buffering(floor):
    player = grounded(floor)
    run_player(player, floor, 1, PlayerInput(jump=True))
    # Fall back down; press jump a few frames before touching the ground.
    frames = 0
    while player.vel.y < 0 or player.rect.bottom < FLOOR_Y - 12:
        run_player(player, floor, 1, PlayerInput())
        frames += 1
    run_player(player, floor, 1, PlayerInput(jump=True))
    assert not player.movement.grounded
    run_player(player, floor, 8, PlayerInput(jump=True))
    assert player.vel.y < 0, "the early press jumped as soon as we landed"


def test_coyote_time(floor):
    ledge = [Tile(x, FLOOR_Y) for x in range(0, 320, 32)]
    player = grounded(ledge, x=280)
    # Run off the ledge, then jump a couple of frames later.
    while player.movement.grounded:
        run_player(player, ledge, 1, PlayerInput(right=True))
    run_player(player, ledge, 2, PlayerInput(right=True))
    run_player(player, ledge, 1, PlayerInput(right=True, jump=True))
    assert player.vel.y < -400, "late jump still works just after leaving the ledge"


def test_no_coyote_jump_after_the_window(floor):
    ledge = [Tile(x, FLOOR_Y) for x in range(0, 320, 32)]
    player = grounded(ledge, x=280)
    while player.movement.grounded:
        run_player(player, ledge, 1, PlayerInput(right=True))
    run_player(player, ledge, 12, PlayerInput(right=True))  # 0.2 s > coyote_time
    run_player(player, ledge, 1, PlayerInput(right=True, jump=True))
    assert player.vel.y > 0


def test_double_jump_from_accessory(floor):
    player = grounded(floor)
    player.equipment.equip_accessory("wings")  # air_jumps +1
    run_player(player, floor, 15, PlayerInput(jump=True))
    run_player(player, floor, 1, PlayerInput())
    run_player(player, floor, 1, PlayerInput(jump=True))
    assert player.vel.y == pytest.approx(-500 + 1200 * DT, abs=1)
    run_player(player, floor, 1, PlayerInput())
    vy = player.vel.y
    run_player(player, floor, 1, PlayerInput(jump=True))
    assert player.vel.y > vy, "only one extra jump"
    run_player(player, floor, 120)
    assert player.movement.grounded
    assert player.movement.ability("jump").air_jumps_used == 0, "refreshed on landing"


def test_double_jump_goes_higher(floor):
    plain = grounded(floor)
    single = jump_height(plain, floor, lambda f: PlayerInput(jump=True))
    winged = grounded(floor)
    winged.equipment.equip_accessory("wings")
    double = jump_height(winged, floor, lambda f: PlayerInput(jump=f < 20 or f >= 22))
    assert double > single * 1.5


# ---------------------------------------------------------------------------
# Falling
# ---------------------------------------------------------------------------
def test_max_fall_speed():
    player = make_player(0, 0)
    run_player(player, [], 120)
    assert player.vel.y == pytest.approx(900)


def test_fast_fall():
    player = make_player(0, 0)
    run_player(player, [], 120, PlayerInput(down=True))
    assert player.vel.y == pytest.approx(1500)


def test_fast_fall_does_not_cancel_a_rising_jump(floor):
    player = grounded(floor)
    run_player(player, floor, 1, PlayerInput(jump=True))
    run_player(player, floor, 1, PlayerInput(jump=True, down=True))
    assert player.vel.y < -500


# ---------------------------------------------------------------------------
# Dashing
# ---------------------------------------------------------------------------
def test_dash(floor):
    player = grounded(floor)
    x = player.rect.x
    run_player(player, floor, 1, PlayerInput(dash=True, right=True))
    assert player.vel.x == 600
    assert player.movement.is_dashing
    assert player.pools["stamina"].current == 80
    assert player.invuln_timer > 0
    run_player(player, floor, 12)
    assert not player.movement.is_dashing
    assert player.rect.x - x == pytest.approx(600 * 0.2, abs=12)
    assert player.vel.x <= 240


def test_dash_uses_facing_without_direction(floor):
    player = grounded(floor)
    player.facing = -1
    run_player(player, floor, 1, PlayerInput(dash=True))
    assert player.vel.x == -600


def test_dash_cooldown(floor):
    player = grounded(floor)
    run_player(player, floor, 1, PlayerInput(dash=True))
    run_player(player, floor, 15)
    run_player(player, floor, 1, PlayerInput(dash=True))
    assert not player.movement.is_dashing, "still cooling down"
    run_player(player, floor, 20)
    run_player(player, floor, 1, PlayerInput(dash=True))
    assert player.movement.is_dashing


def test_dash_needs_stamina(floor):
    player = grounded(floor)
    player.pools["stamina"].current = 10
    run_player(player, floor, 1, PlayerInput(dash=True))
    assert not player.movement.is_dashing


def test_air_dash_ignores_gravity_and_is_limited(floor):
    player = grounded(floor)
    run_player(player, floor, 10, PlayerInput(jump=True))
    run_player(player, floor, 1, PlayerInput(dash=True, right=True))
    assert player.vel.y == 0
    run_player(player, floor, 14)  # dash over, still airborne
    assert not player.movement.grounded
    run_player(player, floor, 1, PlayerInput(dash=True))
    assert not player.movement.is_dashing, "blocked (cooldown and air limit)"
    run_player(player, floor, 120)
    run_player(player, floor, 1, PlayerInput(dash=True))
    assert player.movement.is_dashing, "refreshed on landing"


# ---------------------------------------------------------------------------
# Hitstun, facing, abilities
# ---------------------------------------------------------------------------
def test_hitstun_blocks_control(floor):
    player = grounded(floor)
    player.hitstun = 0.3
    player.vel.x = 300
    run_player(player, floor, 1, PlayerInput(left=True, jump=True))
    assert player.vel.x == pytest.approx(290)  # only hitstun_decel
    assert player.movement.grounded
    assert player.facing == 1


def test_knockback_does_not_turn_the_player(floor):
    player = grounded(floor)
    player.facing = 1
    player.vel.x = -300
    player.hitstun = 0.2
    run_player(player, floor, 1)
    assert player.facing == 1


def test_unknown_ability():
    player = make_player()
    with pytest.raises(KeyError):
        player.movement.set_abilities(["teleport"])


def test_custom_ability_can_be_registered_and_granted(floor, monkeypatch):
    """Extensibility: a new ability is one class; accessories grant it."""

    class Glide(Ability):
        def update(self, frame):
            if frame.input.held("jump") and self.body.vel.y > 0:
                frame.max_fall = 60

    monkeypatch.setitem(ABILITIES, "glide", Glide)
    Glide.name = "glide"
    from tests.helpers import TEST_ITEMS

    items = {**TEST_ITEMS, "accessories": {**TEST_ITEMS["accessories"], "cape": {"abilities": ["glide"]}}}
    from platform_fighter.player import Player
    from tests.helpers import build_content

    config, catalog = build_content(items=items)
    player = Player(0, 0, config, catalog)
    player.equipment.equip_accessory("cape")
    assert "glide" in player.movement.ability_names
    run_player(player, [], 60, PlayerInput(jump=True))
    assert player.vel.y == pytest.approx(60)
    player.equipment.unequip_accessory("cape")
    assert "glide" not in player.movement.ability_names


def test_ability_decorator_sets_name(monkeypatch):
    monkeypatch.setattr("platform_fighter.movement.ABILITIES", dict(ABILITIES))

    @ability("spin")
    class Spin(Ability):
        pass

    from platform_fighter import movement

    assert movement.ABILITIES["spin"] is Spin and Spin.name == "spin"


def test_set_abilities_keeps_state_and_order():
    player = make_player()
    controller: MovementController = player.movement
    jump = controller.ability("jump")
    controller.set_abilities(["dash", "jump", "jump"])
    assert controller.ability_names == ("dash", "jump")
    assert controller.ability("jump") is jump
    assert controller.ability("fast_fall") is None


def test_air_dash_limit_is_separate_from_the_cooldown():
    # Falling through open air for longer than the cooldown: the second dash
    # is refused only because of the one-dash-per-airtime limit.
    player = make_player(0, 0)
    run_player(player, [], 1, PlayerInput(dash=True))
    assert player.movement.is_dashing
    run_player(player, [], 45)  # 0.75 s > 0.5 s cooldown, still airborne
    assert not player.movement.grounded
    run_player(player, [], 1, PlayerInput(dash=True))
    assert not player.movement.is_dashing
    player.stats.set_base("air_dashes", 2)
    run_player(player, [], 1)
    run_player(player, [], 1, PlayerInput(dash=True))
    assert player.movement.is_dashing, "a second air dash with the stat raised"
