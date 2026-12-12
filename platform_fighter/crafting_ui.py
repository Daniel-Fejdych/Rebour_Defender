"""The crafting menu shown while using a crafting station.

Controls: W/S or arrows select, Space/Enter crafts, E or Esc closes. The
game is paused while the menu is open.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

import pygame

from .config import GOLD, GREEN, RED, SCREEN_HEIGHT, SCREEN_WIDTH, WHITE, ui
from .crafting import LOCKED, MISSING, OWNED, READY, CraftingCatalog, RecipeSpec, craft, recipe_status

if TYPE_CHECKING:  # pragma: no cover
    from .input import InputTracker
    from .player import Player

CLOSE, CRAFTED, REFUSED = "close", "crafted", "refused"
OWNED_TAG = "  (owned)"
GREY = (130, 130, 140)


class CraftingMenu:
    def __init__(self, catalog: CraftingCatalog, station_id: str) -> None:
        self.catalog = catalog
        self.station = catalog.stations[station_id]
        self.recipes: list[RecipeSpec] = catalog.recipes_at(station_id)
        self.selected = 0
        self._shade: pygame.Surface | None = None  # built once, reused every frame
        self._name_width: int | None = None  # width of the name column (fixed per menu)
        self.hint = "W/S select   Space craft   E/Esc close"  # set from the key bindings

    @property
    def current(self) -> RecipeSpec | None:
        return self.recipes[self.selected] if self.recipes else None

    def handle(self, input: "InputTracker", player: "Player") -> tuple[str, RecipeSpec | None] | None:
        """React to this frame's presses. Returns (outcome, recipe) or None."""
        if input.pressed("interact") or input.pressed("cancel"):
            return CLOSE, None
        if self.recipes:
            if input.pressed("up"):
                self.selected = (self.selected - 1) % len(self.recipes)
            if input.pressed("down"):
                self.selected = (self.selected + 1) % len(self.recipes)
        if input.pressed("attack") and self.current is not None:
            recipe = self.current
            return (CRAFTED if craft(recipe, player) else REFUSED), recipe
        return None

    # -- drawing -----------------------------------------------------------
    # Rows shown at once; longer lists scroll to keep the selection visible.
    VISIBLE_ROWS = 10
    ROW_HEIGHT = 34  # design units (scaled with ui())

    @property
    def first_visible(self) -> int:
        """Index of the top row shown (the list scrolls with the selection)."""
        rows = self.VISIBLE_ROWS
        if len(self.recipes) <= rows:
            return 0
        return max(0, min(self.selected - rows // 2, len(self.recipes) - rows))

    def draw(self, screen: pygame.Surface, player: "Player", text: Callable, fonts, shade: bool = True) -> None:
        """``shade=False`` when the caller already dimmed the background."""
        font, small = fonts
        shown = self.recipes[self.first_visible:self.first_visible + self.VISIBLE_ROWS]
        row = ui(self.ROW_HEIGHT)
        panel = pygame.Rect(0, 0, min(SCREEN_WIDTH - ui(20), ui(920)), ui(118) + row * max(1, len(shown)))
        panel.center = (SCREEN_WIDTH // 2, SCREEN_HEIGHT // 2 + ui(20))
        if shade:
            if self._shade is None:
                self._shade = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
                self._shade.fill((0, 0, 0, 150))
            screen.blit(self._shade, (0, 0))
        pygame.draw.rect(screen, (28, 26, 34), panel)
        pygame.draw.rect(screen, self.station.color, panel, width=ui(3))

        screen.blit(text(font, self.station.name, self.station.color), (panel.x + ui(16), panel.y + ui(12)))
        count = f"{self.selected + 1}/{len(self.recipes)}" if self.recipes else ""
        screen.blit(text(small, f"{self.hint}   {count}", GREY), (panel.x + ui(16), panel.y + ui(40)))

        # The cost column is placed after the longest name of *every* recipe
        # at this station (plus the "(owned)" tag), so it doesn't move while
        # scrolling or after crafting something.
        if self._name_width is None:
            self._name_width = max(
                (text(font, recipe.name + OWNED_TAG, WHITE).get_width() for recipe in self.recipes), default=0)
        cost_x = panel.x + ui(16) + self._name_width + ui(24)
        cost_right = panel.right - ui(12)

        y = panel.y + ui(66)
        for index, recipe in enumerate(shown, start=self.first_visible):
            status = recipe_status(recipe, player)
            highlight = pygame.Rect(panel.x + ui(8), y - ui(4), panel.width - ui(16), ui(30))
            if index == self.selected:
                pygame.draw.rect(screen, (55, 52, 66), highlight)
            name_color = {READY: WHITE, MISSING: GREY, OWNED: GREEN, LOCKED: GREY}[status]
            label = recipe.name + (OWNED_TAG if status == OWNED else "")
            screen.blit(text(font, label, name_color), (panel.x + ui(16), y))
            x = cost_x
            if status == LOCKED:
                screen.blit(text(small, f"needs {recipe.requires_text}", RED), (x, y + ui(4)))
            else:
                for resource, amount in recipe.cost.items():
                    have = player.inventory.count(resource)
                    color = GOLD if have >= amount else RED
                    cost = text(small, f"{resource.replace('_', ' ')} {have}/{amount}", color)
                    if x + cost.get_width() > cost_right:
                        screen.blit(text(small, "...", color), (x, y + ui(4)))  # never spill out of the panel
                        break
                    screen.blit(cost, (x, y + ui(4)))
                    x += cost.get_width() + ui(10)
            y += row
        if self.first_visible > 0:
            screen.blit(text(small, "^ more", GREY), (panel.right - ui(70), panel.y + ui(44)))
        if self.first_visible + len(shown) < len(self.recipes):
            screen.blit(text(small, "v more", GREY), (panel.right - ui(70), panel.bottom - ui(48)))

        current = self.current
        if current is not None and current.description:
            screen.blit(text(small, current.description, WHITE), (panel.x + ui(16), panel.bottom - ui(28)))
