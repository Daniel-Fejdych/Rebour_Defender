"""Tests for the level checker: trajectory recording, grid replay, CLI."""

from __future__ import annotations

import json
import random

import pytest

from platform_fighter import level_check
from platform_fighter.config import TILE_SIZE
from platform_fighter.entities import Tile
from platform_fighter.level_check import (
    MAX_FRAMES,
    SIM_DT,
    Grid,
    MovementProfile,
    check_room,
    check_world,
    default_profiles,
    default_scripts,
    reachable_cells,
    unreachable_rooms,
)
from platform_fighter.levels import parse_world
from platform_fighter.player import Player, PlayerInput
from platform_fighter.room import place_in_cell
from platform_fighter.world import World
from tests.helpers import TWO_ROOMS, make_player, mini_config, mini_registry


@pytest.fixture(scope="module")
def profile():
    return next(p for p in default_profiles() if p.label == "sword")


def chasm_room(height: int, gap: int) -> tuple[list[str], tuple, tuple]:
    """Start ledge (cols 1-3), target ledge ``gap`` columns further and
    ``height`` tiles higher, over a deep chasm (no way to walk around)."""
    h, w = 16, 24
    rows = [["." for _ in range(w)] for _ in range(h)]
    for c in range(w):
        rows[0][c] = rows[h - 1][c] = "#"
    for r in range(h):
        rows[r][0] = rows[r][w - 1] = "#"
    base = 10
    for c in range(1, 4):
        rows[base + 1][c] = "#"
    for c in range(4 + gap, w - 1):
        rows[base - height + 1][c] = "#"
    return ["".join(r) for r in rows], (3, base), (4 + gap, base - height)


# ---------------------------------------------------------------------------
# Grid
# ---------------------------------------------------------------------------
def test_grid_basics():
    grid = Grid(["###", "#.#", "###"])
    assert grid.solid(-1, 0) and grid.solid(0, 0) and not grid.solid(1, 1)
    assert grid.standable(1, 1)
    assert grid.fall(1, 1) == (1, 1)
    assert grid.fall(0, 0) is None


# ---------------------------------------------------------------------------
# What the shipped movement can do (derived from the real physics)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("height, gap, reachable", [
    (3, 1, True), (3, 3, True), (4, 1, False),   # climbing: 3 tiles yes, 4 no
    (0, 5, True), (0, 7, False),                  # level gaps
    (-2, 9, True),                                # dropping lets you go further
])
def test_jump_envelope(profile, height, gap, reachable):
    rows, start, target = chasm_room(height, gap)
    assert (target in reachable_cells(rows, start, profile)) is reachable


def test_walk_hop_and_drop(profile):
    rows = ["#######", "#.....#", "#.....#", "#.....#", "#..#..#", "#######"]
    reach = reachable_cells(rows, (1, 4), profile)
    assert (5, 4) in reach and (3, 3) in reach


def test_jumps_that_need_a_ceiling_bonk_are_not_assumed(profile):
    # Only 4 px of head room over the block: the model refuses to rely on
    # bonking the ceiling (conservative), even though it might be possible.
    rows = ["#######", "#.....#", "#..#..#", "#######"]
    assert (5, 2) not in reachable_cells(rows, (1, 2), profile)


def test_low_ceiling_blocks_high_jumps(profile):
    rows, start, target = chasm_room(3, 1)
    # A ceiling right over the start ledge.
    rows[start[1] - 2] = rows[start[1] - 2][:1] + "###" + rows[start[1] - 2][4:]
    assert target not in reachable_cells(rows, start, profile)


def test_start_inside_a_wall_reaches_nothing(profile):
    assert reachable_cells(["###", "###"], (1, 0), profile) == set()


def test_double_jump_profile_reaches_higher():
    def winged():
        player = make_player()
        player.equipment.equip_accessory("wings")
        return player

    plain = MovementProfile.record(make_player)
    double = MovementProfile.record(winged)
    assert len(double.trajectories) > len(plain.trajectories)
    rows = ["#" * 10] + ["#" + "." * 8 + "#" for _ in range(12)] + ["#" * 10]
    # A ledge 5 tiles up: too high for one jump of the test player (150 px),
    # easy with a second jump.
    ledge_row = len(rows) - 2 - 5
    rows[ledge_row + 1] = "#" + "....#####"
    start, target = (1, len(rows) - 2), (6, ledge_row)
    assert target not in reachable_cells(rows, start, plain)
    assert target in reachable_cells(rows, start, double)


def test_scripts_cover_directions_holds_and_delays():
    labels = [name for name, _ in default_scripts()]
    assert len(labels) == 27
    assert any("hold=6" in l for l in labels) and any("delay=20" in l for l in labels)
    assert len(default_scripts(air_jumps=1)) > 27


# ---------------------------------------------------------------------------
# Regressions found while validating the model against the real game
# ---------------------------------------------------------------------------
def test_short_hop_back_onto_the_start_is_a_landing(profile):
    # The temporary start floor used while recording must not swallow the
    # landing, or the replay would "fall" off a non-existent edge.
    rows = ["#" * 12, *["#" + "." * 10 + "#" for _ in range(6)], "#" * 12]
    grid = Grid(rows)
    start = (5, 6)
    hop = next(t for t in profile.trajectories if t.label == "jump dir=1 hold=6 delay=20")
    landing = profile.landing(grid, start, hop)
    assert landing is not None and landing[1] == 6 and abs(landing[0] - 5) <= 1


def shipped_world() -> World:
    from platform_fighter.config import DEFAULT_LEVELS_PATH
    from platform_fighter.enemy_config import load_enemy_registry

    return World.load(DEFAULT_LEVELS_PATH, load_enemy_registry().symbols)


def test_touching_a_tile_edge_from_above_counts_as_landing(profile):
    # Room 9 (Forgotten Chapel): a short hop left from the altar ends with
    # the body exactly on a tile boundary, overlapping the next step by a few
    # pixels. In-game the 1-pixel ground probe lands it there.
    rows = shipped_world().rooms[9].rows
    hop = next(t for t in profile.trajectories if t.label == "jump dir=-1 hold=6 delay=0")
    assert profile.landing(Grid(rows), (13, 8), hop) == (9, 12)


def test_replay_matches_real_physics(profile):
    """Oracle: for sampled start cells in a shipped room, every landing the
    model predicts must be where the real Player actually lands."""
    world = shipped_world()
    scripts = dict(default_scripts())
    rng = random.Random(1)
    checked = 0
    for room_id in (1, 7, 16):
        rows = world.rooms[room_id].rows
        grid = Grid(rows)
        tiles = [Tile(c * TILE_SIZE, r * TILE_SIZE) for r, row in enumerate(rows) for c, ch in enumerate(row) if ch == "#"]
        nodes = [(c, r) for r in range(grid.height) for c in range(grid.width) if grid.standable(c, r)]
        for node in rng.sample(nodes, 4):
            for trajectory in profile.trajectories[::3]:
                predicted = profile.landing(grid, node, trajectory)
                if predicted is None or predicted == node:
                    continue
                player = Player(0, 0)
                player.equipment.give_weapon("sword", equip=True)
                player.teleport(*place_in_cell((node[0] * TILE_SIZE, node[1] * TILE_SIZE), player.rect.size))
                t = 0.0
                for _ in range(3):
                    player.update(tiles, SIM_DT, [player], t, PlayerInput())
                    t += SIM_DT
                airborne, actual = False, None
                for frame in range(MAX_FRAMES):
                    player.update(tiles, SIM_DT, [player], t, PlayerInput(**scripts[trajectory.label](frame)))
                    t += SIM_DT
                    if not player.on_ground:
                        airborne = True
                    elif airborne:
                        actual = (player.rect.centerx // TILE_SIZE, player.rect.bottom // TILE_SIZE - 1)
                        break
                checked += 1
                assert actual is not None and actual[1] == predicted[1] and abs(actual[0] - predicted[0]) <= 1, \
                    (room_id, node, trajectory.label, predicted, actual)
    assert checked > 20


# ---------------------------------------------------------------------------
# Room / world checks and the CLI
# ---------------------------------------------------------------------------
def test_check_room_reports_unreachable_doors():
    text = (
        "room 0\ndoor 1 -> 1:1\n"
        "#########\n"
        "#......1#\n"
        "#......##\n"
        "#......##\n"
        "#......##\n"
        "#......##\n"
        "#P.....##\n"
        "#########\n"
        "room 1\n1\n#\n"
    )
    problems = check_room(parse_world(text)[0])
    assert any("door 1 cannot be reached from the start" in p for p in problems)
    assert any("(with the sword)" in p for p in problems), "names the weapon profile"
    assert not any("the start cannot be reached from door 1" in p for p in problems), "dropping down is fine"


def test_check_room_single_profile_has_no_suffix(profile):
    rows = ["######", "#....#", "#...1#", "#P####", "######"]
    text = "room 0\ndoor 1 -> 1:1\n" + "\n".join(rows) + "\nroom 1\n1\n#\n"
    problems = check_room(parse_world(text)[0], [profile])
    assert problems and not any("(with" in p for p in problems)


def test_check_room_ok():
    assert check_room(parse_world(TWO_ROOMS)[0]) == []


def test_unreachable_rooms():
    text = TWO_ROOMS + "room 5\ndoor 1 -> 6:1\n1.\n##\nroom 6\n1\n#\n"
    world = World.from_text(text)
    assert unreachable_rooms(world) == [5, 6]
    assert "Room 5 cannot be reached from the start." in check_world(world)


def test_check_world_reports_oversized_enemies():
    registry = mini_registry()
    world = World.from_text("room 0\n#####\n#P.M#\n#####\n", registry.symbols)
    assert any("overlaps a wall" in p for p in check_world(world, registry))


def test_every_weapon_gets_a_profile():
    from platform_fighter.player_config import default_content

    _, catalog = default_content()
    assert sorted(p.label for p in default_profiles()) == sorted(catalog.weapons)


def test_shipped_world_passes():
    from platform_fighter.enemy_config import load_enemy_registry

    registry = load_enemy_registry()
    assert check_world(World.load(enemy_symbols=registry.symbols), registry) == []


def test_cli_ok(capsys):
    assert level_check.main([]) == 0
    out = capsys.readouterr().out
    assert "OK:" in out and "every weapon" in out and "The Hollow King" in out


def test_cli_reports_problems(tmp_path, capsys):
    bad = tmp_path / "levels.txt"
    bad.write_text(TWO_ROOMS + "room 5\ndoor 1 -> 6:1\n1.\n##\nroom 6\n1\n#\n", encoding="utf-8")
    enemies = tmp_path / "enemies.json"
    enemies.write_text(json.dumps(mini_config()), encoding="utf-8")
    assert level_check.main([str(bad), str(enemies)]) == 1
    assert "cannot be reached" in capsys.readouterr().out


def test_cli_reports_load_errors(tmp_path, capsys):
    assert level_check.main([str(tmp_path / "missing.txt")]) == 1
    assert "ERROR" in capsys.readouterr().out


def test_unreachable_objects_are_reported():
    rows = ["#########", "#...c...#", "#...#...#", "#.......#", "#.......#", "#.......#", "#P.....1#", "#########"]
    text = "room 0\ndoor 1 -> 1:1\nobject c chest scrap=1\n" + "\n".join(rows) + "\nroom 1\n1\n#\n"
    problems = check_room(parse_world(text)[0])
    assert any("the chest 'c' cannot be reached from door 1" in p for p in problems)
    assert not any("from the chest" in p for p in problems), "objects don't need to lead anywhere"
