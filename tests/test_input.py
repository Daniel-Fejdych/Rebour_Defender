"""Tests for the key map, input snapshots and the input tracker."""

from __future__ import annotations

import pygame
import pytest

from platform_fighter.input import ACTIONS, DEFAULT_KEYMAP, InputTracker, PlayerInput


class FakePressed:
    def __init__(self, *down: int) -> None:
        self.down = set(down)

    def __getitem__(self, key: int) -> bool:
        return key in self.down


def test_every_action_has_keys():
    assert set(DEFAULT_KEYMAP) == set(ACTIONS)
    assert all(DEFAULT_KEYMAP[a] for a in ACTIONS)


def test_original_controls_are_kept():
    keys = FakePressed(pygame.K_w, pygame.K_SPACE, pygame.K_LSHIFT, pygame.K_a, pygame.K_e)
    controls = PlayerInput.from_pressed(keys)
    assert controls.jump and controls.attack and controls.special and controls.left and controls.interact


def test_alternative_keys_and_custom_keymap():
    assert PlayerInput.from_pressed(FakePressed(pygame.K_LCTRL)).dash
    assert PlayerInput.from_pressed(FakePressed(pygame.K_TAB)).switch_weapon
    custom = {"jump": (pygame.K_z,)}
    assert PlayerInput.from_pressed(FakePressed(pygame.K_z), custom) == PlayerInput(jump=True)


def test_from_keyboard(monkeypatch):
    monkeypatch.setattr(pygame.key, "get_pressed", lambda: FakePressed(pygame.K_d))
    assert PlayerInput.from_keyboard() == PlayerInput(right=True)


@pytest.mark.parametrize("left, right, expected", [(0, 0, 0), (1, 0, -1), (0, 1, 1), (1, 1, 0)])
def test_horizontal(left, right, expected):
    assert PlayerInput(left=bool(left), right=bool(right)).horizontal == expected


def test_pressed_held_released():
    tracker = InputTracker()
    tracker.update(PlayerInput(jump=True), 0.016)
    assert tracker.pressed("jump") and tracker.held("jump")
    tracker.update(PlayerInput(jump=True), 0.016)
    assert not tracker.pressed("jump") and tracker.held("jump")
    tracker.update(PlayerInput(), 0.016)
    assert tracker.released("jump") and not tracker.held("jump")


def test_buffer_expires_and_can_be_consumed():
    tracker = InputTracker(buffer_time=0.1)
    tracker.update(PlayerInput(attack=True), 0.016)
    tracker.update(PlayerInput(), 0.05)
    assert tracker.buffered("attack")
    tracker.update(PlayerInput(), 0.06)
    assert not tracker.buffered("attack"), "expired after 0.1 s"
    tracker.update(PlayerInput(attack=True), 0.016)
    assert tracker.consume("attack")
    assert not tracker.consume("attack"), "used up"


def test_holding_does_not_rebuffer():
    tracker = InputTracker(buffer_time=0.1)
    tracker.update(PlayerInput(jump=True), 0.016)
    tracker.consume("jump")
    for _ in range(5):
        tracker.update(PlayerInput(jump=True), 0.016)
    assert not tracker.buffered("jump")


def test_clear_and_horizontal():
    tracker = InputTracker()
    tracker.update(PlayerInput(dash=True, left=True), 0.016)
    assert tracker.horizontal == -1
    tracker.clear()
    assert not tracker.buffered("dash")
