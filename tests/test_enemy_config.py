"""Tests for loading, inheriting and validating enemy definitions."""

from __future__ import annotations

import json

import pytest

from platform_fighter.config import DEFAULT_ENEMIES_PATH, ENTITY_SIZE
from platform_fighter.enemy_config import (
    EnemyConfigError,
    EnemyRegistry,
    deep_merge,
    load_enemy_registry,
    parse_enemy_registry,
)
from platform_fighter.loot import Drop
from tests.helpers import MELEE, mini_config, mini_registry


def problems_for(config) -> list[str]:
    with pytest.raises(EnemyConfigError) as info:
        parse_enemy_registry(config)
    return info.value.problems


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------
def test_registry_lookup_by_kind_and_symbol():
    registry = mini_registry()
    assert isinstance(registry, EnemyRegistry)
    assert "dummy" in registry and "nope" not in registry
    assert registry["dummy"].symbol == "D"
    assert registry.for_symbol("H").kind == "chaser"
    assert registry.symbols == frozenset("DHYM")
    assert len(registry) == 4
    assert {spec.kind for spec in registry} == {"dummy", "chaser", "flyer", "summoner"}


def test_spec_fields_and_defaults():
    registry = mini_registry()
    dummy = registry["dummy"]
    assert dummy.name == "Dummy"
    assert dummy.color == (10, 20, 30)
    assert dummy.size == (ENTITY_SIZE, ENTITY_SIZE)
    assert dummy.health == 40
    assert dummy.speed == 100
    assert dummy.jump_speed == 400
    assert dummy.gravity is True and dummy.boss is False
    assert dummy.drops == (Drop("scrap", 2, 2),)
    assert dummy.attacks["melee"]["offset"] == (20, -10), "lists become tuples"
    assert registry["flyer"].gravity is False
    assert registry["summoner"].boss is True


def test_behavior_reference_is_resolved():
    registry = mini_registry()
    assert registry["chaser"].ai["initial"] == "wait"
    assert "chase" in registry["chaser"].ai["states"]


def test_enemy_without_symbol_is_allowed_but_not_placeable():
    registry = mini_registry(minion={"health": 5, "ai": "stand"})
    assert registry["minion"].symbol is None
    assert "minion" in registry
    assert len(registry.symbols) == 4


def test_extends_deep_merges():
    registry = mini_registry(
        big_dummy={"extends": "dummy", "symbol": "Z", "health": 400, "attacks": {"melee": {"damage": 99}}}
    )
    big = registry["big_dummy"]
    assert big.health == 400
    assert big.color == (10, 20, 30), "inherited"
    assert big.attacks["melee"]["damage"] == 99
    assert big.attacks["melee"]["size"] == (30, 20), "nested keys inherited"
    assert registry["dummy"].attacks["melee"]["damage"] == 10, "parent untouched"


def test_extends_chain():
    registry = mini_registry(
        a={"extends": "dummy", "symbol": "A", "health": 1},
        b={"extends": "a", "symbol": "B", "speed": 5},
    )
    assert (registry["b"].health, registry["b"].speed, registry["b"].color) == (1, 5, (10, 20, 30))


def test_inline_ai_can_extend_a_behavior():
    registry = mini_registry(
        patient={
            "extends": "chaser",
            "symbol": "Q",
            "ai": {"extends": "chaser", "states": {"wait": {"transitions": [{"to": "chase", "when": {"player_within": 50}}]}}},
        }
    )
    ai = registry["patient"].ai
    assert ai["initial"] == "wait"
    assert ai["states"]["wait"]["transitions"][0]["when"] == {"player_within": 50}
    assert "chase" in ai["states"]


def test_behaviors_can_extend_behaviors():
    config = mini_config(x={"symbol": "X", "health": 1, "attacks": {"melee": MELEE}, "ai": "chaser2"})
    config["behaviors"]["chaser2"] = {"extends": "chaser", "initial": "chase"}
    registry = parse_enemy_registry(config)
    assert registry["x"].ai["initial"] == "chase"
    assert "wait" in registry["x"].ai["states"]


def test_comment_keys_are_ignored():
    config = mini_config()
    config["_comment"] = "top"
    config["enemies"]["_note"] = "not an enemy"
    config["behaviors"]["_note"] = "not a behavior"
    config["enemies"]["dummy"]["_comment"] = "hi"
    registry = parse_enemy_registry(config)
    assert "_note" not in registry


def test_enemy_without_ai_is_an_error():
    assert any("'ai'" in p for p in problems_for(mini_config(x={"symbol": "X", "health": 1})))


def test_load_from_file(tmp_path):
    path = tmp_path / "enemies.json"
    path.write_text(json.dumps(mini_config()), encoding="utf-8")
    assert load_enemy_registry(path)["dummy"].health == 40


def test_invalid_json_is_reported(tmp_path):
    path = tmp_path / "enemies.json"
    path.write_text("{ nope", encoding="utf-8")
    with pytest.raises(EnemyConfigError, match="invalid JSON"):
        load_enemy_registry(path)


def test_deep_merge():
    base = {"a": {"b": 1, "c": [1]}, "d": 1}
    merged = deep_merge(base, {"a": {"c": [2]}, "e": 3})
    assert merged == {"a": {"b": 1, "c": [2]}, "d": 1, "e": 3}
    assert base == {"a": {"b": 1, "c": [1]}, "d": 1}


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "data, message",
    [
        ([], "top level"),
        ({"enemies": {}, "monsters": {}}, "unknown top-level"),
        ({"enemies": {}}, "non-empty"),
        ({"enemies": {"a": {}}, "behaviors": []}, "'behaviors' must be an object"),
    ],
)
def test_structural_errors(data, message):
    assert any(message in p for p in problems_for(data))


@pytest.mark.parametrize(
    "override, message",
    [
        ({"symbol": "P"}, "reserved"),
        ({"symbol": "DD"}, "uppercase letter"),
        ({"symbol": "d"}, "uppercase letter"),
        ({"symbol": "H"}, "already used by"),
        ({"color": [1, 2]}, "'color'"),
        ({"size": [2, 2]}, "'size'"),
        ({"health": 0}, "'health'"),
        ({"health": 2.5}, "'health'"),
        ({"speed": -1}, "'speed'"),
        ({"jump_speed": 0}, "'jump_speed'"),
        ({"gravity": "yes"}, "'gravity'"),
        ({"boss": 1}, "'boss'"),
        ({"attacks": []}, "'attacks' must be an object"),
        ({"attacks": {"melee": {"damage": 1}}}, "missing"),
        ({"drops": {}}, "'drops' must be a list"),
        ({"drops": [{"resource": "x", "chance": 3}]}, "chance"),
        ({"ai": "dance"}, "unknown behavior 'dance'"),
        ({"ai": {"extends": "dance", "states": {}}}, "unknown behavior 'dance'"),
        ({"ai": 5}, "'ai' must be"),
        ({"ai": {"states": {"a": {"move": {"type": "fly"}}}}}, "move.type"),
        ({"ai": {"states": {"a": {"attacks": [{"attack": "laser"}]}}}}, "unknown attack 'laser'"),
        ({"ai": {"states": {"a": {"summon": {"enemy": "dragon"}}}}}, "unknown enemy 'dragon'"),
        ({"armor": 3}, "unknown field"),
    ],
)
def test_field_errors(override, message):
    config = mini_config()
    config["enemies"]["dummy"].update(override)
    problems = problems_for(config)
    assert any(message in p for p in problems), problems
    assert all("dummy" in p for p in problems if message in p)


def test_all_problems_are_reported_at_once():
    config = mini_config()
    config["enemies"]["dummy"]["health"] = 0
    config["enemies"]["chaser"]["speed"] = -5
    problems = problems_for(config)
    assert len(problems) >= 2
    assert "Invalid enemy configuration" in str(EnemyConfigError(problems))


def test_extends_unknown_and_cycles():
    assert any("unknown enemy 'ghost'" in p for p in problems_for(mini_config(x={"extends": "ghost"})))
    problems = problems_for(mini_config(x={"extends": "y"}, y={"extends": "x"}))
    assert any("cycle" in p for p in problems)


def test_non_object_enemy():
    assert any("must be an object" in p for p in problems_for(mini_config(x=3)))


def test_behavior_cycle():
    config = mini_config(x={"symbol": "X", "health": 1, "ai": "loop1"})
    config["behaviors"]["loop1"] = {"extends": "loop2"}
    config["behaviors"]["loop2"] = {"extends": "loop1"}
    assert any("cycle" in p for p in problems_for(config))


# ---------------------------------------------------------------------------
# The shipped file
# ---------------------------------------------------------------------------
def test_shipped_enemies_file_is_valid():
    registry = load_enemy_registry(DEFAULT_ENEMIES_PATH)
    assert len(registry) >= 8


def test_shipped_roster_has_a_boss_and_an_extends_example():
    registry = load_enemy_registry()
    bosses = [spec for spec in registry if spec.boss]
    assert len(bosses) >= 1
    boss = bosses[0]
    assert boss.health > 2 * max(s.health for s in registry if not s.boss)
    assert boss.size[0] > ENTITY_SIZE
    # Multi-phase: one-shot global transitions on health.
    phases = [t for t in boss.ai.get("transitions", []) if t.get("once") and "health_below" in t.get("when", {})]
    assert len(phases) >= 2
    assert any("summon" in state for state in boss.ai["states"].values())

    raw = json.loads(DEFAULT_ENEMIES_PATH.read_text(encoding="utf-8"))
    assert any("extends" in e for e in raw["enemies"].values())


def test_every_shipped_enemy_drops_something():
    for spec in load_enemy_registry():
        assert spec.drops, spec.kind


def test_extends_replaces_objects_whose_type_changes():
    merged = deep_merge({"move": {"type": "approach", "stop_distance": 60}},
                       {"move": {"type": "keep_distance", "min": 1}})
    assert merged["move"] == {"type": "keep_distance", "min": 1}
    same = deep_merge({"move": {"type": "approach", "stop_distance": 60}}, {"move": {"speed": 3}})
    assert same["move"] == {"type": "approach", "stop_distance": 60, "speed": 3}


def test_the_emperor_is_a_stronger_and_different_king():
    registry = load_enemy_registry()
    king, emperor = registry["hollow_king"], registry["hollow_emperor"]
    assert emperor.boss and emperor.symbol == "K"
    assert emperor.health > king.health and emperor.speed > king.speed
    # Movement differences: feints and double charges, kiting in phase 2.
    assert {"p1_feint", "p1_recharge", "p1_second"} <= set(emperor.ai["states"]) - set(king.ai["states"])
    assert emperor.ai["states"]["p2_fight"]["move"]["type"] != king.ai["states"]["p2_fight"]["move"]["type"]
    assert emperor.ai["states"]["p1_windup"]["transitions"] != king.ai["states"]["p1_windup"]["transitions"]
    # Attack differences: new attacks, bats instead of imps.
    assert {"fan4", "quake"} <= set(emperor.attacks) - set(king.attacks)
    assert emperor.ai["states"]["p2_roar"]["summon"]["enemy"] == "bat"
    assert king.ai["states"]["p2_roar"]["summon"]["enemy"] == "imp"
    # Same overall three-phase structure.
    assert emperor.ai["transitions"] == king.ai["transitions"]
    drops = {d.resource: d.minimum for d in emperor.drops}
    assert drops["crown_shard"] >= 5 and {d.resource: d.minimum for d in king.drops}["crown_shard"] == 1
