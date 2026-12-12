"""The legacy single-file entry point must keep working after the split."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Names the launcher re-exports. The old fixed enemy classes (GroundEnemy...),
# their attack tables, the single-file level loader and the "won" state were
# removed when enemies became data-driven and levels became linked rooms;
# PLAYER_ATTACKS was replaced by weapons in items.json.
LEGACY_NAMES = [
    "TILE_SIZE", "GRAVITY", "SCREEN_WIDTH", "SCREEN_HEIGHT", "FPS",
    "WHITE", "GRAY", "GREEN", "RED", "LIGHT_RED", "BLUE", "LIGHT_BLUE", "BACKGROUND",
    "STATE_PLAYING", "STATE_LOST",
    "chance_this_frame", "AttackDefinition", "Hit", "Stats", "Modifier", "Pools",
    "Equipment", "ItemCatalog", "WeaponSpec", "load_items", "PlayerConfig", "load_content",
    "MovementController", "CombatController",
    "Attack", "Tile", "Entity", "Player", "PlayerInput", "Enemy", "EnemySpec",
    "EnemyRegistry", "load_enemy_registry", "Inventory", "World", "Room", "Door",
    "load_world", "parse_world", "parse_level", "Game", "main",
]


@pytest.mark.parametrize("name", LEGACY_NAMES)
def test_legacy_module_exports(name):
    import platform_fighter_basic

    assert hasattr(platform_fighter_basic, name)


def test_importing_package_does_not_open_a_window():
    code = (
        "import platform_fighter, platform_fighter_basic, pygame;"
        "print(pygame.display.get_surface() is None)"
    )
    env = {**os.environ, "PYTHONPATH": str(PROJECT_ROOT)}
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(os.sep),  # an unrelated working directory
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().endswith("True")


def test_package_main_delegates_to_game_main(monkeypatch):
    import platform_fighter
    from platform_fighter import game

    calls = []
    monkeypatch.setattr(game, "main", lambda: calls.append(1))
    platform_fighter.main()
    assert calls == [1]
