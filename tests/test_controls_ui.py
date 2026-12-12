"""Tests for the in-game Controls (rebinding) menu."""

from __future__ import annotations

import pygame
import pytest

from platform_fighter.controls_ui import SETTLE_FRAMES, ControlsMenu, menu_hint
from platform_fighter.input import DEFAULT_KEYMAP, InputTracker, PlayerInput, set_active_keymap
from platform_fighter.keybinds import Keybinds, default_keymap, load_keybinds
from platform_fighter.ui import BACK


@pytest.fixture(autouse=True)
def restore_active_keymap():
    yield
    set_active_keymap(DEFAULT_KEYMAP)


@pytest.fixture
def menu(tmp_path):
    return ControlsMenu(Keybinds(default_keymap(), path=tmp_path / "k.ini"))


def press(menu, **keys):
    tracker = InputTracker()
    tracker.update(PlayerInput(**keys), 0.016)
    return menu.handle(tracker)


def key(code):
    return pygame.event.Event(pygame.KEYDOWN, key=code)


def select(menu, prefix):
    while not menu.current.label.startswith(prefix):
        press(menu, down=True)


def test_lists_every_action(menu):
    labels = [item.label for item in menu.items]
    assert labels[0] == "Move left: A, Left"
    assert "Jump: W, Up" in labels and labels[-2:] == ["Reset to defaults", "Back"]


def test_rebinding_saves_and_applies(menu, tmp_path):
    select(menu, "Dash")
    assert press(menu, attack=True) is None
    assert menu.capturing == "dash"
    assert press(menu, down=True) is None, "navigation is paused while waiting for a key"
    assert menu.handle_event(key(pygame.K_x))
    assert menu.keybinds.keys("dash") == (pygame.K_x,)
    assert menu.current.label == "Dash: X"
    assert load_keybinds(tmp_path / "k.ini").keys("dash") == (pygame.K_x,), "written to the file"
    from platform_fighter.input import active_keymap

    assert active_keymap()["dash"] == (pygame.K_x,)


def test_settles_before_accepting_input(menu):
    select(menu, "Dash")
    press(menu, attack=True)
    menu.handle_event(key(pygame.K_SPACE))
    for _ in range(SETTLE_FRAMES):
        assert press(menu, attack=True) is None
    assert menu.capturing is None, "the captured key didn't restart capturing"


def test_escape_cancels_and_reserved_keys_are_refused(menu):
    select(menu, "Jump")
    press(menu, attack=True)
    assert menu.handle_event(key(pygame.K_ESCAPE))
    assert menu.message == "Cancelled." and menu.keybinds.keys("jump") == DEFAULT_KEYMAP["jump"]
    for _ in range(SETTLE_FRAMES):
        press(menu)
    press(menu, attack=True)
    menu.handle_event(key(pygame.K_F1))
    assert "reserved" in menu.message


def test_other_events_are_ignored(menu):
    assert not menu.handle_event(key(pygame.K_x)), "not capturing"
    select(menu, "Jump")
    press(menu, attack=True)
    assert not menu.handle_event(pygame.event.Event(pygame.KEYUP, key=pygame.K_x))
    assert menu.capturing == "jump"


def test_conflicts_are_shown(menu):
    select(menu, "Dash")
    press(menu, attack=True)
    menu.handle_event(key(pygame.K_e))
    assert "(also interact)" in menu.current.label


def test_reset_and_back(menu):
    menu.keybinds.bind("jump", [pygame.K_k])
    select(menu, "Reset")
    press(menu, attack=True)
    assert menu.keybinds.keymap == default_keymap()
    assert press(menu, cancel=True) == BACK


def test_unsaved_keybinds_still_work(tmp_path):
    menu = ControlsMenu(Keybinds(default_keymap()))  # no file: nothing written
    select(menu, "Jump")
    press(menu, attack=True)
    menu.handle_event(key(pygame.K_k))
    assert menu.keybinds.keys("jump") == (pygame.K_k,)


def test_save_failure_is_reported(menu, monkeypatch):
    monkeypatch.setattr(menu.keybinds, "save", lambda: (_ for _ in ()).throw(OSError("read-only")))
    select(menu, "Jump")
    press(menu, attack=True)
    menu.handle_event(key(pygame.K_k))
    assert "Couldn't save keybinds" in menu.message


def test_hint_and_draw(menu):
    assert menu_hint(menu.keybinds) == "W/S move   Space choose   Esc back"
    screen = pygame.Surface((800, 600))
    fonts = (pygame.font.Font(None, 40), pygame.font.Font(None, 28), pygame.font.Font(None, 20))
    render = lambda f, t, c: f.render(t, True, c)
    menu.message = "hello"
    menu.draw(screen, render, fonts)
    menu.draw(screen, render, fonts, pygame.Surface((800, 600), pygame.SRCALPHA))
