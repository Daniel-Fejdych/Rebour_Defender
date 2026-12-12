"""Tests for player.json parsing and its cross-checks with items.json."""

from __future__ import annotations

import copy
import json

import pytest

from platform_fighter.config import DEFAULT_PLAYER_PATH
from platform_fighter.player_config import (
    REQUIRED_STATS,
    PlayerConfigError,
    default_content,
    load_content,
    parse_content,
    parse_player_config,
)
from tests.helpers import TEST_ITEMS, TEST_PLAYER


def config_with(**changes):
    data = copy.deepcopy(TEST_PLAYER)
    data.update(changes)
    return data


def problems(data, items=None) -> list[str]:
    with pytest.raises(PlayerConfigError) as info:
        parse_content(data, copy.deepcopy(items or TEST_ITEMS))
    return info.value.problems


def test_parse():
    config = parse_player_config(TEST_PLAYER)
    assert config.stats["move_speed"] == 240
    assert [p.name for p in config.pools] == ["stamina", "mana", "rage"]
    assert config.pool_names == {"stamina", "mana", "rage"}
    assert config.abilities == ("jump", "dash", "fast_fall")
    assert config.weapons == ("blade", "wand") and config.weapon == "blade"
    assert config.accessory_slots == 2
    assert config.size == (28, 28)


def test_default_weapon_is_the_first_owned():
    data = copy.deepcopy(TEST_PLAYER)
    del data["equipment"]["weapon"]
    assert parse_player_config(data).weapon == "blade"


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"speed": 1}, "unknown field"),
        ({"stats": {**TEST_PLAYER["stats"], "move_speed": "fast"}}, "must be a number"),
        ({"stats": {"max_health": 1}}, "missing stat"),
        ({"pools": []}, "'pools' must be an object"),
        ({"pools": {"stamina": {"max": "nope"}}}, "'max' must name a stat"),
        ({"pools": {**TEST_PLAYER["pools"], "health": {"max": "max_health"}}}, "built in"),
        ({"abilities": ["fly"]}, "unknown ability"),
        ({"abilities": "jump"}, "'abilities' must be a list"),
        ({"effects": [{"on": "hit", "type": "explode"}]}, "unknown effect"),
        ({"effects": {}}, "'effects' must be a list"),
        ({"equipment": []}, "'equipment' must be an object"),
        ({"equipment": {"bag": 1}}, "unknown field"),
        ({"equipment": {"weapons": "blade"}}, "list of ids"),
        ({"equipment": {"accessory_slots": -1}}, "accessory_slots"),
        ({"equipment": {"accessories": ["a", "b", "c"], "accessory_slots": 2}}, "only 2 slot"),
        ({"color": "green"}, "'color'"),
        ({"size": [40, 40]}, "'size'"),
    ],
)
def test_player_errors(changes, message):
    with pytest.raises(PlayerConfigError) as info:
        parse_player_config(config_with(**changes))
    assert any(message in p for p in info.value.problems), info.value.problems


def test_stats_must_be_an_object():
    with pytest.raises(PlayerConfigError, match="'stats'"):
        parse_player_config(config_with(stats=[]))
    with pytest.raises(PlayerConfigError, match="top level"):
        parse_player_config([])


@pytest.mark.parametrize(
    "equipment, message",
    [
        ({"weapons": ["blade", "laser"]}, "'laser' is not in items.json"),
        ({"weapons": ["blade"], "weapon": "wand"}, "must be in 'equipment.weapons'"),
        ({"weapons": ["blade"], "accessories": ["crown"]}, "'crown' is not in items.json"),
    ],
)
def test_cross_checks(equipment, message):
    found = problems(config_with(equipment=equipment))
    assert any(message in p for p in found), found


def test_items_are_validated_against_player_stats_and_pools():
    items = copy.deepcopy(TEST_ITEMS)
    items["accessories"]["odd"] = {"modifiers": [{"stat": "luck", "add": 1}]}
    items["weapons"]["blade"]["moves"]["cut"]["cost"] = {"focus": 1}
    from platform_fighter.items import ItemConfigError

    with pytest.raises(ItemConfigError) as info:
        parse_content(copy.deepcopy(TEST_PLAYER), items)
    text = "\n".join(info.value.problems)
    assert "luck" in text and "focus" in text


def test_load_content_from_files(tmp_path):
    player = tmp_path / "player.json"
    items = tmp_path / "items.json"
    player.write_text(json.dumps(TEST_PLAYER), encoding="utf-8")
    items.write_text(json.dumps(TEST_ITEMS), encoding="utf-8")
    config, catalog = load_content(player, items)
    assert config.weapon == "blade" and "wand" in catalog.weapons


def test_shipped_player_config():
    config, catalog = default_content()
    assert set(REQUIRED_STATS) <= set(config.stats)
    assert {"stamina", "mana", "rage"} == config.pool_names
    assert config.weapon in catalog.weapons
    raw = json.loads(DEFAULT_PLAYER_PATH.read_text(encoding="utf-8"))
    assert raw["stats"]["air_jumps"] == 0, "double jump must come from equipment"


def test_shipped_coyote_time():
    config, _ = default_content()
    assert config.stats["coyote_time"] == pytest.approx(0.14)
