"""Tests for the menu widgets."""

from __future__ import annotations

import pygame

from platform_fighter.input import InputTracker, PlayerInput
from platform_fighter.saves import SlotInfo
from platform_fighter.ui import BACK, Menu, MenuItem, MenuStack, confirm_menu, slot_menu


def press(menu, **keys):
    tracker = InputTracker()
    tracker.update(PlayerInput(**keys), 0.016)
    return menu.handle(tracker)


def test_selection_skips_disabled_items_and_wraps():
    menu = Menu("M", [MenuItem("A", "a", False), MenuItem("B", "b"), MenuItem("C", "c", False), MenuItem("D", "d")])
    assert menu.current.label == "B", "starts on the first enabled item"
    press(menu, down=True)
    assert menu.current.label == "D"
    press(menu, down=True)
    assert menu.current.label == "B", "wraps"
    press(menu, up=True)
    assert menu.current.label == "D"


def test_choose_and_back():
    menu = Menu("M", [MenuItem("A", "a")])
    assert press(menu) is None
    assert press(menu, attack=True) == "a"
    assert press(menu, cancel=True) == BACK


def test_all_disabled_and_empty_menus():
    menu = Menu("M", [MenuItem("A", "a", False)])
    assert press(menu, attack=True) is None
    press(menu, down=True)
    assert Menu("Empty", []).current is None
    assert press(Menu("Empty", []), attack=True) is None


def test_menu_stack():
    stack = MenuStack()
    assert stack.top is None and stack.pop() is None
    a, b = Menu("A", []), Menu("B", [])
    stack.push(a)
    stack.push(b)
    assert stack.top is b and len(stack) == 2
    stack.pop()
    assert stack.top is a
    stack.replace_root(b)
    assert len(stack) == 1 and stack.top is b


def test_slot_menus():
    slots = [SlotInfo(1, True, "Cave"), SlotInfo(2, False), SlotInfo(3, True, error="damaged")]
    load = slot_menu("Load", slots, "load", allow_empty=False)
    assert [(i.action, i.enabled) for i in load.items] == [("load:1", True), ("load:2", False), ("load:3", False), (BACK, True)]
    new = slot_menu("New", slots, "new", allow_empty=True)
    assert all(item.enabled for item in new.items), "any slot can be (over)written"


def test_confirm_menu_defaults_to_no():
    menu = confirm_menu("Sure?", "yes_action")
    assert menu.current.action == BACK
    press(menu, down=True)
    assert press(menu, attack=True) == "yes_action"


def test_draw():
    from platform_fighter.config import SCREEN_HEIGHT, SCREEN_WIDTH, ui

    screen = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT))
    fonts = (pygame.font.Font(None, ui(40)), pygame.font.Font(None, ui(30)), pygame.font.Font(None, ui(20)))
    menu = Menu("TTTT", [MenuItem("A", "a"), MenuItem("B", "b", False)], subtitle="sub", footer="foot")
    shade = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
    render = lambda font, text, color: font.render(text, True, color)
    menu.draw(screen, render, fonts, shade)
    title = render(fonts[0], "TTTT", (255, 255, 255)).get_rect(midtop=(SCREEN_WIDTH // 2, ui(Menu.TITLE_Y)))
    drawn = [screen.get_at((x, title.centery))[:3] for x in range(title.left, title.right)]
    assert any(pixel != (0, 0, 0) for pixel in drawn), "title drawn where expected"
