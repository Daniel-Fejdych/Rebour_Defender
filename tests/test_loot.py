"""Tests for drop tables."""

from __future__ import annotations

import itertools

import pytest

from platform_fighter.loot import Drop, format_resources, roll_drops
from tests.helpers import always, never


def test_from_config_fixed_amount():
    assert Drop.from_config({"resource": "scrap", "amount": 2}) == Drop("scrap", 2, 2, 1.0)


def test_from_config_defaults():
    assert Drop.from_config({"resource": "scrap"}) == Drop("scrap", 1, 1, 1.0)


def test_from_config_range_and_chance():
    assert Drop.from_config({"resource": "iron", "amount": [1, 3], "chance": 0.5}) == Drop("iron", 1, 3, 0.5)


@pytest.mark.parametrize(
    "data, message",
    [
        ({"amount": 1}, "resource"),
        ({"resource": ""}, "resource"),
        ({"resource": "x", "amount": "2"}, "int or"),
        ({"resource": "x", "amount": [3, 1]}, "range"),
        ({"resource": "x", "amount": [-1, 1]}, "range"),
        ({"resource": "x", "amount": True}, "int or"),
        ({"resource": "x", "chance": 1.5}, "chance"),
        ({"resource": "x", "chance": "often"}, "chance"),
        ({"resource": "x", "bonus": 1}, "Unknown"),
        ("scrap", "object"),
    ],
)
def test_from_config_rejects_bad_data(data, message):
    with pytest.raises(ValueError, match=message):
        Drop.from_config(data)


def test_guaranteed_drop():
    assert roll_drops([Drop("scrap", 2, 2)], never) == {"scrap": 2}


def test_chance_gate():
    drops = [Drop("crystal", 1, 1, 0.3)]
    assert roll_drops(drops, never) == {}
    assert roll_drops(drops, always) == {"crystal": 1}


def test_range_covers_both_ends():
    drop = [Drop("scrap", 1, 3)]
    assert roll_drops(drop, lambda: 0.0) == {"scrap": 1}
    assert roll_drops(drop, lambda: 0.999) == {"scrap": 3}
    assert roll_drops(drop, lambda: 0.5) == {"scrap": 2}


def test_zero_amount_is_omitted_and_duplicates_sum():
    drops = [Drop("scrap", 0, 0), Drop("iron", 1, 1), Drop("iron", 2, 2)]
    assert roll_drops(drops, never) == {"iron": 3}


def test_roll_uses_one_rng_call_per_decision():
    calls = itertools.count()

    def rng():
        next(calls)
        return 0.1

    roll_drops([Drop("a", 1, 1), Drop("b", 1, 2), Drop("c", 1, 1, 0.5)], rng)
    # a: no roll; b: amount roll; c: chance roll (fixed amount needs no roll)
    assert next(calls) == 2


def test_format_resources():
    assert format_resources({"scrap": 3, "iron": 1}) == "+1 iron, +3 scrap"
    assert format_resources({}) == ""
