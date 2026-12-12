"""The application: main menu, starting/loading games, autosave on exit.

The :class:`App` owns the window and the main loop. It shows the main menu
until a game is started (New game / Load game / Continue), then runs that
:class:`~platform_fighter.game.Game`. The game's pause menu can ask to go
back to the main menu, load another slot or quit; the app autosaves the
running game to its slot whenever the game is left that way or the window
is closed.
"""

from __future__ import annotations

import random
from typing import Callable

import pygame

from .config import BACKGROUND, DEFAULT_KEYBINDS_PATH, FPS, GOLD, SCREEN_HEIGHT, SCREEN_WIDTH, WHITE, ui
from .controls_ui import ControlsMenu, menu_hint
from .game import Game
from .input import InputTracker, PlayerInput
from .keybinds import Keybinds, load_keybinds
from .render import TextCache
from .saves import SaveError, SaveManager
from .timing import clamp_frame_time
from .ui import BACK, Menu, MenuItem, MenuStack, confirm_menu, slot_menu

from .display import TITLE, create_window, is_fullscreen_key, toggle_fullscreen


class App:
    def __init__(
        self,
        saves: SaveManager | None = None,
        screen: pygame.Surface | None = None,
        game_factory: Callable[..., Game] = Game,
        keybinds: Keybinds | None = None,
    ) -> None:
        pygame.init()
        if screen is None:
            screen = create_window()
        self.screen = screen
        self.clock = pygame.time.Clock()
        self.saves = saves if saves is not None else SaveManager()
        self.game_factory = game_factory
        self.text_cache = TextCache()
        self.fonts = (pygame.font.Font(None, ui(64)), pygame.font.Font(None, ui(34)), pygame.font.Font(None, ui(22)))
        self.input = InputTracker()
        self.menus = MenuStack()
        self.game: Game | None = None
        self.running = True
        self.notice = ""  # one line shown under the main menu (e.g. load errors)
        # Key bindings from keybinds.ini (shared by every save).
        self.keybinds = keybinds if keybinds is not None else load_keybinds(DEFAULT_KEYBINDS_PATH)
        self.keybinds.apply()
        if self.keybinds.problems:
            extra = f" (+{len(self.keybinds.problems) - 1} more)" if len(self.keybinds.problems) > 1 else ""
            self.notice = f"keybinds.ini: {self.keybinds.problems[0]}{extra}"
        self.show_main_menu()

    # ------------------------------------------------------------------
    # Menus
    # ------------------------------------------------------------------
    def _main_menu(self) -> Menu:
        latest = self.saves.latest()
        continue_label = f"Continue (slot {latest.slot})" if latest else "Continue"
        return Menu(TITLE, [
            MenuItem(continue_label, f"load:{latest.slot}" if latest else "continue", latest is not None),
            MenuItem("New game", "new_menu"),
            MenuItem("Load game", "load_menu", any(info.usable for info in self.saves.slots())),
            MenuItem("Controls", "controls"),
            MenuItem("Delete save", "delete_menu", any(info.exists for info in self.saves.slots())),
            MenuItem("Quit", "quit"),
        ], subtitle="A platform fighter")

    def show_main_menu(self) -> None:
        self.game = None
        self.menus.replace_root(self._main_menu())
        self.input.clear()

    def _choose(self, action: str) -> None:
        if action == BACK:
            if len(self.menus) > 1:
                self.menus.pop()
        elif action == "new_menu":
            self.menus.push(slot_menu("New game: choose a slot", self.saves.slots(), "new", allow_empty=True))
        elif action == "load_menu":
            self.menus.push(slot_menu("Load game", self.saves.slots(), "load", allow_empty=False))
        elif action.startswith("new:"):
            slot = int(action.split(":")[1])
            if self.saves.info(slot).exists:
                self.menus.push(confirm_menu(f"Overwrite slot {slot}?", f"confirm_new:{slot}"))
            else:
                self.start_new_game(slot)
        elif action.startswith("confirm_new:"):
            self.start_new_game(int(action.split(":")[1]))
        elif action.startswith("load:"):
            self.load_game(int(action.split(":")[1]))
        elif action == "controls":
            self.menus.push(ControlsMenu(self.keybinds))
        elif action == "delete_menu":
            self.menus.push(slot_menu("Delete save", self.saves.slots(), "delete",
                                      enabled=lambda info: info.exists))
        elif action.startswith("delete:"):
            slot = int(action.split(":")[1])
            self.menus.push(confirm_menu(f"Delete slot {slot}? This cannot be undone.", f"confirm_delete:{slot}"))
        elif action.startswith("confirm_delete:"):
            slot = int(action.split(":")[1])
            self.saves.delete(slot)
            self.notice = f"Slot {slot} deleted."
            self.menus.replace_root(self._main_menu())
        elif action == "quit":
            self.running = False

    # ------------------------------------------------------------------
    # Games
    # ------------------------------------------------------------------
    def _new_game_object(self, slot: int) -> Game:
        return self.game_factory(screen=self.screen, slot=slot, saves=self.saves, rng=random.Random(),
                                 keybinds=self.keybinds)

    def start_new_game(self, slot: int) -> None:
        game = self._new_game_object(slot)
        game.save()  # claim the slot straight away
        self.game = game
        self.notice = ""

    def load_game(self, slot: int) -> bool:
        try:
            data = self.saves.read(slot)
            game = self._new_game_object(slot)
            game.load_save(data)
        except SaveError as exc:
            self.notice = str(exc)
            self.show_main_menu()
            return False
        self.game = game
        self.notice = ""
        return True

    def leave_game(self, then: str = "main_menu") -> None:
        """Autosave and leave the running game."""
        if self.game is not None:
            self.game.autosave()
        if then == "quit":
            self.game = None
            self.running = False
        else:
            self.show_main_menu()

    # ------------------------------------------------------------------
    # Loop
    # ------------------------------------------------------------------
    def handle_event(self, event: pygame.event.Event) -> None:
        if is_fullscreen_key(event):
            toggle_fullscreen()
        elif event.type == pygame.QUIT:
            self.leave_game("quit")
        elif self.game is not None:
            self.game.handle_event(event)
        elif isinstance(self.menus.top, ControlsMenu):
            self.menus.top.handle_event(event)

    def update(self, dt: float, controls: PlayerInput | None = None) -> None:
        if controls is None:
            controls = PlayerInput.from_keyboard()
        if self.game is not None:
            self.game.update(dt, controls)
            request, self.game.request = self.game.request, None
            if request in ("main_menu", "quit"):
                self.leave_game(request)
            elif request and request.startswith("load:"):
                self.load_game(int(request.split(":")[1]))
            return
        self.input.update(controls, dt)
        menu = self.menus.top
        action = menu.handle(self.input) if menu is not None else None
        if action is not None:
            self._choose(action)

    def draw(self) -> None:
        if self.game is not None:
            self.game.draw()
            return
        self.screen.fill(BACKGROUND)
        menu = self.menus.top
        if menu is not None:
            menu.hint = menu_hint(self.keybinds)
            menu.draw(self.screen, self.text_cache.render, self.fonts)
        if self.notice:
            surface = self.text_cache.render(self.fonts[2], self.notice, GOLD)
            self.screen.blit(surface, surface.get_rect(midbottom=(SCREEN_WIDTH // 2, SCREEN_HEIGHT - ui(50))))
        hint = self.text_cache.render(self.fonts[2], "Saves: " + str(self.saves.directory), WHITE)
        self.screen.blit(hint, (ui(10), ui(10)))
        pygame.display.flip()

    def run(self) -> None:
        try:
            while self.running:
                dt = clamp_frame_time(self.clock.tick(FPS) / 1000.0)
                for event in pygame.event.get():
                    self.handle_event(event)
                if not self.running:
                    break
                self.update(dt)
                if not self.running:
                    break
                self.draw()
        finally:
            pygame.quit()


def main() -> None:
    App().run()
