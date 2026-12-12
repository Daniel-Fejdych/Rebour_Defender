"""Creating the game window.

The game always draws a 1920x1080 picture. The window is created with
SDL's "scaled" mode, so it can be resized (and F11 toggles fullscreen)
while the picture is scaled to fit - the layout never changes, it just gets
bigger or smaller. On systems where that mode isn't available, a plain
window is used instead.
"""

from __future__ import annotations

import os

import pygame

from .config import SCREEN_HEIGHT, SCREEN_WIDTH

TITLE = "Rebour Defender"


def create_window() -> pygame.Surface:
    pygame.init()
    if os.environ.get("SDL_VIDEODRIVER") == "dummy":
        # Headless (tests, CI): there is nothing to scale to.
        screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
        pygame.display.set_caption(TITLE)
        return screen
    try:
        screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SCALED | pygame.RESIZABLE)
    except pygame.error:
        screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
    pygame.display.set_caption(TITLE)
    return screen


def toggle_fullscreen() -> bool:
    """Switch between window and fullscreen; returns False if unsupported."""
    try:
        pygame.display.toggle_fullscreen()
    except pygame.error:
        return False
    return True


def is_fullscreen_key(event: pygame.event.Event) -> bool:
    return event.type == pygame.KEYDOWN and event.key == pygame.K_F11
