"""Tests for the camera."""

from __future__ import annotations

import pygame

from platform_fighter.camera import Camera

VIEW = pygame.Rect(0, 80, 800, 520)


def test_small_rooms_are_centred():
    cam = Camera(VIEW)
    cam.follow(pygame.Rect(10, 10, 28, 28), 640, 320)
    assert cam.offset == (80, 80 + 100)


def test_big_rooms_follow_the_target():
    cam = Camera(VIEW)
    cam.follow(pygame.Rect(2000, 1000, 28, 28), 8000, 4000)
    assert (cam.x, cam.y) == (2014 - 400, 1014 - 260)
    assert cam.to_screen(pygame.Rect(2000, 1000, 28, 28)).center == (400, 80 + 260)


def test_camera_is_clamped_to_the_room():
    cam = Camera(VIEW)
    cam.follow(pygame.Rect(5, 5, 28, 28), 8000, 4000)
    assert (cam.x, cam.y) == (0, 0)
    cam.follow(pygame.Rect(7990, 3990, 28, 28), 8000, 4000)
    assert (cam.x, cam.y) == (8000 - 800, 4000 - 520)


def test_visibility():
    cam = Camera(VIEW)
    cam.follow(pygame.Rect(2000, 1000, 28, 28), 8000, 4000)
    area = cam.visible_area
    assert area.size == (801, 521), "a 1 px margin so partly visible edge tiles are drawn"
    assert cam.is_visible(pygame.Rect(2000, 1000, 10, 10))
    assert not cam.is_visible(pygame.Rect(100, 100, 10, 10))
    assert cam.is_visible(pygame.Rect(area.right + 5, area.top, 4, 4), margin=10)
