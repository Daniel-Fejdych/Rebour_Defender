"""Tests for the player's resource inventory."""

from __future__ import annotations

import pytest

from platform_fighter.inventory import Inventory


def test_starts_empty():
    inv = Inventory()
    assert len(inv) == 0
    assert inv.total == 0
    assert inv.count("scrap") == 0
    assert "scrap" not in inv
    assert inv.as_dict() == {}


def test_add_and_count():
    inv = Inventory()
    inv.add("scrap", 3)
    inv.add("scrap")
    inv.add("iron", 2)
    assert inv.count("scrap") == 4
    assert inv.total == 6
    assert "iron" in inv
    assert inv.as_dict() == {"iron": 2, "scrap": 4}


def test_initial_contents_and_add_all():
    inv = Inventory({"scrap": 1})
    inv.add_all({"scrap": 2, "crystal": 1})
    assert inv.as_dict() == {"crystal": 1, "scrap": 3}


def test_adding_zero_does_not_create_entries():
    inv = Inventory()
    inv.add("scrap", 0)
    assert len(inv) == 0


@pytest.mark.parametrize("name, amount", [("", 1), ("scrap", -1)])
def test_invalid_additions(name, amount):
    with pytest.raises(ValueError):
        Inventory().add(name, amount)


def test_remove():
    inv = Inventory({"scrap": 5})
    assert inv.remove("scrap", 2) is True
    assert inv.count("scrap") == 3
    assert inv.remove("scrap", 10) is False
    assert inv.count("scrap") == 3
    assert inv.remove("scrap", 3) is True
    assert "scrap" not in inv and len(inv) == 0


def test_remove_negative_is_an_error():
    with pytest.raises(ValueError):
        Inventory().remove("scrap", -1)


def test_has_and_remove_all_are_atomic():
    inv = Inventory({"scrap": 5, "iron": 1})
    recipe = {"scrap": 3, "iron": 2}
    assert not inv.has(recipe)
    assert inv.remove_all(recipe) is False
    assert inv.as_dict() == {"iron": 1, "scrap": 5}, "nothing removed on failure"
    assert inv.remove_all({"scrap": 3, "iron": 1}) is True
    assert inv.as_dict() == {"scrap": 2}


def test_as_dict_is_a_copy_and_iteration_is_sorted():
    inv = Inventory({"scrap": 1, "crystal": 2})
    inv.as_dict()["scrap"] = 99
    assert inv.count("scrap") == 1
    assert list(inv) == [("crystal", 2), ("scrap", 1)]
    assert "crystal" in repr(inv)


def test_contains_ignores_non_strings_and_clear():
    inv = Inventory({"scrap": 1})
    assert 5 not in inv
    inv.clear()
    assert inv.total == 0
