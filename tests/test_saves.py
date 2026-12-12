"""Tests for save slots and saving/loading games."""

from __future__ import annotations

import json

import pytest

from platform_fighter.config import RESPAWN_DELAY, STATE_LOST
from platform_fighter.player import PlayerInput
from platform_fighter.saves import SAVE_VERSION, SaveError, SaveManager, SlotInfo, apply, capture, format_play_time
from platform_fighter.stats import Modifier
from tests.helpers import DT, object_game


@pytest.fixture
def saves(tmp_path):
    return SaveManager(tmp_path / "saves", slots=3)


# ---------------------------------------------------------------------------
# SaveManager
# ---------------------------------------------------------------------------
def test_empty_slots(saves):
    assert [info.exists for info in saves.slots()] == [False, False, False]
    assert saves.latest() is None
    assert saves.info(2).label == "Slot 2: empty"
    with pytest.raises(SaveError, match="empty"):
        saves.read(1)


def test_write_read_and_info(saves):
    saves.write(2, {"version": SAVE_VERSION, "summary": "Cave", "saved_at": "2024-01-01T10:00:00"})
    assert saves.read(2)["summary"] == "Cave"
    info = saves.info(2)
    assert info.usable and info.label == "Slot 2: Cave"
    assert not (saves.directory / "slot_2.tmp").exists(), "written atomically via a temp file"


def test_latest_is_the_most_recent(saves):
    saves.write(1, {"version": 1, "saved_at": "2024-01-02T00:00:00"})
    saves.write(3, {"version": 1, "saved_at": "2024-05-01T00:00:00"})
    assert saves.latest().slot == 3


def test_bad_slots_and_files(saves):
    with pytest.raises(SaveError, match="no save slot 4"):
        saves.path(4)
    saves.directory.mkdir(parents=True)
    saves.path(1).write_text("{broken", encoding="utf-8")
    saves.path(2).write_text(json.dumps([1, 2]), encoding="utf-8")
    saves.path(3).write_text(json.dumps({"version": SAVE_VERSION + 1}), encoding="utf-8")
    assert saves.info(1).error == "damaged" and not saves.info(1).usable
    assert saves.info(2).error == "damaged"
    assert saves.info(3).error == "newer version"
    assert "unreadable" in saves.info(3).label
    with pytest.raises(SaveError, match="newer version"):
        saves.read(3)
    assert saves.latest() is None


def test_delete(saves):
    saves.write(1, {"version": 1})
    saves.delete(1)
    saves.delete(1)  # harmless
    assert not saves.info(1).exists


def test_slot_info_defaults():
    assert not SlotInfo(1, False).usable


@pytest.mark.parametrize("seconds, text", [(0, "0:00"), (75, "1:15"), (3725, "1:02:05")])
def test_format_play_time(seconds, text):
    assert format_play_time(seconds) == text


# ---------------------------------------------------------------------------
# Capturing and applying game state
# ---------------------------------------------------------------------------
def progressed_game():
    game = object_game()
    game.inventory.add_all({"scrap": 12, "gem": 2})
    game.player.health = 61
    game.player.pools["rage"].current = 33
    game.player.equipment.give_weapon("wand", equip=True)
    game.player.equipment.equip_accessory("wings")
    game.player.equipment.add_upgrade("vigor", [Modifier("max_health", add=25)])
    game.world.mark_opened((0, "c"))
    game.world.cleared.add(1)
    game.use_door(game.room.doors["1"])
    game.elapsed_time = 125.0
    return game


def test_capture_is_json_ready_and_complete():
    game = progressed_game()
    data = json.loads(json.dumps(capture(game)))
    assert data["version"] == SAVE_VERSION
    assert data["room"] == 1 and data["entry_door"] == "1"
    # Room 0 (the camp) has no enemies, so it counts as cleared on entry.
    assert data["world"]["cleared"] == [0, 1] and data["world"]["opened"] == [[0, "c"]]
    assert data["player"]["inventory"] == {"gem": 2, "scrap": 12}
    assert data["player"]["equipment"]["weapon"] == "wand"
    assert data["player"]["equipment"]["upgrades"] == {"vigor": [{"stat": "max_health", "add": 25.0, "mul": 1.0}]}
    assert data["play_time"] == 125.0
    assert "Den" in data["summary"] and "2:05" in data["summary"]


def test_round_trip():
    data = json.loads(json.dumps(capture(progressed_game())))
    game = object_game()
    game.load_save(data)
    player = game.player
    assert game.current_room_id == 1 and game.entry_door == "1"
    assert player.rect.colliderect(game.room.doors["1"].rect), "placed at the saved room's entrance"
    assert game.inventory.as_dict() == {"gem": 2, "scrap": 12}
    assert player.weapon.id == "wand" and player.equipment.accessories == ["wings"]
    assert player.max_health == 125 and player.stats.int("air_jumps") == 1
    assert player.pools["rage"].current == 33
    assert game.world.is_opened((0, "c")) and game.world.is_cleared(1)
    assert game.elapsed_time == 125.0
    assert player.health == player.max_health, "room 1 is cleared: entering it heals"


def test_loading_into_an_uncleared_room_keeps_health():
    game = object_game()
    game.use_door(game.room.doors["1"])  # the den has an enemy: not cleared
    game.player.health = 40
    data = capture(game)
    fresh = object_game()
    fresh.load_save(data)
    assert fresh.current_room_id == 1
    assert fresh.player.health == 40
    assert len(fresh.enemies) == 1, "its enemy is back"


def test_loading_resets_the_room_entry_snapshot():
    game = object_game()
    game.inventory.add("scrap", 9)
    data = capture(game)
    fresh = object_game()
    fresh.load_save(data)
    fresh.inventory.add("scrap", 100)
    fresh.player.health = 0
    fresh.update(DT, PlayerInput())
    fresh.update(RESPAWN_DELAY + 0.1, PlayerInput())
    assert fresh.inventory.count("scrap") == 9, "dying returns to the loaded state"


def test_unknown_content_is_dropped():
    data = capture(progressed_game())
    data["room"] = 99
    data["world"]["cleared"] = [1, 99]
    data["world"]["opened"] = [[0, "c"], [0, "z"], [42, "c"]]
    data["player"]["equipment"]["weapons"] = ["blade", "laser"]
    data["player"]["equipment"]["weapon"] = "laser"
    data["player"]["equipment"]["owned_accessories"] = ["wings", "crown"]
    data["player"]["equipment"]["accessories"] = ["wings", "crown"]
    data["player"]["equipment"]["upgrades"]["luck"] = [{"stat": "luck", "add": 1}]
    game = object_game()
    game.load_save(data)
    assert game.current_room_id == game.world.start_room, "unknown room -> start"
    assert game.world.cleared == {0, 1} and game.world.opened == {(0, "c")}
    assert game.player.equipment.weapons == ["blade"] and game.player.weapon.id == "blade"
    assert game.player.equipment.accessories == ["wings"]
    assert "luck" not in game.player.equipment.upgrades


def test_unknown_entry_door_falls_back():
    data = capture(object_game())
    data["entry_door"] = "7"
    game = object_game()
    game.load_save(data)
    assert game.entry_door is None


def test_damaged_data_raises():
    data = capture(object_game())
    del data["player"]
    with pytest.raises(SaveError, match="incomplete or damaged"):
        apply(object_game(), data)


def test_dead_player_is_revived_on_load():
    data = capture(object_game())
    data["player"]["health"] = 0
    game = object_game()
    game.load_save(data)
    assert game.player.health == game.player.max_health


# ---------------------------------------------------------------------------
# Game.save / autosave
# ---------------------------------------------------------------------------
def test_game_save_needs_a_slot(saves):
    game = object_game(saves=saves)
    with pytest.raises(SaveError, match="no save slot"):
        game.save()
    assert game.autosave() is False
    game.save(2)
    assert game.slot == 2 and saves.info(2).usable
    assert game.autosave() is True


def test_saving_while_dead_saves_the_room_entry(saves):
    game = object_game(saves=saves, slot=1)
    game.inventory.add("scrap", 50)
    game.player.health = 0
    game.update(DT, PlayerInput())
    assert game.state == STATE_LOST
    game.save()
    assert saves.read(1)["player"]["inventory"] == {}, "the death already undid this visit"


def test_autosave_failure_is_reported_not_raised(saves, monkeypatch):
    game = object_game(saves=saves, slot=1)
    monkeypatch.setattr(saves, "write", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    assert game.autosave() is False
