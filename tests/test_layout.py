"""Layout at full HD: scaling, zoom, scrolling menus and HUD overlap."""

from __future__ import annotations

import itertools

import pygame
import pytest

from platform_fighter.camera import Camera
from platform_fighter.config import HUD_HEIGHT, SCREEN_HEIGHT, SCREEN_WIDTH, UI_SCALE, WORLD_ZOOM, ui
from platform_fighter.entities import Tile
from platform_fighter.player import PlayerInput
from platform_fighter.render import TileLayer
from platform_fighter.ui import Menu, MenuItem
from tests.helpers import DT, object_game


def test_full_hd_and_scaling():
    assert (SCREEN_WIDTH, SCREEN_HEIGHT) == (1920, 1080)
    assert UI_SCALE == pytest.approx(1.8)
    assert ui(100) == 180 and HUD_HEIGHT == ui(80)


def test_a_full_room_fits_below_the_hud_at_the_world_zoom():
    assert 25 * 32 * WORLD_ZOOM <= SCREEN_WIDTH
    assert 16 * 32 * WORLD_ZOOM <= SCREEN_HEIGHT - HUD_HEIGHT
    assert (32 * WORLD_ZOOM).is_integer(), "whole-pixel tiles: no seams"


# ---------------------------------------------------------------------------
# Camera zoom
# ---------------------------------------------------------------------------
def test_zoomed_camera():
    cam = Camera(pygame.Rect(0, 100, 1920, 980), zoom=1.75)
    cam.follow(pygame.Rect(0, 0, 28, 28), 800, 512)  # a small room: centred
    ox, oy = cam.offset
    assert ox == round((1920 - 800 * 1.75) / 2) and oy == 100 + round((980 - 512 * 1.75) / 2)
    tile = cam.to_screen(pygame.Rect(64, 32, 32, 32))
    assert tile.size == (56, 56)
    assert cam.scale(4) == 7


def test_neighbouring_tiles_meet_exactly_at_any_camera_position():
    cam = Camera(pygame.Rect(0, 0, 1920, 1080), zoom=1.75)
    for x in range(0, 400, 7):
        cam.follow(pygame.Rect(2000 + x, 500, 28, 28), 10_000, 2_000)
        a = cam.to_screen(pygame.Rect(2016, 480, 32, 32))
        b = cam.to_screen(pygame.Rect(2048, 480, 32, 32))
        assert a.right == b.left, x


def test_big_rooms_scroll_in_world_units():
    cam = Camera(pygame.Rect(0, 0, 1750, 875), zoom=1.75)
    cam.follow(pygame.Rect(5000, 3000, 28, 28), 10_000, 10_000)
    assert cam.world_view_size == (1000, 500)
    assert cam.to_screen(pygame.Rect(5000, 3000, 28, 28)).center == pytest.approx((875, 437), abs=2)


def test_tile_chunks_are_cached_at_screen_size():
    layer = TileLayer([Tile(x, 64) for x in range(0, 2048, 32)])
    cam = Camera(pygame.Rect(0, 0, 1920, 1080), zoom=1.75)
    cam.follow(pygame.Rect(900, 64, 28, 28), 2048, 600)
    screen = pygame.Surface((1920, 1080))
    drawn = layer.draw(screen, cam)
    renders = layer.renders
    layer.draw(screen, cam)
    assert layer.renders == renders == drawn, "scaled once, then cached"
    tile = cam.to_screen(pygame.Rect(1024, 64, 32, 32))
    assert screen.get_at(tile.center)[:3] == (100, 100, 100)


# ---------------------------------------------------------------------------
# Menus scroll instead of overflowing
# ---------------------------------------------------------------------------
def long_menu(count=30):
    return Menu("Fast travel", [MenuItem(f"Room {i}", f"travel:{i}") for i in range(count)], subtitle="sub")


def test_long_menus_scroll():
    menu = long_menu()
    rows = menu.visible_rows()
    assert 1 < rows < 30
    assert menu.first_visible == 0
    menu.selected = 29
    assert menu.first_visible == 30 - rows
    menu.selected = 15
    assert menu.first_visible <= 15 < menu.first_visible + rows


def test_visible_rows_stay_above_the_footer():
    menu = long_menu()
    last_row_top = ui(Menu.ITEMS_Y) + ui(36) + (menu.visible_rows() - 1) * ui(Menu.ROW)
    assert last_row_top + ui(Menu.ROW) <= SCREEN_HEIGHT - ui(60)


def test_short_menus_do_not_scroll():
    menu = Menu("M", [MenuItem("A", "a"), MenuItem("B", "b")])
    menu.selected = 1
    assert menu.first_visible == 0


def test_scrolled_menu_draws_only_visible_items():
    menu = long_menu()
    menu.selected = 20
    drawn = []
    render = lambda font, text, color: (drawn.append(text), font.render(text, True, color))[1]
    fonts = (pygame.font.Font(None, ui(60)), pygame.font.Font(None, ui(28)), pygame.font.Font(None, ui(22)))
    menu.draw(pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT)), render, fonts)
    rooms = [t for t in drawn if t.startswith("Room ")]
    assert len(rooms) == menu.visible_rows() and "Room 20" in rooms and "Room 0" not in rooms
    assert "^ more" in drawn and "v more" in drawn


def test_the_fast_travel_menu_scrolls_in_game():
    game = object_game()
    game.world.cleared = set(game.world.rooms)
    travel = game._travel_menu()
    travel.items = [MenuItem(f"Room {i}", f"travel:{i}") for i in range(40)] + travel.items
    game.open_pause()
    game.pause_menus.replace_root(travel)
    for _ in range(35):
        game.update(DT, PlayerInput(down=True))
        game.update(DT, PlayerInput())
    assert travel.first_visible > 0
    game.draw()


# ---------------------------------------------------------------------------
# The crafting menu's columns don't move
# ---------------------------------------------------------------------------
def test_crafting_cost_column_is_stable_while_scrolling_and_crafting():
    from platform_fighter.crafting import default_crafting
    from platform_fighter.crafting_ui import OWNED_TAG, CraftingMenu
    from platform_fighter.player import Player

    menu = CraftingMenu(default_crafting(), "altar")
    player = Player(0, 0)
    font = pygame.font.Font(None, ui(28))
    render = lambda f, t, c: f.render(t, True, c)
    screen = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT))
    widths = set()
    for selected in (0, 8, 15, len(menu.recipes) - 1):
        menu.selected = selected
        menu.draw(screen, player, render, (font, font))
        widths.add(menu._name_width)
    player.equipment.give_weapon("spear")  # a recipe becomes "(owned)"
    menu.draw(screen, player, render, (font, font))
    widths.add(menu._name_width)
    longest = max(font.size(r.name + OWNED_TAG)[0] for r in menu.recipes)
    assert widths == {longest}


# ---------------------------------------------------------------------------
# HUD: nothing overlaps, even with long text everywhere
# ---------------------------------------------------------------------------
def test_fit_text_shortens_with_an_ellipsis():
    game = object_game()
    surface = game.fit_text(game.font, "x" * 500, (255, 255, 255), 200)
    assert surface.get_width() <= 200
    assert game.fit_text(game.font, "short", (255, 255, 255), 500).get_width() < 500


class RecordingSurface(pygame.Surface):
    """A real surface (so pygame.draw works on it) that records text blits."""

    def __init__(self, size):
        super().__init__(size)
        self.blits: list[pygame.Rect] = []

    def blit(self, source, dest, *args, **kwargs):
        topleft = dest if isinstance(dest, tuple) else dest.topleft
        self.blits.append(pygame.Rect(topleft, source.get_size()))
        return super().blit(source, dest, *args, **kwargs)


def test_hud_text_never_overlaps():
    """Worst case: long room names, weapon + two accessories, a door prompt
    and a long inventory at once - no two pieces of HUD text may touch."""
    game = object_game()
    game.player.equipment.give_weapon("wand", equip=True)
    game.player.equipment.equip_accessory("wings")
    game.player.equipment.equip_accessory("leech")
    game.room.spec.name = "The Extraordinarily Long Hall Of Testing Layouts"
    game.world.rooms[1].name = "Another Room With An Absurdly Long Name For The Door"
    for i in range(12):
        game.inventory.add(f"resource_with_long_name_{i}", 1000)
    door = game.room.doors["1"]
    game.player.teleport(door.rect.x + 2, door.rect.y + 4)
    game.update(DT, PlayerInput())
    assert game.interaction_target() is door

    screen = RecordingSurface((SCREEN_WIDTH, SCREEN_HEIGHT))
    game.screen = screen
    game._draw_hud(door)
    texts = screen.blits
    assert len(texts) >= 8, "health, pools, room, prompt, gear, inventory"
    for a, b in itertools.combinations(texts, 2):
        assert not a.colliderect(b), (a, b)
    assert all(r.right <= SCREEN_WIDTH and r.bottom <= HUD_HEIGHT for r in texts)


# ---------------------------------------------------------------------------
# Menus reuse a cached, dimmed backdrop (the world is frozen behind them)
# ---------------------------------------------------------------------------
def test_menu_backdrop_is_cached_and_refreshed_when_something_changes():
    game = object_game()
    game.inventory.add("scrap", 10)
    game.open_crafting("bench")
    game.draw()
    backdrop = game._backdrop
    assert backdrop is not None
    game.draw()
    assert game._backdrop is backdrop, "reused while nothing changes"
    game.update(DT, PlayerInput(attack=True))  # craft the wand: inventory changes
    assert game._backdrop is None, "refreshed after a menu action"
    game.draw()
    game.close_crafting()
    game.draw()
    assert game._backdrop is None, "not used while playing"


def test_zoomed_sprites_are_cached_until_they_change():
    game = object_game()
    chest = game.room.objects["c"]
    game.draw()
    keys = {k for k in game._zoom_cache if k[0] == id(chest)}
    game.draw()
    assert {k for k in game._zoom_cache if k[0] == id(chest)} == keys, "no rescaling"
    game.world.mark_opened(chest.key)
    chest.refresh(game)
    game.draw()
    assert len({k for k in game._zoom_cache if k[0] == id(chest)}) == len(keys) + 1, "redrawn chest rescaled"
