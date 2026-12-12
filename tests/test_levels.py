"""Tests for the room/door level file format."""

from __future__ import annotations

import pytest

from platform_fighter.config import DEFAULT_LEVELS_PATH, ROOM_MAX_COLS, ROOM_MAX_ROWS, TILE_SIZE
from platform_fighter.enemy_config import load_enemy_registry
from platform_fighter.levels import (
    DoorLink,
    LevelError,
    LevelLayout,
    load_world,
    parse_level,
    parse_world,
    start_room_id,
)
from tests.helpers import TWO_ROOMS


def room(body: str, header: str = "room 0") -> str:
    return f"{header}\n{body}\n"


# ---------------------------------------------------------------------------
# parse_level (one grid)
# ---------------------------------------------------------------------------
def test_parse_level_converts_symbols_to_pixel_positions():
    layout = parse_level(["#P.G1", "#####"])
    assert isinstance(layout, LevelLayout)
    t = TILE_SIZE
    assert layout.player == (t, 0)
    assert layout.enemies == [("G", 3 * t, 0)]
    assert layout.doors == {"1": (4 * t, 0)}
    assert layout.tiles[0] == (0, 0)
    assert len(layout.tiles) == 6
    assert (layout.width, layout.height) == (5 * t, 2 * t)


def test_player_is_optional_unless_required():
    assert parse_level(["#.1", "###"]).player is None
    with pytest.raises(LevelError, match="found 0"):
        parse_level(["#.1", "###"], require_player=True)


def test_only_one_player_per_room():
    with pytest.raises(LevelError, match="found 2"):
        parse_level(["PP", "##"])


@pytest.mark.parametrize("level", [None, []])
def test_empty_level(level):
    with pytest.raises(LevelError, match="cannot be empty"):
        parse_level(level)


def test_ragged_rows():
    with pytest.raises(LevelError, match="same width"):
        parse_level(["#P#", "##"])


def test_unknown_symbols():
    with pytest.raises(LevelError, match=r"'\?' at \(2, 0\)"):
        parse_level(["#P?", "###"])
    with pytest.raises(LevelError, match=r"'x' at \(2, 0\)"):
        parse_level(["#Px", "###"], object_symbols={"a"})


def test_enemy_symbols_can_be_restricted():
    assert parse_level(["PG", "##"], enemy_symbols={"G"}).enemies
    with pytest.raises(LevelError, match="'Q'"):
        parse_level(["PQ", "##"], enemy_symbols={"G"})


def test_doors_must_stand_on_tiles_and_be_unique():
    with pytest.raises(LevelError, match="must stand on"):
        parse_level(["P1", "#."])
    with pytest.raises(LevelError, match="must stand on"):
        parse_level(["P1"])
    with pytest.raises(LevelError, match="more than once"):
        parse_level(["1P1", "###"])


def test_room_size_limit():
    assert parse_level(["P" + "." * (ROOM_MAX_COLS - 1), "#" * ROOM_MAX_COLS])
    with pytest.raises(LevelError, match="maximum"):
        parse_level(["P" + "." * ROOM_MAX_COLS, "#" * (ROOM_MAX_COLS + 1)])
    with pytest.raises(LevelError, match="maximum"):
        parse_level(["P"] + ["."] * ROOM_MAX_ROWS)


# ---------------------------------------------------------------------------
# parse_world (whole file)
# ---------------------------------------------------------------------------
def test_parse_world_reads_rooms_options_and_rewards():
    rooms = parse_world(TWO_ROOMS)
    assert sorted(rooms) == [0, 1]
    start, nxt = rooms[0], rooms[1]
    assert (start.name, start.tier, start.reward) == ("Start", 1, None)
    assert (nxt.name, nxt.tier, nxt.reward) == ("Next", 2, {"gold": 7})
    assert start.rows[2] == "#P.2...D1#"
    assert start.doors == {"1", "2"}
    assert start.enemy_symbols == ["D"]
    assert start.has_player_start and not nxt.has_player_start


def test_links_are_two_way():
    rooms = parse_world(TWO_ROOMS)
    assert rooms[0].links == {"1": DoorLink(1, "1"), "2": DoorLink(1, "2")}
    assert rooms[1].links == {"1": DoorLink(0, "1"), "2": DoorLink(0, "2")}
    assert str(DoorLink(3, "2")) == "3:2"


def test_matching_links_on_both_sides_are_fine():
    text = TWO_ROOMS.replace("door 2 -> 0:2", "door 2 -> 0:2\ndoor 1 -> 0:1")
    assert parse_world(text)[1].links["1"] == DoorLink(0, "1")


def test_defaults_for_name_and_tier():
    rooms = parse_world("room 4\nP\n#\n")
    assert (rooms[4].name, rooms[4].tier) == ("Room 4", 1)


def test_comments_and_blank_lines_are_ignored():
    text = "// hello\n\nroom 0 name=\"A\"\n  // inside\nP.\n\n##\n"
    assert parse_world(text)[0].rows == ["P.", "##"]


def test_start_room_id():
    assert start_room_id(parse_world(TWO_ROOMS)) == 0
    with pytest.raises(LevelError):
        start_room_id({})


def test_load_world_from_file(tmp_path):
    path = tmp_path / "levels.txt"
    path.write_text(TWO_ROOMS, encoding="utf-8")
    assert sorted(load_world(path)) == [0, 1]


@pytest.mark.parametrize(
    "text, message",
    [
        ("", "no rooms"),
        ("P\n#\n", "before any 'room'"),
        ("room\nP\n#\n", "needs an id"),
        ("room x\nP\n#\n", "room id must be a whole number"),
        ("room 0 name=\"Unclosed\nP\n#\n", "Line 1"),
        ("room 0 tier=0\nP\n#\n", "tier must be at least 1"),
        ("room 0 tier=high\nP\n#\n", "tier must be a whole number"),
        ("room 0 color=red\nP\n#\n", "unknown room option"),
        ("room 0 fancy\nP\n#\n", "key=value"),
        ("room 0\nP\n#\nroom 0\n.\n#\n", "duplicate room id 0"),
        ("room 0\nreward gold=lots\nP\n#\n", "reward 'gold'"),
        ("room 0\ndoor 1 to 1:1\nP\n#\n", "expected 'door"),
        ("room 0\ndoor a -> 1:1\nP\n#\n", "digits 1-9"),
        ("room 0\ndoor 1 -> 1:1\ndoor 1 -> 1:2\nP1\n##\n", "linked twice"),
        ("room 0\n.\n#\n", "Exactly one room"),
        ("room 0\nP\n#\nroom 1\nP\n#\n", "Exactly one room"),
        ("room 0\ndoor 1 -> 1:1\nP.\n##\nroom 1\n1\n#\n", "not placed in the grid"),
        ("room 0\ndoor 1 -> 5:1\nP1\n##\n", "unknown room 5"),
        ("room 0\ndoor 1 -> 1:2\nP1\n##\nroom 1\n1\n#\n", "does not exist"),
        ("room 0\ndoor 1 -> 0:1\nP1\n##\n", "leads to itself"),
        ("room 0\nP1\n##\n", "lead nowhere"),
        ("room 0\nPx\n##\n", "Room 0"),
    ],
)
def test_world_errors(text, message):
    with pytest.raises(LevelError, match=message):
        parse_world(text)


def test_conflicting_links_are_rejected():
    text = (
        "room 0\ndoor 1 -> 1:1\nP1.2\n####\n"
        "room 1\ndoor 1 -> 0:2\n1\n#\n"
    )
    with pytest.raises(LevelError, match="mismatch"):
        parse_world(text)


def test_enemy_symbols_are_checked_against_the_roster():
    with pytest.raises(LevelError, match="'D'"):
        parse_world(TWO_ROOMS, enemy_symbols={"H"})


# ---------------------------------------------------------------------------
# The shipped world
# ---------------------------------------------------------------------------
def test_shipped_levels_file_is_valid():
    registry = load_enemy_registry()
    rooms = load_world(DEFAULT_LEVELS_PATH, registry.symbols)
    assert 20 <= len(rooms) <= 30
