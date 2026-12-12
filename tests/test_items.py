"""Tests for loading and validating weapons and accessories."""

from __future__ import annotations

import copy
import json

import pytest

from platform_fighter.config import DEFAULT_ITEMS_PATH
from platform_fighter.items import ItemConfigError, MoveMotion, load_items, parse_items
from platform_fighter.player_config import default_content
from platform_fighter.stats import Modifier
from tests.helpers import RECT_HIT, TEST_ITEMS, TEST_STATS


def parse(items=None, **kw):
    return parse_items(copy.deepcopy(items or TEST_ITEMS), known_stats=TEST_STATS,
                       known_pools={"stamina", "mana", "rage"}, **kw)


def problems(items) -> list[str]:
    with pytest.raises(ItemConfigError) as info:
        parse(items)
    return info.value.problems


def with_move(**move) -> dict:
    items = copy.deepcopy(TEST_ITEMS)
    items["weapons"]["blade"]["moves"]["cut"] = {**items["weapons"]["blade"]["moves"]["cut"], **move}
    return items


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------
def test_catalog_contents():
    catalog = parse()
    assert set(catalog.weapons) == {"blade", "wand"}
    assert set(catalog.accessories) == {"wings", "leech"}
    blade = catalog.weapon("blade")
    assert blade.name == "Blade"
    assert blade.inputs == {"attack": ("dive", "cut"), "special": ("charged",)}
    assert catalog.weapon("wand").modifiers == (Modifier("move_speed", 0.0, 0.5),)
    assert catalog.accessory("wings").modifiers == (Modifier("air_jumps", 1.0, 1.0),)


def test_move_fields_and_defaults():
    cut = parse().weapon("blade").moves["cut"]
    assert (cut.windup, cut.active, cut.recovery, cut.damage) == (0.1, 0.1, 0.2, 10)
    assert cut.cost == {"stamina": 10}
    assert cut.combo_next == "cut2" and cut.combo_window == (0.0, 0.2)
    assert cut.motion == MoveMotion()
    assert cut.knockback == (150, -100) and cut.hitstun == 0.2
    assert cut.interruptible and cut.cancel_window == 0.5 and not cut.dash_cancel
    assert len(cut.boxes) == 1 and cut.boxes[0].end == pytest.approx(0.1)
    assert cut.total_time == pytest.approx(0.4)


def test_projectiles_land_boxes_and_motion():
    catalog = parse()
    (zap,) = catalog.weapon("wand").moves["zap"].projectiles
    assert zap.velocity == (600, 0) and zap.lifetime == 1.0 and not zap.pierce
    dive = catalog.weapon("blade").moves["dive"]
    assert dive.motion.lunge == (0, 400) and dive.motion.land_cancel
    assert len(dive.land_boxes) == 1


def test_string_input_is_a_single_move():
    items = copy.deepcopy(TEST_ITEMS)
    items["weapons"]["blade"]["inputs"]["special"] = "charged"
    assert parse(items).weapon("blade").inputs["special"] == ("charged",)


def test_weapon_extends():
    items = copy.deepcopy(TEST_ITEMS)
    items["weapons"]["big_blade"] = {"extends": "blade", "name": "Big", "moves": {"cut": {"damage": 99}}}
    big = parse(items).weapon("big_blade")
    assert big.moves["cut"].damage == 99
    assert big.moves["cut"].recovery == 0.2, "inherited"
    assert "dive" in big.moves


def test_comments_are_ignored():
    items = copy.deepcopy(TEST_ITEMS)
    items["_comment"] = "x"
    items["weapons"]["_note"] = "x"
    items["weapons"]["blade"]["moves"]["cut"]["_why"] = "x"
    assert "_note" not in parse(items).weapons


def test_load_from_file(tmp_path):
    path = tmp_path / "items.json"
    path.write_text(json.dumps(TEST_ITEMS), encoding="utf-8")
    assert "blade" in load_items(path).weapons
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ItemConfigError, match="invalid JSON"):
        load_items(path)


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "move, message",
    [
        ({"windup": -1}, "'windup'"),
        ({"active": 0}, "'active' must be greater than 0"),
        ({"damage": 1.5}, "'damage'"),
        ({"knockback": 5}, "'knockback'"),
        ({"cost": {"gold": 5}}, "unknown pool 'gold'"),
        ({"cost": [5]}, "'cost'"),
        ({"requires": {"swimming": True}}, "unknown requirement"),
        ({"hitboxes": []}, "needs at least one hitbox"),
        ({"hitboxes": "rect"}, "must be a list"),
        ({"hitboxes": [{"shape": "star"}]}, "unknown shape"),
        ({"hitboxes": [{"shape": "rect", "offset": [0, 0], "size": [1, 1], "start": 0.2, "end": 0.1}]}, "before 'start'"),
        ({"hitboxes": [{"shape": "projectile", "size": [1, 1], "velocity": [1, 0]}]}, "'offset'"),
        ({"hitboxes": [{"shape": "projectile", "offset": [0, 0], "size": [1, 1], "velocity": [1, 0], "homing": 1}]}, "no field"),
        ({"hitboxes": [{"shape": "projectile", "offset": [0, 0], "size": [1, 1], "velocity": [1, 0], "count": 0}]}, "'count'"),
        ({"land_hitboxes": RECT_HIT}, "land_cancel"),
        ({"hitboxes": ["rect"]}, "must be an object"),
        ({"motion": {"land_cancel": True}, "land_hitboxes": [{"shape": "projectile", "offset": [0, 0],
          "size": [1, 1], "velocity": [1, 0]}]}, "cannot contain projectiles"),
        ({"motion": {"fly": True}}, "'motion' has unknown"),
        ({"motion": {"lunge": 3}}, "motion.lunge"),
        ({"motion": {"lock_facing": "no"}}, "'lock_facing'"),
        ({"motion": []}, "'motion' must be an object"),
        ({"combo": {"after": 1}}, "'combo' needs"),
        ({"combo": {"next": "cut2", "window": [0.3, 0.1]}}, "combo.window"),
        ({"combo": {"next": "ghost"}}, "unknown move 'ghost'"),
        ({"charge": {"max": 0}}, "'charge'"),
        ({"scaling": {"type": "charge"}}, "'scaling' must be a list"),
        ({"scaling": [{"type": "luck", "bonus": 1}]}, "unknown scaler"),
        ({"effects": [{"on": "hit", "type": "boom"}]}, "unknown effect"),
        ({"effects": "heal"}, "'effects' must be a list"),
        ({"interruptible": 1}, "'interruptible'"),
        ({"speed": 3}, "unknown field"),
    ],
)
def test_move_errors(move, message):
    found = problems(with_move(**move))
    assert any(message in p for p in found), found


@pytest.mark.parametrize(
    "weapon, message",
    [
        ({"moves": {}}, "'moves' must be a non-empty"),
        ({"moves": {"a": {"damage": 1, "hitboxes": RECT_HIT}}}, "'inputs' must map"),
        ({"moves": {"a": {"damage": 1, "hitboxes": RECT_HIT}}, "inputs": {"kick": ["a"]}}, "input 'kick'"),
        ({"moves": {"a": {"damage": 1, "hitboxes": RECT_HIT}}, "inputs": {"attack": []}}, "at least one"),
        ({"moves": {"a": {"damage": 1, "hitboxes": RECT_HIT}}, "inputs": {"attack": ["b"]}}, "unknown move 'b'"),
        ({"moves": {"a": "fast"}, "inputs": {"attack": ["a"]}}, "must be an object"),
        ({"moves": {"a": {"damage": 1, "hitboxes": RECT_HIT}}, "inputs": {"attack": ["a"]}, "color": "red"}, "'color'"),
        ({"moves": {"a": {"damage": 1, "hitboxes": RECT_HIT}}, "inputs": {"attack": ["a"]}, "weight": 3}, "unknown field"),
        ({"moves": {"a": {"damage": 1, "hitboxes": RECT_HIT}}, "inputs": {"attack": ["a"]},
          "modifiers": [{"stat": "luck", "add": 1}]}, "Unknown stat 'luck'"),
        ({"moves": {"a": {"damage": 1, "hitboxes": RECT_HIT}}, "inputs": {"attack": ["a"]}, "modifiers": {}}, "'modifiers' must be a list"),
        ({"moves": {"a": {"damage": 1, "hitboxes": RECT_HIT}}, "inputs": {"attack": ["a"]}, "effects": {}}, "'effects' must be a list"),
        ({"extends": "ghost"}, "unknown weapon 'ghost'"),
    ],
)
def test_weapon_errors(weapon, message):
    items = copy.deepcopy(TEST_ITEMS)
    items["weapons"]["new"] = weapon
    found = problems(items)
    assert any(message in p for p in found), found


@pytest.mark.parametrize(
    "accessory, message",
    [
        ("ring", "must be an object"),
        ({"abilities": ["teleport"]}, "unknown ability"),
        ({"abilities": "jump"}, "'abilities' must be a list"),
        ({"effects": [{"on": "hit", "type": "nope"}]}, "unknown effect"),
        ({"slot": "neck"}, "unknown field"),
    ],
)
def test_accessory_errors(accessory, message):
    items = copy.deepcopy(TEST_ITEMS)
    items["accessories"]["new"] = accessory
    found = problems(items)
    assert any(message in p for p in found), found


@pytest.mark.parametrize(
    "data, message",
    [([], "top level"), ({"armor": {}}, "unknown top-level"), ({"weapons": []}, "must be objects")],
)
def test_top_level_errors(data, message):
    with pytest.raises(ItemConfigError, match=message):
        parse_items(data)


def test_all_problems_reported_together():
    items = with_move(damage=-1, windup=-1)
    items["accessories"]["bad"] = {"abilities": ["x"]}
    assert len(problems(items)) >= 3


def test_without_known_stats_modifiers_are_not_checked():
    items = copy.deepcopy(TEST_ITEMS)
    items["accessories"]["odd"] = {"modifiers": [{"stat": "luck", "add": 1}]}
    assert "odd" in parse_items(items).accessories


# ---------------------------------------------------------------------------
# The shipped file
# ---------------------------------------------------------------------------
def test_shipped_items_are_valid():
    config, catalog = default_content()
    assert {"sword", "spear", "mace", "staff", "axe"} <= set(catalog.weapons)
    assert "feather_charm" in catalog.accessories
    raw = json.loads(DEFAULT_ITEMS_PATH.read_text(encoding="utf-8"))
    assert raw["accessories"]["feather_charm"]["modifiers"] == [{"stat": "air_jumps", "add": 1}]


def test_shipped_weapons_use_different_resources_and_mechanics():
    _, catalog = default_content()
    moves = [m for w in catalog.weapons.values() for m in w.moves.values()]
    pools_used = {pool for m in moves for pool in m.cost}
    assert {"stamina", "mana", "rage"} <= pools_used
    scalers = {s["type"] for m in moves for s in m.scaling}
    assert {"fall_speed", "charge", "speed", "missing_health"} <= scalers
    mace_slam = catalog.weapon("mace").moves["slam"]
    assert mace_slam.motion.land_cancel and mace_slam.land_boxes
    assert any(s["type"] == "fall_speed" for s in mace_slam.scaling)
    assert any(m.projectiles for m in moves)
    assert any(m.combo_next for m in moves)
    assert any(m.rehit for m in moves)


def test_weapons_do_not_touch_jumping():
    """Levels are validated with every weapon, but a weapon changing jump
    physics could still strand a player; keep weapons off those stats."""
    _, catalog = default_content()
    jump_stats = {"jump_speed", "air_jumps", "air_jump_speed", "gravity", "fall_gravity_mult", "jump_cut_gravity_mult"}
    for weapon in catalog.weapons.values():
        assert not jump_stats & {m.stat for m in weapon.modifiers}, weapon.id


def _every_shipped_move():
    _, catalog = default_content()
    return [pytest.param(w.id, m, id=f"{w.id}.{m}") for w in catalog.weapons.values() for m in w.moves]


@pytest.mark.parametrize("weapon_id, move_name", _every_shipped_move())
def test_every_shipped_move_can_be_used_and_connects(weapon_id, move_name):
    """Start each move the way a player would (meeting its requirements),
    and check that it actually damages a dummy in front of / below it."""
    from platform_fighter.entities import Entity, Tile
    from platform_fighter.player import Player, PlayerInput
    from tests.helpers import DT

    player = Player(0, 0)
    player.equipment.give_weapon(weapon_id, equip=True)
    spec = player.weapon.moves[move_name]
    for pool in player.pools:
        pool.current = pool.maximum
    in_air = spec.requires.get("in_air", False) or spec.motion.land_cancel
    floor_y = 600 if in_air else 320
    floor = [Tile(x, floor_y) for x in range(0, 1200, 32)]
    player.teleport(400, (200 if in_air else floor_y - 28))
    if not in_air:
        for _ in range(3):
            player.update(floor, DT, [player], 0.0, PlayerInput())
    player.facing = 1

    # Put the dummy where the move's first hitbox will be (or ahead of a projectile).
    if spec.boxes:
        cx, cy = spec.boxes[0].center
    else:
        cx, cy = spec.projectiles[0].offset[0] + 120, spec.projectiles[0].offset[1]
    dummy = Entity(0, 0, (1, 1, 1), 1000)
    dummy.team = "enemy"
    dummy.rect.center = (player.rect.centerx + round(cx), player.rect.centery + round(cy))
    dummy.position.update(dummy.rect.topleft)

    # Combo follow-ups aren't bound to a button; they use their opener's.
    openers = {m.combo_next: m.name for m in player.weapon.moves.values() if m.combo_next}
    name = move_name
    while name in openers:
        name = openers[name]
    action = next(a for a, moves in player.weapon.inputs.items() if name in moves)
    held = {"down": bool(spec.requires.get("holding_down"))}
    player.input.update(PlayerInput(**held), DT)
    player.combat.input = player.input  # normally set by the per-frame update
    assert player.combat.can_start(spec), "requirements/cost can be met"
    player.combat._start(spec, action)
    t = 0.0
    for _ in range(240):
        t += DT
        player.update(floor, DT, [player, dummy], t, PlayerInput(**held))
        dummy.rect.center = dummy.rect.center  # the dummy holds still
        dummy.vel.update(0, 0)
        if dummy.health < 1000:
            break
    assert dummy.health < 1000, f"{weapon_id}.{move_name} never connected"


def test_shipped_mace_slam_hits_harder_from_higher_up():
    from platform_fighter.entities import Entity, Tile
    from platform_fighter.player import Player, PlayerInput
    from tests.helpers import DT

    def slam_damage(drop_height: int) -> int:
        floor_y = 800
        floor = [Tile(x, floor_y) for x in range(0, 1200, 32)]
        player = Player(0, 0)
        player.equipment.give_weapon("mace", equip=True)
        player.teleport(400, floor_y - 28 - drop_height)
        dummy = Entity(0, 0, (1, 1, 1), 1000)
        dummy.team = "enemy"
        dummy.knockback_resistance = 1.0
        dummy.rect.midbottom = (player.rect.centerx + 40, floor_y)  # hit by the landing shockwave
        dummy.position.update(dummy.rect.topleft)
        t = 0.0
        for frame in range(200):
            t += DT
            controls = PlayerInput(attack=frame == 0)
            player.update(floor, DT, [player, dummy], t, controls)
        return 1000 - dummy.health

    low, mid, high = slam_damage(32), slam_damage(128), slam_damage(400)
    assert 10 < low < mid < high
    assert high >= 1.75 * low
