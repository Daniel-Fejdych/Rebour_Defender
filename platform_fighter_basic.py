"""A small PyGame platform-fighter prototype (launcher / compatibility shim).

Controls:
    A / D        Move left / right
    W            Jump (hold for higher jumps)
    S            Fast-fall; hold with attack in the air for plunges/slams
    Space        Attack                 (also J)
    Left Shift   Special attack         (also K; hold to charge some moves)
    Left Ctrl    Dash                   (also L)
    Tab          Switch weapon          (also Q)
    M            Fast travel (needs the Wayfinder's Compass)
    E            Use a door, chest or crafting station (also closes menus)
    Esc          Pause menu (save, load, main menu) / close menus
    F1           Toggle hitbox debug overlay
    F11          Toggle fullscreen

All keys can be rebound (Controls menu, or edit keybinds.ini).

Install PyGame with ``python -m pip install pygame`` before running this file.

The implementation lives in the :mod:`platform_fighter` package. This module
keeps the original entry point (``python platform_fighter_basic.py``) working
and re-exports the main public names.
"""

from __future__ import annotations

from platform_fighter.attack_data import AttackDefinition
from platform_fighter.attacks import Attack, Hit
from platform_fighter.app import App
from platform_fighter.camera import Camera
from platform_fighter.combat import CombatController
from platform_fighter.crafting import CraftingCatalog, craft, load_crafting
from platform_fighter.objects import Chest, CraftingStation, Interactable
from platform_fighter.saves import SaveError, SaveManager
from platform_fighter.tilemap import SpatialIndex, TileMap
from platform_fighter.config import *  # noqa: F401,F403 - re-export constants
from platform_fighter.enemies import Enemy
from platform_fighter.enemy_config import EnemyRegistry, EnemySpec, load_enemy_registry
from platform_fighter.entities import Entity, Tile
from platform_fighter.game import Game, main
from platform_fighter.equipment import Equipment
from platform_fighter.inventory import Inventory
from platform_fighter.keybinds import Keybinds, load_keybinds
from platform_fighter.items import ItemCatalog, WeaponSpec, load_items
from platform_fighter.movement import MovementController
from platform_fighter.player_config import PlayerConfig, load_content
from platform_fighter.pools import Pools
from platform_fighter.stats import Modifier, Stats
from platform_fighter.levels import load_world, parse_level, parse_world
from platform_fighter.player import Player, PlayerInput
from platform_fighter.room import Door, Room
from platform_fighter.timing import chance_this_frame, clamp_frame_time
from platform_fighter.world import World

if __name__ == "__main__":
    main()
