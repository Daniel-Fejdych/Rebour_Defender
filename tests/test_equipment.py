"""Tests for owned weapons, equipping and accessories."""

from __future__ import annotations

import pytest

from platform_fighter.equipment import Equipment
from platform_fighter.items import parse_items
from platform_fighter.stats import Stats
from tests.helpers import TEST_ITEMS, TEST_STATS


@pytest.fixture
def equipment():
    changes = []
    eq = Equipment(parse_items(TEST_ITEMS), Stats(TEST_STATS), accessory_slots=1, on_change=lambda: changes.append(1))
    eq.changes = changes
    return eq


def test_starts_empty(equipment):
    assert equipment.weapon is None
    assert equipment.cycle_weapon() is None
    assert equipment.effects() == ()


def test_give_first_weapon_equips_it(equipment):
    equipment.give_weapon("blade")
    assert equipment.weapon.id == "blade"
    equipment.give_weapon("wand")
    assert equipment.weapon.id == "blade", "later weapons aren't auto-equipped"
    equipment.give_weapon("wand", equip=True)
    assert equipment.weapon.id == "wand"
    equipment.give_weapon("wand")
    assert equipment.weapons == ["blade", "wand"], "no duplicates"


def test_weapon_modifiers_apply_and_are_replaced(equipment):
    equipment.give_weapon("blade")
    equipment.give_weapon("wand", equip=True)
    assert equipment.stats["move_speed"] == 120
    equipment.equip_weapon("blade")
    assert equipment.stats["move_speed"] == 240
    equipment.equip_weapon(None)
    assert equipment.weapon is None


def test_unknown_or_unowned_weapons(equipment):
    with pytest.raises(ValueError, match="Unknown weapon"):
        equipment.give_weapon("rocket")
    with pytest.raises(ValueError, match="doesn't own"):
        equipment.equip_weapon("wand")


def test_cycle_weapon(equipment):
    equipment.give_weapon("blade")
    equipment.give_weapon("wand")
    assert equipment.cycle_weapon().id == "wand"
    assert equipment.cycle_weapon().id == "blade"
    assert equipment.cycle_weapon(-1).id == "wand"


def test_accessories(equipment):
    equipment.equip_accessory("wings")
    assert equipment.stats.int("air_jumps") == 1
    assert [a.id for a in equipment.accessory_specs] == ["wings"]
    with pytest.raises(ValueError, match="already equipped"):
        equipment.equip_accessory("wings")
    with pytest.raises(ValueError, match="slots are full"):
        equipment.equip_accessory("leech")
    equipment.unequip_accessory("wings")
    assert equipment.stats.int("air_jumps") == 0
    with pytest.raises(ValueError, match="not equipped"):
        equipment.unequip_accessory("wings")
    with pytest.raises(ValueError, match="Unknown accessory"):
        equipment.equip_accessory("crown")


def test_effects_and_abilities(equipment):
    equipment.accessory_slots = 2
    equipment.equip_accessory("leech")
    assert equipment.effects() == ({"on": "hit", "type": "heal", "fraction": 0.5},)
    assert equipment.granted_abilities() == ()


def test_snapshot_and_restore(equipment):
    equipment.give_weapon("blade")
    equipment.equip_accessory("wings")
    state = equipment.snapshot()
    equipment.unequip_accessory("wings")
    equipment.give_weapon("wand", equip=True)
    equipment.restore(state)
    assert equipment.weapon.id == "blade"
    assert equipment.weapons == ["blade"]
    assert equipment.stats.int("air_jumps") == 1


def test_change_callback(equipment):
    equipment.give_weapon("blade")
    equipment.equip_accessory("wings")
    assert len(equipment.changes) == 2
