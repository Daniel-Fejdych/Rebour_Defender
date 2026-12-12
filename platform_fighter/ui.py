"""Simple keyboard menus (main menu, pause menu, save-slot pickers).

Controls: W/S or arrows to move, Space/Enter to choose, Esc to go back.
A :class:`MenuStack` handles nested menus ("Load game" -> slot list ->
"Overwrite?"...).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

import pygame

from .config import GOLD, SCREEN_HEIGHT, SCREEN_WIDTH, WHITE, ui

if TYPE_CHECKING:  # pragma: no cover
    from .input import InputTracker

GREY = (120, 120, 130)
BACK = "back"


@dataclass
class MenuItem:
    label: str
    action: str
    enabled: bool = True


class Menu:
    def __init__(self, title: str, items: list[MenuItem], subtitle: str = "", footer: str = "") -> None:
        self.title = title
        self.items = items
        self.subtitle = subtitle
        self.footer = footer
        self.selected = 0
        self._move(0)  # start on the first enabled item

    @property
    def current(self) -> MenuItem | None:
        return self.items[self.selected] if self.items else None

    def _move(self, step: int) -> None:
        if not any(item.enabled for item in self.items):
            return
        index = self.selected
        for _ in range(len(self.items)):
            if step:
                index = (index + step) % len(self.items)
            if self.items[index].enabled:
                self.selected = index
                return
            step = step or 1

    def handle(self, input: "InputTracker") -> str | None:
        """Returns the chosen item's action, ``"back"``, or None."""
        if input.pressed("cancel"):
            return BACK
        if input.pressed("up"):
            self._move(-1)
        if input.pressed("down"):
            self._move(1)
        if input.pressed("attack") and self.current is not None and self.current.enabled:
            return self.current.action
        return None

    # Footer hint, set by the owner from the current key bindings.
    hint = "W/S move   Space/Enter choose   Esc back"

    # Layout (design units at 800x600; scaled with ui()).
    TITLE_Y = 90
    ITEMS_Y = 160
    ROW = 40
    BOTTOM_MARGIN = 110  # room for the footer (and the pause menu's inventory)

    def visible_rows(self, has_subtitle: bool | None = None) -> int:
        """How many items fit between the title and the footer."""
        has_subtitle = bool(self.subtitle) if has_subtitle is None else has_subtitle
        top = ui(self.ITEMS_Y) + (ui(36) if has_subtitle else 0)
        return max(1, (SCREEN_HEIGHT - ui(self.BOTTOM_MARGIN) - top) // ui(self.ROW))

    @property
    def first_visible(self) -> int:
        """Long menus (e.g. many fast-travel destinations) scroll to keep the
        selection on screen."""
        rows = self.visible_rows()
        if len(self.items) <= rows:
            return 0
        return max(0, min(self.selected - rows // 2, len(self.items) - rows))

    def draw(self, screen: pygame.Surface, text: Callable, fonts, shade: pygame.Surface | None = None) -> None:
        title_font, font, small = fonts
        if shade is not None:
            screen.blit(shade, (0, 0))
        title = text(title_font, self.title, GOLD)
        screen.blit(title, title.get_rect(midtop=(SCREEN_WIDTH // 2, ui(self.TITLE_Y))))
        y = ui(self.ITEMS_Y)
        if self.subtitle:
            sub = text(small, self.subtitle, GREY)
            screen.blit(sub, sub.get_rect(midtop=(SCREEN_WIDTH // 2, y)))
            y += ui(36)
        first = self.first_visible
        shown = self.items[first:first + self.visible_rows()]
        if first > 0:
            more = text(small, "^ more", GREY)
            screen.blit(more, more.get_rect(midbottom=(SCREEN_WIDTH // 2, y - ui(2))))
        for index, item in enumerate(shown, start=first):
            color = WHITE if item.enabled else GREY
            label = text(font, item.label, color)
            rect = label.get_rect(midtop=(SCREEN_WIDTH // 2, y))
            if index == self.selected:
                pygame.draw.rect(screen, (60, 56, 74), rect.inflate(ui(30), ui(10)))
                marker = text(font, ">", GOLD)
                screen.blit(marker, (rect.left - ui(24), rect.top))
            screen.blit(label, rect)
            y += ui(self.ROW)
        if first + len(shown) < len(self.items):
            more = text(small, "v more", GREY)
            screen.blit(more, more.get_rect(midtop=(SCREEN_WIDTH // 2, y - ui(6))))
        footer = text(small, self.footer or self.hint, GREY)
        screen.blit(footer, footer.get_rect(midbottom=(SCREEN_WIDTH // 2, SCREEN_HEIGHT - ui(20))))


class MenuStack:
    """Nested menus; the top one receives input."""

    def __init__(self, root: Menu | None = None) -> None:
        self.menus: list[Menu] = [root] if root is not None else []

    @property
    def top(self) -> Menu | None:
        return self.menus[-1] if self.menus else None

    def push(self, menu: Menu) -> None:
        self.menus.append(menu)

    def pop(self) -> Menu | None:
        return self.menus.pop() if self.menus else None

    def replace_root(self, menu: Menu) -> None:
        self.menus = [menu]

    def __len__(self) -> int:
        return len(self.menus)


def slot_menu(title: str, slots, action_prefix: str, allow_empty: bool = False,
              enabled: Callable | None = None) -> Menu:
    """A menu listing save slots. ``allow_empty`` (new game / saving): any
    slot can be chosen, even an empty or damaged one, to be overwritten.
    Otherwise (loading) only readable saves can be chosen. ``enabled`` (a
    function of the slot info) overrides both, e.g. "exists" for deleting."""
    if enabled is None:
        enabled = (lambda info: True) if allow_empty else (lambda info: info.usable)
    items = [MenuItem(info.label, f"{action_prefix}:{info.slot}", enabled=enabled(info)) for info in slots]
    return Menu(title, items + [MenuItem("Back", BACK)])


def confirm_menu(question: str, yes_action: str) -> Menu:
    return Menu(question, [MenuItem("No", BACK), MenuItem("Yes", yes_action)])
