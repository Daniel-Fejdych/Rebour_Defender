"""Tests for window creation and fullscreen toggling."""

from __future__ import annotations

import pygame

from platform_fighter import display
from platform_fighter.config import SCREEN_HEIGHT, SCREEN_WIDTH


def test_create_window_is_full_hd():
    screen = display.create_window()
    assert screen.get_size() == (SCREEN_WIDTH, SCREEN_HEIGHT)
    assert pygame.display.get_caption()[0] == display.TITLE


def test_scaled_window_outside_headless_mode(monkeypatch):
    calls = []

    def fake_set_mode(size, flags=0):
        calls.append(flags)
        if flags:
            raise pygame.error("no renderer")
        return pygame.Surface(size)

    monkeypatch.setenv("SDL_VIDEODRIVER", "x11")
    monkeypatch.setattr(pygame.display, "set_mode", fake_set_mode)
    monkeypatch.setattr(pygame.display, "set_caption", lambda title: None)
    screen = display.create_window()
    assert calls == [pygame.SCALED | pygame.RESIZABLE, 0], "scaled first, plain window as fallback"
    assert screen.get_size() == (SCREEN_WIDTH, SCREEN_HEIGHT)


def test_fullscreen_key_and_toggle(monkeypatch):
    assert display.is_fullscreen_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11))
    assert not display.is_fullscreen_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F10))
    monkeypatch.setattr(pygame.display, "toggle_fullscreen", lambda: 1)
    assert display.toggle_fullscreen()

    def broken():
        raise pygame.error("unsupported")

    monkeypatch.setattr(pygame.display, "toggle_fullscreen", broken)
    assert not display.toggle_fullscreen()
