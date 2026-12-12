"""Player input: key mapping, per-frame snapshots, edges and buffering.

:class:`PlayerInput` is what was held down this frame (easy to construct in
tests, replays or from a gamepad). :class:`InputTracker` turns a stream of
snapshots into *events*: which actions were just pressed or released, and a
short buffer so a press slightly before it can take effect (jumping just
before landing, attacking during the previous swing's recovery) still counts.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from typing import Mapping, Sequence

import pygame

ACTIONS = (
    "left", "right", "up", "down", "jump", "attack", "special", "dash", "interact", "switch_weapon",
    "travel", "cancel",
)

DEFAULT_KEYMAP: dict[str, tuple[int, ...]] = {
    # Original controls are unchanged (W jump, Space attack, Left Shift heavy);
    # arrow keys / J-K-L work as alternatives. A key may serve several actions
    # (W is both "jump" and "up", for future up-attacks).
    "left": (pygame.K_a, pygame.K_LEFT),
    "right": (pygame.K_d, pygame.K_RIGHT),
    "up": (pygame.K_w, pygame.K_UP),
    "down": (pygame.K_s, pygame.K_DOWN),
    "jump": (pygame.K_w, pygame.K_UP),
    "attack": (pygame.K_SPACE, pygame.K_j, pygame.K_RETURN),
    "special": (pygame.K_LSHIFT, pygame.K_k),
    "dash": (pygame.K_LCTRL, pygame.K_l),
    "interact": (pygame.K_e,),
    "switch_weapon": (pygame.K_TAB, pygame.K_q),
    "travel": (pygame.K_m,),  # fast travel (needs the Wayfinder's Compass)
    "cancel": (pygame.K_ESCAPE, pygame.K_BACKSPACE),  # pause / close menus
}

# The key map used by PlayerInput.from_keyboard(). The app replaces it with
# the bindings from keybinds.ini (see platform_fighter.keybinds).
_active_keymap: Mapping[str, Sequence[int]] = DEFAULT_KEYMAP


def set_active_keymap(keymap: Mapping[str, Sequence[int]]) -> None:
    global _active_keymap
    _active_keymap = keymap


def active_keymap() -> Mapping[str, Sequence[int]]:
    return _active_keymap

# Seconds a press stays "buffered" waiting for a chance to act.
DEFAULT_BUFFER_TIME = 0.15


@dataclass(frozen=True)
class PlayerInput:
    """The set of actions held down during one frame."""

    left: bool = False
    right: bool = False
    up: bool = False
    down: bool = False
    jump: bool = False
    attack: bool = False
    special: bool = False
    dash: bool = False
    interact: bool = False
    switch_weapon: bool = False
    travel: bool = False
    cancel: bool = False

    @property
    def horizontal(self) -> int:
        """-1, 0 or 1. Pressing both directions cancels out."""
        return int(self.right) - int(self.left)

    def held(self, action: str) -> bool:
        return bool(getattr(self, action))

    @classmethod
    def from_pressed(
        cls,
        keys: Sequence[bool],
        keymap: Mapping[str, Sequence[int]] = DEFAULT_KEYMAP,
    ) -> "PlayerInput":
        """Build a snapshot from ``pygame.key.get_pressed()``."""
        return cls(**{action: any(keys[key] for key in keymap.get(action, ())) for action in ACTIONS})

    @classmethod
    def from_keyboard(cls, keymap: Mapping[str, Sequence[int]] | None = None) -> "PlayerInput":
        """Read the live keyboard using ``keymap`` (default: the active one)."""
        return cls.from_pressed(pygame.key.get_pressed(), keymap if keymap is not None else _active_keymap)


assert tuple(f.name for f in fields(PlayerInput)) == ACTIONS


class InputTracker:
    """Tracks presses, releases and buffered presses across frames."""

    def __init__(self, buffer_time: float = DEFAULT_BUFFER_TIME) -> None:
        self.buffer_time = buffer_time
        self.current = PlayerInput()
        self.previous = PlayerInput()
        self._buffer: dict[str, float] = {}

    def update(self, controls: PlayerInput, dt: float) -> None:
        self.previous, self.current = self.current, controls
        for action in list(self._buffer):
            self._buffer[action] -= dt
            if self._buffer[action] <= 0:
                del self._buffer[action]
        for action in ACTIONS:
            if self.pressed(action):
                self._buffer[action] = self.buffer_time

    # -- queries ---------------------------------------------------------
    @property
    def horizontal(self) -> int:
        return self.current.horizontal

    def held(self, action: str) -> bool:
        return self.current.held(action)

    def pressed(self, action: str) -> bool:
        """Went down this frame."""
        return self.current.held(action) and not self.previous.held(action)

    def released(self, action: str) -> bool:
        return self.previous.held(action) and not self.current.held(action)

    def buffered(self, action: str) -> bool:
        """Pressed within the last ``buffer_time`` seconds and not yet used."""
        return action in self._buffer

    def consume(self, action: str) -> bool:
        """Use up a buffered press; returns whether there was one."""
        return self._buffer.pop(action, None) is not None

    def clear(self) -> None:
        self._buffer.clear()
