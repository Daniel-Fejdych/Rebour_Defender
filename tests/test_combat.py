"""Tests for the combat controller (weapon moves) using the test player."""

from __future__ import annotations

import copy

import pytest

from platform_fighter.combat import ACTIVE, RECOVERY, WINDUP, CombatController
from platform_fighter.entities import Entity, Tile
from platform_fighter.items import parse_items
from platform_fighter.player import Player, PlayerInput
from tests.helpers import DT, RECT_HIT, TEST_ITEMS, build_content, make_player, run_player

FLOOR_Y = 320
GROUND = FLOOR_Y - 28


@pytest.fixture
def floor():
    return [Tile(x, FLOOR_Y) for x in range(0, 2000, 32)]


def dummy(x: int, y: int = GROUND, health: int = 500) -> Entity:
    target = Entity(x, y, (1, 1, 1), health)
    target.team = "enemy"
    return target


def setup(floor, target_dx: int = 30, items=None, **overrides):
    """A grounded player facing right and a dummy ``target_dx`` px ahead."""
    if items is not None:
        config, catalog = build_content(overrides or None, items)
        player = Player(400, GROUND, config, catalog)
    else:
        player = make_player(400, GROUND, **overrides)
    target = dummy(400 + target_dx)
    run_player(player, floor, 3, entities=[player, target])
    player.facing = 1
    return player, target


def press(action: str, **held) -> "callable":
    """Controls that press ``action`` on the first frame only."""
    return lambda frame: PlayerInput(**{action: frame == 0}, **held)


def items_with(**weapons):
    items = copy.deepcopy(TEST_ITEMS)
    items["weapons"].update(weapons)
    items["weapons"]["blade"]["inputs"] = {**items["weapons"]["blade"]["inputs"]}
    return items


# ---------------------------------------------------------------------------
# Phases, hitboxes, costs
# ---------------------------------------------------------------------------
def test_attack_goes_through_its_phases(floor):
    player, target = setup(floor)
    combat = player.combat
    run_player(player, floor, 1, PlayerInput(attack=True), entities=[player, target])
    assert combat.current.spec.name == "cut"
    assert combat.current.phase == WINDUP
    assert player.pools["stamina"].current == 90
    run_player(player, floor, 6, entities=[player, target])  # 0.1 s windup over
    assert combat.current.phase == ACTIVE
    run_player(player, floor, 6, entities=[player, target])
    assert combat.current.phase == RECOVERY
    run_player(player, floor, 13, entities=[player, target])
    assert combat.current is None


def test_hitbox_only_during_active_and_hits_once(floor):
    player, target = setup(floor)
    run_player(player, floor, 5, press("attack"), entities=[player, target])
    assert target.health == 500, "no damage during windup"
    run_player(player, floor, 20, entities=[player, target])
    assert target.health == 490


def test_hit_knocks_back_and_stuns(floor):
    player, target = setup(floor)
    run_player(player, floor, 8, press("attack"), entities=[player, target])
    assert target.vel.x == 150 and target.vel.y == -100
    assert target.hitstun == pytest.approx(0.2)


def test_hit_runs_player_effects(floor):
    player, target = setup(floor)
    run_player(player, floor, 8, press("attack"), entities=[player, target])
    assert player.pools["rage"].current == 5  # player.json-style "on hit" effect


def test_no_stamina_no_attack(floor):
    player, target = setup(floor)
    player.pools["stamina"].current = 5
    run_player(player, floor, 1, PlayerInput(attack=True), entities=[player, target])
    assert player.combat.current is None


def test_buffered_press_starts_when_possible(floor):
    player, target = setup(floor)
    player.pools["stamina"].current = 5  # too poor for 'cut' (10)
    run_player(player, floor, 1, PlayerInput(attack=True), entities=[player, target])
    assert player.combat.current is None
    player.pools["stamina"].current = 50
    run_player(player, floor, 1, entities=[player, target])
    assert player.combat.current is not None, "the press was buffered for a moment"


def test_requirements_pick_the_move(floor):
    player, target = setup(floor)
    run_player(player, floor, 1, PlayerInput(attack=True, down=True), entities=[player, target])
    assert player.combat.current.spec.name == "cut", "dive needs to be in the air"
    player.combat.cancel()
    run_player(player, floor, 8, PlayerInput(jump=True), entities=[player, target])
    run_player(player, floor, 1, PlayerInput(attack=True, down=True), entities=[player, target])
    assert player.combat.current.spec.name == "dive"


def test_starting_a_move_turns_toward_input(floor):
    player, target = setup(floor)
    run_player(player, floor, 1, PlayerInput(attack=True, left=True), entities=[player, target])
    assert player.facing == -1


def test_facing_is_locked_during_the_move(floor):
    player, target = setup(floor)
    run_player(player, floor, 1, PlayerInput(attack=True), entities=[player, target])
    run_player(player, floor, 3, PlayerInput(left=True), entities=[player, target])
    assert player.facing == 1


# ---------------------------------------------------------------------------
# Combos, charging, cancelling
# ---------------------------------------------------------------------------
def test_combo_into_next_move(floor):
    player, target = setup(floor)
    run_player(player, floor, 14, press("attack"), entities=[player, target])  # into recovery
    assert player.combat.current.phase == RECOVERY
    run_player(player, floor, 1, PlayerInput(attack=True), entities=[player, target])
    assert player.combat.current.spec.name == "cut2"
    run_player(player, floor, 10, entities=[player, target])
    assert target.health == 500 - 10 - 20


def test_early_press_is_buffered_into_the_combo(floor):
    player, target = setup(floor)
    # Press during the active phase; it is remembered until recovery starts.
    run_player(player, floor, 9, lambda f: PlayerInput(attack=f in (0, 8)), entities=[player, target])
    run_player(player, floor, 5, entities=[player, target])
    assert player.combat.current.spec.name == "cut2"


def test_charging(floor):
    player, target = setup(floor)
    # Hold 'special' for 0.1 s windup + 0.25 s of charge, then release.
    run_player(player, floor, 21, PlayerInput(special=True), entities=[player, target])
    move = player.combat.current
    assert move.phase == WINDUP and move.charge == pytest.approx(0.5, abs=0.05)
    run_player(player, floor, 10, entities=[player, target])
    assert target.health == 500 - 15  # 10 * (1 + 0.5)


def test_full_charge_releases_automatically(floor):
    player, target = setup(floor)
    run_player(player, floor, 60, PlayerInput(special=True), entities=[player, target])
    assert target.health == 480  # 10 * (1 + 1.0)


def test_tap_does_not_charge(floor):
    player, target = setup(floor)
    run_player(player, floor, 20, press("special"), entities=[player, target])
    assert target.health == 490


def test_jump_cancels_only_late_in_recovery(floor):
    player, target = setup(floor)
    run_player(player, floor, 13, press("attack"), entities=[player, target])  # just into recovery
    run_player(player, floor, 1, PlayerInput(jump=True), entities=[player, target])
    assert player.combat.busy and player.movement.grounded, "too early to cancel"
    run_player(player, floor, 6, PlayerInput(jump=True), entities=[player, target])
    assert not player.combat.busy
    assert player.vel.y < 0, "the buffered jump cancelled the recovery"


def test_dash_waits_for_the_cancel_window(floor):
    player, target = setup(floor)
    run_player(player, floor, 1, PlayerInput(attack=True), entities=[player, target])
    run_player(player, floor, 1, PlayerInput(dash=True), entities=[player, target])
    assert not player.movement.is_dashing


def test_dash_cancel_moves():
    items = copy.deepcopy(TEST_ITEMS)
    items["weapons"]["blade"]["moves"]["cut"]["dash_cancel"] = True
    config, catalog = build_content(items=items)
    floor = [Tile(x, FLOOR_Y) for x in range(0, 2000, 32)]
    player = Player(400, GROUND, config, catalog)
    run_player(player, floor, 3)
    run_player(player, floor, 1, PlayerInput(attack=True))
    run_player(player, floor, 1, PlayerInput(dash=True))
    assert player.movement.is_dashing and not player.combat.busy


def test_no_attacks_while_dashing(floor):
    player, target = setup(floor)
    run_player(player, floor, 1, PlayerInput(dash=True), entities=[player, target])
    run_player(player, floor, 1, PlayerInput(attack=True), entities=[player, target])
    assert not player.combat.busy


def test_getting_hit_interrupts(floor):
    player, target = setup(floor)
    run_player(player, floor, 2, press("attack"), entities=[player, target])
    player.hitstun = 0.2
    run_player(player, floor, 1, entities=[player, target])
    assert not player.combat.busy
    assert player.attacks == []


def test_uninterruptible_moves_keep_going(floor):
    items = copy.deepcopy(TEST_ITEMS)
    items["weapons"]["blade"]["moves"]["cut"]["interruptible"] = False
    player, target = setup(floor, items=items)
    run_player(player, floor, 2, press("attack"), entities=[player, target])
    player.hitstun = 0.2
    run_player(player, floor, 1, entities=[player, target])
    assert player.combat.busy


# ---------------------------------------------------------------------------
# Motion: lunges, plunges, speed
# ---------------------------------------------------------------------------
def test_lunge_and_slowdown(floor):
    items = items_with(lance={
        "inputs": {"attack": ["poke"]},
        "moves": {"poke": {"windup": 0.1, "active": 0.2, "recovery": 0.1, "damage": 1, "hitboxes": RECT_HIT,
                           "motion": {"speed_scale": 0.25, "lunge": [500, 0], "hold_velocity": True}}},
    })
    items_player = copy.deepcopy(items)
    config, catalog = build_content({"equipment": {"weapons": ["lance"], "weapon": "lance"}}, items_player)
    player = Player(400, GROUND, config, catalog)
    run_player(player, floor, 3)
    run_player(player, floor, 1, PlayerInput(attack=True, right=True))
    run_player(player, floor, 4, PlayerInput(right=True))
    assert player.vel.x == pytest.approx(60), "windup: run speed scaled to 25%"
    run_player(player, floor, 3, PlayerInput(right=True))
    assert player.vel.x == 500, "active: lunge velocity held"


def test_plunge_scales_with_fall_speed_and_shockwaves(floor):
    # The dummy stands beside the landing spot: only the landing shockwave
    # (80 px wide, centred on the player) can reach it.
    player, target = setup(floor, target_dx=40)
    run_player(player, floor, 30, PlayerInput(jump=True))
    run_player(player, floor, 1, PlayerInput(attack=True, down=True), entities=[player, target])
    assert player.combat.current.spec.name == "dive"
    assert player.vel.y >= 400, "lunge straight down (plus fast-fall gravity)"
    while player.combat.current.phase != RECOVERY:
        run_player(player, floor, 1, PlayerInput(down=True), entities=[player, target])
    assert player.movement.grounded, "landing ended the active phase"
    peak = player.combat.current.peak_fall_speed
    run_player(player, floor, 2, entities=[player, target])
    assert 500 - target.health == round(10 * (1 + 0.5 * peak / 100))
    assert 500 - target.health > 10


def test_fall_speed_scaling_formula(floor):
    player, _ = setup(floor)
    player.combat.try_start("attack")  # cut
    move = player.combat.current
    move.peak_fall_speed = 0
    assert player.combat.damage_for(move) == 10
    dive_spec = player.weapon.moves["dive"]
    from platform_fighter.combat import ActiveMove

    dive = ActiveMove(dive_spec, "attack", "blade", 1.0)
    dive.peak_fall_speed = 600
    assert player.combat.damage_for(dive) == 40  # 10 * (1 + 0.5 * 6)


# ---------------------------------------------------------------------------
# Projectiles
# ---------------------------------------------------------------------------
def test_projectile_costs_mana_and_stops_on_first_hit(floor):
    player, target = setup(floor, target_dx=200)
    player.equipment.equip_weapon("wand")
    behind = dummy(400 + 260)
    run_player(player, floor, 30, press("attack"), entities=[player, target, behind])
    assert player.pools["mana"].current == 20
    assert target.health == 493
    assert behind.health == 500, "doesn't pierce"


def test_projectile_aims_at_enemies_in_front():
    items = copy.deepcopy(TEST_ITEMS)
    items["weapons"]["wand"]["moves"]["zap"]["hitboxes"][0]["aim"] = True
    floor = [Tile(x, FLOOR_Y) for x in range(0, 2000, 32)]
    config, catalog = build_content({"equipment": {"weapons": ["wand"]}}, items)
    player = Player(400, GROUND, config, catalog)
    above = dummy(600, GROUND - 150)
    behind = dummy(200, GROUND)
    run_player(player, floor, 3, entities=[player, above, behind])
    player.facing = 1
    run_player(player, floor, 1, PlayerInput(attack=True), entities=[player, above, behind])
    (shot,) = [a for a in player.attacks if not a.follows_owner]
    assert shot.velocity.x > 0 and shot.velocity.y < 0, "aimed up at the target in front"
    assert shot.velocity.length() == pytest.approx(600)


def test_aim_without_targets_flies_straight():
    items = copy.deepcopy(TEST_ITEMS)
    items["weapons"]["wand"]["moves"]["zap"]["hitboxes"][0].update(aim=True, count=3, spread=20)
    config, catalog = build_content({"equipment": {"weapons": ["wand"]}}, items)
    player = Player(400, GROUND, config, catalog)
    player.facing = -1
    player.combat.input = None
    player.combat.try_start("attack")
    player.combat.update(DT, 0.0, None)
    shots = [a for a in player.attacks if not a.follows_owner]
    assert len(shots) == 3
    # Facing left (180 degrees), fanned +-10 degrees.
    assert sorted(round(s.velocity.as_polar()[1]) for s in shots) == [-170, 170, 180]


# ---------------------------------------------------------------------------
# Stats, cooldowns, rehit, effects
# ---------------------------------------------------------------------------
def test_attack_speed_stat(floor):
    player, target = setup(floor, stats={"attack_speed": 2.0})
    run_player(player, floor, 1, PlayerInput(attack=True), entities=[player, target])
    run_player(player, floor, 3, entities=[player, target])
    assert player.combat.current.phase == ACTIVE, "0.1 s windup takes 0.05 s"


def test_damage_mult_stat(floor):
    player, target = setup(floor, stats={"damage_mult": 1.5})
    run_player(player, floor, 10, press("attack"), entities=[player, target])
    assert target.health == 485


def test_cooldown():
    items = copy.deepcopy(TEST_ITEMS)
    items["weapons"]["blade"]["moves"]["cut"]["cooldown"] = 1.0
    items["weapons"]["blade"]["moves"]["cut"].pop("combo")
    config, catalog = build_content(items=items)
    floor = [Tile(x, FLOOR_Y) for x in range(0, 2000, 32)]
    player = Player(400, GROUND, config, catalog)
    t = run_player(player, floor, 30, press("attack"))
    t = run_player(player, floor, 1, PlayerInput(attack=True), start=t)
    assert not player.combat.busy
    t = run_player(player, floor, 60, start=t)
    run_player(player, floor, 1, PlayerInput(attack=True), start=t)
    assert player.combat.busy


def test_rehit_hits_repeatedly(floor):
    items = items_with(spinner={
        "inputs": {"attack": ["spin"]},
        "moves": {"spin": {"windup": 0.0, "active": 0.5, "recovery": 0.1, "damage": 5, "rehit": 0.1,
                           "hitboxes": [{"shape": "rect", "offset": [-30, -20], "size": [60, 40]}]}},
    })
    config, catalog = build_content({"equipment": {"weapons": ["spinner"]}}, items)
    player = Player(400, GROUND, config, catalog)
    target = dummy(420)
    target.invuln_duration = 0
    run_player(player, floor, 3, entities=[player, target])
    run_player(player, floor, 40, press("attack"), entities=[player, target])
    assert 500 - target.health >= 20, "hit several times during one spin"


def test_move_effects_and_accessory_effects(floor):
    items = copy.deepcopy(TEST_ITEMS)
    items["weapons"]["blade"]["moves"]["cut"]["effects"] = [
        {"on": "hit", "type": "restore", "pool": "mana", "amount": 5},
        {"on": "kill", "type": "restore", "pool": "rage", "amount": 50},
    ]
    player, target = setup(floor, items=items)
    player.pools["mana"].current = 0
    player.equipment.equip_accessory("leech")
    player.health = 50
    target.health = 10
    run_player(player, floor, 10, press("attack"), entities=[player, target])
    assert player.pools["mana"].current == 5
    assert player.pools["rage"].current == 5 + 50  # base on-hit + move on-kill
    assert player.health == 55  # leech heals 50% of 10


def test_hurt_effects(floor):
    player, _ = setup(floor)
    from platform_fighter.attacks import Hit

    player.receive_hit(Hit(10))
    assert player.pools["rage"].current == 0  # the test config has no 'hurt' effect
    player.invuln_timer = 0
    player.config = player.config.__class__(**{**player.config.__dict__, "effects": (
        {"on": "hurt", "type": "restore", "pool": "rage", "amount": 7},)})
    player.receive_hit(Hit(10))
    assert player.pools["rage"].current == 7


# ---------------------------------------------------------------------------
# Controller outside the player
# ---------------------------------------------------------------------------
def test_controller_works_for_any_entity():
    catalog = parse_items(copy.deepcopy(TEST_ITEMS))
    owner = Entity(100, 100, (1, 1, 1), 50)
    owner.team = "enemy"
    target = dummy(130, 100)
    target.team = "player"
    combat = CombatController(owner, weapon=catalog.weapon("blade"))
    assert combat.try_start("special")  # no pools: only free moves
    assert not combat.can_start(catalog.weapon("blade").moves["cut"]), "costs need pools"
    t = 0.0
    for _ in range(30):
        t += DT
        combat.update(DT, t, None, [owner, target])
        owner.update_attacks(DT, [owner, target])
    assert target.health == 490


def test_set_weapon_cancels(floor):
    player, target = setup(floor)
    run_player(player, floor, 8, press("attack"), entities=[player, target])
    assert player.attacks
    player.equipment.equip_weapon("wand")
    assert not player.combat.busy
    assert all(not a.alive() for a in player.attacks if a.follows_owner)


def test_switch_weapon_key(floor):
    player, _ = setup(floor)
    run_player(player, floor, 1, PlayerInput(switch_weapon=True))
    assert player.weapon.id == "wand"
    run_player(player, floor, 1, PlayerInput(switch_weapon=True))
    assert player.weapon.id == "wand", "holding doesn't cycle again"
    run_player(player, floor, 1)
    run_player(player, floor, 1, PlayerInput(switch_weapon=True))
    assert player.weapon.id == "blade"


def test_cannot_switch_mid_attack(floor):
    player, _ = setup(floor)
    run_player(player, floor, 1, PlayerInput(attack=True))
    run_player(player, floor, 1, PlayerInput(switch_weapon=True))
    assert player.weapon.id == "blade"


def test_no_weapon_no_moves():
    player = make_player()
    player.equipment.equip_weapon(None)
    assert player.combat.weapon is None
    assert not player.combat.try_start("attack")


@pytest.mark.parametrize("aim_range, aimed", [(None, False), (1000, True)])
def test_aim_range(aim_range, aimed):
    items = copy.deepcopy(TEST_ITEMS)
    zap = items["weapons"]["wand"]["moves"]["zap"]["hitboxes"][0]
    zap["aim"] = True
    if aim_range:
        zap["aim_range"] = aim_range
    config, catalog = build_content({"equipment": {"weapons": ["wand"]}}, items)
    floor = [Tile(x, FLOOR_Y) for x in range(0, 2000, 32)]
    player = Player(100, GROUND, config, catalog)
    far = dummy(700, GROUND - 150)  # ~620 px away: beyond the default 520 px
    run_player(player, floor, 3, entities=[player, far])
    player.facing = 1
    run_player(player, floor, 1, PlayerInput(attack=True), entities=[player, far])
    (shot,) = [a for a in player.attacks if not a.follows_owner]
    assert (shot.velocity.y < 0) is aimed
