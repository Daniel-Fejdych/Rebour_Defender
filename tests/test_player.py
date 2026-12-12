"""Tests for the assembled Player (using the test configuration)."""

from __future__ import annotations

import pygame
import pytest

from platform_fighter.attacks import Hit
from platform_fighter.config import TEAM_PLAYER
from platform_fighter.entities import Tile
from platform_fighter.player import Player, PlayerInput, PlayerState
from tests.helpers import make_player, run_player


@pytest.fixture
def floor():
    return [Tile(x, 64) for x in range(0, 640, 32)]


def test_player_is_built_from_config():
    player = make_player(5, 6)
    assert player.rect.topleft == (5, 6)
    assert player.team == TEAM_PLAYER
    assert player.health == player.max_health == 100
    assert player.weapon.id == "blade"
    assert player.equipment.weapons == ["blade", "wand"]
    assert player.pools["stamina"].current == 100
    assert player.pools["rage"].current == 0
    assert player.inventory.total == 0
    assert player.movement.ability_names == ("jump", "dash", "fast_fall")


def test_default_player_uses_shipped_content():
    player = Player(0, 0)
    assert player.weapon.id == "sword"
    assert player.max_health == 150


def test_stat_driven_properties():
    player = make_player(stats={"hurt_invulnerability": 0.25, "knockback_resistance": 0.5})
    assert player.invuln_duration == 0.25
    assert player.knockback_resistance == 0.5


def test_hurt_invulnerability(floor):
    player = make_player()
    assert player.take_damage(10)
    assert not player.take_damage(10)
    assert player.health == 90


def test_knockback_resistance_from_stats():
    player = make_player(stats={"knockback_resistance": 0.5})
    player.receive_hit(Hit(5, knockback=pygame.Vector2(200, -100), hitstun=0.4))
    assert (player.vel.x, player.vel.y, player.hitstun) == (100, -50, pytest.approx(0.2))


def test_max_health_follows_stat_modifiers():
    from platform_fighter.stats import Modifier

    player = make_player()
    player.stats.set_source("blessing", [Modifier("max_health", add=50)])
    player._equipment_changed()
    assert player.max_health == 150
    player.health = 150
    player.stats.remove_source("blessing")
    player._equipment_changed()
    assert player.health == player.max_health == 100, "clamped when the maximum drops"


def test_full_heal():
    player = make_player()
    player.health = 3
    player.full_heal()
    assert player.health == 100


def test_heal_never_revives_or_overheals():
    player = make_player()
    player.health = 95
    assert player.heal(20) == 5
    player.health = 0
    assert player.heal(20) == 0


def test_teleport_resets_motion_attacks_and_input(floor):
    player = make_player(0, 36)
    run_player(player, floor, 3)
    run_player(player, floor, 1, PlayerInput(attack=True, jump=True))
    player.hitstun = 1
    player.teleport(200, 10)
    assert player.rect.topleft == (200, 10)
    assert player.vel == (0, 0)
    assert player.attacks == [] and not player.combat.busy
    assert player.hitstun == 0
    assert not player.input.buffered("attack")
    assert not player.movement.grounded


def test_snapshot_and_restore():
    player = make_player()
    player.inventory.add("scrap", 3)
    player.pools["rage"].current = 40
    player.health = 70
    state = player.snapshot()
    assert isinstance(state, PlayerState)
    player.inventory.add("scrap", 10)
    player.pools["rage"].current = 0
    player.health = 5
    player.equipment.equip_accessory("wings")
    player.equipment.equip_weapon("wand")
    player.invuln_timer = 2
    player.restore(state)
    assert player.health == 70
    assert player.inventory.as_dict() == {"scrap": 3}
    assert player.pools["rage"].current == 40
    assert player.weapon.id == "blade" and player.equipment.accessories == []
    assert player.invuln_timer == 0


def test_update_reads_keyboard_by_default(floor, monkeypatch):
    class Pressed:
        def __getitem__(self, key):
            return key == pygame.K_d

    monkeypatch.setattr(pygame.key, "get_pressed", lambda: Pressed())
    player = make_player(0, 36)
    player.update(floor, 1 / 60, [player], 0.0)
    assert player.vel.x > 0


def test_slash_hits_enemy_but_not_self(floor):
    from tests.helpers import mini_registry, spawn

    player = make_player(0, 36)
    run_player(player, floor, 3)
    enemy = spawn(mini_registry(), "chaser", player.rect.right + 5, player.rect.y)
    enemy.health = 100
    run_player(player, floor, 15, lambda f: PlayerInput(attack=f == 0), entities=[player, enemy])
    assert enemy.health == 90
    assert player.health == 100


def test_starting_accessories_from_config():
    player = make_player(equipment={"weapons": ["blade"], "accessories": ["wings"]})
    assert player.equipment.accessories == ["wings"]
    assert player.stats.int("air_jumps") == 1


# ---------------------------------------------------------------------------
# Starting loadout and the playtest kill rod (shipped content)
# ---------------------------------------------------------------------------
def test_player_starts_with_one_basic_weapon_and_the_kill_rod():
    player = Player(0, 0)
    assert player.equipment.weapons == ["sword", "kill_rod"]
    assert player.weapon.id == "sword"
    assert player.equipment.accessories == []


def test_invulnerable_stat_blocks_all_damage():
    from platform_fighter.stats import Modifier

    player = make_player()
    player.stats.set_source("test", [Modifier("invulnerable", add=1)])
    assert player.invulnerable
    assert not player.take_damage(50)
    assert player.receive_hit(Hit(50, knockback=pygame.Vector2(300, 0), hitstun=1)) == 0
    assert player.health == 100 and player.vel.x == 0 and player.hitstun == 0
    player.stats.remove_source("test")
    assert player.take_damage(50)


def test_kill_rod_makes_you_invincible_only_while_held():
    player = Player(0, 0)
    player.equipment.equip_weapon("kill_rod")
    assert player.invulnerable and not player.take_damage(10_000)
    player.equipment.equip_weapon("sword")
    assert not player.invulnerable


def test_kill_rod_one_shots_the_boss():
    from platform_fighter.enemies import Enemy
    from platform_fighter.enemy_config import load_enemy_registry

    floor = [Tile(x, 320) for x in range(0, 1600, 32)]
    player = Player(400, 292)
    player.equipment.equip_weapon("kill_rod")
    boss = Enemy(load_enemy_registry()["hollow_king"], 440, 264)
    run_player(player, floor, 3, entities=[player, boss])
    player.facing = 1
    run_player(player, floor, 6, lambda f: PlayerInput(attack=f == 0), entities=[player, boss])
    assert boss.health == 0


def test_kill_rod_beam_reaches_far_flying_enemies():
    from platform_fighter.enemies import Enemy
    from platform_fighter.enemy_config import load_enemy_registry

    floor = [Tile(x, 320) for x in range(0, 1600, 32)]
    player = Player(100, 292)
    player.equipment.equip_weapon("kill_rod")
    bat = Enemy(load_enemy_registry()["bat"], 700, 180)
    run_player(player, floor, 3, entities=[player, bat])
    player.facing = 1
    run_player(player, floor, 40, lambda f: PlayerInput(special=f == 0), entities=[player, bat])
    assert bat.health == 0
