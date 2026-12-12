"""Key bindings stored in ``keybinds.ini``, shared by every save.

The file is plain text, meant to be edited in any text editor (the game
doesn't need to be running)::

    [keys]
    jump = w, up
    attack = space, j, return

Key names are pygame's (``a``, ``space``, ``left shift``, ``return``,
``escape``, ``f5``...). Several keys per action are separated by commas.
The game rewrites the file when keys are rebound from the Controls menu.

Problems never lock you out: an unknown key name is skipped, an action
with no usable key falls back to its default, and **Esc** always stays
bound to back / pause.
"""

from __future__ import annotations

import configparser
from dataclasses import dataclass, field
from os import PathLike
from pathlib import Path
from typing import Mapping, Sequence, Union

import pygame

from .config import DEFAULT_KEYBINDS_PATH
from .input import ACTIONS, DEFAULT_KEYMAP, set_active_keymap

StrPath = Union[str, "PathLike[str]"]

SECTION = "keys"

# Keys the game keeps for itself: Esc always works as "back / pause" (so a
# bad binding can never trap you in a menu) and F1 toggles the debug view.
ALWAYS_CANCEL = pygame.K_ESCAPE
RESERVED = {pygame.K_F1: "the hitbox debug view"}

ACTION_LABELS = {
    "left": "Move left",
    "right": "Move right",
    "up": "Up (menus)",
    "down": "Down / fast-fall",
    "jump": "Jump",
    "attack": "Attack / confirm",
    "special": "Special attack",
    "dash": "Dash",
    "interact": "Use (doors, chests, stations)",
    "switch_weapon": "Switch weapon",
    "travel": "Fast travel",
    "cancel": "Back / pause",
}


def _ensure_pygame() -> None:
    # Key names need SDL; loading keybinds must work before the game starts.
    if not pygame.get_init():
        pygame.init()


def key_name(code: int) -> str:
    _ensure_pygame()
    return pygame.key.name(code)


def key_code(name: str) -> int | None:
    """The pygame key code for a name like ``"left shift"`` (None if unknown)."""
    _ensure_pygame()
    try:
        return pygame.key.key_code(name.strip().lower())
    except ValueError:
        return None


def describe_keys(codes: Sequence[int]) -> str:
    return ", ".join(key_name(code).title() for code in codes) or "(none)"


@dataclass
class Keybinds:
    """The active key map plus any problems found while loading it."""

    keymap: dict[str, tuple[int, ...]]
    problems: list[str] = field(default_factory=list)
    path: Path | None = None

    def keys(self, action: str) -> tuple[int, ...]:
        return self.keymap.get(action, ())

    def label(self, action: str) -> str:
        """The first key of an action, for hints like "[E] Open chest"."""
        keys = self.keys(action)
        return key_name(keys[0]).title() if keys else "?"

    def bind(self, action: str, keys: Sequence[int]) -> None:
        if action not in ACTIONS:
            raise KeyError(f"Unknown action {action!r}.")
        for code in keys:
            if code in RESERVED:
                raise ValueError(f"{key_name(code).title()} is reserved for {RESERVED[code]}.")
            if code == ALWAYS_CANCEL and action != "cancel":
                raise ValueError("Escape is reserved for back / pause.")
        self.keymap[action] = _with_escape(action, tuple(dict.fromkeys(keys)))

    def reset(self) -> None:
        self.keymap = default_keymap()

    def apply(self) -> None:
        """Make these the keys the game reads."""
        set_active_keymap(self.keymap)

    def conflicts(self, action: str) -> list[str]:
        """Other actions sharing a key with ``action``."""
        mine = set(self.keys(action))
        return [other for other, keys in self.keymap.items() if other != action and mine & set(keys)]

    def save(self, path: StrPath | None = None) -> None:
        path = Path(path) if path is not None else self.path
        if path is None:
            raise ValueError("No keybinds file to save to.")
        save_keybinds(path, self.keymap)
        self.path = path


def default_keymap() -> dict[str, tuple[int, ...]]:
    return {action: tuple(DEFAULT_KEYMAP[action]) for action in ACTIONS}


def _with_escape(action: str, keys: tuple[int, ...]) -> tuple[int, ...]:
    if action == "cancel" and ALWAYS_CANCEL not in keys:
        return (ALWAYS_CANCEL, *keys)
    return keys


def parse_keybinds(text: str) -> Keybinds:
    """Read keybinds from the file's text; never raises for bad content."""
    keymap = default_keymap()
    problems: list[str] = []
    parser = configparser.ConfigParser(inline_comment_prefixes=("#", ";"), interpolation=None)
    try:
        parser.read_string(text)
    except configparser.Error as exc:
        return Keybinds(keymap, [f"could not read the file ({exc.__class__.__name__}); using default keys"])
    if not parser.has_section(SECTION):
        return Keybinds(keymap, [f"no [{SECTION}] section; using default keys"] if text.strip() else [])

    for action, value in parser.items(SECTION):
        if action not in ACTIONS:
            problems.append(f"unknown action {action!r} (known: {', '.join(ACTIONS)})")
            continue
        codes = []
        for name in value.split(","):
            if not name.strip():
                continue
            code = key_code(name)
            if code is None:
                problems.append(f"{action}: unknown key {name.strip()!r} (ignored)")
            elif code in RESERVED or (code == ALWAYS_CANCEL and action != "cancel"):
                problems.append(f"{action}: {name.strip()!r} is reserved (ignored)")
            else:
                codes.append(code)
        if codes:
            keymap[action] = _with_escape(action, tuple(dict.fromkeys(codes)))
        else:
            problems.append(f"{action}: no usable keys, using the default ({describe_keys(keymap[action])})")
    return Keybinds(keymap, problems)


def format_keybinds(keymap: Mapping[str, Sequence[int]]) -> str:
    lines = [
        "# Rebour Defender key bindings - edit with any text editor.",
        "#",
        "# One line per action: action = key, key, ...   (several keys allowed)",
        "# Key names: letters (a, w), digits (1), space, return, tab, escape,",
        "# backspace, left shift, right shift, left ctrl, left alt, up, down,",
        "# left, right, f2 ... f12, keypad names like [1] ...",
        "# Lines starting with # are comments. Unknown keys are ignored; an action",
        "# left without keys gets its default. Esc always works as back / pause,",
        "# and F1 is kept for the debug view. Delete this file to restore defaults.",
        "# The game rewrites this file when you rebind keys in Options > Controls.",
        "",
        f"[{SECTION}]",
    ]
    width = max(len(action) for action in ACTIONS)
    rows = [(action, ", ".join(key_name(code) for code in keymap.get(action, ()))) for action in ACTIONS]
    names_width = max(len(names) for _, names in rows)
    for action, names in rows:
        lines.append(f"{action.ljust(width)} = {names.ljust(names_width)}  # {ACTION_LABELS.get(action, action)}")
    return "\n".join(lines) + "\n"


def save_keybinds(path: StrPath, keymap: Mapping[str, Sequence[int]]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(format_keybinds(keymap), encoding="utf-8")
    tmp.replace(path)


def load_keybinds(path: StrPath = DEFAULT_KEYBINDS_PATH) -> Keybinds:
    """Load the keybinds file; a missing file means default keys."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return Keybinds(default_keymap(), [], path)
    except OSError as exc:
        return Keybinds(default_keymap(), [f"could not read {path.name} ({exc}); using default keys"], path)
    binds = parse_keybinds(text)
    binds.path = path
    return binds
