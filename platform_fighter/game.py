"""The :class:`Game`: room-to-room travel, rewards, respawning and the main loop."""

from __future__ import annotations

import random
from dataclasses import dataclass, field

import pygame

from .config import (
    BACKGROUND,
    DEFAULT_ENEMIES_PATH,
    DEFAULT_LEVELS_PATH,
    DOOR_HIGHLIGHT,
    FPS,
    GOLD,
    GREEN,
    HEALTH_BAR_BACK,
    HUD_BACKGROUND,
    HUD_HEIGHT,
    HUD_RESOURCE_ORDER,
    WORLD_ZOOM,
    ui,
    MESSAGE_DURATION,
    RED,
    RESPAWN_DELAY,
    ROOM_ENTRY_GRACE,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    STATE_CRAFTING,
    STATE_LOST,
    STATE_PAUSED,
    STATE_PLAYING,
    STATE_WON,
    TILE_SIZE,
    WHITE,
)
from .enemies import Enemy
from .enemy_config import EnemyRegistry, load_enemy_registry
from .entities import Entity
from .loot import format_resources, roll_drops
from .player import Player, PlayerInput, PlayerState
from .camera import Camera
from .display import create_window
from .crafting import CraftingCatalog, default_crafting

# The unlock granted by the Wayfinder's Compass (see crafting.json).
FAST_TRAVEL = "fast_travel"
from .crafting_ui import CLOSE, CRAFTED, CraftingMenu
from .levels import LevelError
from .objects import Chest, Interactable, validate_objects
from .controls_ui import ControlsMenu, menu_hint
from .keybinds import Keybinds, default_keymap
from .saves import SaveError, SaveManager, apply as apply_save, capture as capture_save, format_play_time
from .ui import BACK, Menu, MenuItem, MenuStack, confirm_menu, slot_menu
from .render import TextCache, TileLayer
from .tilemap import SpatialIndex
from .room import Door, Room
from .timing import clamp_frame_time
from .world import World


@dataclass(frozen=True)
class RoomEntry:
    """The state of the game at the moment the player entered a room. Dying
    puts everything back exactly like this."""

    room_id: int
    door: str | None
    player: PlayerState
    cleared: frozenset[int] = field(default_factory=frozenset)
    visited: frozenset[int] = field(default_factory=frozenset)
    opened: frozenset[tuple[int, str]] = field(default_factory=frozenset)


class Game:
    """Owns the window, the player, the world and the current room.

    Progression works through doors: stand in a doorway and press E to move
    to the linked room. Clearing every enemy in a room grants its reward once,
    fully heals the player and keeps the room empty for good; leaving an
    uncleared room resets it. Entering a cleared room also fully heals.

    Dying puts the game back to exactly how it was when the player entered
    the current room (same health, resources, inventory and progress).
    """

    def __init__(
        self,
        world: World | None = None,
        registry: EnemyRegistry | None = None,
        start_room: int | None = None,
        rng: random.Random | None = None,
        player: Player | None = None,
        crafting: CraftingCatalog | None = None,
        screen: pygame.Surface | None = None,
        slot: int | None = None,
        saves: SaveManager | None = None,
        keybinds: Keybinds | None = None,
    ) -> None:
        self.registry = registry if registry is not None else load_enemy_registry(DEFAULT_ENEMIES_PATH)
        self.world = world if world is not None else World.load(DEFAULT_LEVELS_PATH, self.registry.symbols)
        self.crafting = crafting if crafting is not None else default_crafting()
        problems = validate_objects(self.world.rooms, self.crafting)
        if problems:
            raise LevelError("\n".join(problems))
        self.rng = rng if rng is not None else random.Random()
        self.menu: CraftingMenu | None = None

        pygame.init()
        if screen is None:
            screen = create_window()
        self.screen = screen
        # Save slot this game belongs to (None = not saved, e.g. in tests).
        self.slot = slot
        self.saves = saves if saves is not None else SaveManager()
        # Key bindings (shared with the app; not tied to a file in tests).
        self.keybinds = keybinds if keybinds is not None else Keybinds(default_keymap())
        self.won = False
        # The pause menu (and its sub-menus), and requests for the app that
        # owns this game: "main_menu", "quit" or "load:<slot>".
        self.pause_menus = MenuStack()
        self.request: str | None = None
        self.clock = pygame.time.Clock()
        self.font = pygame.font.Font(None, ui(28))
        self.small_font = pygame.font.Font(None, ui(22))
        self.large_font = pygame.font.Font(None, ui(60))
        self.text_cache = TextCache()
        # Translucent swing overlays by (size, colour): hitbox sizes repeat.
        self._swing_cache: dict[tuple, pygame.Surface] = {}
        self._shade: pygame.Surface | None = None
        self._zoom_cache: dict[tuple, pygame.Surface] = {}
        # While a menu is open the world is frozen: the dimmed world + HUD is
        # drawn once into this backdrop and reused until something changes.
        self._backdrop: pygame.Surface | None = None
        # The room is drawn below the HUD; big rooms scroll with the player.
        self.camera = Camera(pygame.Rect(0, HUD_HEIGHT, SCREEN_WIDTH, SCREEN_HEIGHT - HUD_HEIGHT), WORLD_ZOOM)

        self.running = True
        self.state = STATE_PLAYING
        # Hitbox outlines (F1) help while tuning attacks; on by default.
        self.show_hitboxes = True
        # Monotonic game clock (seconds of gameplay) used for cooldowns.
        self.elapsed_time = 0.0
        self.respawn_timer = 0.0
        # (text, seconds left) shown in the bottom-left corner.
        self.messages: list[list] = []

        # The player can be injected (tests, save games); otherwise it's built
        # from player.json + items.json.
        self.player = player if player is not None else Player(0, 0)
        self.room: Room
        self.current_room_id = start_room if start_room is not None else self.world.start_room
        # Door the player came through (None = the P start); used on respawn.
        self.entry_door: str | None = None
        self.enter_room(self.current_room_id, None)

    # ------------------------------------------------------------------
    # Convenience accessors (kept for readability in tests and drawing)
    # ------------------------------------------------------------------
    @property
    def tiles(self) -> pygame.sprite.Group:
        return self.room.tiles

    @property
    def enemies(self) -> pygame.sprite.Group:
        return self.room.enemies

    @property
    def inventory(self):
        return self.player.inventory

    # ------------------------------------------------------------------
    # Rooms and doors
    # ------------------------------------------------------------------
    def enter_room(self, room_id: int, door: str | None) -> None:
        """Go to ``room_id`` (arriving at ``door``, or the start), heal if the
        room is already cleared, and remember this moment for respawning."""
        self._load_room(room_id, door)
        if not self.world.is_cleared(room_id) and not self.room.had_enemies:
            # Nothing to fight here: it counts as cleared, without a reward.
            self.world.mark_cleared(room_id)
        if self.world.is_cleared(room_id):
            self.player.full_heal()
        self.entry = RoomEntry(
            room_id=room_id,
            door=door,
            player=self.player.snapshot(),
            cleared=frozenset(self.world.cleared),
            visited=frozenset(self.world.visited),
            opened=frozenset(self.world.opened),
        )

    def _load_room(self, room_id: int, door: str | None) -> None:
        spec = self.world.room(room_id)
        cleared = self.world.is_cleared(room_id)
        self.room = Room(spec, self.registry, spawn_enemies=not cleared, rng=self.rng.random)
        self.tile_layer = TileLayer(self.room.tiles)
        for obj in self.room.objects.values():
            obj.refresh(self)
        self.current_room_id = room_id
        self.entry_door = door
        self.world.mark_visited(room_id)
        # Note: ``elapsed_time`` is deliberately *not* reset here. Attack
        # cooldowns are timestamps on this clock and the player keeps them
        # between rooms, so the clock must never go backwards.

        self.player.teleport(*self.room.spawn_point(self.player.rect.size, door))
        self.player.invuln_timer = max(self.player.invuln_timer, ROOM_ENTRY_GRACE)

    def use_door(self, door: Door) -> None:
        link = door.link
        target = self.world.room(link.room)
        self.enter_room(link.room, link.door)
        self.add_message(f"Entered {target.name} (tier {target.tier})", WHITE)

    def key_label(self, action: str) -> str:
        """The key currently bound to ``action``, for on-screen hints."""
        return self.keybinds.label(action)

    def door_under_player(self) -> Door | None:
        return self.room.door_at(self.player.rect)

    def interaction_target(self) -> Door | Interactable | None:
        """The door or object the player is standing on (E uses it)."""
        return self.room.interactable_at(self.player.rect)

    # ------------------------------------------------------------------
    # Crafting
    # ------------------------------------------------------------------
    def open_crafting(self, station_id: str) -> None:
        self.menu = CraftingMenu(self.crafting, station_id)
        k = self.key_label
        self.menu.hint = f"{k('up')}/{k('down')} select   {k('attack')} craft   {k('interact')}/Esc close"
        self.state = STATE_CRAFTING
        self.player.input.clear()

    def close_crafting(self) -> None:
        self.menu = None
        self.state = STATE_PLAYING
        self.player.input.clear()

    def _update_crafting(self, controls: PlayerInput, dt: float) -> None:
        self.player.input.update(controls, dt)
        result = self.menu.handle(self.player.input, self.player)
        if result is None:
            return
        self.refresh_backdrop()  # inventory / messages behind the menu changed
        outcome, recipe = result
        if outcome == CLOSE:
            self.close_crafting()
        elif outcome == CRAFTED:
            self.add_message(f"Crafted {recipe.name}!", GREEN)
            if self.check_victory():
                self.menu = None
        else:
            from .crafting import LOCKED, OWNED, recipe_status

            status = recipe_status(recipe, self.player)
            if status == OWNED:
                reason = "You already have it."
            elif status == LOCKED:
                reason = f"Requires {recipe.requires_text}."
            else:
                reason = "Not enough resources."
            self.add_message(f"Can't craft {recipe.name}: {reason}", RED)

    # ------------------------------------------------------------------
    # Messages
    # ------------------------------------------------------------------
    def add_message(self, text: str, color: tuple[int, int, int] = WHITE) -> None:
        self.messages.append([text, MESSAGE_DURATION, color])
        del self.messages[:-5]  # keep the last few

    def _tick_messages(self, dt: float) -> None:
        for message in self.messages:
            message[1] -= dt
        self.messages = [m for m in self.messages if m[1] > 0]

    # ------------------------------------------------------------------
    # Simulation
    # ------------------------------------------------------------------
    def update(self, dt: float, controls: PlayerInput | None = None) -> None:
        """Advance gameplay by one frame. ``controls`` defaults to the keyboard."""
        if self.state not in (STATE_PAUSED, STATE_WON):
            self._tick_messages(dt)  # messages wait while the game is paused

        if self.state == STATE_LOST:
            self.respawn_timer -= dt
            if self.respawn_timer <= 0:
                self.respawn()
            return

        if controls is None:
            controls = PlayerInput.from_keyboard()

        if self.state == STATE_CRAFTING:
            self._update_crafting(controls, dt)
            return
        if self.state == STATE_PAUSED:
            self._update_pause(controls, dt)
            return
        if self.state == STATE_WON:
            self.player.input.update(controls, dt)
            if self.player.input.pressed("attack") or self.player.input.pressed("cancel"):
                self.state = STATE_PLAYING
                self.player.input.clear()
            return

        self.elapsed_time += dt
        tiles = self.room.tile_map
        # Spatial index of every character, rebuilt each frame, so collision
        # and hit checks only look at nearby characters.
        entities = SpatialIndex([self.player, *self.room.enemies.sprites()])
        self.player.update(tiles, dt, entities, self.elapsed_time, controls)
        if self.player.input.pressed("cancel"):
            self.open_pause()
            return
        if self.player.input.pressed("travel"):
            can_travel, reason = self.can_fast_travel()
            if can_travel:
                self.open_pause()
                self.pause_menus.replace_root(self._travel_menu())
            else:
                self.add_message(f"Can't fast travel: {reason}.", RED)

        # Doors and objects trigger on the key *press*, so arriving in a
        # doorway while still holding E doesn't bounce the player straight back.
        if self.player.input.pressed("interact"):
            target = self.interaction_target()
            if isinstance(target, Door):
                self.use_door(target)
                return
            if target is not None:
                target.interact(self)
                self.check_victory()
                if self.state != STATE_PLAYING:
                    return

        enemy: Enemy
        for enemy in tuple(self.room.enemies):
            enemy.update(tiles, self.player, dt, entities, self.elapsed_time)
        self.room.spawn_summons(avoid=self.player.rect)

        # Death is checked first: a player killed on the same frame as the
        # last enemy must not be rescued by the room-clear heal.
        if self.player.health <= 0:
            self.state = STATE_LOST
            self.respawn_timer = RESPAWN_DELAY
            return

        self._collect_defeated()

    def _collect_defeated(self) -> None:
        """Remove dead enemies, pay out their drops, and handle room clears."""
        for enemy in tuple(self.room.enemies):
            if enemy.health > 0 or not enemy.alive():
                continue
            self.room.enemies.remove(enemy)
            # A summoner's minions vanish with it (and drop nothing).
            for minion in enemy.minions:
                minion.health = 0
                self.room.enemies.remove(minion)
            if enemy.summoned:
                continue
            loot = roll_drops(enemy.spec.drops, self.rng.random)
            if loot:
                self.inventory.add_all(loot)
                self.add_message(f"{enemy.spec.name}: {format_resources(loot)}", GOLD)

        if self.room.had_enemies and not self.room.enemies and not self.world.is_cleared(self.current_room_id):
            reward = self.world.mark_cleared(self.current_room_id)
            self.inventory.add_all(reward)
            self.player.full_heal()
            suffix = f": {format_resources(reward)}" if reward else ""
            self.add_message(f"Room cleared{suffix}. Fully healed!", GREEN)
            self.check_victory()

    # ------------------------------------------------------------------
    # Fast travel
    # ------------------------------------------------------------------
    def can_fast_travel(self) -> tuple[bool, str]:
        """Fast travel needs the Wayfinder's Compass, a cleared current room
        and at least one cleared room reachable through cleared rooms."""
        if not self.player.equipment.has_unlock(FAST_TRAVEL):
            return False, "needs the Wayfinder's Compass"
        if not self.world.is_cleared(self.current_room_id):
            return False, "clear this room first"
        if not self.world.travel_destinations(self.current_room_id):
            return False, "no cleared route to another room"
        return True, ""

    def _travel_menu(self) -> Menu:
        destinations = self.world.travel_destinations(self.current_room_id)
        rooms = sorted((self.world.room(r) for r in destinations), key=lambda room: (room.tier, room.name))
        items = [MenuItem(f"{room.name} (tier {room.tier})", f"travel:{room.id}") for room in rooms]
        return Menu("Fast travel", items + [MenuItem("Back", BACK)],
                    subtitle="Cleared rooms you can reach through cleared rooms")

    def fast_travel(self, room_id: int) -> bool:
        """Jump to a cleared room along a cleared route, arriving through the
        door that route enters by. Returns False if it isn't allowed."""
        can_travel, _ = self.can_fast_travel()
        destinations = self.world.travel_destinations(self.current_room_id)
        if not can_travel or room_id not in destinations:
            return False
        self.enter_room(room_id, destinations[room_id])
        self.add_message(f"Travelled to {self.world.room(room_id).name}.", WHITE)
        return True

    # ------------------------------------------------------------------
    # Victory
    # ------------------------------------------------------------------
    def craftable_weapons(self) -> set[str]:
        """Every weapon some recipe can make."""
        return {g["id"] for r in self.crafting.recipes.values() for g in r.gives if g["type"] == "weapon"}

    def chest_keys(self) -> set[tuple[int, str]]:
        return {(room.id, letter) for room in self.world.rooms.values()
                for letter, decl in room.objects.items() if decl.kind == Chest.kind}

    def progress(self) -> dict[str, tuple[int, int]]:
        """(done, total) for each victory condition."""
        weapons = self.craftable_weapons()
        chests = self.chest_keys()
        return {
            "rooms": (len(self.world.cleared & set(self.world.rooms)), len(self.world.rooms)),
            "chests": (len(self.world.opened & chests), len(chests)),
            "weapons": (len(weapons & set(self.player.equipment.weapons)), len(weapons)),
        }

    def progress_text(self) -> str:
        p = self.progress()
        return "   ".join(f"{name.title()} {done}/{total}" for name, (done, total) in p.items())

    def check_victory(self) -> bool:
        """Win once every room is cleared, every chest opened and every
        craftable weapon crafted. Returns True the moment the game is won."""
        if self.won:
            return False
        if all(done >= total for done, total in self.progress().values()):
            self.won = True
            self.state = STATE_WON
            self.menu = None
            self.player.input.clear()
            return True
        return False

    # ------------------------------------------------------------------
    # Pause menu
    # ------------------------------------------------------------------
    def _pause_root(self) -> Menu:
        can_save = self.slot is not None
        can_travel, reason = self.can_fast_travel()
        travel_label = "Fast travel" if can_travel else f"Fast travel ({reason})"
        return Menu("Paused", [
            MenuItem("Resume", "resume"),
            MenuItem(f"Save game (slot {self.slot})" if can_save else "Save game (no slot)", "save", can_save),
            MenuItem("Load game", "load_menu"),
            MenuItem(travel_label, "travel_menu", can_travel),
            MenuItem("Controls", "controls"),
            MenuItem("Main menu", "main_menu"),
            MenuItem("Quit", "quit"),
        ], subtitle=self.progress_text())

    def open_pause(self) -> None:
        self.pause_menus.replace_root(self._pause_root())
        self.state = STATE_PAUSED
        self.player.input.clear()

    def close_pause(self) -> None:
        self.pause_menus = MenuStack()
        self.state = STATE_PLAYING
        self.player.input.clear()

    def _update_pause(self, controls: PlayerInput, dt: float) -> None:
        self.player.input.update(controls, dt)
        menu = self.pause_menus.top
        action = menu.handle(self.player.input) if menu else BACK
        if action is None:
            return
        self.refresh_backdrop()
        if action == BACK:
            self.pause_menus.pop()
            if not len(self.pause_menus):
                self.close_pause()
        elif action == "resume":
            self.close_pause()
        elif action == "save":
            try:
                self.save()
                self.add_message(f"Saved to slot {self.slot}.", GREEN)
            except (OSError, SaveError) as exc:
                self.add_message(f"Saving failed: {exc}", RED)
            self.close_pause()
        elif action == "load_menu":
            self.pause_menus.push(slot_menu("Load game", self.saves.slots(), "load", allow_empty=False))
        elif action == "travel_menu":
            self.pause_menus.push(self._travel_menu())
        elif action.startswith("travel:"):
            self.close_pause()
            self.fast_travel(int(action.split(":", 1)[1]))
        elif action == "controls":
            self.pause_menus.push(ControlsMenu(self.keybinds))
        elif action.startswith("load:"):
            self.pause_menus.push(confirm_menu("Load? Unsaved progress is lost.", "confirm_" + action))
        elif action.startswith("confirm_load:"):
            self.request = action.removeprefix("confirm_")
        elif action in ("main_menu", "quit"):
            self.request = action

    # ------------------------------------------------------------------
    # Saving
    # ------------------------------------------------------------------
    def save(self, slot: int | None = None) -> None:
        """Write the current progress to ``slot`` (default: this game's)."""
        slot = slot if slot is not None else self.slot
        if slot is None:
            raise SaveError("This game has no save slot.")
        if self.state == STATE_LOST:
            # Dying resets to the room entry anyway: save that state.
            self.respawn()
        self.saves.write(slot, capture_save(self))
        self.slot = slot

    def autosave(self) -> bool:
        """Save to this game's slot if it has one (used when exiting)."""
        if self.slot is None:
            return False
        try:
            self.save()
        except (OSError, SaveError):
            return False
        return True

    def load_save(self, data) -> None:
        """Replace the current progress with saved ``data``."""
        self.menu = None
        self.pause_menus = MenuStack()
        self.state = STATE_PLAYING
        self.messages.clear()
        apply_save(self, data)
        # A save that already meets every condition (e.g. made before the
        # victory check existed) still gets its victory screen.
        self.check_victory()

    def respawn(self) -> None:
        """Put everything back the way it was when the player entered this
        room: health, resources, inventory, equipment and room progress."""
        entry = self.entry
        self.world.cleared = set(entry.cleared)
        self.world.visited = set(entry.visited)
        self.world.opened = set(entry.opened)
        self.player.restore(entry.player)
        self.messages.clear()
        self._load_room(entry.room_id, entry.door)
        self.state = STATE_PLAYING

    # ------------------------------------------------------------------
    # Input
    # ------------------------------------------------------------------
    def handle_event(self, event: pygame.event.Event) -> None:
        """React to a single window/keyboard event."""
        top = self.pause_menus.top
        if self.state == STATE_PAUSED and isinstance(top, ControlsMenu) and top.handle_event(event):
            self.refresh_backdrop()  # key hints in the HUD changed
            return
        if event.type == pygame.QUIT:
            self.running = False
        elif event.type == pygame.KEYDOWN and event.key == pygame.K_F1:
            self.show_hitboxes = not self.show_hitboxes

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------
    @property
    def room_offset(self) -> tuple[int, int]:
        """Screen position of the room's top-left corner."""
        self.camera.follow(self.player.rect, self.room.width, self.room.height)
        return self.camera.offset

    def draw(self) -> None:
        """Render the visible part of the room, then the HUD and banners.

        Only what the camera can see is drawn: tiles come from cached chunk
        surfaces, and off-screen doors, characters and hitboxes are skipped,
        so the cost depends on the screen size rather than the room size.
        While a menu is open (the world is frozen), the dimmed world is
        drawn once and reused, so menus cost almost nothing.
        """
        menu_open = self.menu is not None or self.state in (STATE_PAUSED, STATE_WON)
        if not menu_open:
            self._backdrop = None
            self._draw_world_and_hud()
        else:
            if self._backdrop is None or self._backdrop.get_size() != self.screen.get_size():
                self._draw_world_and_hud()
                self.screen.blit(self.shade, (0, 0))
                self._backdrop = self.screen.copy()
            else:
                self.screen.blit(self._backdrop, (0, 0))

        if self.menu is not None:
            self.menu.draw(self.screen, self.player, self.text, (self.font, self.small_font), shade=False)
        if self.state == STATE_PAUSED and self.pause_menus.top is not None:
            self.pause_menus.top.hint = menu_hint(self.keybinds)
            self.pause_menus.top.draw(self.screen, self.text, (self.large_font, self.font, self.small_font))
            if self.pause_menus.top.title == "Paused":
                self._draw_inventory_panel()
        if self.state == STATE_WON:
            self._draw_victory()

        pygame.display.flip()

    def refresh_backdrop(self) -> None:
        """Something shown behind a menu changed (inventory, keys...)."""
        self._backdrop = None

    def _draw_world_and_hud(self) -> None:
        self.screen.fill(BACKGROUND)
        camera = self.camera
        camera.follow(self.player.rect, self.room.width, self.room.height)
        at = camera.to_screen
        visible = camera.visible_area.inflate(64, 64)
        outline = camera.scale(2)

        self.screen.set_clip(camera.view)
        self.tile_layer.draw(self.screen, camera)

        target = self.interaction_target()
        for door in self.room.doors.values():
            if visible.colliderect(door.rect):
                self._blit_zoomed(door, at(door.rect))
                self._draw_door_marker(door, at(door.rect), door is target)
        for obj in self.room.objects.values():
            if visible.colliderect(obj.rect):
                self._blit_zoomed(obj, at(obj.rect))
                if obj is target and obj.prompt(self):
                    pygame.draw.rect(self.screen, DOOR_HIGHLIGHT, at(obj.rect), width=outline)

        self._draw_player_swings(at, visible)
        characters: list[Entity] = [self.player, *self.room.enemies.sprites()]
        for entity in characters:
            if visible.colliderect(entity.rect):
                # Characters are flat-coloured boxes: drawing the zoomed
                # rectangle is cheaper (and sharper) than scaling the sprite.
                pygame.draw.rect(self.screen, entity._shown_color, at(entity.rect))
                if isinstance(entity, Enemy) and not entity.spec.boss and entity.health < entity.max_health:
                    self._draw_bar(at(entity.rect), entity)
            if self.show_hitboxes:
                for attack in entity.attacks:
                    rect = attack.get_rect()
                    if visible.colliderect(rect):
                        pygame.draw.rect(self.screen, WHITE, at(rect), width=outline)
        self.screen.set_clip(None)

        self._draw_hud(target)
        self._draw_boss_bar()
        self._draw_messages()

        if self.state == STATE_LOST:
            self._draw_centered_banner("YOU DIED", WHITE)

    def text(self, font: pygame.font.Font, text: str, color: tuple[int, int, int]) -> pygame.Surface:
        """Rendered text, cached (the HUD redraws the same strings every frame)."""
        return self.text_cache.render(font, text, color)

    def fit_text(self, font: pygame.font.Font, text: str, color: tuple[int, int, int], width: int) -> pygame.Surface:
        """Rendered text, shortened with '...' so it is at most ``width`` wide."""
        surface = self.text(font, text, color)
        if surface.get_width() <= width:
            return surface
        while text and self.text(font, text + "...", color).get_width() > width:
            text = text[:-1]
        return self.text(font, text.rstrip() + "...", color)

    def _blit_zoomed(self, sprite, rect: pygame.Rect) -> None:
        """Draw a small world sprite (door, chest, station) at its zoomed
        size. Zoomed copies are cached until the sprite redraws itself."""
        image = sprite.image
        if image.get_size() != rect.size:
            key = (id(sprite), getattr(sprite, "image_version", 0), rect.size)
            zoomed = self._zoom_cache.get(key)
            if zoomed is None:
                if len(self._zoom_cache) > 256:
                    self._zoom_cache.clear()
                zoomed = self._zoom_cache[key] = pygame.transform.scale(image, rect.size)
            image = zoomed
        self.screen.blit(image, rect)

    def _draw_door_marker(self, door: Door, rect: pygame.Rect, active: bool) -> None:
        """Pips above each door show the destination tier (gold = harder and
        richer than this room, green tick = already cleared)."""
        target = self.world.room(door.link.room)
        better = target.tier > self.room.spec.tier
        color = GOLD if better else WHITE
        z = self.camera.scale  # sizes below are in world pixels
        for i in range(target.tier):
            pip = pygame.Rect(0, 0, z(4), z(4))
            pip.center = (rect.centerx + z(-(target.tier - 1) * 3 + i * 6), rect.top - z(6))
            pygame.draw.rect(self.screen, color, pip)
        if self.world.is_cleared(target.id):
            pygame.draw.rect(self.screen, GREEN, pygame.Rect(rect.right - z(6), rect.top + z(2), z(4), z(4)))
        if active:
            pygame.draw.rect(self.screen, DOOR_HIGHLIGHT, rect, width=z(2))

    def _draw_bar(self, rect: pygame.Rect, entity: Entity) -> None:
        """Small health bar just above an entity's on-screen ``rect``."""
        z = self.camera.scale
        bar = pygame.Rect(rect.left, rect.top - z(7), rect.width, z(4))
        pygame.draw.rect(self.screen, HEALTH_BAR_BACK, bar)
        filled = bar.copy()
        filled.width = round(bar.width * entity.health / entity.max_health)
        pygame.draw.rect(self.screen, RED, filled)

    def _draw_player_swings(self, at, visible: pygame.Rect) -> None:
        """Weapon hitboxes are drawn as translucent shapes in the weapon's
        colour, so swings are visible without the F1 debug overlay."""
        if not self.player.attacks:
            return
        weapon = self.player.weapon
        color = weapon.color if weapon else WHITE
        for attack in self.player.attacks:
            rect = attack.get_rect()
            if not visible.colliderect(rect):
                continue
            screen_rect = at(rect)
            key = (screen_rect.size, color)
            swing = self._swing_cache.get(key)
            if swing is None:
                swing = pygame.Surface(screen_rect.size, pygame.SRCALPHA)
                swing.fill((*color, 110))
                self._swing_cache[key] = swing
            self.screen.blit(swing, screen_rect)

    def _draw_meter(self, x: int, y: int, width: int, height: int, fraction: float,
                    color: tuple[int, int, int], label: str | None = None) -> None:
        pygame.draw.rect(self.screen, (40, 40, 48), pygame.Rect(x, y, width, height))
        filled = pygame.Rect(x, y, round(width * max(0.0, min(1.0, fraction))), height)
        pygame.draw.rect(self.screen, color, filled)
        if label:
            text = self.text(self.small_font, label, WHITE)
            self.screen.blit(text, (x + width + ui(8), y + (height - text.get_height()) // 2))

    def _draw_hud(self, target: Door | Interactable | None) -> None:
        """Three columns: health/pools | room, gear, inventory | use-prompt.

        The prompt ("[E] Enter ...") has the right end of the first row to
        itself; the room name is shortened if it would reach it, and the
        gear and inventory rows below use the full width, so nothing can
        overlap.
        """
        pygame.draw.rect(self.screen, HUD_BACKGROUND, pygame.Rect(0, 0, SCREEN_WIDTH, HUD_HEIGHT))
        player = self.player
        margin = ui(12)
        right = SCREEN_WIDTH - margin

        # Left: health and resource pools.
        self._draw_meter(margin, ui(8), ui(180), ui(14), player.health / player.max_health, RED,
                         f"{player.health}/{player.max_health}")
        y = ui(30)
        for pool in player.pools:
            # 16-unit rows: the labels must not overlap each other.
            self._draw_meter(margin, y, ui(180), ui(7), pool.fraction, pool.spec.color,
                             f"{pool.name} {int(pool.current)}")
            y += ui(16)

        # Right of row 1: what E does here.
        x = ui(310)
        row_1_right = right
        hint = None
        if isinstance(target, Door):
            room = self.world.room(target.link.room)
            hint = f"[{self.key_label('interact')}] Enter {room.name} (tier {room.tier})"
        elif target is not None:
            hint = target.prompt(self)
        if hint:
            surface = self.fit_text(self.font, hint, DOOR_HIGHLIGHT, (right - x) // 2)
            rect = surface.get_rect(topright=(right, ui(6)))
            self.screen.blit(surface, rect)
            row_1_right = rect.left - ui(20)

        # Middle: room (row 1), weapon and accessories (row 2), inventory (row 3).
        spec = self.room.spec
        status = "cleared" if self.world.is_cleared(spec.id) else f"{len(self.room.enemies)} enemies"
        room_text = self.fit_text(self.font, f"{spec.name}  (tier {spec.tier}, {status})", WHITE, row_1_right - x)
        self.screen.blit(room_text, (x, ui(6)))
        weapon = player.weapon
        gear = f"Weapon: {weapon.name if weapon else 'none'}  [{self.key_label('switch_weapon')}]"
        if player.equipment.accessories:
            gear += "     Accessories: " + ", ".join(a.name for a in player.equipment.accessory_specs)
        self.screen.blit(self.fit_text(self.small_font, gear, weapon.color if weapon else WHITE, right - x), (x, ui(33)))
        self._draw_inventory_line(x, ui(55), right)

    def _ordered_inventory(self) -> list[tuple[str, int]]:
        """Base resources first (HUD_RESOURCE_ORDER), then the rest A-Z."""
        items = self.inventory.as_dict()
        first = [(name, items[name]) for name in HUD_RESOURCE_ORDER if name in items]
        return first + [(name, count) for name, count in items.items() if name not in HUD_RESOURCE_ORDER]

    def _draw_inventory_line(self, x: int, y: int, right: int) -> None:
        """As many resources as fit on one HUD line, then '+N more'."""
        items = self._ordered_inventory()
        if not items:
            self.screen.blit(self.text(self.small_font, "Inventory empty", GOLD), (x, y))
            return
        more_width = self.text(self.small_font, f"+{len(items)} more (Esc)", GOLD).get_width()
        # (Esc is always bound to the pause menu, which lists everything.)
        for index, (name, count) in enumerate(items):
            surface = self.text(self.small_font, f"{name.replace('_', ' ')}: {count}", GOLD)
            remaining = len(items) - index
            limit = right if remaining == 1 else right - more_width - ui(12)
            if x + surface.get_width() > limit:
                self.screen.blit(self.text(self.small_font, f"+{remaining} more (Esc)", GOLD), (x, y))
                return
            self.screen.blit(surface, (x, y))
            x += surface.get_width() + ui(14)

    def _draw_inventory_panel(self) -> None:
        """The full inventory, in a column on the left of the pause menu
        (clear of the centred menu items, however many there are)."""
        items = self._ordered_inventory()
        if not items:
            return
        x, top, row = ui(30), ui(160), ui(22)
        rows_fit = max(1, (SCREEN_HEIGHT - ui(60) - top) // row)
        column_width = ui(170)
        self.screen.blit(self.text(self.small_font, "Inventory", GOLD), (x, top - ui(28)))
        for index, (name, count) in enumerate(items):
            col, line_no = divmod(index, rows_fit)
            line = self.text(self.small_font, f"{name.replace('_', ' ')}: {count}", WHITE)
            self.screen.blit(line, (x + col * column_width, top + line_no * row))

    def _draw_boss_bar(self) -> None:
        bosses = [e for e in self.room.enemies if e.spec.boss]
        if not bosses:
            return
        boss = bosses[0]
        bar = pygame.Rect(ui(100), SCREEN_HEIGHT - ui(22), SCREEN_WIDTH - ui(200), ui(12))
        pygame.draw.rect(self.screen, HEALTH_BAR_BACK, bar)
        filled = bar.copy()
        filled.width = round(bar.width * boss.health / boss.max_health)
        pygame.draw.rect(self.screen, RED, filled)
        name = self.text(self.small_font, boss.spec.name, WHITE)
        self.screen.blit(name, name.get_rect(midbottom=(SCREEN_WIDTH // 2, bar.top - ui(2))))

    def _draw_messages(self) -> None:
        y = SCREEN_HEIGHT - ui(40)
        for text, _time_left, color in reversed(self.messages):
            surface = self.text(self.small_font, text, color)
            self.screen.blit(surface, (ui(12), y))
            y -= ui(20)

    @property
    def shade(self) -> pygame.Surface:
        """A translucent full-screen backdrop for menus (built once)."""
        if self._shade is None:
            self._shade = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
            self._shade.fill((0, 0, 0, 195))
        return self._shade

    def _draw_victory(self) -> None:
        lines = [
            (self.large_font, "VICTORY!", GOLD),
            (self.font, "Every room cleared, every chest opened,", WHITE),
            (self.font, "every weapon crafted. You have won!", WHITE),
            (self.small_font, f"Play time {format_play_time(self.elapsed_time)}", WHITE),
            (self.small_font, f"Press {self.key_label('attack')} to keep playing", (150, 150, 160)),
        ]
        y = SCREEN_HEIGHT // 2 - ui(90)
        for font, line, color in lines:
            surface = self.text(font, line, color)
            self.screen.blit(surface, surface.get_rect(midtop=(SCREEN_WIDTH // 2, y)))
            y += surface.get_height() + ui(14)

    def banner_for_state(self) -> tuple[str, tuple[int, int, int]] | None:
        return ("YOU DIED", WHITE) if self.state == STATE_LOST else None

    def _draw_centered_banner(self, message: str, color: tuple[int, int, int]) -> None:
        text = self.text(self.large_font, message, color)
        self.screen.blit(text, text.get_rect(center=(SCREEN_WIDTH // 2, SCREEN_HEIGHT // 2)))

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------
    def run(self) -> None:
        """Run just this game (without the main menu) until the window is
        closed or the pause menu asks to leave; autosaves when leaving.
        The normal entry point is :class:`~platform_fighter.app.App`."""
        try:
            while self.running:
                # Clamp long frames so physics can't tunnel through tiles.
                dt = clamp_frame_time(self.clock.tick(FPS) / 1000.0)
                for event in pygame.event.get():
                    self.handle_event(event)
                if not self.running:
                    break
                self.update(dt)
                if self.request in ("main_menu", "quit"):
                    self.running = False
                    break
                self.draw()
            self.autosave()
        finally:
            # Always release SDL resources, including when an exception occurs.
            pygame.quit()


def main() -> None:
    """Start the application (main menu first)."""
    from .app import main as app_main

    app_main()
