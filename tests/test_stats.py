"""Tests for stats and modifiers."""

from __future__ import annotations

import pytest

from platform_fighter.stats import Modifier, Stats


def test_base_values():
    stats = Stats({"speed": 100, "jumps": 0})
    assert stats.get("speed") == 100
    assert stats["jumps"] == 0
    assert "speed" in stats and "armor" not in stats
    assert stats.names == {"speed", "jumps"}
    assert sorted(stats) == ["jumps", "speed"]


def test_unknown_stat():
    with pytest.raises(KeyError):
        Stats({}).get("speed")


def test_add_then_multiply():
    stats = Stats({"speed": 100})
    stats.set_source("boots", [Modifier("speed", add=20), Modifier("speed", mul=1.5)])
    stats.set_source("curse", [Modifier("speed", mul=0.5)])
    assert stats.get("speed") == pytest.approx((100 + 20) * 1.5 * 0.5)


def test_sources_replace_and_remove():
    stats = Stats({"jumps": 0})
    stats.set_source("charm", [Modifier("jumps", add=1)])
    stats.set_source("charm", [Modifier("jumps", add=2)])
    assert stats.int("jumps") == 2
    stats.remove_source("charm")
    assert stats.int("jumps") == 0
    stats.remove_source("never_added")  # harmless
    assert stats.sources == {}


def test_cache_invalidation_on_base_change():
    stats = Stats({"hp": 10})
    stats.set_source("ring", [Modifier("hp", mul=2)])
    assert stats["hp"] == 20
    stats.set_base("hp", 15)
    assert stats["hp"] == 30
    assert stats.base("hp") == 15


def test_modifier_for_unknown_stat_is_rejected():
    with pytest.raises(KeyError):
        Stats({"hp": 1}).set_source("x", [Modifier("mana", add=1)])


def test_int_rounds_and_snapshot():
    stats = Stats({"jumps": 0.6, "speed": 1})
    assert stats.int("jumps") == 1
    assert stats.snapshot() == {"jumps": 0.6, "speed": 1.0}


def test_modifier_from_config():
    assert Modifier.from_config({"stat": "speed", "add": 5}) == Modifier("speed", 5.0, 1.0)
    assert Modifier.from_config({"stat": "speed", "mul": 1.1, "_c": 1}, {"speed"}) == Modifier("speed", 0.0, 1.1)


@pytest.mark.parametrize(
    "data, message",
    [
        ("speed", "object"),
        ({"add": 1}, "'stat'"),
        ({"stat": "speed"}, "needs 'add'"),
        ({"stat": "speed", "add": "lots"}, "numbers"),
        ({"stat": "speed", "add": 1, "pct": 2}, "Unknown modifier field"),
        ({"stat": "armor", "add": 1}, "Unknown stat 'armor'"),
    ],
)
def test_modifier_from_config_errors(data, message):
    with pytest.raises(ValueError, match=message):
        Modifier.from_config(data, {"speed"})
