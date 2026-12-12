"""The Controls menu: rebinding keys in-game.

Pick an action, then press the key you want for it (it replaces that
action's keys; Esc cancels). Changes apply immediately and are written to
``keybinds.ini``, which can also be edited by hand (see
:mod:`platform_fighter.keybinds`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

import pygame

from .config import GOLD, SCREEN_HEIGHT, SCREEN_WIDTH, WHITE, ui
from .input import ACTIONS
from .keybinds import ACTION_LABELS, ALWAYS_CANCEL, Keybinds, describe_keys, key_name
from .ui import BACK, Menu, MenuItem

if TYPE_CHECKING:  # pragma: no cover
    from .input import InputTracker

GREY = (120, 120, 130)
# Frames to ignore menu input after a key is captured: the tracker compares
# against the previous frame's (old) bindings, so the new key could otherwise
# look like a fresh press and re-trigger the menu.
SETTLE_FRAMES = 3


def menu_hint(keybinds: Keybinds) -> str:
    up, down, ok = keybinds.label("up"), keybinds.label("down"), keybinds.label("attack")
    return f"{up}/{down} move   {ok} choose   Esc back"


class ControlsMenu(Menu):
    def __init__(self, keybinds: Keybinds) -> None:
        self.keybinds = keybinds
        self.capturing: str | None = None
        self.message = ""
        self._settle = 0
        super().__init__("Controls", self._items())

    def _items(self) -> list[MenuItem]:
        items = []
        for action in ACTIONS:
            keys = describe_keys(self.keybinds.keys(action))
            clash = self.keybinds.conflicts(action)
            note = f"  (also {', '.join(clash)})" if clash and action not in ("up", "jump") else ""
            items.append(MenuItem(f"{ACTION_LABELS[action]}: {keys}{note}", f"bind:{action}"))
        items.append(MenuItem("Reset to defaults", "reset"))
        items.append(MenuItem("Back", BACK))
        return items

    def _refresh(self) -> None:
        selected = self.selected
        self.items = self._items()
        self.selected = min(selected, len(self.items) - 1)
        self.keybinds.apply()
        if self.keybinds.path is not None:
            try:
                self.keybinds.save()
            except OSError as exc:
                self.message = f"Couldn't save keybinds: {exc}"

    # -- input ---------------------------------------------------------------
    def handle(self, input: "InputTracker") -> str | None:
        if self.capturing is not None:
            return None  # waiting for handle_event()
        if self._settle > 0:
            self._settle -= 1
            return None
        action = super().handle(input)
        if action is None:
            return None
        if action.startswith("bind:"):
            self.capturing = action.split(":", 1)[1]
            self.message = f"Press a key for '{ACTION_LABELS[self.capturing]}' (Esc cancels)"
            return None
        if action == "reset":
            self.keybinds.reset()
            self._refresh()
            self.message = "All keys reset to their defaults."
            return None
        return action

    def handle_event(self, event: pygame.event.Event) -> bool:
        """Feed raw key presses while capturing; True if the event was used."""
        if self.capturing is None or event.type != pygame.KEYDOWN:
            return False
        action, self.capturing = self.capturing, None
        self._settle = SETTLE_FRAMES
        if event.key == ALWAYS_CANCEL:
            self.message = "Cancelled."
            return True
        try:
            self.keybinds.bind(action, [event.key])
        except ValueError as exc:
            self.message = str(exc)
            return True
        self.message = f"'{ACTION_LABELS[action]}' is now {key_name(event.key).title()}."
        self._refresh()
        return True

    # -- drawing ---------------------------------------------------------------
    def draw(self, screen: pygame.Surface, text: Callable, fonts, shade: pygame.Surface | None = None) -> None:
        title_font, font, small = fonts
        if shade is not None:
            screen.blit(shade, (0, 0))
        else:
            screen.fill((24, 24, 30))
        title = text(title_font, self.title, GOLD)
        # Below the HUD strip (this menu is also opened from the pause menu).
        screen.blit(title, title.get_rect(midtop=(SCREEN_WIDTH // 2, ui(84))))
        y = ui(150)
        for index, item in enumerate(self.items):
            color = GOLD if index == self.selected else WHITE
            line = text(small if len(item.label) > 44 else font, item.label, color)
            rect = line.get_rect(midtop=(SCREEN_WIDTH // 2, y))
            if index == self.selected:
                pygame.draw.rect(screen, (60, 56, 74), rect.inflate(ui(24), ui(6)))
            screen.blit(line, rect)
            y += ui(26)
        if self.message:
            note = text(small, self.message, GOLD if self.capturing else WHITE)
            screen.blit(note, note.get_rect(midbottom=(SCREEN_WIDTH // 2, SCREEN_HEIGHT - ui(44))))
        hint = text(small, f"{menu_hint(self.keybinds)}   (also editable in keybinds.ini)", GREY)
        screen.blit(hint, hint.get_rect(midbottom=(SCREEN_WIDTH // 2, SCREEN_HEIGHT - ui(16))))
