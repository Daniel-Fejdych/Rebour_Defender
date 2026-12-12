"""Tests for the keybinds file and rebinding."""

from __future__ import annotations

import pygame
import pytest

from platform_fighter.config import DEFAULT_KEYBINDS_PATH
from platform_fighter.input import ACTIONS, DEFAULT_KEYMAP, PlayerInput, active_keymap, set_active_keymap
from platform_fighter.keybinds import (
    ALWAYS_CANCEL,
    Keybinds,
    default_keymap,
    describe_keys,
    format_keybinds,
    key_code,
    key_name,
    load_keybinds,
    parse_keybinds,
    save_keybinds,
)


@pytest.fixture(autouse=True)
def restore_active_keymap():
    yield
    set_active_keymap(DEFAULT_KEYMAP)


def test_key_names_round_trip():
    for code in (pygame.K_a, pygame.K_LSHIFT, pygame.K_SPACE, pygame.K_F5, pygame.K_UP):
        assert key_code(key_name(code)) == code
    assert key_code("  Left Shift ") == pygame.K_LSHIFT
    assert key_code("not a key") is None
    assert describe_keys([pygame.K_w, pygame.K_UP]) == "W, Up"
    assert describe_keys([]) == "(none)"


def test_file_round_trip(tmp_path):
    path = tmp_path / "keys.ini"
    save_keybinds(path, default_keymap())
    binds = load_keybinds(path)
    assert binds.keymap == default_keymap() and binds.problems == [] and binds.path == path
    assert not (tmp_path / "keys.tmp").exists()


def test_file_is_human_readable():
    text = format_keybinds(default_keymap())
    assert text.startswith("# ") and "[keys]" in text
    assert "jump" in text and "= w, up" in text
    assert "left shift" in text, "pygame's plain key names"


def test_hand_edited_file():
    text = """
    # my keys
    [keys]
    jump = k        # comment after a value
    attack = space, F
    dash = x, banana
    """
    binds = parse_keybinds(text)
    assert binds.keys("jump") == (pygame.K_k,)
    assert binds.keys("attack") == (pygame.K_SPACE, pygame.K_f)
    assert binds.keys("dash") == (pygame.K_x,)
    assert binds.keys("left") == DEFAULT_KEYMAP["left"], "unlisted actions keep their defaults"
    assert binds.problems == ["dash: unknown key 'banana' (ignored)"]


@pytest.mark.parametrize(
    "text, problem",
    [
        ("[keys]\nfly = x\n", "unknown action 'fly'"),
        ("[keys]\njump = banana\n", "no usable keys, using the default"),
        ("[keys]\njump = f1\n", "reserved"),
        ("[keys]\njump = escape\n", "reserved"),
        ("not an ini file at all", "could not read the file"),
        ("[other]\na = b\n", "no [keys] section"),
    ],
)
def test_bad_files_never_lock_you_out(text, problem):
    binds = parse_keybinds(text)
    assert any(problem in p for p in binds.problems), binds.problems
    assert all(binds.keys(action) for action in ACTIONS), "every action still has keys"


def test_escape_always_cancels():
    binds = parse_keybinds("[keys]\ncancel = p\n")
    assert binds.keys("cancel") == (ALWAYS_CANCEL, pygame.K_p)


def test_missing_and_empty_files(tmp_path):
    assert load_keybinds(tmp_path / "nope.ini").keymap == default_keymap()
    assert parse_keybinds("").problems == []


def test_unreadable_file(tmp_path):
    (tmp_path / "dir.ini").mkdir()
    binds = load_keybinds(tmp_path / "dir.ini")
    assert binds.problems and binds.keymap == default_keymap()


def test_bind_reset_conflicts_and_save(tmp_path):
    binds = Keybinds(default_keymap(), path=tmp_path / "k.ini")
    binds.bind("dash", [pygame.K_e])
    assert binds.keys("dash") == (pygame.K_e,)
    assert binds.conflicts("dash") == ["interact"]
    assert binds.label("dash") == "E"
    with pytest.raises(ValueError, match="reserved"):
        binds.bind("jump", [pygame.K_F1])
    with pytest.raises(ValueError, match="Escape"):
        binds.bind("jump", [pygame.K_ESCAPE])
    with pytest.raises(KeyError):
        binds.bind("fly", [pygame.K_x])
    binds.bind("cancel", [pygame.K_p])
    assert binds.keys("cancel") == (ALWAYS_CANCEL, pygame.K_p)
    binds.save()
    assert load_keybinds(tmp_path / "k.ini").keys("dash") == (pygame.K_e,)
    binds.reset()
    assert binds.keymap == default_keymap()
    assert Keybinds({}).label("jump") == "?"


def test_save_needs_a_path():
    with pytest.raises(ValueError):
        Keybinds(default_keymap()).save()


def test_apply_changes_what_the_keyboard_means(monkeypatch):
    binds = Keybinds(default_keymap())
    binds.bind("jump", [pygame.K_k])
    binds.apply()
    assert active_keymap() is binds.keymap

    class Pressed:
        def __getitem__(self, key):
            return key == pygame.K_k

    monkeypatch.setattr(pygame.key, "get_pressed", lambda: Pressed())
    assert PlayerInput.from_keyboard().jump


def test_shipped_keybinds_file_matches_the_defaults():
    binds = load_keybinds(DEFAULT_KEYBINDS_PATH)
    assert binds.problems == []
    assert binds.keymap == default_keymap(), "keybinds.ini ships with the default keys"
