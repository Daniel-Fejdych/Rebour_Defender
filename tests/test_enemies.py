"""Tests for the generic Enemy and for the behaviours shipped in enemies.json."""

from __future__ import annotations

import pygame
import pytest

from platform_fighter.config import TEAM_ENEMY
from platform_fighter.enemies import Enemy
from platform_fighter.enemy_config import load_enemy_registry
from platform_fighter.entities import Tile
from platform_fighter.player import Player
from tests.helpers import DT, always, mini_registry, never, spawn

GROUND_Y = 64 - 28


@pytest.fixture(scope="module")
def shipped():
    return load_enemy_registry()


@pytest.fixture
def registry():
    return mini_registry()


def arena(width=40):
    """A long floor at y=64 with walls at both ends."""
    return [Tile(x, 64) for x in range(0, width * 32, 32)] + [Tile(0, 32), Tile((width - 1) * 32, 32)]


def simulate(enemy, player, tiles, seconds, extra=()):
    """Run the enemy for ``seconds``; returns the set of states visited."""
    states = {enemy.state}
    for frame in range(int(seconds * 60)):
        enemy.update(tiles, player, DT, [player, enemy, *extra], frame * DT)
        states.add(enemy.state)
    return states


# ---------------------------------------------------------------------------
# Generic Enemy
# ---------------------------------------------------------------------------
def test_enemy_is_built_from_spec(registry):
    enemy = Enemy(registry["summoner"], 10, 20)
    assert enemy.kind == "summoner"
    assert enemy.team == TEAM_ENEMY
    assert enemy.rect.topleft == (10, 20)
    assert enemy.rect.size == (40, 40)
    assert enemy.health == enemy.max_health == 100
    assert enemy.home == pygame.Vector2(enemy.rect.midbottom)
    assert not enemy.summoned


def test_walker_falls_and_flyer_floats(registry):
    walker = spawn(registry, "dummy", 50, 0)
    flyer = spawn(registry, "flyer", 100, 0)
    player = Player(500, 0)
    for f in range(60):
        walker.update([], player, DT, [walker], f * DT)
        flyer.update([], player, DT, [flyer], f * DT)
    assert walker.rect.y > 100
    assert flyer.rect.y == 0


def test_chaser_chases_and_attacks(registry):
    tiles = arena()
    enemy = spawn(registry, "chaser", 100, GROUND_Y)
    player = Player(250, GROUND_Y)
    simulate(enemy, player, tiles, 2.0)
    assert enemy.state == "chase"
    assert player.health < player.max_health


def test_facing_override_survives_movement(registry):
    enemy = spawn(registry, "dummy", 100, GROUND_Y)
    enemy.brain.states = {"a": {"move": {"type": "flee"}, "face": "player"}}
    enemy.brain.state = "a"
    player = Player(300, GROUND_Y)
    enemy.update(arena(), player, DT, [player, enemy], 0.0)
    assert enemy.vel.x < 0, "walking away"
    assert enemy.facing == 1, "but still facing the player"


def test_contact_damage_only_while_enabled(registry):
    enemy = spawn(registry, "dummy", 100, GROUND_Y)
    player = Player(128, GROUND_Y)  # touching
    assert not enemy.apply_contact_damage(player)
    enemy.contact_damage = 12
    assert enemy.apply_contact_damage(player)
    assert player.health == player.max_health - 12
    player.invuln_timer = 0
    enemy.health = 0
    assert not enemy.apply_contact_damage(player), "dead enemies don't hurt"


def test_contact_damage_needs_touch(registry):
    enemy = spawn(registry, "dummy", 100, GROUND_Y)
    enemy.contact_damage = 12
    assert not enemy.apply_contact_damage(Player(300, GROUND_Y))


def test_request_summon_queues_kinds(registry):
    boss = spawn(registry, "summoner", 200, 100)
    boss.request_summon("flyer")
    boss.request_summon("flyer")
    assert boss.pending_summons == ["flyer", "flyer"]


def test_minion_tracking(registry):
    boss = spawn(registry, "summoner")
    group = pygame.sprite.Group()
    minion = spawn(registry, "flyer")
    group.add(minion)
    boss.adopt_minion(minion)
    assert boss.alive_minion_count() == 1
    group.remove(minion)
    assert boss.alive_minion_count() == 0, "minions removed from the room don't count"


# ---------------------------------------------------------------------------
# Shipped behaviours (scenario tests against enemies.json)
# ---------------------------------------------------------------------------
def test_grunt_notices_then_chases(shipped):
    tiles = arena()
    grunt = Enemy(shipped["grunt"], 400, GROUND_Y, rng=never)
    player = Player(250, GROUND_Y)
    states = simulate(grunt, player, tiles, 1.0)
    assert {"patrol", "alert", "chase"} <= states


def test_grunt_flees_when_badly_hurt(shipped):
    tiles = arena()
    grunt = Enemy(shipped["grunt"], 400, GROUND_Y, rng=never)
    grunt.health = 10
    player = Player(300, GROUND_Y)
    simulate(grunt, player, tiles, 0.1)
    assert grunt.state == "flee"
    assert grunt.vel.x > 0, "running away from the player"


def test_grunt_gives_up_and_returns_home(shipped):
    tiles = arena(60)
    grunt = Enemy(shipped["grunt"], 300, GROUND_Y, rng=never)
    player = Player(200, GROUND_Y)
    simulate(grunt, player, tiles, 1.0)
    assert grunt.state == "chase"
    player.teleport(1800, GROUND_Y)  # way out of range
    states = simulate(grunt, player, tiles, 8.0)
    assert "return" in states
    assert abs(grunt.rect.centerx - grunt.home.x) < 120


def test_warden_holds_post_and_leashes(shipped):
    tiles = arena(60)
    warden = Enemy(shipped["warden"], 800, GROUND_Y, rng=never)
    player = Player(300, GROUND_Y)
    simulate(warden, player, tiles, 1.0)
    assert warden.state == "guard"
    assert warden.rect.x == 800, "doesn't move while the player is far"

    player.teleport(700, GROUND_Y)
    simulate(warden, player, tiles, 0.5)
    assert warden.state == "engage"

    player.teleport(100, GROUND_Y)  # run away: it must not follow far
    states = simulate(warden, player, tiles, 6.0)
    assert "return" in states
    assert warden.state == "guard"
    assert abs(warden.rect.centerx - warden.home.x) <= 8


def test_charger_winds_up_charges_and_stuns_on_walls(shipped):
    tiles = arena(20)
    charger = Enemy(shipped["charger"], 300, GROUND_Y, rng=never)
    # Player stands against the left wall; the charge slams into the player
    # (characters are solid), which counts as being blocked.
    player = Player(32, GROUND_Y)
    player.stats.set_base("hurt_invulnerability", 0)
    states = simulate(charger, player, tiles, 3.0)
    assert {"windup", "charge", "stunned"} <= states
    assert player.health < player.max_health, "the charge connects"


def test_bat_dives_at_player(shipped):
    bat = Enemy(shipped["bat"], 200, 100, rng=always)
    player = Player(260, 300)
    states = simulate(bat, player, [], 4.0)
    assert {"roost", "hover", "windup", "dive"} <= states


def test_turret_only_fires_with_line_of_sight(shipped):
    turret = Enemy(shipped["turret"], 300, 100, rng=always)
    player = Player(100, 100)
    wall = [Tile(200, y) for y in range(0, 200, 32)]
    simulate(turret, player, wall, 1.0)
    assert turret.state == "idle"
    assert turret.attacks == []
    simulate(turret, player, [], 0.2)
    assert turret.state == "firing"
    assert turret.attacks, "fires once it can see the player"
    assert turret.rect.topleft == (300, 100), "never moves"


def test_archer_keeps_its_distance(shipped):
    tiles = arena(40)
    archer = Enemy(shipped["archer"], 600, GROUND_Y, rng=never)
    player = Player(450, GROUND_Y)
    simulate(archer, player, tiles, 2.0)
    assert archer.state in ("kite", "panic")
    assert abs(archer.rect.centerx - player.rect.centerx) >= 130
    assert archer.facing == -1, "faces the player while backing off"


def test_brute_enrages_at_low_health(shipped):
    brute = Enemy(shipped["brute"], 300, 0, rng=never)
    player = Player(100, 0)
    brute.health = 50
    simulate(brute, player, arena(), 0.1)
    assert brute.state == "rage"
    assert brute.color != shipped["brute"].color


def test_elite_warden_inherits_from_warden(shipped):
    warden, elite = shipped["warden"], shipped["elite_warden"]
    assert elite.health > warden.health
    assert elite.attacks["melee"]["damage"] > warden.attacks["melee"]["damage"]
    assert elite.attacks["melee"]["size"] == warden.attacks["melee"]["size"]
    assert set(elite.ai["states"]) == set(warden.ai["states"])


def test_boss_phases(shipped):
    tiles = arena(25)
    boss = Enemy(shipped["hollow_king"], 500, 64 - 56, rng=never)
    player = Player(300, GROUND_Y)
    simulate(boss, player, tiles, 0.5, extra=())
    assert boss.state.startswith("p1")

    boss.health = int(boss.max_health * 0.5)
    simulate(boss, player, tiles, 0.1)
    assert boss.state == "p2_roar"
    simulate(boss, player, tiles, 0.6)
    assert boss.pending_summons, "phase 2 opens by summoning imps"

    boss.pending_summons.clear()
    boss.health = int(boss.max_health * 0.2)
    simulate(boss, player, tiles, 0.1)
    assert boss.state == "p3_roar"
    simulate(boss, player, tiles, 1.0)
    assert boss.state.startswith("p3")


def test_boss_fan_attack_fires_several_aimed_projectiles(shipped):
    boss = Enemy(shipped["hollow_king"], 500, 0)
    player = Player(100, 0)
    boss.try_attack("fan5", 0.0, target=player)
    assert len(boss.attacks) == 5
    assert all(a.velocity.x < 0 for a in boss.attacks)


# ---------------------------------------------------------------------------
# Reacting to hits
# ---------------------------------------------------------------------------
def test_hitstun_pauses_the_ai_and_slides(registry):
    import pygame

    from platform_fighter.attacks import Hit

    enemy = spawn(registry, "chaser", 100, GROUND_Y)
    player = Player(150, GROUND_Y)
    enemy.receive_hit(Hit(1, knockback=pygame.Vector2(300, 0), hitstun=0.3))
    tiles = arena()
    enemy.update(tiles, player, DT, [enemy], 0.0)
    assert enemy.brain.state_time == 0, "brain didn't run"
    assert 0 < enemy.vel.x < 300, "sliding to a stop"
    simulate(enemy, player, tiles, 0.5)
    assert enemy.hitstun == 0 and enemy.brain.state_time > 0


def test_flying_hitstun_damps_both_axes(registry):
    enemy = spawn(registry, "flyer", 100, 100)
    enemy.vel.update(100, -100)
    enemy.hitstun = 0.5
    enemy.update([], Player(0, 0), DT, [enemy], 0.0)
    assert abs(enemy.vel.x) < 100 and abs(enemy.vel.y) < 100


def test_knockback_resistance_comes_from_the_spec(shipped):
    assert Enemy(shipped["hollow_king"], 0, 0).knockback_resistance == 0.85
    assert Enemy(shipped["grunt"], 0, 0).knockback_resistance == 0.0


def test_knockback_resistance_validation():
    from platform_fighter.enemy_config import EnemyConfigError, parse_enemy_registry
    from tests.helpers import mini_config

    config = mini_config()
    config["enemies"]["dummy"]["knockback_resistance"] = 2
    with pytest.raises(EnemyConfigError, match="knockback_resistance"):
        parse_enemy_registry(config)


def test_contact_damage_knocks_the_player_away(registry):
    enemy = spawn(registry, "dummy", 100, GROUND_Y)
    enemy.contact_damage = 10
    player = Player(120, GROUND_Y)
    assert enemy.apply_contact_damage(player)
    assert player.vel.x > 0 and player.hitstun > 0


def test_no_contact_damage_while_reeling(registry):
    enemy = spawn(registry, "dummy", 100, GROUND_Y)
    enemy.contact_damage = 10
    enemy.hitstun = 0.2
    assert not enemy.apply_contact_damage(Player(120, GROUND_Y))


@pytest.mark.parametrize("kind", ["hollow_king", "hollow_emperor"])
def test_dormant_bosses_wake_when_hit_from_afar(shipped, kind):
    """No cheesing from the door: damage wakes a boss even out of range."""
    import pygame as pg

    from platform_fighter.attacks import Hit

    boss = Enemy(shipped[kind], 1000, 64 - 56, rng=never)
    player = Player(100, GROUND_Y)  # ~900 px away: far outside its 380 px wake range
    tiles = arena(40)
    simulate(boss, player, tiles, 1.0)
    assert boss.state == "dormant"
    boss.receive_hit(Hit(1, knockback=pg.Vector2(0, 0)))
    simulate(boss, player, tiles, 0.1)
    assert boss.state.startswith("p1_"), "woken by the hit"
    x = boss.rect.centerx
    simulate(boss, player, tiles, 1.5)
    assert boss.rect.centerx < x or boss.state != "p1_duel", "comes for the player"
