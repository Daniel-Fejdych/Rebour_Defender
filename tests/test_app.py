"""Tests for the application shell: main menu, new/load/continue, autosave."""

from __future__ import annotations

import json
import random

import pygame
import pytest

from platform_fighter.app import App
from platform_fighter.config import SCREEN_HEIGHT, SCREEN_WIDTH, STATE_PAUSED
from platform_fighter.game import Game
from platform_fighter.player import PlayerInput
from platform_fighter.saves import SaveManager
from platform_fighter.world import World
from tests.helpers import OBJECT_ROOMS, crafting_catalog, make_player, mini_registry


def factory(**kwargs):
    """Games built from the small test content (the app passes screen,
    slot, saves and rng)."""
    registry = mini_registry()
    kwargs.pop("rng", None)
    return Game(world=World.from_text(OBJECT_ROOMS, registry.symbols), registry=registry,
                rng=random.Random(0), player=make_player(), crafting=crafting_catalog(), **kwargs)


@pytest.fixture
def saves(tmp_path):
    return SaveManager(tmp_path, slots=3)


@pytest.fixture
def keybinds(tmp_path):
    from platform_fighter.keybinds import Keybinds, default_keymap

    return Keybinds(default_keymap(), path=tmp_path / "keybinds.ini")


@pytest.fixture
def app(saves, keybinds):
    # Never touch the real keybinds.ini or saves/ from tests.
    return App(saves=saves, screen=pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT)), game_factory=factory, keybinds=keybinds)


def tap(app, **keys):
    app.update(1 / 60, PlayerInput(**keys))
    app.update(1 / 60, PlayerInput())


def labels(app):
    return [(item.label, item.enabled) for item in app.menus.top.items]


def test_main_menu_without_saves(app):
    assert app.game is None
    assert labels(app) == [("Continue", False), ("New game", True), ("Load game", False), ("Controls", True),
                           ("Delete save", False), ("Quit", True)]
    assert app.menus.top.current.label == "New game"
    app.draw()


def test_new_game_claims_the_chosen_slot(app, saves):
    tap(app, attack=True)  # New game
    tap(app, down=True)  # slot 2
    tap(app, attack=True)
    assert app.game is not None and app.game.slot == 2
    assert saves.info(2).usable


def test_overwriting_a_slot_asks_first(app, saves):
    saves.write(1, json.loads(json.dumps({"version": 1, "summary": "old", "saved_at": "x"})))
    app.show_main_menu()
    tap(app, down=True)  # from Continue (enabled now) to New game
    tap(app, attack=True)
    tap(app, attack=True)  # slot 1 (occupied)
    assert app.game is None and app.menus.top.title == "Overwrite slot 1?"
    tap(app, attack=True)  # "No" is the default
    assert app.game is None and len(app.menus) == 2
    tap(app, attack=True)
    tap(app, down=True)
    tap(app, attack=True)  # Yes
    assert app.game is not None and app.game.slot == 1


def test_back_goes_up_one_menu(app):
    tap(app, attack=True)
    assert len(app.menus) == 2
    tap(app, cancel=True)
    assert len(app.menus) == 1
    tap(app, cancel=True)
    assert len(app.menus) == 1, "the main menu stays"


def test_pause_menu_back_to_main_menu_autosaves_and_continue_restores(app, saves):
    app.start_new_game(1)
    game = app.game
    game.inventory.add("scrap", 42)
    tap(app, cancel=True)
    assert game.state == STATE_PAUSED
    while game.pause_menus.top.current.label != "Main menu":
        tap(app, down=True)
    tap(app, attack=True)
    assert app.game is None
    assert saves.read(1)["player"]["inventory"] == {"scrap": 42}
    assert labels(app)[0] == ("Continue (slot 1)", True)
    tap(app, attack=True)  # Continue
    assert app.game is not None and app.game.inventory.count("scrap") == 42


def test_closing_the_window_autosaves(app, saves):
    app.start_new_game(3)
    app.game.inventory.add("iron", 3)
    app.handle_event(pygame.event.Event(pygame.QUIT))
    assert not app.running
    assert saves.read(3)["player"]["inventory"] == {"iron": 3}


def test_quit_from_the_pause_menu_autosaves(app, saves):
    app.start_new_game(1)
    app.game.inventory.add("gem", 1)
    app.game.request = "quit"
    app.update(1 / 60, PlayerInput())
    assert not app.running and saves.read(1)["player"]["inventory"] == {"gem": 1}


def test_closing_the_window_at_the_main_menu(app, saves):
    app.handle_event(pygame.event.Event(pygame.QUIT))
    assert not app.running and saves.latest() is None


def test_quit_item(app):
    tap(app, up=True)  # wraps to Quit
    tap(app, attack=True)
    assert not app.running


def test_load_from_the_main_menu(app, saves):
    app.start_new_game(2)
    app.game.inventory.add("scrap", 5)
    app.leave_game()
    tap(app, down=True)
    tap(app, down=True)  # Load game
    tap(app, attack=True)
    assert [label for label, _ in labels(app)][1].startswith("Slot 2:")
    tap(app, attack=True)  # first enabled slot = 2
    assert app.game.slot == 2 and app.game.inventory.count("scrap") == 5


def test_loading_a_damaged_save_shows_a_notice(app, saves):
    saves.directory.mkdir(exist_ok=True)
    saves.path(1).write_text('{"version": 1}', encoding="utf-8")
    assert app.load_game(1) is False
    assert app.game is None and "incomplete or damaged" in app.notice
    app.draw()


def test_load_from_the_pause_menu(app, saves):
    app.start_new_game(1)
    app.game.inventory.add("scrap", 1)
    app.game.save()
    app.game.inventory.add("scrap", 99)
    game = app.game
    tap(app, cancel=True)
    tap(app, down=True)
    tap(app, down=True)  # Load game
    tap(app, attack=True)
    tap(app, attack=True)  # slot 1
    assert game.pause_menus.top.title.startswith("Load?")
    tap(app, down=True)
    tap(app, attack=True)  # Yes
    assert app.game is not game
    assert app.game.inventory.count("scrap") == 1


def test_draw_in_game(app):
    app.start_new_game(1)
    app.draw()


def test_run_loop_exits_on_quit(app, saves):
    app.start_new_game(1)
    pygame.event.post(pygame.event.Event(pygame.QUIT))
    app.run()
    assert saves.info(1).usable
    pygame.init()


def test_update_reads_the_keyboard_by_default(app, monkeypatch):
    monkeypatch.setattr(PlayerInput, "from_keyboard", staticmethod(lambda keymap=None: PlayerInput()))
    app.update(1 / 60)
    assert app.game is None


# ---------------------------------------------------------------------------
# Deleting saves and the Controls menu
# ---------------------------------------------------------------------------
def go_to(app, label):
    for _ in range(len(app.menus.top.items) + 1):
        if app.menus.top.current.label.startswith(label):
            return
        tap(app, down=True)
    raise AssertionError(label)


def test_delete_save(app, saves):
    app.start_new_game(2)
    app.leave_game()
    go_to(app, "Delete save")
    tap(app, attack=True)
    assert [(i.label.split(":")[0], i.enabled) for i in app.menus.top.items] == [
        ("Slot 1", False), ("Slot 2", True), ("Slot 3", False), ("Back", True)]
    tap(app, attack=True)  # slot 2
    assert app.menus.top.title == "Delete slot 2? This cannot be undone."
    tap(app, attack=True)  # "No" is the default
    assert saves.info(2).exists
    tap(app, attack=True)
    tap(app, down=True)
    tap(app, attack=True)  # Yes
    assert not saves.info(2).exists and app.notice == "Slot 2 deleted."
    assert len(app.menus) == 1 and labels(app)[0] == ("Continue", False)


def test_damaged_saves_can_be_deleted(app, saves):
    saves.directory.mkdir(exist_ok=True)
    saves.path(3).write_text("{broken", encoding="utf-8")
    app.show_main_menu()
    go_to(app, "Delete save")
    tap(app, attack=True)
    assert app.menus.top.items[2].enabled


def test_controls_from_the_main_menu(app, keybinds):
    go_to(app, "Controls")
    tap(app, attack=True)
    go_to(app, "Jump")
    tap(app, attack=True)
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_k))
    assert keybinds.keys("jump") == (pygame.K_k,)
    assert keybinds.path.exists(), "written to the keybinds file (a temp one here)"
    app.draw()


def test_keybind_problems_are_shown(saves, tmp_path):
    from platform_fighter.keybinds import load_keybinds

    path = tmp_path / "kb.ini"
    path.write_text("[keys]\njump = bananas\ndash = nope\n", encoding="utf-8")
    app = App(saves=saves, screen=pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT)), game_factory=factory,
              keybinds=load_keybinds(path))
    assert app.notice.startswith("keybinds.ini: jump: unknown key 'bananas'")
    assert "(+3 more)" in app.notice


def test_games_get_the_apps_keybinds(app, keybinds):
    app.start_new_game(1)
    assert app.game.keybinds is keybinds


def test_f11_toggles_fullscreen(app, monkeypatch):
    from platform_fighter import app as app_module

    toggled = []
    monkeypatch.setattr(app_module, "toggle_fullscreen", lambda: toggled.append(1))
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11))
    assert toggled == [1] and app.running
