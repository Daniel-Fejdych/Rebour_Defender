"""Tests for attack definitions and their validation."""

from __future__ import annotations

import pytest

from platform_fighter.attack_data import normalise_attack, validate_attack
from platform_fighter.enemy_config import load_enemy_registry

VALID = {"offset": [1, 2], "size": [10, 10], "damage": 5, "duration": 0.2, "cooldown": 0.5}


def test_every_shipped_enemy_attack_is_valid():
    registry = load_enemy_registry()
    for spec in registry:
        for name, data in spec.attacks.items():
            assert validate_attack(name, data) == [], f"{spec.kind}.{name}"


def test_minimal_and_full_definitions_are_valid():
    assert validate_attack("a", VALID) == []
    full = {**VALID, "velocity": [100, 0], "aim": True, "count": 3, "spread": 20, "_note": "comment",
            "knockback": [100, -50], "hitstun": 0.3}
    assert validate_attack("a", full) == []


@pytest.mark.parametrize(
    "change, message",
    [
        ({"damage": None}, "damage"),
        ({"damage": 0}, "damage"),
        ({"cooldown": -1}, "cooldown"),
        ({"duration": True}, "duration"),
        ({"size": [0, 10]}, "size"),
        ({"size": [10]}, "size"),
        ({"offset": "left"}, "offset"),
        ({"velocity": [1, 2, 3]}, "velocity"),
        ({"count": 0}, "count"),
        ({"count": 1.5}, "count"),
        ({"spread": -5}, "spread"),
        ({"aim": "yes"}, "aim"),
        ({"aim": True}, "velocity"),
        ({"knockback": 3}, "knockback"),
        ({"hitstun": -1}, "hitstun"),
        ({"stun": 1}, "unknown"),
    ],
)
def test_invalid_definitions(change, message):
    data = {**VALID, **change}
    data = {k: v for k, v in data.items() if v is not None}
    errors = validate_attack("a", data)
    assert errors, change
    assert any(message in e for e in errors), errors


def test_missing_fields_are_all_reported():
    errors = validate_attack("a", {})
    assert len(errors) == 5


def test_non_object_definition():
    assert validate_attack("a", [1, 2]) == ["attack 'a' must be an object"]


def test_normalise_converts_lists_and_drops_comments():
    result = normalise_attack({**VALID, "velocity": [1, 0], "knockback": [5, 6], "_note": "x"})
    assert result["knockback"] == (5, 6)
    assert result["offset"] == (1, 2)
    assert result["size"] == (10, 10)
    assert result["velocity"] == (1, 0)
    assert "_note" not in result
