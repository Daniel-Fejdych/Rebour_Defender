"""Tests for the Attack hitbox / projectile."""

from __future__ import annotations

import pygame
import pytest

from platform_fighter.attacks import Attack
from platform_fighter.entities import Tile
from tests.helpers import DT


def make_attack(owner, **overrides):
    params = dict(offset=(30, -10), size=(40, 20), damage=10, duration=0.2)
    params.update(overrides)
    return Attack(owner, **params)


# ---------------------------------------------------------------------------
# Placement
# ---------------------------------------------------------------------------
def test_hitbox_extends_right_of_owner_when_facing_right(make_entity):
    owner = make_entity(100, 100, facing=1)  # centre = (114, 114)
    rect = make_attack(owner).get_rect()
    assert rect.topleft == (114 + 30, 114 - 10)
    assert rect.size == (40, 20)


def test_hitbox_is_mirrored_when_facing_left(make_entity):
    owner = make_entity(100, 100, facing=-1)
    rect = make_attack(owner).get_rect()
    # Right edge sits at centre - offset, so the box never overlaps the owner.
    assert rect.right == 114 - 30
    assert rect.left == 114 - 30 - 40
    assert rect.top == 104


def test_melee_attack_follows_its_owner(make_entity):
    owner = make_entity(100, 100)
    attack = make_attack(owner)
    owner.rect.x += 50
    attack.update(DT, [owner])
    assert attack.get_rect().left == owner.rect.centerx + 30


# ---------------------------------------------------------------------------
# Projectiles
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("facing", [1, -1])
def test_projectile_moves_in_facing_direction(make_entity, facing):
    owner = make_entity(200, 100, facing=facing)
    attack = make_attack(owner, velocity=(600.0, 0.0), duration=3.0)
    assert not attack.follows_owner
    start = attack.position.x
    attack.update(0.5, [owner])
    assert attack.position.x - start == pytest.approx(300 * facing)


def test_projectile_does_not_follow_owner(make_entity):
    owner = make_entity(200, 100)
    attack = make_attack(owner, velocity=(100.0, 0.0), duration=3.0)
    start = pygame.Vector2(attack.position)
    owner.rect.y += 100
    attack.update(0.1, [owner])
    assert attack.position.y == start.y


@pytest.mark.parametrize("velocity", [(0, 0), [0.0, 0.0], (0.0, 0)])
def test_any_zero_velocity_means_melee(make_entity, velocity):
    assert make_attack(make_entity(), velocity=velocity).follows_owner


def test_projectile_is_destroyed_by_solid_tiles(make_entity):
    owner = make_entity(200, 100, facing=-1)
    attack = make_attack(owner, velocity=(400.0, 0.0), duration=3.0)
    wall = Tile(100, 96)
    for _ in range(60):
        attack.update(DT, [owner], [wall])
        if not attack.alive():
            break
    assert not attack.alive()
    assert attack.get_rect().left >= wall.rect.left  # stopped at, not past, the wall


def test_projectile_stopped_by_wall_cannot_hit_target_behind_it(make_entity):
    owner = make_entity(200, 100, facing=-1, team="enemy")
    target = make_entity(20, 100, team="player")
    attack = make_attack(owner, velocity=(400.0, 0.0), duration=3.0)
    wall = Tile(100, 96)
    for _ in range(120):
        attack.update(DT, [owner, target], [wall])
    assert target.health == 100


def test_melee_attack_is_not_blocked_by_tiles(make_entity):
    owner = make_entity(100, 100)
    target = make_entity(150, 100)
    attack = make_attack(owner)
    attack.update(DT, [owner, target], [Tile(140, 96)])
    assert attack.alive()
    assert target.health == 90


# ---------------------------------------------------------------------------
# Damage
# ---------------------------------------------------------------------------
def test_attack_damages_overlapping_target_once(make_entity):
    owner = make_entity(100, 100)
    target = make_entity(150, 100)
    attack = make_attack(owner)
    for _ in range(5):
        attack.update(DT, [owner, target])
    assert target.health == 90
    assert attack.hit_targets == {target}


def test_attack_never_hits_its_owner(make_entity):
    owner = make_entity(100, 100)
    attack = make_attack(owner, offset=(-14, -14), size=(28, 28))
    attack.update(DT, [owner])
    assert owner.health == 100


def test_attack_ignores_targets_out_of_reach(make_entity):
    owner = make_entity(100, 100)
    target = make_entity(400, 100)
    make_attack(owner).update(DT, [owner, target])
    assert target.health == 100


def test_attack_ignores_dead_targets(make_entity):
    owner = make_entity(100, 100)
    target = make_entity(150, 100, health=0)
    attack = make_attack(owner)
    attack.update(DT, [owner, target])
    assert target not in attack.hit_targets


def test_attack_hits_multiple_targets(make_entity):
    owner = make_entity(100, 100, team="player")
    a = make_entity(145, 100, team="enemy")
    b = make_entity(150, 100, team="enemy")
    make_attack(owner).update(DT, [owner, a, b])
    assert (a.health, b.health) == (90, 90)


def test_no_friendly_fire_between_teammates(make_entity):
    owner = make_entity(100, 100, team="enemy")
    ally = make_entity(150, 100, team="enemy")
    make_attack(owner).update(DT, [owner, ally])
    assert ally.health == 100


def test_teamless_owner_can_hit_anyone(make_entity):
    owner = make_entity(100, 100, team=None)
    target = make_entity(150, 100, team="enemy")
    make_attack(owner).update(DT, [owner, target])
    assert target.health == 90


def test_hit_on_invulnerable_target_is_consumed(make_entity):
    owner = make_entity(100, 100)
    target = make_entity(150, 100)
    target.invuln_timer = 1.0
    attack = make_attack(owner)
    attack.update(DT, [owner, target])
    target.invuln_timer = 0.0
    attack.update(DT, [owner, target])
    assert target.health == 100
    assert target in attack.hit_targets


# ---------------------------------------------------------------------------
# Lifetime and drawing
# ---------------------------------------------------------------------------
def test_attack_expires_after_its_duration(make_entity):
    owner = make_entity()
    attack = make_attack(owner, duration=0.1)
    attack.update(0.05, [owner])
    assert attack.alive()
    attack.update(0.05, [owner])
    assert not attack.alive()


def test_expired_attack_deals_no_damage(make_entity):
    owner = make_entity(100, 100)
    target = make_entity(150, 100)
    attack = make_attack(owner, duration=0.01)
    attack.update(0.02, [owner, target])
    assert target.health == 100


def test_draw_outlines_hitbox(make_entity):
    surface = pygame.Surface((300, 300))
    owner = make_entity(100, 100)
    attack = make_attack(owner)
    attack.draw(surface)
    rect = attack.get_rect()
    assert surface.get_at(rect.topleft)[:3] == (255, 255, 255)
    assert surface.get_at(rect.center)[:3] == (0, 0, 0)  # outline only


# ---------------------------------------------------------------------------
# Hits: knockback, hit groups, piercing, damage functions
# ---------------------------------------------------------------------------
def test_knockback_points_away_from_the_attacker(make_entity):
    owner = make_entity(100, 100)
    right = make_entity(140, 100)
    left = make_entity(60, 100)
    make_attack(owner, offset=(-60, -20), size=(120, 40), knockback=(100, -50)).update(DT, [owner, right, left])
    assert right.vel.x == 100 and left.vel.x == -100
    assert right.vel.y == -50


def test_projectile_knockback_follows_its_flight(make_entity):
    owner = make_entity(300, 100, facing=-1)
    target = make_entity(240, 100)
    attack = make_attack(owner, offset=(0, -5), size=(10, 10), velocity=(200.0, 0.0), duration=2.0,
                         knockback=(80, 0))
    for _ in range(30):
        attack.update(DT, [owner, target])
    assert target.vel.x == -80


def test_no_knockback_when_disabled(make_entity):
    owner = make_entity(100, 100)
    target = make_entity(150, 100)
    make_attack(owner, knockback=None).update(DT, [owner, target])
    assert target.health == 90 and target.vel.x == 0


def test_shared_hit_group_hits_once_across_hitboxes(make_entity):
    owner = make_entity(100, 100)
    target = make_entity(150, 100)
    group = set()
    for _ in range(3):
        make_attack(owner, hit_group=group).update(DT, [owner, target])
    assert target.health == 90


def test_non_piercing_projectile_stops_at_first_target(make_entity):
    owner = make_entity(0, 100)
    first = make_entity(100, 100)
    second = make_entity(140, 100)
    attack = make_attack(owner, offset=(0, -5), size=(10, 10), velocity=(300.0, 0.0), duration=2.0, pierce=False)
    for _ in range(60):
        attack.update(DT, [owner, first, second])
    assert first.health == 90 and second.health == 100
    assert not attack.alive()


def test_projectile_gravity(make_entity):
    owner = make_entity(0, 0)
    attack = make_attack(owner, velocity=(100.0, 0.0), duration=2.0, gravity=600)
    attack.update(0.5, [owner])
    assert attack.velocity.y == pytest.approx(300)


def test_damage_fn_and_on_hit_callback(make_entity):
    owner = make_entity(100, 100)
    target = make_entity(150, 100)
    seen = []
    attack = make_attack(owner, damage_fn=lambda t: 33, on_hit=lambda t, hit, dealt: seen.append((t, dealt)),
                         source="test.move")
    attack.update(DT, [owner, target])
    assert target.health == 67
    assert seen == [(target, 33)]
    assert attack.make_hit(target).source == "test.move"


def test_melee_hitbox_keeps_its_side_if_owner_turns(make_entity):
    owner = make_entity(100, 100, facing=1)
    attack = make_attack(owner)
    owner.facing = -1
    attack.update(DT, [owner])
    assert attack.get_rect().left > owner.rect.centerx
