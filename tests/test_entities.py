"""Tests for Tile and the shared Entity behaviour (physics, combat, visuals)."""

from __future__ import annotations

import pytest

from platform_fighter.attacks import Attack
from platform_fighter.config import ENTITY_SIZE, GRAVITY, GRAY, TILE_SIZE, WHITE
from platform_fighter.entities import Tile
from tests.helpers import DT

SIMPLE_ATTACKS = {
    "jab": {"offset": (20, 0), "size": (10, 10), "damage": 5, "duration": 0.1, "cooldown": 0.5},
    "shot": {
        "offset": (20, 0),
        "size": (10, 10),
        "damage": 5,
        "duration": 1.0,
        "cooldown": 0.5,
        "velocity": (100.0, 0.0),
    },
}


def test_tile_geometry_and_colour():
    tile = Tile(64, 32)
    assert tile.rect.topleft == (64, 32)
    assert tile.rect.size == (TILE_SIZE, TILE_SIZE)
    assert tile.image.get_at((0, 0))[:3] == GRAY


def test_entity_initial_state(make_entity):
    e = make_entity(10, 20, health=42)
    assert e.rect.topleft == (10, 20)
    assert e.rect.size == (ENTITY_SIZE, ENTITY_SIZE)
    assert (e.health, e.max_health) == (42, 42)
    assert e.is_alive
    assert e.vel == (0, 0)
    assert e.attacks == []


# ---------------------------------------------------------------------------
# Physics
# ---------------------------------------------------------------------------
def test_gravity_accelerates_downwards(make_entity):
    e = make_entity()
    e.apply_gravity(0.5)
    assert e.vel.y == pytest.approx(GRAVITY * 0.5)


def test_free_fall_moves_down(make_entity):
    e = make_entity(0, 0)
    e.vel.y = 120
    e.move([], [e], 0.5)
    assert e.rect.y == 60
    assert not e.on_ground


def test_landing_on_a_tile(make_entity, floor):
    e = make_entity(0, 30)
    e.vel.y = 600
    e.move(floor, [e], DT)
    assert e.rect.bottom == 64
    assert e.on_ground
    assert e.vel.y == 0
    assert e.position.y == e.rect.y


def test_standing_on_a_tile_stays_grounded(make_entity, floor):
    e = make_entity(0, 64 - ENTITY_SIZE)
    for _ in range(30):
        e.apply_gravity(DT)
        e.move(floor, [e], DT)
    assert e.on_ground
    assert e.rect.bottom == 64


def test_hitting_a_ceiling_stops_upward_motion(make_entity):
    ceiling = Tile(0, 0)
    e = make_entity(0, 34)
    e.vel.y = -600
    e.move([ceiling], [e], DT)
    assert e.rect.top == ceiling.rect.bottom
    assert e.vel.y == 0
    assert not e.on_ground


@pytest.mark.parametrize("vx, expected_side", [(600, "right"), (-600, "left")])
def test_walls_block_horizontal_movement(make_entity, vx, expected_side):
    wall = Tile(100, 0) if vx > 0 else Tile(0, 0)
    e = make_entity(100 - ENTITY_SIZE - 2 if vx > 0 else 34, 0)
    e.vel.x = vx
    e.move([wall], [e], DT)
    assert e.blocked_horizontal
    if expected_side == "right":
        assert e.rect.right == wall.rect.left
    else:
        assert e.rect.left == wall.rect.right
    assert e.position.x == e.rect.x


def test_blocked_flag_resets_when_free(make_entity):
    e = make_entity()
    e.blocked_horizontal = True
    e.vel.x = 100
    e.move([], [e], DT)
    assert not e.blocked_horizontal


def test_facing_follows_horizontal_velocity(make_entity):
    e = make_entity()
    e.vel.x = -10
    e.move([], [e], DT)
    assert e.facing == -1
    e.vel.x = 0
    e.move([], [e], DT)
    assert e.facing == -1, "standing still keeps the previous facing"
    e.vel.x = 10
    e.move([], [e], DT)
    assert e.facing == 1


def test_fractional_movement_accumulates(make_entity):
    e = make_entity(0, 0)
    e.vel.x = 30  # 0.5 px per frame at 60 FPS
    for _ in range(60):
        e.move([], [e], DT)
    assert e.rect.x == 30


def test_entities_are_solid_to_each_other(make_entity):
    mover = make_entity(0, 0)
    blocker = make_entity(40, 0)
    mover.vel.x = 1200
    mover.move([], [mover, blocker], DT)
    assert mover.rect.right == blocker.rect.left
    assert mover.blocked_horizontal


def test_can_stand_on_another_entity(make_entity):
    top = make_entity(0, 0)
    bottom = make_entity(0, 30)
    top.vel.y = 300
    top.move([], [top, bottom], DT)
    assert top.rect.bottom == bottom.rect.top
    assert top.on_ground


def test_dead_entities_are_not_solid(make_entity):
    mover = make_entity(0, 0)
    corpse = make_entity(40, 0, health=0)
    mover.vel.x = 1200
    mover.move([], [mover, corpse], DT)
    assert not mover.blocked_horizontal
    assert mover.rect.x == 20


# ---------------------------------------------------------------------------
# Attacks and cooldowns
# ---------------------------------------------------------------------------
def test_try_attack_creates_attack_from_definition(make_entity):
    e = make_entity()
    e.attack_defs = SIMPLE_ATTACKS
    assert e.try_attack("jab", 0.0) is True
    (attack,) = e.attacks
    assert isinstance(attack, Attack)
    assert (attack.damage, attack.size, attack.follows_owner) == (5, (10, 10), True)


def test_try_attack_with_velocity_creates_projectile(make_entity):
    e = make_entity()
    e.attack_defs = SIMPLE_ATTACKS
    e.try_attack("shot", 0.0)
    assert not e.attacks[0].follows_owner


def test_unknown_attack_is_ignored(make_entity):
    e = make_entity()
    e.attack_defs = SIMPLE_ATTACKS
    assert e.try_attack("nope", 0.0) is False
    assert e.attacks == []


def test_cooldown_is_respected_per_attack(make_entity):
    e = make_entity()
    e.attack_defs = SIMPLE_ATTACKS
    assert e.try_attack("jab", 1.0)
    assert not e.try_attack("jab", 1.4)
    assert e.try_attack("shot", 1.4), "cooldowns are tracked per attack"
    assert e.try_attack("jab", 1.5)
    assert len(e.attacks) == 3


def test_can_attack_does_not_start_the_cooldown(make_entity):
    e = make_entity()
    e.attack_defs = SIMPLE_ATTACKS
    assert e.can_attack("jab", 0.0)
    assert e.can_attack("jab", 0.0)
    assert e.attacks == []


def test_create_attack_adds_default_attack(make_entity):
    e = make_entity()
    e.create_attack()
    assert len(e.attacks) == 1
    assert e.attacks[0].damage == 1


def test_update_attacks_removes_expired_ones(make_entity):
    e = make_entity()
    e.attack_defs = SIMPLE_ATTACKS
    e.try_attack("jab", 0.0)  # 0.1 s
    e.try_attack("shot", 0.0)  # 1.0 s
    e.update_attacks(0.2, [e])
    assert len(e.attacks) == 1
    assert not e.attacks[0].follows_owner


def test_draw_attacks_does_not_fail(make_entity):
    import pygame

    e = make_entity()
    e.attack_defs = SIMPLE_ATTACKS
    e.try_attack("jab", 0.0)
    e.draw_attacks(pygame.Surface((100, 100)))


# ---------------------------------------------------------------------------
# Damage, invulnerability and flashing
# ---------------------------------------------------------------------------
def test_take_damage_reduces_health_and_flashes(make_entity):
    e = make_entity(health=50)
    assert e.take_damage(20) is True
    assert e.health == 30
    assert e.flash_timer > 0


def test_health_never_goes_negative(make_entity):
    e = make_entity(health=5)
    e.take_damage(50)
    assert e.health == 0
    assert not e.is_alive


@pytest.mark.parametrize("amount", [0, -5])
def test_non_positive_damage_is_ignored(make_entity, amount):
    e = make_entity(health=50)
    assert e.take_damage(amount) is False
    assert e.health == 50


def test_dead_entities_take_no_damage(make_entity):
    e = make_entity(health=0)
    assert e.take_damage(10) is False


def test_invulnerability_window_blocks_damage(make_entity):
    e = make_entity(health=50)
    e.invuln_duration = 0.5
    assert e.take_damage(10)
    assert not e.take_damage(10)
    assert e.health == 40
    e.update_flash(0.6)
    assert e.take_damage(10)
    assert e.health == 30


def test_zero_invulnerability_allows_consecutive_hits(make_entity):
    e = make_entity(health=50)
    e.take_damage(10)
    e.take_damage(10)
    assert e.health == 30


def test_flash_then_restore_colour(make_entity):
    e = make_entity(color=(10, 20, 30))
    e.take_damage(1)
    e.update_flash(0.01)
    assert e.image.get_at((0, 0))[:3] == WHITE
    e.update_flash(0.2)
    assert e.image.get_at((0, 0))[:3] == (10, 20, 30)


def test_invulnerability_flicker_uses_dimmed_colour(make_entity):
    e = make_entity(color=(100, 200, 50))
    e.invuln_timer = 0.08  # after the tick: int(0.07 * 20) = 1 -> dimmed frame
    e.update_flash(0.01)
    assert e.image.get_at((0, 0))[:3] == (50, 100, 25)


def test_timers_never_go_negative(make_entity):
    e = make_entity()
    e.update_flash(10.0)
    assert e.flash_timer == 0.0
    assert e.invuln_timer == 0.0


def test_on_ground_does_not_flicker_while_resting(make_entity, floor):
    # Regression: sub-pixel gravity steps left the rect touching but not
    # overlapping the floor, so ``on_ground`` alternated every frame.
    e = make_entity(0, 64 - ENTITY_SIZE)
    history = []
    for _ in range(20):
        e.apply_gravity(DT)
        e.move(floor, [e], DT)
        history.append(e.on_ground)
    assert all(history)
    assert e.rect.bottom == 64


def test_ground_probe_ignores_upward_motion(make_entity, floor):
    e = make_entity(0, 64 - ENTITY_SIZE)
    e.vel.y = -500
    e.move(floor, [e], DT)
    assert not e.on_ground
    assert e.vel.y == -500


def test_ground_probe_does_not_ground_a_falling_entity_in_mid_air(make_entity, floor):
    e = make_entity(0, 0)
    e.vel.y = 1
    e.move(floor, [e], DT)
    assert not e.on_ground


# ---------------------------------------------------------------------------
# Size, blocked flags and advanced projectiles
# ---------------------------------------------------------------------------
def test_entity_custom_size():
    from platform_fighter.entities import Entity

    e = Entity(0, 0, (1, 1, 1), 10, size=(40, 56))
    assert e.rect.size == (40, 56)
    assert e.image.get_size() == (40, 56)


def test_blocked_vertical_is_set_by_floors_and_cleared_in_the_air(make_entity, floor):
    e = make_entity(0, 30)
    e.vel.y = 600
    e.move(floor, [e], DT)
    assert e.blocked_vertical and e.blocked
    e.vel.y = -100
    e.move(floor, [e], DT)
    assert not e.blocked_vertical


PROJECTILES = {
    "aimed": {"offset": (0, 0), "size": (4, 4), "damage": 1, "duration": 1.0, "cooldown": 0.1,
              "velocity": (100.0, 0.0), "aim": True},
    "fan": {"offset": (0, 0), "size": (4, 4), "damage": 1, "duration": 1.0, "cooldown": 0.1,
            "velocity": (100.0, 0.0), "count": 3, "spread": 90},
}


def test_aimed_projectile_flies_at_target(make_entity):
    shooter = make_entity(0, 0)
    target = make_entity(300, 400)
    shooter.attack_defs = PROJECTILES
    assert shooter.try_attack("aimed", 0.0, target=target)
    (shot,) = shooter.attacks
    assert shot.velocity.length() == pytest.approx(100)
    assert shot.velocity.x == pytest.approx(60)
    assert shot.velocity.y == pytest.approx(80)


def test_aimed_projectile_without_target_uses_facing(make_entity):
    shooter = make_entity(0, 0, facing=-1)
    shooter.attack_defs = PROJECTILES
    shooter.try_attack("aimed", 0.0)
    assert shooter.attacks[0].velocity.x == pytest.approx(-100)


def test_aimed_projectile_at_own_position_uses_facing(make_entity):
    shooter = make_entity(0, 0, facing=-1)
    shooter.attack_defs = PROJECTILES
    shooter.try_attack("aimed", 0.0, target=shooter)
    assert shooter.attacks[0].velocity.x == pytest.approx(-100)


def test_fan_spreads_projectiles_evenly(make_entity):
    shooter = make_entity(0, 0, facing=1)
    shooter.attack_defs = PROJECTILES
    shooter.try_attack("fan", 0.0)
    angles = sorted(round(a.velocity.as_polar()[1]) for a in shooter.attacks)
    assert angles == [-45, 0, 45]
    assert all(a.velocity.length() == pytest.approx(100) for a in shooter.attacks)
    assert len(shooter.attack_cooldowns) == 1, "one cooldown for the whole volley"


def test_unmirrored_attack_keeps_world_velocity(make_entity):
    owner = make_entity(facing=-1)
    attack = Attack(owner, (0, 0), (4, 4), 1, 1.0, velocity=(50.0, 0.0), mirror=False)
    assert attack.velocity.x == 50


# ---------------------------------------------------------------------------
# Hits, healing, knockback
# ---------------------------------------------------------------------------
def test_receive_hit_applies_damage_knockback_and_hitstun(make_entity):
    import pygame

    from platform_fighter.attacks import Hit

    e = make_entity(health=50)
    dealt = e.receive_hit(Hit(12, knockback=pygame.Vector2(-200, -100), hitstun=0.3))
    assert dealt == 12 and e.health == 38
    assert (e.vel.x, e.vel.y) == (-200, -100)
    assert e.hitstun == pytest.approx(0.3)


def test_receive_hit_returns_actual_damage(make_entity):
    from platform_fighter.attacks import Hit

    e = make_entity(health=5)
    assert e.receive_hit(Hit(12)) == 5


def test_blocked_hits_have_no_knockback(make_entity):
    import pygame

    from platform_fighter.attacks import Hit

    e = make_entity()
    e.invuln_timer = 1
    assert e.receive_hit(Hit(10, knockback=pygame.Vector2(300, 0), hitstun=1)) == 0
    assert e.vel.x == 0 and e.hitstun == 0


@pytest.mark.parametrize("resistance, expected_vx", [(0.0, 200), (0.5, 100), (1.0, 0)])
def test_knockback_resistance(make_entity, resistance, expected_vx):
    import pygame

    from platform_fighter.attacks import Hit

    e = make_entity()
    e.knockback_resistance = resistance
    e.receive_hit(Hit(1, knockback=pygame.Vector2(200, 0), hitstun=0.4))
    assert e.vel.x == expected_vx
    assert e.hitstun == pytest.approx(0.4 * (1 - resistance))


def test_zero_vertical_knockback_keeps_vertical_speed(make_entity):
    import pygame

    from platform_fighter.attacks import Hit

    e = make_entity()
    e.vel.y = 123
    e.receive_hit(Hit(1, knockback=pygame.Vector2(50, 0)))
    assert e.vel.y == 123


def test_hitstun_ticks_down(make_entity):
    e = make_entity()
    e.hitstun = 0.1
    e.update_flash(0.05)
    assert e.hitstun == pytest.approx(0.05)
    e.update_flash(1)
    assert e.hitstun == 0


def test_heal(make_entity):
    e = make_entity(health=50)
    e.health = 20
    assert e.heal(10.4) == 10
    assert e.heal(100) == 20 and e.health == 50
    assert e.heal(-5) == 0


def test_hooks_are_no_ops_by_default(make_entity):
    from platform_fighter.attacks import Hit

    e = make_entity()
    e.on_hit_landed(e, Hit(1), 1)
    e.on_hurt(Hit(1), 1)


def test_auto_face_can_be_disabled(make_entity):
    e = make_entity(facing=1)
    e.auto_face = False
    e.vel.x = -100
    e.move([], [e], DT)
    assert e.facing == 1


def test_overlapping_characters_separate_instead_of_teleporting(make_entity):
    # Regression: moving while already overlapping another character used to
    # snap you to its far side (e.g. after knockback pushed you into it).
    mover = make_entity(100, 0)
    other = make_entity(110, 0)  # overlapping by 18 px
    mover.vel.x = 60
    mover.move([], [mover, other], DT)
    assert mover.rect.x == 101, "moved normally, no snap to other.rect.left - width"
    mover.vel.x = -600
    for _ in range(5):
        mover.move([], [mover, other], DT)
    assert not mover.rect.colliderect(other.rect)


def test_non_overlapping_characters_are_still_solid(make_entity):
    mover = make_entity(0, 0)
    other = make_entity(40, 0)
    mover.vel.x = 1200
    mover.move([], [mover, other], DT)
    assert mover.rect.right == other.rect.left
