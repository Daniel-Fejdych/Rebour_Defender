"""Global configuration: screen, physics, colours and game states."""
from __future__ import annotations
from pathlib import Path
# ---------------------------------------------------------------------------
# World and display
# ---------------------------------------------------------------------------
TILE_SIZE = 32
GRAVITY = 1_000
# Full HD window. The window can be resized or made fullscreen (F11); the
# picture is scaled to fit, so the layout below always stays aligned.
SCREEN_WIDTH = 1920
SCREEN_HEIGHT = 1080
# The UI (HUD, menus, text) was laid out for 800x600. Every UI measurement
# goes through ui(), which scales it to the real screen height.
UI_SCALE = SCREEN_HEIGHT / 600
def ui(pixels: float) -> int:
    """Scale a UI measurement designed at 800x600 to the real screen."""
    return round(pixels * UI_SCALE)
# The world is drawn zoomed: 32 px tiles appear 56 px on screen, so a full
# 25x16-tile room fills the view below the HUD. 32 * 1.75 is a whole number,
# so tile edges stay crisp (no rounding seams between tiles).
WORLD_ZOOM = 1.75
FPS = 60
# Longest simulated step, in seconds. A window drag or a debugger pause can
# make ``Clock.tick`` report a huge delta; integrating that in one step lets
# characters tunnel straight through the floor, so larger deltas are clamped.
MAX_FRAME_TIME = 1 / 20
# Pause between the player's death and respawning at the room entrance.
RESPAWN_DELAY = 2.0
# Seconds of invulnerability granted when entering a room, so guards standing
# next to the destination door cannot hit the player on the very first frame.
ROOM_ENTRY_GRACE = 1.0
# How long pickup / room messages stay on screen.
MESSAGE_DURATION = 3.0
# Height of the HUD strip drawn above the room.
HUD_HEIGHT = ui(80)
# Resources listed first in the HUD / inventory (others follow alphabetically).
HUD_RESOURCE_ORDER = ("scrap", "iron", "crystal", "essence")
# Rooms bigger than the screen scroll with the camera. This is only a
# sanity limit against typos (e.g. a runaway row); memory and speed don't
# depend on room size (collision uses a tile grid, drawing uses chunks).
ROOM_MAX_COLS = 1000
ROOM_MAX_ROWS = 1000
# Size of every character's square body, in pixels.
ENTITY_SIZE = 28
# Knockback (x away from the attacker, y) and hitstun used by attacks that
# don't specify their own (e.g. enemy attacks in enemies.json).
DEFAULT_KNOCKBACK = (160.0, -140.0)
DEFAULT_HITSTUN = 0.15
# ---------------------------------------------------------------------------
# Colours
# ---------------------------------------------------------------------------
WHITE = (255, 255, 255)
GRAY = (100, 100, 100)
GREEN = (0, 200, 0)
RED = (200, 0, 0)
LIGHT_RED = (255, 100, 100)
BLUE = (0, 0, 200)
LIGHT_BLUE = (100, 100, 255)
BACKGROUND = (30, 30, 30)
HUD_BACKGROUND = (18, 18, 24)
DOOR_COLOR = (140, 90, 40)
DOOR_FRAME = (90, 55, 25)
DOOR_HIGHLIGHT = (255, 210, 120)
GOLD = (240, 200, 60)
HEALTH_BAR_BACK = (70, 20, 20)
# ---------------------------------------------------------------------------
# Game states
# ---------------------------------------------------------------------------
# Simple string constants for the game's finite-state machine. Using plain
# strings keeps the prototype readable while still letting us switch on state
# in ``update`` and ``draw``.
STATE_PLAYING = "playing"
STATE_LOST = "lost"  # showing the death banner before respawning
STATE_CRAFTING = "crafting"  # the crafting menu is open (game paused)
STATE_PAUSED = "paused"  # the pause menu is open
STATE_WON = "won"  # the victory screen is showing (the game continues after)
# ---------------------------------------------------------------------------
# Teams
# ---------------------------------------------------------------------------
# Attacks never damage characters on the same team as their owner.
TEAM_PLAYER = "player"
TEAM_ENEMY = "enemy"
# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------
# Resolved relative to the project, not the current working directory, so
# the game can be launched from anywhere.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LEVELS_PATH = PROJECT_ROOT / "levels.txt"
DEFAULT_ENEMIES_PATH = PROJECT_ROOT / "enemies.json"
DEFAULT_ITEMS_PATH = PROJECT_ROOT / "items.json"
DEFAULT_PLAYER_PATH = PROJECT_ROOT / "player.json"
DEFAULT_CRAFTING_PATH = PROJECT_ROOT / "crafting.json"
# Save files (one JSON file per slot). Not part of the game's content.
DEFAULT_SAVE_DIR = PROJECT_ROOT / "saves"
# Key bindings (plain text, shared by all saves, editable by hand).
DEFAULT_KEYBINDS_PATH = PROJECT_ROOT / "keybinds.ini"
SAVE_SLOTS = 3
# ---------------------------------------------------------------------------
# Rewards
# ---------------------------------------------------------------------------
# Resources granted the first time a room is cleared of enemies, by room tier,
# unless the room declares its own ``reward`` line in the levels file. Tiers
# above the table use ``scrap = 5 * tier``.
DEFAULT_CLEAR_REWARDS: dict[int, dict[str, int]] = {
    1: {"scrap": 5},
    2: {"scrap": 8, "iron": 1},
    3: {"scrap": 12, "iron": 2, "crystal": 1},
    4: {"scrap": 16, "iron": 3, "crystal": 2, "essence": 2},
    5: {"scrap": 20, "crystal": 6, "essence": 5},
}
